"""Input and model failures must remain useful errors, not native crashes."""

import tempfile
import unittest
from pathlib import Path
from fitmirror.vision import PoseEngine
from fitmirror.model_assets import ModelUnavailable, verified_model_bytes
from fitmirror.web import create_app


class VisionValidationTests(unittest.TestCase):
    def test_empty_and_non_jpeg_are_rejected(self):
        engine=PoseEngine(Path("unused.task"))
        for data in (b"",b"garbage",b"\x89PNG\r\n\x1a\n"):
            with self.assertRaises(ValueError): engine.detect(data)

    def test_truncated_jpeg_is_rejected(self):
        with self.assertRaises(ValueError):
            PoseEngine(Path("unused.task")).detect(b"\xff\xd8\xff\x00")

    def test_model_missing_and_corrupted_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"pose.task"
            with self.assertRaises(ModelUnavailable): verified_model_bytes(path)
            path.write_bytes(b"damaged model")
            with self.assertRaises(ModelUnavailable): verified_model_bytes(path)

    def test_corrupt_model_is_not_advertised_as_ready(self):
        with tempfile.TemporaryDirectory() as folder:
            model=Path(folder)/"corrupt.task"
            model.write_bytes(b"bad model")
            engine=PoseEngine(model)
            client=create_app(Path(folder)/"data",engine).test_client()
            health=client.get("/api/health")
            self.assertFalse(health.json["model_available"])
            self.assertIn("校验",health.json["model_error"])
            self.assertEqual(client.post("/api/sessions",json={"mode":"camera"}).status_code,503)


if __name__=="__main__":
    unittest.main()
