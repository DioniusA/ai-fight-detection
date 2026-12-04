import unittest

from incident_gate import IncidentGate


class IncidentGateTest(unittest.TestCase):
    def setUp(self):
        self.gate = IncidentGate(threshold=0.5, confirm_clips=2, cooldown_sec=30)

    def test_single_high_clip_is_not_incident(self):
        self.assertFalse(self.gate.update("cam", 0.9, now=0))

    def test_two_consecutive_high_clips_make_incident(self):
        self.gate.update("cam", 0.9, now=0)
        self.assertTrue(self.gate.update("cam", 0.6, now=3))

    def test_low_clip_breaks_the_streak(self):
        self.gate.update("cam", 0.9, now=0)
        self.gate.update("cam", 0.2, now=3)
        self.assertFalse(self.gate.update("cam", 0.9, now=6))

    def test_threshold_is_inclusive(self):
        self.gate.update("cam", 0.5, now=0)
        self.assertTrue(self.gate.update("cam", 0.5, now=3))

    def test_cameras_are_counted_separately(self):
        self.gate.update("a", 0.9, now=0)
        self.assertFalse(self.gate.update("b", 0.9, now=3))
        self.assertTrue(self.gate.update("a", 0.9, now=6))

    def test_no_second_incident_within_cooldown(self):
        self.gate.update("cam", 0.9, now=0)
        self.gate.update("cam", 0.9, now=3)
        self.gate.update("cam", 0.9, now=6)
        self.assertFalse(self.gate.update("cam", 0.9, now=9))

    def test_incident_again_after_cooldown(self):
        self.gate.update("cam", 0.9, now=0)
        self.gate.update("cam", 0.9, now=3)
        self.gate.update("cam", 0.9, now=30)
        self.assertTrue(self.gate.update("cam", 0.9, now=34))

    def test_streak_restarts_after_incident(self):
        gate = IncidentGate(threshold=0.5, confirm_clips=2, cooldown_sec=0)
        gate.update("cam", 0.9, now=0)
        gate.update("cam", 0.9, now=3)
        self.assertFalse(gate.update("cam", 0.9, now=6))
        self.assertTrue(gate.update("cam", 0.9, now=9))

    def test_cooldown_is_per_camera(self):
        self.gate.update("a", 0.9, now=0)
        self.gate.update("a", 0.9, now=3)
        self.gate.update("b", 0.9, now=4)
        self.assertTrue(self.gate.update("b", 0.9, now=5))


if __name__ == "__main__":
    unittest.main()
