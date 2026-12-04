"""Подтверждение инцидента по камере: N клипов подряд >= порога, затем cooldown.

Как в ../aggression_detector (kafka_consumer.py): после инцидента серия обнуляется; во время cooldown серия копится,
но инцидент не создаётся.
"""


class IncidentGate:
    def __init__(self, threshold: float, confirm_clips: int, cooldown_sec: float):
        self.threshold = threshold
        self.confirm_clips = max(1, confirm_clips)
        self.cooldown_sec = max(0.0, cooldown_sec)
        self._streak: dict[str, int] = {}
        self._last_incident: dict[str, float] = {}

    def streak(self, camera_id: str) -> int:
        return self._streak.get(camera_id, 0)

    def update(self, camera_id: str, fight_prob: float, now: float) -> bool:
        """Учесть клип камеры; True — пора создать инцидент."""
        if fight_prob < self.threshold:
            self._streak[camera_id] = 0
            return False
        self._streak[camera_id] = self.streak(camera_id) + 1
        if self._streak[camera_id] < self.confirm_clips:
            return False
        last = self._last_incident.get(camera_id)
        if last is not None and now - last < self.cooldown_sec:
            return False
        self._last_incident[camera_id] = now
        self._streak[camera_id] = 0
        return True
