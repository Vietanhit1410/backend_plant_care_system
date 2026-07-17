import logging
import sys


def setup_logger(name: str) -> logging.Logger:
    """
    Hàm khởi tạo logger chuẩn cho toàn hệ thống.
    Format: [Thời gian] [Tên Module] [Cấp độ] - Nội dung
    """
    logger = logging.getLogger(name)

    # Tránh duplicate log nếu logger đã được setup
    if not logger.handlers:
        logger.setLevel(logging.DEBUG)  # Bật DEBUG để thấy rõ luồng chạy lúc phát triển

        formatter = logging.Formatter(
            fmt='%(asctime)s | %(name)-20s | %(levelname)-8s | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )

        # Ghi ra Console
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

        # Ghi ra File (Tùy chọn, bạn có thể uncomment nếu cần lưu file)
        # file_handler = logging.FileHandler('smart_garden.log', encoding='utf-8')
        # file_handler.setFormatter(formatter)
        # logger.addHandler(file_handler)

    return logger