"""Behavioral regressions for counting and failure boundaries."""

import unittest
from dataclasses import replace
from fitmirror.analysis import Landmark, SquatAnalyzer, angle
from fitmirror.demo import pose_for_angle, demo_frames


class AnalyzerTests(unittest.TestCase):
    def feed(self, analyzer, values, dt=.2, start=0, lean=12):
        result = None
        for i, value in enumerate(values):
            result = analyzer.update(pose_for_angle(value, lean), start + i * dt)
        return result

    def test_geometry(self):
        self.assertAlmostEqual(angle(Landmark(1, 0), Landmark(0, 0), Landmark(0, 1)), 90)
        self.assertIsNone(angle(Landmark(0, 0), Landmark(0, 0), Landmark(0, 1)))

    def test_demo_separates_completion_and_quality(self):
        analyzer = SquatAnalyzer()
        for i, pts in enumerate(demo_frames()):
            result = analyzer.update(pts, i * .2)
        self.assertEqual((result["count"], result["qualified"]), (3, 2))
        self.assertEqual(result["reps"][1]["issues"], ["深度不足"])
        self.assertEqual([r["score"] for r in result["reps"]], [100, 65, 100])

    def test_begins_crouched_does_not_count(self):
        result = self.feed(SquatAnalyzer(), [90] * 8 + [174] * 8)
        self.assertEqual(result["count"], 0)

    def test_standing_jitter_does_not_count(self):
        result = self.feed(SquatAnalyzer(), [174] * 8 + [159, 163, 160, 166] * 10)
        self.assertEqual(result["count"], 0)

    def test_no_pose_does_not_count(self):
        analyzer = SquatAnalyzer()
        for i in range(30):
            result = analyzer.update([], i * .2)
        self.assertEqual(result["count"], 0)
        self.assertFalse(result["tracking"])

    def test_occlusion_discards_partial_rep(self):
        analyzer = SquatAnalyzer()
        self.feed(analyzer, [174] * 5 + [130] * 3 + [90] * 4)
        analyzer.update([], 2.4)
        result = self.feed(analyzer, [90] * 4 + [174] * 7, start=2.6)
        self.assertEqual(result["count"], 0)

    def test_pause_discards_partial_rep(self):
        analyzer = SquatAnalyzer()
        self.feed(analyzer, [174] * 5 + [130] * 3 + [90] * 3)
        analyzer.interrupt()
        result = self.feed(analyzer, [174] * 8, start=2.2)
        self.assertEqual(result["count"], 0)

    def test_long_frame_gap_discards_partial_rep(self):
        analyzer = SquatAnalyzer()
        self.feed(analyzer, [174] * 5 + [130] * 4 + [90] * 3)
        result = self.feed(analyzer, [174] * 8, start=5)
        self.assertEqual(result["count"], 0)

    def test_low_confidence_is_rejected(self):
        pts = [replace(p, visibility=.4) for p in pose_for_angle(174)]
        result = SquatAnalyzer().update(pts, 0)
        self.assertFalse(result["tracking"])

    def test_front_view_is_rejected(self):
        pts = pose_for_angle(174)
        pts[11] = replace(pts[11], x=.25)
        pts[12] = replace(pts[12], x=.75)
        result = SquatAnalyzer().update(pts, 0)
        self.assertFalse(result["tracking"])

    def test_out_of_frame_is_rejected(self):
        pts = pose_for_angle(174)
        pts[27] = replace(pts[27], y=1.1)
        pts[28] = replace(pts[28], y=1.1)
        self.assertFalse(SquatAnalyzer().update(pts, 0)["tracking"])

    def test_fast_rep_receives_feedback(self):
        values = [174] * 8 + [130] * 3 + [85] * 4 + [130] * 3 + [174] * 8
        result = self.feed(SquatAnalyzer(), values, dt=.06)
        self.assertEqual(result["count"], 1)
        self.assertIn("节奏过快", result["reps"][0]["issues"])

    def test_lean_receives_feedback(self):
        values = [174] * 5 + [130] * 3 + [85] * 4 + [130] * 3 + [174] * 5
        result = self.feed(SquatAnalyzer(), values, lean=55)
        self.assertEqual(result["count"], 1)
        self.assertIn("前倾较多", result["reps"][0]["issues"])

    def test_profile_changes_depth(self):
        values = [174] * 5 + [130] * 3 + [105] * 4 + [130] * 3 + [174] * 5
        self.assertEqual(self.feed(SquatAnalyzer("starter"), values)["qualified"], 1)
        self.assertEqual(self.feed(SquatAnalyzer("standard"), values)["qualified"], 0)

    def test_timestamp_and_nan_are_rejected(self):
        analyzer = SquatAnalyzer()
        analyzer.update(pose_for_angle(174), 0)
        with self.assertRaises(ValueError): analyzer.update(pose_for_angle(174), 0)
        with self.assertRaises(ValueError): analyzer.update([], float("nan"))
        pts = pose_for_angle(174); pts[0] = Landmark(float("nan"), .1)
        self.assertFalse(analyzer.update(pts, .2)["tracking"])

    def test_unfinished_rep_not_counted(self):
        result = self.feed(SquatAnalyzer(), [174] * 5 + [130] * 3 + [85] * 10)
        self.assertEqual(result["count"], 0)

    def test_pause_clears_metrics_and_requires_fresh_setup(self):
        analyzer = SquatAnalyzer()
        self.feed(analyzer, [174] * 5)
        analyzer.interrupt()
        result = analyzer.snapshot()
        self.assertEqual(result["metrics"], {})
        self.assertEqual(result["phase"], "waiting")
        self.assertFalse(result["tracking"])

    def test_side_loss_during_setup_cannot_mix_smoothing_samples(self):
        analyzer = SquatAnalyzer()
        analyzer.update(pose_for_angle(174), 0)
        points = pose_for_angle(174)
        for i in (11, 23, 25, 27): points[i] = replace(points[i], visibility=.1)
        result = analyzer.update(points, .2)
        self.assertFalse(result["tracking"])
        self.assertEqual(result["phase"], "waiting")
        result = analyzer.update(points, .4)
        self.assertEqual(result["metrics"]["side"], "right")
        self.assertEqual(result["phase"], "waiting")

    def test_lean_decision_uses_unrounded_value(self):
        values = [174] * 5 + [130] * 3 + [85] * 4 + [130] * 3 + [174] * 5
        result = self.feed(SquatAnalyzer(), values, lean=45.04)
        self.assertIn("前倾较多", result["reps"][0]["issues"])

    def test_duration_decision_uses_unrounded_value(self):
        analyzer = SquatAnalyzer()
        times = [0,.2,.4,.5,.6,.7,.8,1,1.2,1.3,1.4,1.5,1.6,2.099]
        values = [174]*3 + [130]*3 + [90]*3 + [174]*5
        for timestamp,value in zip(times,values):
            result=analyzer.update(pose_for_angle(value),timestamp)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["reps"][0]["duration"], 1.5)
        self.assertIn("节奏过快", result["reps"][0]["issues"])

    def test_exact_depth_and_lean_endpoints_are_qualified(self):
        values = [174] * 6 + [130] * 4 + [100] * 8 + [130] * 4 + [174] * 8
        result = self.feed(SquatAnalyzer(), values, lean=45)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["reps"][0]["issues"], [])

    def test_exact_standing_endpoint_allows_setup_and_return(self):
        values = [160] * 6 + [130] * 4 + [95] * 8 + [130] * 4 + [160] * 8
        result = self.feed(SquatAnalyzer(), values)
        self.assertEqual(result["count"], 1)


if __name__ == "__main__":
    unittest.main()
