"""Time sources for the adaptation curve."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from math import ceil

type AdaptationClock = Callable[[], datetime]


@dataclass(frozen=True)
class PlaybackClock:
    start: datetime
    end: datetime | None
    monotonic: Callable[[], float]
    started_at: float
    duration: float

    @property
    def expires_at(self) -> float:
        return self.started_at + self.duration

    def __call__(self) -> datetime:
        return self.frame(self.monotonic())[0]

    def frame(self, now: float) -> tuple[datetime, float]:
        """Return the sampled UTC instant and the next monotonic deadline."""
        start = self.start.astimezone(UTC)
        if self.end is None:
            return start, self.expires_at

        # Show both endpoints, with roughly two seconds between playback frames.
        steps = ceil(self.duration / 2)
        interval = self.duration / (steps + 1)
        frame = max(0, min(steps, int((now - self.started_at) / interval)))
        span = self.end.astimezone(UTC) - start
        deadline = self.expires_at if frame == steps else self.started_at + (frame + 1) * interval
        return start + span * (frame / steps), deadline
