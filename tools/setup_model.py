"""Download the official MediaPipe model atomically and verify its checksum."""

import hashlib
import json
import urllib.request
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fitmirror.model_assets import MODEL_SHA256, MODEL_URL


def main():
    folder = ROOT / "models"
    folder.mkdir(exist_ok=True)
    manifest = folder / "model_manifest.json"
    path = folder / "pose_landmarker_lite.task"
    metadata = dict(url=MODEL_URL, sha256=MODEL_SHA256, file=path.name,
                    upstream="Google MediaPipe", license="Apache-2.0")
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == MODEL_SHA256:
        manifest.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        print("MediaPipe model verified.")
        return
    temp = path.with_suffix(".download")
    try:
        with urllib.request.urlopen(MODEL_URL, timeout=60) as response, temp.open("wb") as output:
            while chunk := response.read(262144):
                output.write(chunk)
        digest = hashlib.sha256(temp.read_bytes()).hexdigest()
        if digest != MODEL_SHA256:
            raise RuntimeError("Model checksum mismatch; download not installed.")
        if temp.stat().st_size < 1000000:
            raise RuntimeError("Model file is incomplete.")
        temp.replace(path)
        manifest.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        print("Model downloaded and verified:", digest)
    finally:
        temp.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
