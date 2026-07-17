from app.core.logger_config import setup_logger

logger = setup_logger(__name__)


def evolve_value(
        old_val: float, measured_val: float, conf_score: float,
        alpha: float, max_delta_pct: float, outlier_pct: float
) -> float:
    """Cập nhật giá trị học máy (Dùng cho E và R_base)"""
    if old_val <= 0:
        return measured_val

    diff_pct = (abs(measured_val - old_val) / old_val) * 100.0
    if diff_pct > outlier_pct:
        logger.warning(f"HỌC BỊ TỪ CHỐI: Lệch {diff_pct:.1f}% vượt ngưỡng {outlier_pct}%. Giữ nguyên: {old_val}")
        return old_val

    delta = measured_val - old_val
    max_step = old_val * (max_delta_pct / 100.0)

    if abs(delta) > max_step:
        delta = max_step if delta > 0 else -max_step

    active_alpha = alpha * conf_score
    new_val = old_val + (active_alpha * delta)

    return round(new_val, 3)


def evolve_weather_weights(
        brain: object, actual_loss: float, predicted_loss: float,
        prev_factors: dict, alpha: float
):
    """
    TRUY VẾT NGƯỢC (BACKPROPAGATION): Phân bổ trách nhiệm cho từng Trọng số Thời tiết.
    Thằng nào hoạt động mạnh nhất hôm qua -> Phải chịu trách nhiệm cao nhất cho sai số hôm nay.
    """
    if predicted_loss <= 0 or brain.learned_R_base <= 0:
        return

    # Tính độ lệch hệ số nhân (Lẽ ra phải dùng hệ số nào vs Đã dùng hệ số nào)
    target_multiplier = actual_loss / brain.learned_R_base
    actual_multiplier = predicted_loss / brain.learned_R_base
    delta_m = target_multiplier - actual_multiplier

    # Nếu sai số quá nhỏ (< 5%), coi như là nhiễu tự nhiên, bỏ qua không phạt
    if abs(delta_m) < 0.05:
        return

        # Tìm "Thủ phạm" dựa trên mức độ hoạt động (Càng xa 1.0 càng hoạt động mạnh)
    act_vpd = abs(prev_factors["vpd"] - 1.0)
    act_uv = abs(prev_factors["uv"] - 1.0)
    act_wind = abs(prev_factors["wind"] - 1.0)
    total_activity = act_vpd + act_uv + act_wind

    if total_activity == 0:
        return

    # Cập nhật trọng số theo tỷ lệ trách nhiệm (Khóa trong khoảng 0.1 -> 1.0)
    brain.weight_vpd = max(0.1, min(1.0, brain.weight_vpd + (alpha * delta_m * (act_vpd / total_activity))))
    brain.weight_uv = max(0.1, min(1.0, brain.weight_uv + (alpha * delta_m * (act_uv / total_activity))))
    brain.weight_wind = max(0.1, min(1.0, brain.weight_wind + (alpha * delta_m * (act_wind / total_activity))))

    logger.info(
        f"🧠 Truy vết Trọng số: Lỗi Delta={delta_m:+.2f} | Mới: VPD={brain.weight_vpd:.2f}, UV={brain.weight_uv:.2f}, Wind={brain.weight_wind:.2f}")