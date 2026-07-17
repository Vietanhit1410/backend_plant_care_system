import asyncio
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.core.database import SessionLocal
from app.core.logger_config import setup_logger
from app.models.plant_log import LogsPlant
from app.models.device import Device
from app.models.device_knowledge import DeviceKnowledge
from app.models.weather import WeatherData
from app.models.enums import LogPlantStatus
from utils.package_loader import PackageLoader
from app.core.package_config import PlantPackageConfig
from app.infrastructure.mqtt_client import mqtt_manager

from .environmental import evaluate_environment
from .stability import is_in_deadzone, detect_interference, calc_confidence
from .learning import evolve_value, evolve_weather_weights
from .planner import calc_water_ml

logger = setup_logger(__name__)


async def wait_user_response(log_id: str, id_device: str, timeout_seconds: int = 300):
    logger.info(f"⏳ Bắt đầu đếm ngược {timeout_seconds}s chờ User phản hồi bệnh cho Log {log_id}...")
    await asyncio.sleep(timeout_seconds)

    db = SessionLocal()
    try:
        log = db.query(LogsPlant).filter(LogsPlant.id_log == log_id).first()
        # Nếu hết 5 phút mà Log vẫn kẹt ở USER_PENDING
        if log and log.diagnosis_status == LogPlantStatus.USER_PENDING:
            logger.warning(f"⏰ Hết 5 phút! User không phản hồi Log {log_id}. Tự động SKIP.")

            # 1. Đổi trạng thái thành USER_SKIP
            log.diagnosis_status = LogPlantStatus.USER_SKIP
            log.user_done = "Quá 5p không phản hồi"
            log.system_action_desc = "Người dùng không xác nhận bệnh trong 5 phút. Tự động bỏ qua (Skip)."
            db.commit()

            # 2. Bắn WebSocket ép Frontend gỡ màn hình khóa "Đang bận"
            device = db.query(Device).filter(Device.id_device == id_device).first()
            if device and device.id_user:
                from app.core.ws_manager import manager
                await manager.send_personal_message({
                    "type": "STATE_UPDATE",
                    "current_action_state": "IDLE",
                    "is_locked": False,
                    "message": "Đã quá 5 phút. Hệ thống tự động bỏ qua chẩn đoán bệnh."
                }, device.id_user)
    except Exception as e:
        logger.exception(f"❌ Lỗi trong Background Task wait_user_response: {e}")
    finally:
        db.close()


async def wait_moisture_timeout(log_id: str, id_user: int, timeout_seconds: int = 300):
    """
    Đếm ngược chờ thiết bị đo độ ẩm sau khi bơm.
    Nếu hết thời gian mà mạch không gửi tín hiệu post_irrigation, đánh dấu FAILED.
    """
    logger.info(f"⏳ Kích hoạt đếm ngược {timeout_seconds}s chờ nước ngấm cho Log {log_id}...")
    await asyncio.sleep(timeout_seconds)

    db = SessionLocal()
    try:
        log = db.query(LogsPlant).filter(LogsPlant.id_log == log_id).first()

        # Nếu sau khi ngủ dậy, status vẫn kẹt ở trạng thái đo độ ẩm
        if log and log.diagnosis_status == LogPlantStatus.WAITING_MOISTURE_AFTER:
            logger.warning(f"⏰ Hết thời gian! Thiết bị mất kết nối khi đo độ ẩm cho Log {log_id}. Chuyển sang FAILED.")

            log.diagnosis_status = LogPlantStatus.FAILED
            log.system_action_desc = (
                                                 log.system_action_desc or "") + " | LỖI: Mất tín hiệu mạng từ thiết bị sau khi bơm."
            db.commit()

            # Bắn WebSocket để Frontend ngay lập tức gỡ bỏ vòng quay Loading (Trả quyền điều khiển)
            from app.core.ws_manager import manager
            if id_user:
                await manager.send_personal_message({
                    "type": "CYCLE_TIMEOUT",
                    "new_state": "IDLE",
                    "message": "Thiết bị mất phản hồi sau khi tưới. Đã hủy bỏ chu kỳ hiện tại.",
                    "log_id": log_id
                }, id_user)

    except Exception as e:
        logger.exception(f"❌ Lỗi trong Background Task wait_moisture_timeout: {e}")
    finally:
        db.close()


