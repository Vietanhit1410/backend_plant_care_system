from app.core.logger_config import setup_logger

logger = setup_logger(__name__)


def calc_water_ml(
        current_m: float, r_base: float, w_factor: float, cycle_hours: float,
        target_m: float, max_m: float, learned_E: float,
        safety_margin: float, min_ml: int, max_ml: int
) -> int:
    """Tính số lượng ml nước cần bơm"""

    # 1. Dự báo mất nước trong TOÀN BỘ chu kỳ tới (Vận tốc x Hệ số x Số giờ)
    predicted_loss = r_base * w_factor * cycle_hours

    # 2. Tính đỉnh độ ẩm cần bơm tới (Tưới đón đầu)
    target_peak = target_m + predicted_loss + safety_margin

    # 3. Kìm hãm chống ngạt rễ (Capping at Max)
    target_peak = min(target_peak, max_m)

    # 4. Yêu cầu ẩm bù đắp
    gain_req = target_peak - current_m

    # Nếu đất đang ẩm hơn mức cần bơm -> Dừng
    if gain_req <= 0:
        logger.info(f"Đất đủ ẩm (Hiện tại {current_m}% >= Đỉnh mục tiêu {target_peak:.1f}%). Bỏ qua tưới.")
        return 0

    # 5. Quy đổi độ ẩm (%) ra lượng nước (ml) thông qua Hệ số ngấm E
    raw_ml = gain_req * learned_E

    # 6. Giới hạn bơm vật lý
    if raw_ml < min_ml:
        logger.info(f"Lượng nước quá ít ({raw_ml:.0f}ml < {min_ml}ml). Tắt bơm bảo vệ rơ-le.")
        return 0

    return int(min(raw_ml, max_ml))