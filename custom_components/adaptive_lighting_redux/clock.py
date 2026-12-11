"""Time sources for the adaptation curve."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from math import ceil

type AdaptationClock = Callable[[], datetime]

DEFAULT_PLAYBACK_FREQUENCY = 0.5


@dataclass(frozen=True)
class PlaybackClock:
    start: datetime
    end: datetime | None
    monotonic: Callable[[], float]
    started_at: float
    duration: float
    frequency: float = DEFAULT_PLAYBACK_FREQUENCY

    @property
    def expires_at(self) -> float:
        return self.started_at + self.duration

    @property
    def _steps(self) -> int:
        return ceil(self.duration * self.frequency)

    @property
    def frame_interval(self) -> float:
        """Real seconds per frame, including time to show the final endpoint."""
        return self.duration / (self._steps + 1)

    def __call__(self) -> datetime:
        return self.frame(self.monotonic())[0]

    def frame(self, now: float) -> tuple[datetime, float]:
        """Return the sampled UTC instant and the next monotonic deadline."""
        start = self.start.astimezone(UTC)
        if self.end is None:
            return start, self.expires_at

        steps = self._steps
        interval = self.frame_interval
        frame = max(0, min(steps, int((now - self.started_at) / interval)))
        # Rounding the absolute deadline can leave the quotient just below the next frame.
        if frame < steps and now >= self.started_at + (frame + 1) * interval:
            frame += 1
        span = self.end.astimezone(UTC) - start
        deadline = self.expires_at if frame == steps else self.started_at + (frame + 1) * interval
        return start + span * (frame / steps), deadline
