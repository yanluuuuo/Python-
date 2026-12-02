"""Geometry and a time-based squat state machine, independent of MediaPipe/UI.

Only visible, side-facing poses advance the state. A repetition requires a
stable standing pose, a descent, and a stable return to standing. The heuristic
score describes this application's rules; it is not a clinical assessment.
"""

from dataclasses import dataclass, asdict
from math import acos, degrees, hypot, isfinite
from statistics import median
from collections import deque


@dataclass(frozen=True)
class Landmark:
    x: float
    y: float
    visibility: float = 1.0


@dataclass(frozen=True)
class Profile:
    name: str
    stand: float
    depth: float
    min_seconds: float
    max_lean: float


PROFILES = {
    "starter": Profile("入门练习", 160, 110, 1.2, 50),
    "standard": Profile("标准训练", 160, 100, 1.5, 45),
}

# Absorb trigonometric round-off only; this is far below display precision.
EPSILON = 1e-9


def angle(a: Landmark, b: Landmark, c: Landmark) -> float | None:
    """Return the angle at b, in degrees; reject degenerate/nonfinite input."""
    u, v = (a.x - b.x, a.y - b.y), (c.x - b.x, c.y - b.y)
    length = hypot(*u) * hypot(*v)
    if length < 1e-8 or not isfinite(length):
        return None
    return degrees(acos(max(-1, min(1, (u[0] * v[0] + u[1] * v[1]) / length))))


