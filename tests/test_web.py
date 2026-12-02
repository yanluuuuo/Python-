"""HTTP integration tests use a temporary SQLite database, never user history."""

import tempfile
import csv
import io
import unittest
from pathlib import Path
from unittest.mock import patch
from fitmirror.web import create_app
from fitmirror.demo import pose_for_angle
from fitmirror.model_assets import ModelUnavailable


class FakeEngine:
    model = Path(__file__)
    def check_model(self): pass
    def detect(self, data):
        if data != b"valid": raise ValueError("无效图像")
        return [], 640, 480, 1.0
    def close(self): pass


class WebTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = create_app(self.temp.name, FakeEngine())
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp.cleanup()

    def start(self, **kwargs):
        response = self.client.post("/api/sessions", json=dict(mode="demo", **kwargs))
        self.assertEqual(response.status_code, 201)
        return response.json["id"]

    def test_health_and_page(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/api/health").json["application"], "FitMirror")

    def test_bad_options(self):
        for body in ([], {}, {"mode":"unknown"}, {"mode":"demo","target":True},
                     {"mode":"demo","target":0}, {"mode":"demo","target":51},
                     {"mode":"demo","profile":[]}):
            self.assertEqual(self.client.post("/api/sessions", json=body).status_code, 400)

    def test_demo_save_export_and_persist(self):
        sid = self.start(target=3)
        for _ in range(114):
            response = self.client.post(f"/api/sessions/{sid}/frame", json={})
            self.assertEqual(response.status_code, 200)
        self.assertEqual((response.json["count"], response.json["qualified"]), (3,2))
        self.assertTrue(response.json["demo_done"])
        for _ in range(2):
            self.assertEqual(self.client.post(f"/api/sessions/{sid}/finish").status_code, 200)
        history = self.client.get("/api/history").json["sessions"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["mode"], "demo")
        export = self.client.get(f"/api/history/{sid}/export.csv")
        self.assertEqual(export.status_code, 200)
        self.assertTrue(export.data.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(len(export.data.decode("utf-8-sig").splitlines()), 4)
        self.assertEqual(self.client.get(f"/api/history/{sid}/export.json").json["count"], 3)
        other = create_app(self.temp.name, FakeEngine()).test_client()
        self.assertEqual(len(other.get("/api/history").json["sessions"]), 1)

    def test_pause_and_resume(self):
        sid=self.start()
        self.assertEqual(self.client.post(f"/api/sessions/{sid}/pause", json={"paused":True}).status_code,200)
        self.assertEqual(self.client.post(f"/api/sessions/{sid}/frame",json={}).status_code,409)
        self.assertEqual(self.client.post(f"/api/sessions/{sid}/pause",json={"paused":False}).status_code,200)
        self.assertEqual(self.client.post(f"/api/sessions/{sid}/frame",json={}).status_code,200)
        self.assertEqual(self.client.post(f"/api/sessions/{sid}/pause",json={"paused":"yes"}).status_code,400)

    def test_unknown_session(self):
        self.assertEqual(self.client.post("/api/sessions/missing/frame",json={}).status_code,404)

    def test_camera_mime_and_bad_frame(self):
        sid=self.client.post("/api/sessions",json={"mode":"camera"}).json["id"]
        self.assertEqual(self.client.post(f"/api/sessions/{sid}/frame",json={}).status_code,400)
        self.assertEqual(self.client.post(f"/api/sessions/{sid}/frame",data=b"bad",content_type="image/jpeg").status_code,400)
        self.assertFalse(self.client.post(f"/api/sessions/{sid}/frame",data=b"valid",content_type="image/jpeg").json["tracking"])

    def test_body_limit(self):
        sid=self.client.post("/api/sessions",json={"mode":"camera"}).json["id"]
        response=self.client.post(f"/api/sessions/{sid}/frame",data=b"x"*(1024*1024+1),content_type="image/jpeg")
        self.assertEqual(response.status_code,413)

    def test_delete_and_missing_export(self):
        sid=self.start();self.client.post(f"/api/sessions/{sid}/finish")
        self.assertEqual(self.client.delete(f"/api/history/{sid}").status_code,200)
        self.assertEqual(self.client.get(f"/api/history/{sid}/export.json").status_code,404)
        self.assertEqual(self.client.delete(f"/api/history/{sid}").status_code,404)

    def test_cross_site_request_rejected(self):
        self.assertEqual(self.client.post("/api/sessions",json={"mode":"demo"},headers={"Origin":"https://example.com"}).status_code,403)

    def test_finished_session_rejects_frames(self):
        sid=self.start();self.client.post(f"/api/sessions/{sid}/finish")
        self.assertEqual(self.client.post(f"/api/sessions/{sid}/frame",json={}).status_code,409)

    def test_active_session_limit(self):
        for _ in range(8): self.start()
        self.assertEqual(self.client.post("/api/sessions",json={"mode":"demo"}).status_code,429)

    def test_save_failure_can_retry_without_losing_completed_reps(self):
        sid=self.start(target=3)
        for _ in range(114): self.client.post(f"/api/sessions/{sid}/frame",json={})
        with patch.object(self.app.extensions["store"], "save", side_effect=OSError("disk full")):
            with self.assertLogs(level="ERROR"):
                response=self.client.post(f"/api/sessions/{sid}/finish")
        self.assertEqual(response.status_code,503)
        self.assertFalse(self.app.extensions["sessions"][sid].ended)
        self.assertTrue(self.app.extensions["sessions"][sid].paused)
        self.assertEqual(self.client.get("/api/history").json["sessions"],[])
        saved=self.client.post(f"/api/sessions/{sid}/finish")
        self.assertEqual(saved.status_code,200)
        self.assertEqual((saved.json["count"],saved.json["qualified"]),(3,2))
        self.assertEqual(len(self.client.get("/api/history").json["sessions"]),1)

    def test_pause_does_not_report_stale_tracking(self):
        sid=self.start()
        self.client.post(f"/api/sessions/{sid}/frame",json={})
        response=self.client.post(f"/api/sessions/{sid}/pause",json={"paused":True})
        self.assertFalse(response.json["tracking"])
        self.assertEqual(response.json["metrics"],{})

    def test_finish_after_deleted_record_has_explicit_error(self):
        sid=self.start()
        self.client.post(f"/api/sessions/{sid}/finish")
        self.client.delete(f"/api/history/{sid}")
        response=self.client.post(f"/api/sessions/{sid}/finish")
        self.assertEqual(response.status_code,410)
        self.assertIn("已删除",response.json["error"])

    def test_invalid_camera_frame_interrupts_partial_motion(self):
        sid=self.client.post("/api/sessions",json={"mode":"camera"}).json["id"]
        analyzer=self.app.extensions["sessions"][sid].analyzer
        for i,value in enumerate([174]*5+[130]*3+[90]*3):
            analyzer.update(pose_for_angle(value),i*.2)
        self.assertEqual(analyzer.phase,"bottom")
        response=self.client.post(f"/api/sessions/{sid}/frame",data=b"bad",content_type="image/jpeg")
        self.assertEqual(response.status_code,400)
        for i in range(8): result=analyzer.update(pose_for_angle(174),2.2+i*.2)
        self.assertEqual(result["count"],0)

    def test_model_failure_is_actionable(self):
        sid=self.client.post("/api/sessions",json={"mode":"camera"}).json["id"]
        with patch.object(self.app.extensions["pose_engine"],"detect",side_effect=ModelUnavailable("模型校验失败")):
            response=self.client.post(f"/api/sessions/{sid}/frame",data=b"valid",content_type="image/jpeg")
        self.assertEqual(response.status_code,503)
        self.assertIn("模型校验失败",response.json["error"])

    def test_malformed_json_is_localized(self):
        response=self.client.post("/api/sessions",data=b"{",content_type="application/json")
        self.assertEqual(response.status_code,400)
        self.assertIn("格式无效",response.json["error"])

    def test_paused_duration_excludes_pause_and_save_delay(self):
        sid=self.start()
        session=self.app.extensions["sessions"][sid]
        session.created=session.touched=session.resumed=100
        with patch("fitmirror.web.monotonic",return_value=110):
            paused=self.client.post(f"/api/sessions/{sid}/pause",json={"paused":True})
        with patch("fitmirror.web.monotonic",return_value=150):
            saved=self.client.post(f"/api/sessions/{sid}/finish")
        self.assertEqual(paused.json["elapsed"],10)
        self.assertEqual(saved.json["elapsed"],10)

    def test_empty_csv_preserves_session_metadata(self):
        sid=self.start()
        self.client.post(f"/api/sessions/{sid}/finish")
        response=self.client.get(f"/api/history/{sid}/export.csv")
        rows=list(csv.DictReader(io.StringIO(response.data.decode("utf-8-sig"))))
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["训练编号"],sid)
        self.assertEqual(rows[0]["完成次数"],"0")
        self.assertEqual(rows[0]["提示"],"本组无完整动作")

    def test_discard_releases_capacity_without_saving(self):
        ids=[self.start() for _ in range(8)]
        response=self.client.post(f"/api/sessions/{ids[0]}/discard")
        self.assertEqual(response.status_code,200)
        self.assertTrue(response.json["discarded"])
        self.assertEqual(self.client.post(f"/api/sessions/{ids[0]}/frame",json={}).status_code,409)
        self.assertEqual(self.client.get("/api/history").json["sessions"],[])
        self.start()

    def test_discard_does_not_delete_a_saved_record(self):
        sid=self.start()
        self.client.post(f"/api/sessions/{sid}/finish")
        response=self.client.post(f"/api/sessions/{sid}/discard")
        self.assertEqual(response.status_code,200)
        self.assertEqual(len(self.client.get("/api/history").json["sessions"]),1)


if __name__ == "__main__":
    unittest.main()
