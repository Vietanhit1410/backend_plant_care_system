import enum

class DeviceStatus(str, enum.Enum):
    FACTORY = "factory"
    WAITING_WIFI = "waiting_wifi"
    WAITING_CONFIG = "waiting_config"
    ACTIVE = "active"

class LogPlantStatus(str, enum.Enum):
    WAITING_TELEMETRY = "waiting_telemetry"
    WAITING_IMAGE = "waiting_image"
    AI_PROCESSING = "ai_processing"
    USER_PENDING = "user_pending"
    USER_SKIP = "user_skip"
    USER_MANUAL_CARE = "user_manual_care"
    SYSTEM_CARE = "system_care"
    USER_NO_RESPONSE = "user_no_response"
    WAITING_POST_WATER = "waiting_post_water"
    WAITING_MOISTURE_AFTER = "waiting_moisture_after"     # TÍN HIỆU MỚI: Bơm xong, đang chờ nước ngấm (Trích xuất dữ liệu)
    EXTERNAL_INTERFERENCE = "external_interference"
    COMPLETED = "completed"
    FAILED = "failed"