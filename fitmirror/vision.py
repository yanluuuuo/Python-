"""Lazy CPU MediaPipe Tasks adapter. Model weights remain on this machine."""

from pathlib import Path
from threading import Lock
from time import perf_counter
from .analysis import Landmark
from .model_assets import ModelUnavailable, verified_model_bytes


class PoseEngine:
    def __init__(self, model: Path):
        self.model = model
        self._detector = None
        self._lock = Lock()

    def check_model(self):
        """Verify bytes before advertising availability or opening a session."""
        verified_model_bytes(self.model)

    def detect(self, jpeg: bytes):
        import cv2
        import numpy as np
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python.vision import PoseLandmarker, PoseLandmarkerOptions, RunningMode

        if not jpeg.startswith(b"\xff\xd8\xff"):
            raise ValueError("无法读取图像，请发送有效 JPEG 图像")
        try:
            frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        except cv2.error as error:
            raise ValueError("无法解码 JPEG 图像，请重新开启摄像头") from error
        if frame is None:
            raise ValueError("无法读取图像，请使用有效 JPEG 图像")
        height, width = frame.shape[:2]
        if width > 1920 or height > 1080 or min(width, height) < 64:
            raise ValueError("图像尺寸须在 64 像素至 1920 × 1080 之间")
        started = perf_counter()
        with self._lock:
            if self._detector is None:
                model_bytes = verified_model_bytes(self.model)
                try:
                    self._detector = PoseLandmarker.create_from_options(PoseLandmarkerOptions(
                        # Bytes avoid native file-path failures on Windows
                        # when the project directory contains Chinese.
                        base_options=BaseOptions(model_asset_buffer=model_bytes),
                        running_mode=RunningMode.IMAGE, num_poses=1,
                        min_pose_detection_confidence=.6,
                        min_pose_presence_confidence=.6))
                except (RuntimeError, ValueError, OSError) as error:
                    raise ModelUnavailable("姿态模型初始化失败，请检查依赖或重新运行安装环境.cmd") from error
            result = self._detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB,
                                                   data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
        points = [Landmark(p.x, p.y, p.visibility) for p in result.pose_landmarks[0]] if result.pose_landmarks else []
        return points, width, height, round((perf_counter() - started) * 1000, 1)

    def close(self):
        with self._lock:
            if self._detector is not None:
                self._detector.close()
                self._detector = None
