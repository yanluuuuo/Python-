"""Flask HTTP boundary, session lifecycle, validation and export."""

import atexit
import csv
import io
import json
import logging
import sqlite3
from dataclasses import asdict
from pathlib import Path
from threading import RLock
from time import monotonic
from uuid import uuid4

from flask import Flask, jsonify, render_template, request, Response
from werkzeug.exceptions import HTTPException
from . import __version__
from .analysis import PROFILES, SquatAnalyzer
from .demo import demo_frames
from .storage import Storage
from .vision import PoseEngine
from .model_assets import ModelUnavailable

ROOT = Path(__file__).resolve().parent.parent
MAX_FRAME_BYTES = 1024 * 1024


class TrainingSession:
    def __init__(self, mode, profile, target):
        self.id = uuid4().hex
        self.mode, self.profile, self.target = mode, profile, target
        self.analyzer = SquatAnalyzer(profile)
        self.created = self.touched = self.resumed = monotonic()
        self.active_seconds = 0.0
        self.paused = self.ended = False
        self.demo_index = 0
        self.frames = demo_frames() if mode == "demo" else []
        self.lock = RLock()

    def elapsed(self):
        return round(self.active_seconds + (0 if self.paused or self.ended else monotonic() - self.resumed), 1)

    def info(self):
        return dict(id=self.id, mode=self.mode, target=self.target, paused=self.paused,
                    ended=self.ended, elapsed=self.elapsed(),
                    **self.analyzer.snapshot(bool(self.analyzer.last_metrics)))


