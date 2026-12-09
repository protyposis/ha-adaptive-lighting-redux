"""Clock for replaying a single local day's lighting curve."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from math import ceil

_DAY = timedelta(days=1)


@dataclass(frozen=True)
class Preview:
    start_time: time
    end_time: time | None
    started_at: float
    duration: float

    @property
    def expires_at(self) -> float:
        return self.started_at + self.duration

    def frame(self, now: float) -> tuple[time, float]:
        """Return the simulated wall time and the next update's monotonic deadline."""
        if self.end_time is None:
            return self.start_time, self.expires_at

        # Show both endpoints, with roughly two seconds between playback frames.
        steps = ceil(self.duration / 2)
        interval = self.duration / (steps + 1)
        frame = max(0, min(steps, int((now - self.started_at) / interval)))
        start = datetime.combine(date.min, self.start_time)
        end = datetime.combine(date.min, self.end_time)
        span = (end - start) % _DAY or _DAY
        simulated_time = (start + span * (frame / steps)).time()
        deadline = self.expires_at if frame == steps else self.started_at + (frame + 1) * interval
        return simulated_time, deadline
