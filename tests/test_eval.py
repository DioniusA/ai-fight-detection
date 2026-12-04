import unittest

import numpy as np

from detector import clip_frame_indices, clip_start_indices, frame_interval_for_fps
from eval import best_threshold, binary_metrics, confirm_score


class ClipSamplingTest(unittest.TestCase):
    def test_interval_scales_with_fps(self):
        self.assertEqual(frame_interval_for_fps(30), 6)
        self.assertEqual(frame_interval_for_fps(25), 5)
        self.assertEqual(frame_interval_for_fps(2), 1)

    def test_sliding_starts_cover_video(self):
        # 150 кадров, шаг 6: клип занимает 73 кадра -> начала 0..72 через 6
        self.assertEqual(clip_start_indices(150, 6, 6), list(range(0, 78, 6)))

    def test_short_video_gives_single_padded_clip(self):
        self.assertEqual(clip_start_indices(50, 6, 6), [0])
        idx = clip_frame_indices(0, 6, 50)
        self.assertEqual(len(idx), 13)
        self.assertEqual(idx[:9], list(range(0, 54, 6))[:9])
        self.assertEqual(idx[-1], 49)


class ScoringTest(unittest.TestCase):
    def test_confirm_needs_two_consecutive_clips(self):
        self.assertAlmostEqual(confirm_score([0.9, 0.1, 0.9]), 0.1)
        self.assertAlmostEqual(confirm_score([0.1, 0.8, 0.9]), 0.8)

    def test_confirm_single_clip_is_its_prob(self):
        self.assertAlmostEqual(confirm_score([0.7]), 0.7)

    def test_metrics_on_known_case(self):
        m = binary_metrics(np.array([1, 1, 0, 0]), np.array([0.9, 0.4, 0.6, 0.1]), 0.5)
        self.assertEqual((m["acc"], m["prec"], m["rec"]), (0.5, 0.5, 0.5))

    def test_best_threshold_separates_perfectly(self):
        m = best_threshold(np.array([1, 1, 0, 0]), np.array([0.9, 0.4, 0.3, 0.1]))
        self.assertEqual((m["thr"], m["f1"]), (0.4, 1.0))


if __name__ == "__main__":
    unittest.main()
