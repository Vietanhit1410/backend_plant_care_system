import os
from typing import Optional, Dict
import torch
from ultralytics import YOLO

from app.core.config import BASE_DIR
from app.core.logger_config import setup_logger

# Khởi tạo logger cho riêng module AIEngine
logger = setup_logger(__name__)


class AIEngine:
    def __init__(self):
        """
        Khởi tạo AIEngine.
        Biến self.models hoạt động như một bộ đệm (in-memory cache)
        để lưu trữ các model đã được load, tránh việc phải load lại file .pt từ ổ cứng cho mỗi lần dự đoán.
        """
        self.models: Dict[str, YOLO] = {}

        # Kiểm tra thiết bị có hỗ trợ GPU hay không
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        logger.info(f"AIEngine initialized. Computation device set to: {self.device.upper()}")

    def _load_model(self, package_id: str) -> Optional[YOLO]:
        # Nếu model đã được load vào RAM trước đó, sử dụng luôn để tiết kiệm thời gian
        if package_id in self.models:
            logger.debug(f"Using cached model: {package_id}")
            return self.models[package_id]

        # Đảm bảo lấy đường dẫn tuyệt đối từ thư mục gốc của Project
        model_path = os.path.join(
            BASE_DIR,
            "packages",
            package_id,
            "model.pt"
        )
        logger.info(
            f"Loading model | package_id={package_id} | path={model_path}"
        )

        if not os.path.exists(model_path):
            logger.error(f"Model not found: {model_path}")
            return None

        try:
            model = YOLO(model_path)

            # Chuyển model lên GPU nếu có
            if self.device == "cuda":
                model.to("cuda")

            logger.info(
                f"Model loaded successfully | classes={model.names} | device={self.device.upper()}"
            )
            # Lưu model vào cache
            self.models[package_id] = model
            return model

        except Exception:
            logger.exception(
                f"Failed to load model: {model_path}"
            )
            return None

    def get_model_classes(self, package_id: str):
        model = self._load_model(package_id)
        return model.names if model else {}

    def predict(
            self,
            package_id: str,
            image_path: str,
            confidence_threshold: float = 0.8
    ):
        logger.info(
            f"Prediction started | package_id={package_id} | image={image_path}"
        )

        if not os.path.exists(image_path):
            logger.error(f"Image not found: {image_path}")
            return {
                "diagnosis": "error",
                "confidence": 0.0,
                "detections": [],
                "message": "Image not found",
                "predicted_image_path": None
            }

        model = self._load_model(package_id)

        if model is None:
            return {
                "diagnosis": "error",
                "confidence": 0.0,
                "detections": [],
                "message": "Model not found",
                "predicted_image_path": None
            }

        try:
            # Thực hiện dự đoán với Ultralytics YOLO, ép chạy trên thiết bị đã xác định (GPU/CPU)
            results = model.predict(
                source=image_path,
                conf=confidence_threshold,
                save=False,  # Giữ False để ngăn YOLO tự tạo thư mục runs/detect
                verbose=False,
                device=self.device
            )

            result = results[0]
            boxes = result.boxes

            # --- VẼ VÀ LƯU ẢNH SONG SONG ---
            # Tách tên file và phần mở rộng (VD: /data/uploads/image.jpg -> /data/uploads/image và .jpg)
            base_name, ext = os.path.splitext(image_path)
            # Tạo đường dẫn mới thêm chữ _predicted (VD: /data/uploads/image_predicted.jpg)
            predicted_image_path = f"{base_name}_predicted{ext}"

            # Lưu ảnh đã được vẽ bounding boxes
            result.save(filename=predicted_image_path)
            logger.info(f"Saved annotated image to: {predicted_image_path}")
            # --------------------------------

            logger.info(
                f"Prediction completed | detections={len(boxes)} | device={self.device.upper()}"
            )

            # Trường hợp không phát hiện bệnh -> healthy
            if len(boxes) == 0:
                logger.info("No disease detected. Plant is healthy.")
                return {
                    "diagnosis": "healthy",
                    "confidence": 1.0,
                    "detections": [],
                    "predicted_image_path": predicted_image_path
                }

            detections = []
            best_confidence = 0.0
            best_label = "healthy"

            # Xử lý các khung nhận diện (Bounding Boxes)
            for index, box in enumerate(boxes, start=1):
                cls_id = int(box.cls[0])
                confidence = float(box.conf[0])
                class_name = model.names[cls_id]
                bbox = [int(v) for v in box.xyxy[0].tolist()]

                detections.append({
                    "class_id": cls_id,
                    "class_name": class_name,
                    "confidence": round(confidence, 4),
                    "bbox": bbox
                })

                logger.info(
                    f"Detection #{index} | "
                    f"class={class_name} | "
                    f"confidence={confidence:.4f} | "
                    f"bbox={bbox}"
                )

                # Tìm kết quả có độ tin cậy cao nhất để đưa ra chẩn đoán cuối cùng
                if confidence > best_confidence:
                    best_confidence = confidence
                    best_label = class_name

            logger.info(
                f"Final diagnosis | "
                f"label={best_label} | "
                f"confidence={best_confidence:.4f}"
            )

            return {
                "diagnosis": best_label,
                "confidence": round(best_confidence, 4),
                "detections": detections,
                "predicted_image_path": predicted_image_path  # Trả về đường dẫn ảnh để API/DB có thể sử dụng
            }

        except Exception:
            logger.exception(
                f"Prediction failed | package_id={package_id} | image={image_path}"
            )

            return {
                "diagnosis": "error",
                "confidence": 0.0,
                "detections": [],
                "message": "Prediction failed",
                "predicted_image_path": None
            }


# Khởi tạo instance dùng chung (Singleton Pattern)
ai_engine = AIEngine()