def create_app(data_dir=None, engine=None):
    app = Flask(__name__, template_folder=str(ROOT / "templates"), static_folder=str(ROOT / "static"))
    app.json.ensure_ascii = False
    app.config["MAX_CONTENT_LENGTH"] = MAX_FRAME_BYTES
    store = Storage(Path(data_dir or ROOT / "data") / "fitmirror.sqlite3")
    pose_engine = engine or PoseEngine(ROOT / "models" / "pose_landmarker_lite.task")
    if engine is None:
        atexit.register(pose_engine.close)
    sessions = {}
    sessions_lock = RLock()
    app.extensions.update(store=store, sessions=sessions, pose_engine=pose_engine)

    @app.before_request
    def local_request():
        # The app binds to loopback. Refuse cross-site browser writes as well.
        if request.path.startswith("/api/") and request.method != "GET":
            origin = request.headers.get("Origin")
            if origin and origin != request.host_url.rstrip("/"):
                return jsonify(error="请从本地应用页面操作"), 403

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store" if request.path.startswith("/api/") else "no-cache"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(self), microphone=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; "
            "media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'")
        return response

    @app.errorhandler(Exception)
    def errors(error):
        if isinstance(error, HTTPException):
            messages = {400: "请求内容格式无效，请刷新页面后重试", 413: "单帧图像不能超过 1 MB",
                        415: "请发送 JSON 或 JPEG 数据"}
            return jsonify(error=messages.get(error.code, error.description)), error.code
        if isinstance(error, ValueError):
            return jsonify(error=str(error)), 400
        if isinstance(error, ModelUnavailable):
            return jsonify(error=str(error)), 503
        if isinstance(error, (sqlite3.Error, OSError)):
            logging.exception("Local storage failed")
            return jsonify(error="本地读写失败，请检查磁盘空间和目录权限后重试"), 503
        logging.exception("Request failed")
        return jsonify(error="处理失败，请查看 data/application.log 后重试"), 500

    def lookup(session_id):
        with sessions_lock:
            session = sessions.get(session_id)
        if session is None:
            from werkzeug.exceptions import NotFound
            raise NotFound("训练已过期，请开始新的训练")
        session.touched = monotonic()
        return session

    @app.get("/")
    def index():
        return render_template("index.html", version=__version__)

    @app.get("/api/health")
    def health():
        model_error = None
        try:
            pose_engine.check_model()
        except ModelUnavailable as error:
            model_error = str(error)
        return jsonify(status="ok", application="FitMirror", version=__version__,
                       model_available=model_error is None, model_error=model_error,
                       profiles={k: asdict(v) for k, v in PROFILES.items()})

    @app.post("/api/sessions")
    def start():
        body = request.get_json()
        if not isinstance(body, dict):
            raise ValueError("训练参数须为 JSON 对象")
        mode, profile, target = body.get("mode"), body.get("profile", "standard"), body.get("target", 10)
        if mode not in ("demo", "camera") or not isinstance(profile, str) or profile not in PROFILES:
            raise ValueError("请选择有效的输入来源和训练方案")
        if type(target) is not int or not 1 <= target <= 50:
            raise ValueError("目标次数须为 1 至 50 的整数")
        if mode == "camera":
            pose_engine.check_model()
        with sessions_lock:
            # Expired partial sessions are deliberately not promoted to history.
            for key in list(sessions):
                if monotonic() - sessions[key].touched > 1800:
                    del sessions[key]
            if sum(not s.ended for s in sessions.values()) >= 8:
                return jsonify(error="训练窗口过多，请结束其他训练或稍后重试"), 429
            session = TrainingSession(mode, profile, target)
            sessions[session.id] = session
        return jsonify(session.info()), 201

    @app.post("/api/sessions/<session_id>/frame")
    def frame(session_id):
        session = lookup(session_id)
        with session.lock:
            if session.ended or session.paused:
                return jsonify(error="训练已暂停或结束"), 409
            inference_ms, points = None, []
            done = False
            if session.mode == "demo":
                if session.demo_index >= len(session.frames):
                    return jsonify(**session.info(), points=[], demo_done=True)
                points = session.frames[session.demo_index]
                timestamp = session.demo_index * .2
                session.demo_index += 1
                width, height = 640, 480
                done = session.demo_index == len(session.frames)
            else:
                try:
                    if request.mimetype != "image/jpeg":
                        raise ValueError("摄像头帧须为 image/jpeg")
                    points, width, height, inference_ms = pose_engine.detect(request.get_data())
                except Exception:
                    session.analyzer.interrupt()
                    raise
                timestamp = monotonic()
            session.analyzer.update(points, timestamp, width, height)
            return jsonify(**session.info(), points=[asdict(p) for p in points],
                           width=width, height=height, inference_ms=inference_ms, demo_done=done)

    @app.post("/api/sessions/<session_id>/pause")
    def pause(session_id):
        session = lookup(session_id)
        body = request.get_json()
        if not isinstance(body, dict) or type(body.get("paused")) is not bool:
            raise ValueError("paused 参数须为布尔值")
        with session.lock:
            if session.ended:
                return jsonify(error="训练已结束"), 409
            wanted = body["paused"]
            if wanted != session.paused:
                if wanted:
                    session.active_seconds += monotonic() - session.resumed
                else:
                    session.resumed = monotonic()
                session.paused = wanted
                session.analyzer.interrupt()
            return jsonify(session.info())

    @app.post("/api/sessions/<session_id>/finish")
    def finish(session_id):
        session = lookup(session_id)
        with session.lock:
            if not session.ended:
                # Freeze time before I/O, but only end after the commit succeeds.
                # A full/locked disk must leave the same data available to retry.
                if not session.paused:
                    session.active_seconds += monotonic() - session.resumed
                    session.paused = True
                state = session.info()
                payload = {k: state[k] for k in ("count", "qualified", "average_score", "reps", "elapsed", "target")}
                store.save(session.id, session.mode, session.profile, payload)
                session.ended = True
                session.analyzer.interrupt()
            record = store.get(session_id)
            if record is None:
                return jsonify(error="这条训练记录已删除，请开始新的训练"), 410
            return jsonify(record)

    @app.get("/api/history")
    def history():
        return jsonify(sessions=store.list())

    @app.post("/api/sessions/<session_id>/discard")
    def discard(session_id):
        # pagehide runs only after the browser accepts leaving the page.
        # Release abandoned temporary sessions without changing saved history.
        with sessions_lock:
            session = sessions.get(session_id)
        if session is not None:
            with session.lock:
                if not session.ended:
                    session.active_seconds = session.elapsed()
                    session.ended = True
                    session.analyzer.interrupt()
                    session.frames.clear()
        return jsonify(discarded=True)

    @app.delete("/api/history/<session_id>")
    def delete(session_id):
        if not store.delete(session_id):
            return jsonify(error="记录不存在或已删除"), 404
        return jsonify(deleted=True)

    @app.get("/api/history/<session_id>/export.<kind>")
    def export(session_id, kind):
        record = store.get(session_id)
        if record is None:
            return jsonify(error="记录不存在"), 404
        if kind == "json":
            data = json.dumps(dict(application="FitMirror", version=__version__, **record),
                              ensure_ascii=False, indent=2)
            mimetype = "application/json"
        elif kind == "csv":
            out = io.StringIO(newline="")
            writer = csv.writer(out)
            writer.writerow(["训练编号", "来源", "方案", "动作序号", "最小膝角", "动作秒数", "最大前倾角", "规则分", "达标", "提示",
                             "保存时间UTC", "训练秒数", "目标次数", "完成次数", "达标次数", "平均规则分"])
            metadata = [record["created_at"], record["elapsed"], record["target"], record["count"],
                        record["qualified"], record["average_score"] if record["average_score"] is not None else ""]
            for rep in record["reps"]:
                writer.writerow([record["id"], record["mode"], record["profile"], rep["index"], rep["min_angle"],
                                 rep["duration"], rep["max_lean"], rep["score"], "是" if rep["qualified"] else "否",
                                 "、".join(rep["issues"]) or "动作达标", *metadata])
            if not record["reps"]:
                writer.writerow([record["id"], record["mode"], record["profile"], "", "", "", "", "", "",
                                 "本组无完整动作", *metadata])
            data, mimetype = "\ufeff" + out.getvalue(), "text/csv"
        else:
            return jsonify(error="仅支持 CSV 和 JSON 导出"), 400
        return Response(data, mimetype=mimetype, headers={
            "Content-Disposition": f'attachment; filename="fitmirror-{session_id[:8]}.{kind}"'})

    return app