class SquatAnalyzer:
    """Debounced state transitions with hysteresis and visibility gating."""

    def __init__(self, profile: str = "standard"):
        if profile not in PROFILES:
            raise ValueError("未知训练方案")
        self.profile = PROFILES[profile]
        self.phase = "waiting"
        self.reps: list[dict] = []
        self.samples = deque(maxlen=3)
        self.stable_since: float | None = None
        self.last_timestamp: float | None = None
        self.started_at: float | None = None
        self.minimum = 180.0
        self.max_lean = 0.0
        self.side: str | None = None
        self.feedback = "请侧身站立，让肩、髋、膝、脚踝完整入镜"
        self.last_metrics: dict = {}

    def interrupt(self) -> None:
        """Discard incomplete movement after pause, camera loss or long gaps."""
        self.phase = "waiting"
        self.stable_since = self.started_at = None
        self.samples.clear()
        self.side = None
        self.last_metrics = {}
        self.feedback = "请先站直，重新确认起始姿态"

    def _metrics(self, points: list[Landmark], width: int, height: int):
        if len(points) != 33 or width <= 0 or height <= 0:
            return None, "未检测到完整人体，请调整站位"
        if any(not all(isfinite(v) for v in (p.x, p.y, p.visibility)) for p in points):
            return None, "关键点数据无效，请重新入镜"
        candidates = []
        for name, ids in (("left", (11, 23, 25, 27)), ("right", (12, 24, 26, 28))):
            raw = [points[i] for i in ids]
            quality = min(p.visibility for p in raw)
            if quality < .65 or any(not .015 < p.x < .985 or not .015 < p.y < .985 for p in raw):
                continue
            scaled = [Landmark(p.x * width, p.y * height) for p in raw]
            shoulder, hip, knee, ankle = scaled
            knee_angle = angle(hip, knee, ankle)
            torso = hypot(shoulder.x - hip.x, shoulder.y - hip.y)
            if knee_angle is None or torso < height * .07 or ankle.y <= hip.y:
                continue
            # Normalize shoulder separation by torso length, not image width.
            other = points[12 if name == "left" else 11]
            shoulder_span = abs(raw[0].x - other.x) * width / torso
            if other.visibility >= .65 and shoulder_span > .72:
                continue
            lean = degrees(acos(max(-1, min(1, (hip.y - shoulder.y) / torso))))
            candidates.append((name, quality, knee_angle, lean))
        if not candidates:
            return None, "请侧身并后退一些，保持肩到脚踝清晰可见"
        # Lock from the first setup frame, including the smoothing window.
        # Switching sides requires a reset and a fresh standing confirmation.
        if self.side:
            candidates = [v for v in candidates if v[0] == self.side]
            if not candidates:
                return None, "当前侧关键点被遮挡，请恢复原站位"
        chosen = max(candidates, key=lambda c: c[1])
        return dict(side=chosen[0], visibility=chosen[1], raw_angle=chosen[2], lean=chosen[3]), ""

    def update(self, points: list[Landmark], timestamp: float, width=640, height=480) -> dict:
        if not isfinite(timestamp) or (self.last_timestamp is not None and timestamp <= self.last_timestamp):
            raise ValueError("帧时间必须严格递增")
        gap = self.last_timestamp is not None and timestamp - self.last_timestamp > .8 + EPSILON
        self.last_timestamp = timestamp
        if gap:
            self.interrupt()
        metrics, reason = self._metrics(points, width, height)
        if metrics is None:
            # Any tracking break invalidates a partial repetition. This avoids
            # joining a descent to a different movement after occlusion.
            self.interrupt()
            self.feedback = reason
            self.last_metrics = {}
            return self.snapshot(False)
        self.side = metrics["side"]
        self.samples.append(metrics["raw_angle"])
        value = median(self.samples)
        lean = metrics["lean"]
        metrics["angle"] = round(value, 1)
        metrics["lean"] = round(metrics["lean"], 1)
        metrics["visibility"] = round(metrics["visibility"], 3)
        self.last_metrics = metrics
        if self.phase == "waiting":
            if value >= self.profile.stand - EPSILON:
                if self.stable_since is None:
                    self.stable_since = timestamp
                if timestamp - self.stable_since >= .35 - EPSILON:
                    self.phase = "standing"
                    self.side = metrics["side"]
                    self.feedback = "准备完成，缓慢屈髋下蹲"
                else:
                    self.feedback = "保持站直，正在确认起始姿态"
            else:
                self.stable_since = None
                self.feedback = "先站直，再开始本次动作"
        elif self.phase == "standing":
            self.feedback = "准备完成，缓慢屈髋下蹲"
            if value < 145 - EPSILON:
                self.phase = "descending"
                self.side = metrics["side"]
                self.started_at = timestamp
                self.minimum = value
                self.max_lean = lean
                self.stable_since = None
        else:
            self.minimum = min(self.minimum, value)
            self.max_lean = max(self.max_lean, lean)
            if self.started_at is not None and timestamp - self.started_at > 20:
                self.interrupt()
                self.feedback = "本次动作时间较长，请站直后重新开始"
                return self.snapshot(False)
            if value <= self.profile.depth + EPSILON:
                self.phase = "bottom"
                self.feedback = "已达到目标深度，平稳起身"
            elif self.minimum < value - 8 - EPSILON:
                self.phase = "ascending"
                self.feedback = "平稳起身，回到站立姿态"
            else:
                self.feedback = "缓慢下蹲，保持动作可控"
            if lean > self.profile.max_lean + EPSILON:
                self.feedback = "躯干前倾较多，请适当挺胸并减小幅度"
            if value >= self.profile.stand - EPSILON:
                if self.stable_since is None:
                    self.stable_since = timestamp
                elif timestamp - self.stable_since >= .25 - EPSILON:
                    self._finish(timestamp)
                    self.phase = "standing"
                    self.stable_since = None
            else:
                self.stable_since = None
        return self.snapshot(True)

    def _finish(self, timestamp: float):
        raw_duration = timestamp - self.started_at
        duration = round(raw_duration, 2)
        issues = []
        if self.minimum > self.profile.depth + EPSILON:
            issues.append("深度不足")
        if raw_duration < self.profile.min_seconds - EPSILON:
            issues.append("节奏过快")
        if self.max_lean > self.profile.max_lean + EPSILON:
            issues.append("前倾较多")
        score = max(0, 100 - sum({"深度不足": 35, "节奏过快": 25, "前倾较多": 25}[v] for v in issues))
        self.reps.append(dict(index=len(self.reps) + 1, min_angle=round(self.minimum, 1),
                              duration=duration, max_lean=round(self.max_lean, 1), score=score,
                              qualified=not issues, issues=issues))
        self.feedback = "完成一次，动作达标" if not issues else "完成一次：" + "、".join(issues)
        self.started_at = None

    def snapshot(self, tracking=False):
        return dict(phase=self.phase, tracking=tracking, feedback=self.feedback,
                    metrics=self.last_metrics, count=len(self.reps),
                    qualified=sum(r["qualified"] for r in self.reps),
                    average_score=round(sum(r["score"] for r in self.reps) / len(self.reps)) if self.reps else None,
                    reps=list(self.reps), profile=asdict(self.profile))
