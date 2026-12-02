"""Deterministic, labelled landmark replay. No video inference is claimed."""

from math import radians, sin, cos
from .analysis import Landmark


def pose_for_angle(value: float, lean: float = 12) -> list[Landmark]:
    """Side-view articulated stick figure with an exact pixel-space knee angle."""
    knee = (.55, .64)
    ankle = (.55, .90)
    # Use 640 x 480 pixels so x/y normalization cannot distort the angle.
    hip = (knee[0] - sin(radians(value)) * 125 / 640,
           knee[1] + cos(radians(value)) * 125 / 480)
    shoulder = (hip[0] + sin(radians(lean)) * 115 / 640,
                hip[1] - cos(radians(lean)) * 115 / 480)
    pts = [Landmark(.5, .2) for _ in range(33)]
    for side, offset in ((0, 0), (1, .018)):
        def p(v):
            return Landmark(v[0] + offset, v[1], .98)
        pts[11 + side], pts[23 + side], pts[25 + side], pts[27 + side] = map(p, (shoulder, hip, knee, ankle))
        pts[13 + side] = Landmark(shoulder[0] + .1, shoulder[1] + .08)
        pts[15 + side] = Landmark(shoulder[0] + .21, shoulder[1] + .04)
        pts[29 + side] = Landmark(ankle[0] - .025 + offset, ankle[1] + .025)
        pts[31 + side] = Landmark(ankle[0] + .085 + offset, ankle[1] + .025)
    pts[0] = Landmark(shoulder[0] + .02, shoulder[1] - .085)
    return pts


def demo_frames():
    """Three movements: qualified, shallow, then qualified."""
    frames = []
    for value in (86, 124, 90):
        for a, b, n in ((174, 174, 7), (174, value, 10), (value, value, 4),
                        (value, 174, 10), (174, 174, 7)):
            frames.extend(pose_for_angle(a + (b - a) * i / max(1, n - 1)) for i in range(n))
    return frames
