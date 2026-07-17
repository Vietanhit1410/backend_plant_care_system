import math
from app.core.logger_config import setup_logger

logger = setup_logger(__name__)


def calculate_vpd(temp: float, humidity: float) -> float:
    """Tính toán Áp suất Thiếu hụt Hơi nước (VPD) - Mức độ khô hanh của không khí"""
    if temp is None or humidity is None:
        return 1.0
    es = 0.6108 * math.exp((17.27 * temp) / (temp + 237.3))
    return es * (1.0 - (humidity / 100.0))


def calculate_stress_multiplier(
        current_weather_value: float,
        safe_threshold: float,
        increase_rate: float,
        max_multiplier_cap: float
) -> float:
    """Tính hệ số nhân lượng nước khi thời tiết vượt ngưỡng (Dùng cho Nắng UV, Gió)"""
    if current_weather_value > safe_threshold:
        calculated_multiplier = 1.0 + increase_rate * (current_weather_value - safe_threshold)
        return min(calculated_multiplier, max_multiplier_cap)
    return 1.0


def calculate_rain_risk(rain_prob: float, humidity: float, pressure: float) -> float:
    """Tính điểm rủi ro mưa (0.0 -> 1.0) kết hợp từ Xác suất API, Độ ẩm vườn và Áp suất"""
    h_risk = max((humidity - 70.0) / 30.0, 0.0)
    p_risk = min(max(1005.0 - (pressure or 1005.0), 0.0) / 15.0, 1.0)
    prob_risk = (rain_prob or 0.0) / 100.0
    return min((prob_risk * 0.6) + (h_risk * 0.2) + (p_risk * 0.2), 1.0)


def evaluate_environment(
        temp: float, hum: float, uv: float, wind: float, press: float, rain_prob: float,
        ideal_temp_max: float, ideal_temp_min: float, ideal_hum_max: float, ideal_hum_min: float,
        ideal_uv_max: float, ideal_wind_max: float,
        w_vpd: float, w_uv: float, w_wind: float,
        vpd_h_slope: float, vpd_l_slope: float, f_max: float, f_min: float,
        uv_slope: float, wind_slope: float,
        rain_min_prob: float, rain_reduction: float, current_moisture: float, crit_moisture: float
) -> dict:
    """Hàm Nhạc trưởng của Environmental. Trả về DICTIONARY chứa chi tiết Hệ số và Các Factor"""

    # 1. KIỂM TRA SINH TỒN (Khô hạn khẩn cấp)
    if current_moisture <= crit_moisture:
        logger.warning(f"KHẨN CẤP: Đất khô {current_moisture}% <= {crit_moisture}%. Bỏ qua nguy cơ mưa.")
        return {
            "final_multiplier": 1.0,
            "should_water": True,
            "factors": {"vpd": 1.0, "uv": 1.0, "wind": 1.0}
        }

    # 2. TÍNH NHU CẦU BỐC HƠI THEO "ĐIỂM VÀNG" VPD
    current_vpd = calculate_vpd(temp, hum)
    target_temp = (ideal_temp_max + ideal_temp_min) / 2.0
    target_hum = (ideal_hum_max + ideal_hum_min) / 2.0
    target_vpd = calculate_vpd(target_temp, target_hum)

    vpd_multiplier = 1.0
    if current_vpd > target_vpd:
        vpd_multiplier = min(1.0 + vpd_h_slope * (current_vpd - target_vpd), f_max)
    elif current_vpd < target_vpd:
        vpd_multiplier = max(1.0 - vpd_l_slope * (target_vpd - current_vpd), f_min)

    # 3. TÍNH NHU CẦU KHÁT NƯỚC DO NẮNG VÀ GIÓ
    uv_multiplier = calculate_stress_multiplier(uv, ideal_uv_max, uv_slope, f_max)
    wind_multiplier = calculate_stress_multiplier(wind, ideal_wind_max, wind_slope, f_max)

    total_demand_multiplier = 1.0 + (
            (vpd_multiplier - 1.0) * w_vpd +
            (uv_multiplier - 1.0) * w_uv +
            (wind_multiplier - 1.0) * w_wind
    )

    # 4. TÍNH CHỈ SỐ KÌM HÃM NẾU SẮP MƯA
    rain_risk_score = calculate_rain_risk(rain_prob, hum, press)

    if (rain_risk_score * 100.0) >= rain_min_prob:
        logger.info(f"Hoãn tưới. Rủi ro mưa cao: {rain_risk_score * 100:.1f}%")
        return {
            "final_multiplier": rain_reduction,
            "should_water": False,
            "factors": {"vpd": 1.0, "uv": 1.0, "wind": 1.0}
        }

    # 5. CHỐT HỆ SỐ CUỐI CÙNG
    rain_suppression = 1.0 - (rain_risk_score * 0.5)
    final_multiplier = total_demand_multiplier * rain_suppression
    final_multiplier = max(0.1, min(final_multiplier, 2.0))

    # TRẢ VỀ DICT ĐỂ LƯU VÀO DATABASE
    return {
        "final_multiplier": round(final_multiplier, 3),
        "should_water": True,
        "factors": {
            "vpd": round(vpd_multiplier, 3),
            "uv": round(uv_multiplier, 3),
            "wind": round(wind_multiplier, 3)
        }
    }