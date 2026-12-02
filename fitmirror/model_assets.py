"""Pinned official model identity shared by installation and runtime checks."""

import hashlib
from pathlib import Path

MODEL_URL = "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task"
MODEL_SHA256 = "59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a"


class ModelUnavailable(RuntimeError):
    """The local model is missing, damaged or cannot be initialized."""


def verified_model_bytes(path: Path) -> bytes:
    try:
        data = path.read_bytes()
    except OSError as error:
        raise ModelUnavailable("姿态模型无法读取，请运行安装环境.cmd后重试") from error
    if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
        raise ModelUnavailable("姿态模型校验失败，请运行安装环境.cmd修复")
    return data