async def wait_pump_timeout(log_id: str, id_user: int, timeout_seconds: int = 180):
    """Đếm ngược chờ máy bơm hoàn thành. Nếu quá 3 phút mạch không báo tắt bơm -> Lỗi phần cứng"""
    logger.info(f"⏳ Kích hoạt đếm ngược {timeout_seconds}s chờ tắt bơm cho Log {log_id}...")
    await asyncio.sleep(timeout_seconds)

    db = SessionLocal()
    try:
        log = db.query(LogsPlant).filter(LogsPlant.id_log == log_id).first()
        # Nếu vẫn kẹt ở WAITING_POST_WATER
        if log and log.diagnosis_status == LogPlantStatus.WAITING_POST_WATER:
            logger.warning(f"⏰ Hết thời gian chờ bơm! Log {log_id} bị kẹt. Đánh rớt thành FAILED.")
            log.diagnosis_status = LogPlantStatus.FAILED
            log.system_action_desc = (
                                                 log.system_action_desc or "") + " | LỖI PHẦN CỨNG: Không tưới được, vui lòng kiểm tra máy bơm."
            db.commit()

            from app.core.ws_manager import manager
            if id_user:
                await manager.send_personal_message({
                    "type": "CYCLE_TIMEOUT",
                    "new_state": "IDLE",
                    "message": "Lỗi phần cứng: Máy bơm không phản hồi, đã hủy bỏ.",
                    "log_id": log_id
                }, id_user)
    except Exception as e:
        logger.exception(f"❌ Lỗi trong Background Task wait_pump_timeout: {e}")
    finally:
        db.close()
