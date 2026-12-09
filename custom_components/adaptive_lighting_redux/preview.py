"""Clock for holding or fast-forwarding adaptation time."""

from dataclasses import dataclass
from datetime import UTC, datetime
from math import ceil


@dataclass(frozen=True)
class Preview:
    start: datetime
    end: datetime | None
    started_at: float
    duration: float

    @property
    def expires_at(self) -> float:
        return self.started_at + self.duration

    def frame(self, now: float) -> tuple[datetime, float]:
        """Return the simulated UTC time and the next update's monotonic deadline."""
        start = self.start.astimezone(UTC)
        if self.end is None:
            return start, self.expires_at

        # Show both endpoints, with roughly two seconds between playback frames.
        steps = ceil(self.duration / 2)
        interval = self.duration / (steps + 1)
        frame = max(0, min(steps, int((now - self.started_at) / interval)))
        span = self.end.astimezone(UTC) - start
        simulated_time = start + span * (frame / steps)
        deadline = self.expires_at if frame == steps else self.started_at + (frame + 1) * interval
        return simulated_time, deadline
