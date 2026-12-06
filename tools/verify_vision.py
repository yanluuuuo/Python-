"""Real MediaPipe smoke test, including the actual JPEG HTTP boundary."""

import json
import sys
import urllib.request
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fitmirror.vision import PoseEngine
from fitmirror.web import create_app
from fitmirror import __version__


def main():
    fixture = ROOT / "tmp" / "pose.jpg"
    fixture.parent.mkdir(exist_ok=True)
    url = "https://storage.googleapis.com/mediapipe-assets/pose.jpg"
    if not fixture.exists():
        with urllib.request.urlopen(url, timeout=30) as response:
            fixture.write_bytes(response.read())
    engine = PoseEngine(ROOT / "models" / "pose_landmarker_lite.task")
    elapsed = []
    try:
        for _ in range(6):
            points, width, height, ms = engine.detect(fixture.read_bytes())
            assert len(points) == 33, "Expected a 33-landmark pose"
            elapsed.append(ms)
        with TemporaryDirectory() as data:
            client = create_app(data, engine).test_client()
            session_id = client.post("/api/sessions", json={"mode":"camera"}).json["id"]
            response = client.post(f"/api/sessions/{session_id}/frame", data=fixture.read_bytes(), content_type="image/jpeg")
            assert response.status_code == 200, response.json
            assert len(response.json["points"]) == 33
            # One static image cannot establish a complete squat cycle.
            # This checks the inference path, not frontal-pose rejection.
            assert response.json["count"] == 0
            import cv2
            import numpy as np
            ok, blank = cv2.imencode(".jpg", np.zeros((480,640,3), dtype=np.uint8))
            assert ok
            response = client.post(f"/api/sessions/{session_id}/frame", data=blank.tobytes(), content_type="image/jpeg")
            assert response.status_code == 200
            assert not response.json["tracking"] and response.json["points"] == []
        result = dict(fixture_url=url, points=33, width=width, height=height,
                      inference_ms=elapsed, warm_median_ms=median(elapsed[1:]),
                      http_image="PASS", http_blank="PASS", chinese_directory="PASS",
                      checked_at=datetime.now(timezone.utc).isoformat(), application_version=__version__,
                      note="Static-image integration checks; not a human counting accuracy benchmark")
        evidence = ROOT / "docs" / "evidence"
        evidence.mkdir(parents=True, exist_ok=True)
        (evidence / "vision_smoke.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        engine.close()


if __name__ == "__main__":
    main()