class SmartOrchestrator:

    def _get_or_init_brain(self, db: Session, device: Device) -> DeviceKnowledge:
        brain = db.query(DeviceKnowledge).filter_by(id_device=device.id_device).first()
        if not brain:
            brain = DeviceKnowledge(
                id_device=device.id_device, id_package=device.id_package,
                learned_E=20.0, learned_R_base=0.5, stability_confidence=0.1
            )
            db.add(brain)
            db.commit()
            db.refresh(brain)
        return brain

    def _get_prev_log(self, db: Session, device_id: str, current_log_id: str) -> LogsPlant:
        return db.query(LogsPlant).filter(
            LogsPlant.id_device == device_id,
            LogsPlant.id_log != current_log_id,
            LogsPlant.diagnosis_status.in_([LogPlantStatus.COMPLETED, LogPlantStatus.WAITING_POST_WATER])
        ).order_by(desc(LogsPlant.created_at)).first()

    def _handle_learning_absorption_phase(self, log: LogsPlant, payload: dict, brain: DeviceKnowledge,
                                          cfg: PlantPackageConfig):
        if log.ai_detected and log.ai_detected != "healthy":
            logger.info("🚫 Bỏ qua học Hệ số ngấm (E) vì cây đang mắc bệnh.")
            log.diagnosis_status = LogPlantStatus.COMPLETED
            return

        log.moisture_after = payload.get("soil_moisture")
        log.diagnosis_status = LogPlantStatus.COMPLETED

        if not is_in_deadzone(log.moisture_after, log.moisture_before, cfg.stability_and_learning.deadzone_threshold):
            actual_gain = log.moisture_after - log.moisture_before
            if actual_gain > 1.0 and log.water_amount > 0:
                measured_E = log.water_amount / actual_gain
                conf = calc_confidence(
                    actual=measured_E, predicted=0.0, learned=brain.learned_E,
                    w_hist=cfg.stability_and_learning.confidence_weights["history_consistency"],
                    w_sens=cfg.stability_and_learning.confidence_weights["sensor_stability"],
                    w_weath=0.0, is_evaporation=False
                )
                brain.learned_E = evolve_value(
                    old_val=brain.learned_E, measured_val=measured_E, conf_score=conf,
                    alpha=cfg.stability_and_learning.learning_rate_alpha,
                    max_delta_pct=cfg.stability_and_learning.max_delta_step_percent,
                    outlier_pct=cfg.stability_and_learning.outlier_threshold_percent
                )
                log.reliability_score = conf
                logger.info(f"🧠 Đã tiến hóa [E] thành {brain.learned_E:.2f}")

    def _handle_learning_evaporation_phase(self, db: Session, log: LogsPlant, device: Device, weather: WeatherData,
                                           payload: dict, brain: DeviceKnowledge, cfg: PlantPackageConfig):
        log.moisture_before = payload.get("soil_moisture", log.moisture_before)
        prev_log = self._get_prev_log(db, device.id_device, log.id_log)

        if prev_log:
            if prev_log.ai_detected and prev_log.ai_detected != "healthy":
                logger.info("🚫 Bỏ qua học Hệ số bốc hơi (R_base) vì chu kỳ trước cây mắc bệnh.")
                return

            # ==========================================
            # TRẠM 1: KIỂM DUYỆT THỜI GIAN (TIME TTL)
            # ==========================================
            cycle_hours = (device.cycle_setting_time or 60) / 60.0
            time_diff_hours = (log.created_at - prev_log.created_at).total_seconds() / 3600.0

            if time_diff_hours <= 0: return

            if time_diff_hours > (1.5 * cycle_hours):
                logger.warning(
                    f"🚫 [GATEKEEPER] CẤM HỌC TẬP: Chu kỳ bị gián đoạn ({time_diff_hours:.1f}h > {1.5 * cycle_hours:.1f}h). Mất tín hiệu thời tiết thực.")
                return

            # ==========================================
            # TRẠM 2: KIỂM DUYỆT UY TÍN API (API ACCURACY)
            # ==========================================
            if weather and prev_log.weather:
                temp_diff = abs(weather.temperature - prev_log.weather.temperature)
                hum_diff = abs(weather.humidity - prev_log.weather.humidity)

                if temp_diff > 5.0 or hum_diff > 20.0:
                    logger.warning(
                        f"🚫 [GATEKEEPER] CẤM HỌC TẬP: API Dự báo lừa đảo! (Nhiệt lệch {temp_diff:.1f}°C, Ẩm lệch {hum_diff:.1f}%).")
                    return

            last_peak = prev_log.moisture_after if prev_log.moisture_after else prev_log.moisture_before

            # ==========================================
            # TRẠM 3: KIỂM DUYỆT NHIỄU VẬT LÝ
            # ==========================================
            is_interference = detect_interference(
                current_m=log.moisture_before, prev_m=last_peak,
                pump_ml=prev_log.water_amount, limit=cfg.stability_and_learning.interference_limit
            )

            if is_interference:
                prev_log.diagnosis_status = LogPlantStatus.EXTERNAL_INTERFERENCE
                logger.warning("🚫 [GATEKEEPER] CẤM HỌC TẬP: Phát hiện nhiễu ngoại cảnh (Có mưa rào / Tưới tay).")
                return

            # NẾU QUA ĐƯỢC 3 TRẠM -> TIẾN HÀNH HỌC TẬP
            if not is_in_deadzone(log.moisture_before, last_peak, cfg.stability_and_learning.deadzone_threshold):
                actual_loss_total = last_peak - log.moisture_before
                if actual_loss_total > 0:

                    # Quy đổi Lượng mất (%) -> Vận tốc mất (%/giờ)
                    actual_velocity = actual_loss_total / time_diff_hours
                    predicted_velocity = (prev_log.system_predicted_loss or 0.0) / cycle_hours

                    # 1. HỌC TRỌNG SỐ THỜI TIẾT TỪ VẬN TỐC (BACKPROPAGATION)
                    if prev_log.factor_vpd is not None:
                        prev_factors = {"vpd": prev_log.factor_vpd, "uv": prev_log.factor_uv,
                                        "wind": prev_log.factor_wind}
                        evolve_weather_weights(
                            brain=brain, actual_loss=actual_velocity, predicted_loss=predicted_velocity,
                            prev_factors=prev_factors, alpha=cfg.stability_and_learning.learning_rate_alpha
                        )

                    # 2. HỌC HỆ SỐ R_BASE TỪ VẬN TỐC
                    weather_mult_used = predicted_velocity / brain.learned_R_base if brain.learned_R_base > 0 else 1.0
                    measured_R = (actual_velocity / weather_mult_used) if weather_mult_used > 0 else actual_velocity

                    conf = calc_confidence(
                        actual=actual_velocity, predicted=predicted_velocity, learned=brain.learned_R_base,
                        w_hist=cfg.stability_and_learning.confidence_weights["history_consistency"],
                        w_sens=cfg.stability_and_learning.confidence_weights["sensor_stability"],
                        w_weath=cfg.stability_and_learning.confidence_weights["weather_alignment"],
                        is_evaporation=True
                    )
                    brain.learned_R_base = evolve_value(
                        old_val=brain.learned_R_base, measured_val=measured_R, conf_score=conf,
                        alpha=cfg.stability_and_learning.learning_rate_alpha,
                        max_delta_pct=cfg.stability_and_learning.max_delta_step_percent,
                        outlier_pct=cfg.stability_and_learning.outlier_threshold_percent
                    )
                    log.evaporation_loss_actual = actual_loss_total  # Lưu tổng số mất để ra DB dễ nhìn
                    logger.info(f"🧠 Đã tiến hóa [R_base] thành {brain.learned_R_base:.2f} %/h")

    def _handle_biological_protection_phase(self, log: LogsPlant, id_device: str) -> bool:
        if log.trigger_source == "manual":
            return False

        if log.ai_detected and log.ai_detected != "healthy":
            logger.warning(f"🦠 AI Phát hiện bệnh: {log.ai_detected}. Treo máy chờ người dùng!")
            log.diagnosis_status = LogPlantStatus.USER_PENDING
            log.system_action_desc = f"Hệ thống tạm dừng do phát hiện dấu hiệu: {log.ai_detected}"
            asyncio.create_task(wait_user_response(log.id_log, id_device, 300))
            return True
        return False

    def _handle_planning_phase(self, log: LogsPlant, device: Device, weather: WeatherData, brain: DeviceKnowledge,
                               cfg: PlantPackageConfig) -> dict | None:
        if weather and device.is_outside:
            env_result = evaluate_environment(
                temp=weather.temperature, hum=weather.humidity, uv=weather.uv_index,
                wind=weather.wind_speed, press=weather.pressure, rain_prob=weather.rain_probability,
                ideal_temp_max=cfg.biological_profile.ideal_range["temperature"]["max"],
                ideal_temp_min=cfg.biological_profile.ideal_range["temperature"]["min"],
                ideal_hum_max=cfg.biological_profile.ideal_range["humidity"]["max"],
                ideal_hum_min=cfg.biological_profile.ideal_range["humidity"]["min"],
                ideal_uv_max=cfg.biological_profile.ideal_range["uv_index"]["max"],
                ideal_wind_max=cfg.biological_profile.ideal_range["wind_speed"]["max"],
                w_vpd=brain.weight_vpd, w_uv=brain.weight_uv, w_wind=brain.weight_wind,
                vpd_h_slope=cfg.environmental_factors.vpd_high_slope,
                vpd_l_slope=cfg.environmental_factors.vpd_low_slope,
                f_max=cfg.environmental_factors.factor_max_limit,
                f_min=cfg.environmental_factors.factor_min_limit,
                uv_slope=cfg.environmental_factors.uv_slope,
                wind_slope=cfg.environmental_factors.wind_slope,
                rain_min_prob=cfg.rain_strategy.min_prob,
                rain_reduction=cfg.rain_strategy.reduction_factor,
                current_moisture=log.moisture_before,
                crit_moisture=cfg.biological_profile.ideal_range["soil_moisture"]["critical"]
            )

            mult = env_result["final_multiplier"]
            should_water = env_result["should_water"]

            log.factor_vpd = env_result["factors"]["vpd"]
            log.factor_uv = env_result["factors"]["uv"]
            log.factor_wind = env_result["factors"]["wind"]
            log.weight_vpd_used = brain.weight_vpd
            log.weight_uv_used = brain.weight_uv
            log.weight_wind_used = brain.weight_wind

        else:
            mult, should_water = 1.0, True
            log.factor_vpd = log.factor_uv = log.factor_wind = 1.0
            log.weight_vpd_used = log.weight_uv_used = log.weight_wind_used = 0.0

        cycle_hours = (device.cycle_setting_time or 60) / 60.0
        log.system_predicted_loss = round(brain.learned_R_base * mult * cycle_hours, 2)
        log.system_action_desc = f"Hệ số thời tiết: {mult:.2f}x | Dự kiến {cycle_hours:.1f}h tới mất: {log.system_predicted_loss}%"

        ml_to_pump = 0
        if should_water:
            ml_to_pump = calc_water_ml(
                current_m=log.moisture_before,
                r_base=brain.learned_R_base,
                w_factor=mult,
                cycle_hours=cycle_hours,
                target_m=cfg.biological_profile.ideal_range["soil_moisture"]["target"],
                max_m=cfg.biological_profile.ideal_range["soil_moisture"]["max"],
                learned_E=brain.learned_E,
                safety_margin=cfg.pump_hardware.safety_margin,
                min_ml=cfg.pump_hardware.min_ml,
                max_ml=cfg.pump_hardware.max_ml
            )

        # ==========================================
        # LUỒNG THỦ CÔNG (MANUAL)
        # ==========================================
        if log.trigger_source == "manual":
            # LUÔN LUÔN CHUYỂN VỀ TRẠNG THÁI NÀY ĐỂ HIỆN LÊN MÀN HÌNH FRONTEND
            log.diagnosis_status = LogPlantStatus.USER_MANUAL_CARE
            if ml_to_pump > 0:
                log.system_action_desc = f"ĐỀ XUẤT TƯỚI: {ml_to_pump}ml. (Hệ số thời tiết: {mult:.2f}x)"
            else:
                log.system_action_desc = f"ĐỀ XUẤT: KHÔNG TƯỚI. (Đất đủ ẩm, Hệ số TT: {mult:.2f}x)"
            return None

        # ==========================================
        # LUỒNG TỰ ĐỘNG (AUTO)
        # ==========================================
        if ml_to_pump > 0:
            log.water_amount = ml_to_pump
            log.diagnosis_status = LogPlantStatus.WAITING_POST_WATER
            log.system_action_desc = f"QUYẾT ĐỊNH: TƯỚI {ml_to_pump}ml. (Hệ số thời tiết: {mult:.2f}x)"
            return {"action": "relay_on", "value": ml_to_pump, "id_log": log.id_log,
                    "trigger_source": log.trigger_source}

        # Nếu Auto mà đất đủ ẩm -> Mới chốt sổ
        log.diagnosis_status = LogPlantStatus.COMPLETED
        log.system_action_desc = f"QUYẾT ĐỊNH: KHÔNG TƯỚI. (Lý do: Đất vẫn đủ ẩm, Hệ số TT: {mult:.2f}x)"
        return None

    async def process_telemetry(self, db: Session, payload: dict, log: LogsPlant):
        logger.info(f"--- [BẮT ĐẦU ORCHESTRATOR] Log_ID: {log.id_log} ---")

        id_device = log.id_device
        device = db.query(Device).filter_by(id_device=id_device).first()
        brain = self._get_or_init_brain(db, device)
        weather = db.query(WeatherData).filter_by(id_weather_data=log.id_weather_data).first()
        cfg = PackageLoader.get_package_params(device.id_package)

        if payload.get("trigger_learning") == "post_irrigation":
            self._handle_learning_absorption_phase(log, payload, brain, cfg)
            db.commit()

            # [THÊM MỚI] Chu kỳ thành công rực rỡ, giải phóng giao diện về IDLE
            from app.core.ws_manager import manager
            if device.id_user:
                await manager.send_personal_message({
                    "type": "CYCLE_COMPLETED",
                    "new_state": "IDLE",
                    "message": "Chu kỳ tưới và học tập đã hoàn tất thành công.",
                    "log_id": log.id_log
                }, device.id_user)

            return None

        # TRUYỀN THÊM device VÀ weather VÀO ĐỂ GATEKEEPER CÓ THỂ ĐỐI CHIẾU
        self._handle_learning_evaporation_phase(db, log, device, weather, payload, brain, cfg)

        is_paused = self._handle_biological_protection_phase(log, id_device)
        if is_paused:
            db.commit()
            return None

        mqtt_command = self._handle_planning_phase(log, device, weather, brain, cfg)
        db.commit()
        return mqtt_command


smart_orchestrator = SmartOrchestrator()