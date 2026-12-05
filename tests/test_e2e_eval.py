import unittest

from e2e_eval import segment_ranges, summarize


class SegmentRangesTest(unittest.TestCase):
    def test_five_sec_video_gives_two_clips(self):
        self.assertEqual(segment_ranges(150, 30, 2.5), [(0, 75), (75, 150)])

    def test_tail_shorter_than_clip_dropped(self):
        self.assertEqual(segment_ranges(140, 30, 2.5), [(0, 75)])

    def test_video_shorter_than_clip_is_one_clip(self):
        self.assertEqual(segment_ranges(40, 30, 2.5), [(0, 40)])


def video(label, alert_clip, latency=0.1):
    return {"label": label, "alert_clip": alert_clip, "clip_ends_sec": [2.5, 5.0], "latencies_sec": [latency] * 2}


class SummarizeTest(unittest.TestCase):
    def test_counts_video_as_fight_when_any_clip_alerted(self):
        s = summarize([video(1, 1), video(1, None), video(0, 0), video(0, None)])
        self.assertEqual((s["tp"], s["fp"]), (1, 1))
        self.assertEqual((s["acc"], s["prec"], s["rec"]), (0.5, 0.5, 0.5))

    def test_time_to_alert_only_for_true_positives(self):
        s = summarize([video(1, 0, 0.2), video(1, 1, 0.4), video(0, 0, 9.0)])
        self.assertAlmostEqual(s["time_to_alert_sec"]["mean"], ((2.5 + 0.2) + (5.0 + 0.4)) / 2)
        self.assertAlmostEqual(s["alert_on_first_clip"], 0.5)

    def test_no_detections_gives_empty_alert_stats(self):
        s = summarize([video(1, None), video(0, None)])
        self.assertIsNone(s["time_to_alert_sec"]["mean"])
        self.assertIsNone(s["alert_on_first_clip"])


if __name__ == "__main__":
    unittest.main()
