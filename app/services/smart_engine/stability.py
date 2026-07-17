from app.core.logger_config import setup_logger

logger = setup_logger(__name__)


def is_in_deadzone(current_m: float, prev_m: float, deadzone_th: float) -> bool:
    """Lọc nhiễu: Bỏ qua biến động quá nhỏ của cảm biến (VD: lệch < 1.5%)"""
    if current_m is None or prev_m is None:
        return False
    return abs(current_m - prev_m) <= deadzone_th


def detect_interference(current_m: float, prev_m: float, pump_ml: float, limit: float) -> bool:
    """Phát hiện ngoại cảnh can thiệp (VD: Tưới tay, Trời mưa)"""
    if current_m is None or prev_m is None:
        return False
    # Nếu bơm < 10ml (gần như tắt) MÀ độ ẩm lại TĂNG VỌT > giới hạn
    return (pump_ml <= 10.0) and (current_m > (prev_m + limit))


def calc_confidence(
        actual: float, predicted: float, learned: float,
        w_hist: float, w_sens: float, w_weath: float,
        is_evaporation: bool = False
) -> float:
    """Tính điểm tin cậy cho một lần học (0.1 -> 1.0)"""
    if learned == 0:
        return 0.5  # Chưa có bài học nào, mức tin cậy trung bình

    # Điểm Lịch sử (Thực tế lệch so với bài học cũ bao nhiêu %)
    dev = abs(actual - learned) / learned
    history_score = max(0.0, 1.0 - (dev / 0.5))

    # Điểm Cảm biến (Cố định ở mức 0.8 cho Hardware Onion v1)
    sensor_score = 0.8

    # Áp dụng cho Hệ số ngấm (E) - Không phụ thuộc thời tiết
    if not is_evaporation:
        score = (history_score * w_hist) + (sensor_score * w_sens)
        return round(min(1.0, max(0.1, score)), 2)

    # Áp dụng cho Hệ số bốc hơi (R_base) - Phụ thuộc rất mạnh vào thời tiết dự báo
    weather_score = 0.5
    if predicted > 0:
        weather_dev = abs(actual - predicted) / predicted
        weather_score = max(0.0, 1.0 - (weather_dev / 0.6))

    score = (history_score * w_hist) + (sensor_score * w_sens) + (weather_score * w_weath)
    return round(min(1.0, max(0.1, score)), 2)