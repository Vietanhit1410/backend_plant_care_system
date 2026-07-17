from collections import defaultdict
from sqlalchemy.orm import Session
from app.models.plant_log import LogsPlant, LogPlantStatus
from app.models.device import Device
from app.models.device_knowledge import DeviceKnowledge
from app.infrastructure.mqtt_client import mqtt_manager
from utils.package_loader import PackageLoader
from app.services.smart_engine.planner import calc_water_ml

# THÊM BỘ GHI LOG
from app.core.logger_config import setup_logger

logger = setup_logger(__name__)


class DiagnosisService:

    def process_user_checklist(self, db: Session, id_log: str, selected_symptoms: list, user_action: str) -> dict:
        logger.info(f"🧑‍⚕️ Bắt đầu xử lý chẩn đoán từ User cho Log {id_log} | Hành động: {user_action}")

        log = db.query(LogsPlant).filter(LogsPlant.id_log == id_log).first()
        if not log or log.diagnosis_status != LogPlantStatus.USER_PENDING:
            logger.error("❌ Log không hợp lệ hoặc đã qua trạng thái chờ.")
            return {"error": True, "message": "Bản ghi không hợp lệ hoặc đã được xử lý."}

        device = db.query(Device).filter(Device.id_device == log.id_device).first()
        ai_class = log.ai_detected

        if user_action == "skip":
            logger.info("⏩ Người dùng chọn SKIP.")
            self._handle_user_skip(db, log, device)
            return {"error": False, "status": "skipped", "message": "Đã bỏ qua chẩn đoán. Hệ thống không can thiệp."}

        logger.info(f"📊 Triệu chứng User tick: {selected_symptoms}")
        final_disease_id = self._calculate_disease_score(device.id_package, ai_class, selected_symptoms)

        if not final_disease_id:
            logger.warning("⚠️ Không đủ điểm để kết luận bệnh. Ép về SKIP.")
            log.diagnosis_status = LogPlantStatus.USER_SKIP
            log.system_action_desc = "Các triệu chứng User chọn chưa đủ điểm để chốt bệnh cụ thể. Tự động bỏ qua."
            db.commit()
            return {"error": True, "message": "Chưa đủ triệu chứng để kết luận bệnh cụ thể."}

        logger.info(f"✅ Đã chốt bệnh thành công: {final_disease_id.upper()}")
        return self._apply_system_care(db, log, device, final_disease_id)

    def _handle_user_skip(self, db: Session, log: LogsPlant, device: Device):
        log.diagnosis_status = LogPlantStatus.USER_SKIP
        brain = db.query(DeviceKnowledge).filter_by(id_device=device.id_device).first()
        if brain:
            brain.skip_count += 1
        log.system_action_desc = "Người dùng đã bỏ qua cảnh báo bệnh."
        db.commit()

    def _calculate_disease_score(self, package_id: str, ai_class: str, selected_symptoms: list) -> str:
        checklist_cfg = PackageLoader.get_checklist(package_id).get(ai_class, {})
        diseases_cfg = PackageLoader.get_diseases(package_id) or {}

        disease_scores = defaultdict(float)

        for symptom in checklist_cfg.get("symptoms", []):
            if symptom["id"] in selected_symptoms:
                for disease_id, weight in symptom.get("disease_mapping", {}).items():
                    disease_scores[disease_id] += weight

        final_disease_id = None
        max_score = 0.0

        for d_id, score in disease_scores.items():
            threshold = diseases_cfg.get(d_id, {}).get("threshold", 0.7)
            logger.debug(f" - Bệnh {d_id}: Điểm = {score} (Ngưỡng = {threshold})")
            if score >= threshold and score > max_score:
                final_disease_id = d_id
                max_score = score

        return final_disease_id

    def _apply_system_care(self, db: Session, log: LogsPlant, device: Device, disease_id: str) -> dict:
        care_config = PackageLoader.get_care(device.id_package).get(disease_id, {})
        diseases_cfg = PackageLoader.get_config(device.id_package, "diseases") or {}

        multiplier = care_config.get("water_multiplier", 1.0)
        logger.info(f"💊 Lấy phác đồ điều trị: Bơm nước x {multiplier}")

        brain = db.query(DeviceKnowledge).filter_by(id_device=device.id_device).first()
        cfg = PackageLoader.get_package_params(device.id_package)

        cycle_hours = (device.cycle_setting_time or 60) / 60.0

        # LẤY THỜI TIẾT TỪ DB ĐỂ TÍNH TOÁN CHÍNH XÁC NHƯ ORCHESTRATOR
        from app.services.smart_engine.environmental import evaluate_environment
        mult = 1.0
        if log.weather and device.is_outside:
            env_result = evaluate_environment(
                temp=log.weather.temperature, hum=log.weather.humidity, uv=log.weather.uv_index,
                wind=log.weather.wind_speed, press=log.weather.pressure, rain_prob=log.weather.rain_probability,
                ideal_temp_max=cfg.biological_profile.ideal_range["temperature"]["max"],
                ideal_temp_min=cfg.biological_profile.ideal_range["temperature"]["min"],
                ideal_hum_max=cfg.biological_profile.ideal_range["humidity"]["max"],
                ideal_hum_min=cfg.biological_profile.ideal_range["humidity"]["min"],
                ideal_uv_max=cfg.biological_profile.ideal_range["uv_index"]["max"],
                ideal_wind_max=cfg.biological_profile.ideal_range["wind_speed"]["max"],
                w_vpd=brain.weight_vpd, w_uv=brain.weight_uv, w_wind=brain.weight_wind,
                vpd_h_slope=cfg.environmental_factors.vpd_high_slope,
                vpd_l_slope=cfg.environmental_factors.vpd_low_slope,
                f_max=cfg.environmental_factors.factor_max_limit, f_min=cfg.environmental_factors.factor_min_limit,
                uv_slope=cfg.environmental_factors.uv_slope, wind_slope=cfg.environmental_factors.wind_slope,
                rain_min_prob=cfg.rain_strategy.min_prob, rain_reduction=cfg.rain_strategy.reduction_factor,
                current_moisture=log.moisture_before,
                crit_moisture=cfg.biological_profile.ideal_range["soil_moisture"]["critical"]
            )
            mult = env_result["final_multiplier"]
            logger.info(f"🌤️ Hệ số thời tiết thực tế được áp dụng: {mult:.2f}x")

        # Áp dụng Hệ số thời tiết (mult) vào hàm tính toán
        base_ml = calc_water_ml(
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

        final_ml = int(base_ml * multiplier)
        logger.info(f"🧮 Tính toán: Lượng nước cơ bản = {base_ml}ml -> Áp dụng bệnh lý = {final_ml}ml")

        disease_name = diseases_cfg.get(disease_id, {}).get('name', disease_id)
        action_text = care_config.get("system_action", "")

        log.final_disease = disease_id
        log.water_amount = final_ml
        log.system_advice = " | ".join(care_config.get("system_cannot", []))

        import asyncio
        from app.core.ws_manager import manager

        if final_ml > 0 and not care_config.get("block_auto_irrigation"):
            logger.info(f"💦 Kích hoạt bơm {final_ml}ml xuống phần cứng.")
            log.system_action_desc = f"[{disease_name}] {action_text} (Đã bơm {final_ml}ml)"
            log.diagnosis_status = LogPlantStatus.WAITING_POST_WATER
            mqtt_manager.publish(f"iot/device/{device.id_device}/command", {
                "action": "relay_on",
                "value": final_ml,
                "id_log": log.id_log,
                "trigger_source": log.trigger_source
            })
            new_state = "SYSTEM_BUSY"

            # KÍCH HOẠT WATCHDOG CHỜ BƠM 3 PHÚT
            if device.id_user:
                try:
                    loop = asyncio.get_running_loop()
                    from app.services.smart_engine.orchestrator import wait_pump_timeout
                    loop.create_task(wait_pump_timeout(log.id_log, device.id_user, 180))
                except RuntimeError:
                    pass
        else:
            reason = "Yêu cầu ngừng tưới" if care_config.get("block_auto_irrigation") else "Đất đã đủ ẩm"
            logger.info(f"🚫 Không kích hoạt bơm. Lý do: {reason}. Chốt Log.")
            log.system_action_desc = f"[{disease_name}] {action_text} (Không bơm vì: {reason})"
            log.diagnosis_status = LogPlantStatus.COMPLETED
            new_state = "IDLE"

        db.commit()

        if device.id_user:
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(manager.send_personal_message({
                    "type": "SYSTEM_CARE_APPLIED",
                    "new_state": new_state,
                    "message": f"Hệ thống đã ghi nhận bệnh '{disease_name}'.",
                    "log_id": log.id_log
                }, device.id_user))
            except RuntimeError:
                pass

        return {
            "error": False,
            "status": "treated",
            "disease_name": disease_name,
            "system_action": log.system_action_desc,
            "human_advice": log.system_advice
        }
    def get_checklist_for_log(self, db: Session, id_log: str) -> dict:
        log = db.query(LogsPlant).filter(LogsPlant.id_log == id_log).first()
        if not log: return {"error": True, "message": "Bản ghi không tồn tại."}
        if log.diagnosis_status != LogPlantStatus.USER_PENDING:
            return {"error": True, "message": "Bản ghi này không ở trạng thái chờ xác nhận."}

        device = db.query(Device).filter(Device.id_device == log.id_device).first()
        checklist_cfg = PackageLoader.get_checklist(device.id_package)
        ai_class = log.ai_detected
        specific_checklist = checklist_cfg.get(ai_class)

        if not specific_checklist:
            return {"error": True, "message": f"Không có checklist cho triệu chứng {ai_class}."}

        return {
            "error": False,
            "data": {
                "title": specific_checklist.get("title", "Vui lòng chọn các triệu chứng bạn thấy:"),
                "ai_detected": ai_class,
                "symptoms": [{"id": s["id"], "label": s["label"]} for s in specific_checklist.get("symptoms", [])]
            }
        }


diagnosis_service = DiagnosisService()