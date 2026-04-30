"""
Generate docs/brightness-curves.png.

Plots brightness per BrightnessMode over a full day using real solar events
computed from a geographic location via astral.

Usage:
    uv run python scripts/plot_brightness_curves.py [options]

Options:
    --lat FLOAT       Latitude  (default: 46.6167, Klagenfurt AT)
    --lon FLOAT       Longitude (default: 14.3000, Klagenfurt AT)
    --date DATE       ISO date, e.g. 2026-06-21 (default: today UTC)
    --label TEXT      Description shown in chart subtitle, e.g. "Oslo at summer solstice"
    --out PATH        Output file (default: docs/brightness-curves.png)
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
from astral import Observer, SunDirection
from astral.sun import blue_hour, golden_hour, sun

# Make the package importable when run from the repo root or scripts/
sys.path.insert(0, str(Path(__file__).parent.parent))

from custom_components.adaptive_lighting_redux.sun_tracker import (
    SolarEvents,
    SunConfig,
    SunTracker,
)

# ── Defaults ──────────────────────────────────────────────────────────────────
DEFAULT_LAT = 46.6167  # Klagenfurt, Austria
DEFAULT_LON = 14.3000
DEFAULT_LABEL = "Klagenfurt, Austria"


def solar_events_for(observer: Observer, day: date) -> SolarEvents:
    s = sun(observer, date=day, tzinfo=timezone.utc)
    return SolarEvents(
        dawn=s["dawn"],
        sunrise=s["sunrise"],
        noon=s["noon"],
        sunset=s["sunset"],
        dusk=s["dusk"],
    )


def all_solar_events(observer: Observer, day: date) -> dict[str, datetime]:
    """Return all named astral solar events in chronological order for the day."""
    s = sun(observer, date=day, tzinfo=timezone.utc)
    bh_rise = blue_hour(observer, date=day, direction=SunDirection.RISING, tzinfo=timezone.utc)
    bh_set = blue_hour(observer, date=day, direction=SunDirection.SETTING, tzinfo=timezone.utc)
    gh_rise = golden_hour(observer, date=day, direction=SunDirection.RISING, tzinfo=timezone.utc)
    gh_set = golden_hour(observer, date=day, direction=SunDirection.SETTING, tzinfo=timezone.utc)
    return {
        "dawn": s["dawn"],
        "blue hour end": bh_rise[1],
        "sunrise": s["sunrise"],
        "golden hour end": gh_rise[1],
        "noon": s["noon"],
        "golden hour start": gh_set[0],
        "sunset": s["sunset"],
        "blue hour start": bh_set[0],
        "dusk": s["dusk"],
    }


def _dt_to_h(dt: datetime) -> float:
    return dt.hour + dt.minute / 60 + dt.second / 3600


def plot(
    *,
    lat: float = DEFAULT_LAT,
    lon: float = DEFAULT_LON,
    day: date | None = None,
    label: str = DEFAULT_LABEL,
    out: Path = Path("docs/brightness-curves.png"),
) -> None:
    day = day or date.today()
    observer = Observer(latitude=lat, longitude=lon)
    events = solar_events_for(observer, day)
    event_map = all_solar_events(observer, day)

    # ── Sample every minute over 24 hours ─────────────────────────────────────
    minutes = list(range(0, 24 * 60))
    hours = [m / 60 for m in minutes]
    times = [datetime(day.year, day.month, day.day, m // 60, m % 60, tzinfo=timezone.utc) for m in minutes]
    hours.append(24.0)
    times.append(datetime(day.year, day.month, day.day, 0, 0, tzinfo=timezone.utc))

    cfg_base = dict(
        min_color_temp=2700,
        max_color_temp=6500,
        min_brightness=1,
        max_brightness=100,
        sleep_color_temp=1000,
        sleep_brightness=1,
    )

    modes = ["default", "linear", "tanh"]
    colors = ["#e6a817", "#4a90d9", "#5cb85c"]
    mode_labels = [
        "default  (flat day, linear night)",
        "linear",
        "tanh  (S-curve)",
    ]

    fig, ax = plt.subplots(figsize=(14, 5))

    for mode, color, mode_label in zip(modes, colors, mode_labels):
        cfg = SunConfig(**cfg_base, brightness_mode=mode)  # type: ignore[arg-type]
        tracker = SunTracker(cfg)
        brightness = [tracker.compute(t, events).brightness_pct for t in times]
        ax.plot(hours, brightness, label=mode_label, color=color, linewidth=2, zorder=3)

    # ── Solar event markers ────────────────────────────────────────────────────
    for name, dt in event_map.items():
        h = _dt_to_h(dt)
        ax.axvline(h, color="gray", linewidth=0.8, linestyle="--", alpha=0.5, zorder=2)
        ax.text(h, 97, name, fontsize=7.5, color="gray", rotation=90, ha="center", va="top", zorder=4)

    ax.set_xlim(0, 24)
    ax.set_ylim(0, 105)
    ax.xaxis.set_major_locator(ticker.MultipleLocator(2))
    ax.xaxis.set_minor_locator(ticker.MultipleLocator(1))
    ax.yaxis.set_major_locator(ticker.MultipleLocator(10))
    ax.set_xlabel("Hour of day (UTC)", fontsize=11)
    ax.set_ylabel("Brightness (%)", fontsize=11)
    subtitle = f"{label}  ·  {day.isoformat()}  ·  {lat:.4f}°N, {lon:.4f}°E"
    ax.set_title(
        f"Adaptive Lighting — brightness curves by mode (min=1%, max=100%)\n{subtitle}",
        fontsize=12,
    )
    ax.legend(fontsize=10)
    ax.grid(axis="y", alpha=0.3)

    out.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    print(f"Saved {out}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lat", type=float, default=DEFAULT_LAT)
    parser.add_argument("--lon", type=float, default=DEFAULT_LON)
    parser.add_argument("--date", dest="day", type=date.fromisoformat, default=None)
    parser.add_argument("--label", type=str, default=DEFAULT_LABEL)
    parser.add_argument("--out", type=Path, default=Path("docs/brightness-curves.png"))
    args = parser.parse_args()

    plot(lat=args.lat, lon=args.lon, day=args.day, label=args.label, out=args.out)


if __name__ == "__main__":
    main()
