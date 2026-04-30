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
from astral import Depression, Observer, SunDirection
from astral.sun import blue_hour, dawn, dusk, elevation as solar_elevation, golden_hour, midnight, noon as astral_noon, sunrise as astral_sunrise, sunset as astral_sunset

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
    s = _sun_individual(observer, day)
    noon_dt = s["noon"]  # always present
    sunrise_dt = s["sunrise"] or noon_dt
    sunset_dt = s["sunset"] or noon_dt
    dawn_dt = s["dawn"] or sunrise_dt
    dusk_dt = s["dusk"] or sunset_dt
    return SolarEvents(dawn=dawn_dt, sunrise=sunrise_dt, noon=noon_dt, sunset=sunset_dt, dusk=dusk_dt)


def _try_event(fn: object, *args: object, **kwargs: object) -> datetime | None:
    """Call an astral function; return None if the event doesn't occur."""
    try:
        return fn(*args, **kwargs)  # type: ignore[operator]
    except ValueError:
        return None


def _sun_individual(observer: Observer, day: date) -> dict[str, datetime | None]:
    """Compute each core sun event independently; returns None for events that don't occur."""
    noon_dt: datetime = astral_noon(observer, date=day, tzinfo=timezone.utc)
    return {
        "dawn": _try_event(dawn, observer, date=day, tzinfo=timezone.utc),
        "sunrise": _try_event(astral_sunrise, observer, date=day, tzinfo=timezone.utc),
        "noon": noon_dt,
        "sunset": _try_event(astral_sunset, observer, date=day, tzinfo=timezone.utc),
        "dusk": _try_event(dusk, observer, date=day, tzinfo=timezone.utc),
    }


def twilight_bands(
    observer: Observer, day: date
) -> tuple[list[tuple[float, float, str]], dict[str, datetime], list[str]]:
    """Return shaded band spans, labeled boundary events, and unavailable event names."""
    civil_dawn_dt = _try_event(dawn, observer, date=day, depression=Depression.CIVIL, tzinfo=timezone.utc)
    nautical_dawn_dt = _try_event(dawn, observer, date=day, depression=Depression.NAUTICAL, tzinfo=timezone.utc)
    astro_dawn_dt = _try_event(dawn, observer, date=day, depression=Depression.ASTRONOMICAL, tzinfo=timezone.utc)
    civil_dusk_dt = _try_event(dusk, observer, date=day, depression=Depression.CIVIL, tzinfo=timezone.utc)
    nautical_dusk_dt = _try_event(dusk, observer, date=day, depression=Depression.NAUTICAL, tzinfo=timezone.utc)
    astro_dusk_dt = _try_event(dusk, observer, date=day, depression=Depression.ASTRONOMICAL, tzinfo=timezone.utc)
    s_indiv = _sun_individual(observer, day)
    sunrise_dt_tb = s_indiv["sunrise"]
    sunset_dt_tb = s_indiv["sunset"]

    spans: list[tuple[float, float, str]] = []
    if astro_dawn_dt and nautical_dawn_dt:
        spans.append((_dt_to_h(astro_dawn_dt), _dt_to_h(nautical_dawn_dt), "#a0b0d0"))
    if nautical_dawn_dt and civil_dawn_dt:
        spans.append((_dt_to_h(nautical_dawn_dt), _dt_to_h(civil_dawn_dt), "#b8cce4"))
    if civil_dawn_dt and sunrise_dt_tb:
        spans.append((_dt_to_h(civil_dawn_dt), _dt_to_h(sunrise_dt_tb), "#d6e8f5"))
    if civil_dusk_dt and sunset_dt_tb:
        spans.append((_dt_to_h(sunset_dt_tb), _dt_to_h(civil_dusk_dt), "#d6e8f5"))
    if civil_dusk_dt and nautical_dusk_dt:
        spans.append((_dt_to_h(civil_dusk_dt), _dt_to_h(nautical_dusk_dt), "#b8cce4"))
    if nautical_dusk_dt and astro_dusk_dt:
        spans.append((_dt_to_h(nautical_dusk_dt), _dt_to_h(astro_dusk_dt), "#a0b0d0"))

    boundaries: dict[str, datetime] = {}
    unavailable: list[str] = []
    for name, dt in [
        ("astronomical dawn", astro_dawn_dt),
        ("nautical dawn", nautical_dawn_dt),
        ("nautical dusk", nautical_dusk_dt),
        ("astronomical dusk", astro_dusk_dt),
    ]:
        if dt is not None:
            boundaries[name] = dt
        else:
            unavailable.append(name)

    return spans, boundaries, unavailable


def all_solar_events(
    observer: Observer, day: date
) -> tuple[dict[str, datetime], list[str]]:
    """Return named solar events in chronological order, plus unavailable event names."""
    s = _sun_individual(observer, day)
    bh_rise = _try_event(blue_hour, observer, date=day, direction=SunDirection.RISING, tzinfo=timezone.utc)
    bh_set = _try_event(blue_hour, observer, date=day, direction=SunDirection.SETTING, tzinfo=timezone.utc)
    gh_rise = _try_event(golden_hour, observer, date=day, direction=SunDirection.RISING, tzinfo=timezone.utc)
    gh_set = _try_event(golden_hour, observer, date=day, direction=SunDirection.SETTING, tzinfo=timezone.utc)

    unavailable: list[str] = []
    timed: list[tuple[str, datetime]] = [("noon", s["noon"])]  # noon always present

    def _add(name: str, dt: datetime | None) -> None:
        if dt is not None:
            timed.append((name, dt))
        else:
            unavailable.append(name)

    _add("civil dawn", s["dawn"])
    _add("blue hour end", bh_rise[1] if bh_rise else None)
    _add("sunrise", s["sunrise"])
    _add("golden hour end", gh_rise[1] if gh_rise else None)
    _add("golden hour start", gh_set[0] if gh_set else None)
    _add("blue hour start", bh_set[0] if bh_set else None)
    _add("sunset", s["sunset"])
    _add("civil dusk", s["dusk"])

    timed.sort(key=lambda x: x[1])
    return dict(timed), unavailable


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
    event_map, unavailable_solar = all_solar_events(observer, day)
    spans, twilight_boundaries, unavailable_twilight = twilight_bands(observer, day)
    unavailable = unavailable_twilight + unavailable_solar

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

    fig, (ax_top, ax_bottom) = plt.subplots(
        2,
        1,
        figsize=(14, 7),
        sharex=True,
        gridspec_kw={"height_ratios": [2.2, 1.4]},
    )

    # ── Twilight band shading ──────────────────────────────────────────────────
    for start_h, end_h, band_color in spans:
        ax_top.axvspan(start_h, end_h, color=band_color, alpha=0.35, zorder=1)

    for mode, color, mode_label in zip(modes, colors, mode_labels):
        cfg = SunConfig(**cfg_base, brightness_mode=mode)  # type: ignore[arg-type]
        tracker = SunTracker(cfg)
        brightness = [tracker.compute(t, events).brightness_pct for t in times]
        ax_top.plot(hours, brightness, label=mode_label, color=color, linewidth=2, zorder=3)

    # ── Bottom chart: true solar elevation angle ──────────────────────────────
    elevations = [float(solar_elevation(observer, t)) for t in times]
    ax_bottom.plot(hours, elevations, color="#444", linewidth=1.8, zorder=3)

    twilight_levels = [
        (0, "horizon"),
        (-6, "civil twilight"),
        (-12, "nautical twilight"),
        (-18, "astronomical twilight"),
    ]
    for level, label_text in twilight_levels:
        style = "-" if level == 0 else "--"
        color = "#666" if level == 0 else "#8c8c8c"
        ax_bottom.axhline(level, color=color, linewidth=0.9, linestyle=style, alpha=0.8, zorder=1)
        ax_bottom.text(23.9, level + 0.35, label_text, fontsize=7, color=color, ha="right", va="bottom")

    # Requested semantic labels relative to the horizon line.
    noon_h = _dt_to_h(events.noon)
    ax_bottom.text(noon_h, 1.5, "day", fontsize=9, color="#333", ha="center", va="bottom")
    ax_bottom.text(noon_h, -1.5, "night", fontsize=9, color="#333", ha="center", va="top")

    # ── Solar event markers ────────────────────────────────────────────────────
    for name, dt in event_map.items():
        h = _dt_to_h(dt)
        ax_top.axvline(h, color="gray", linewidth=0.8, linestyle="--", alpha=0.5, zorder=2)
        ax_top.text(h, 97, name, fontsize=7.5, color="gray", rotation=90, ha="center", va="top", zorder=4)
        ax_bottom.axvline(h, color="gray", linewidth=0.8, linestyle="--", alpha=0.5, zorder=2)

    # ── Twilight boundary markers ──────────────────────────────────────────────
    for name, dt in twilight_boundaries.items():
        h = _dt_to_h(dt)
        ax_top.axvline(h, color="#4a5a7a", linewidth=0.8, linestyle=":", alpha=0.6, zorder=2)
        ax_top.text(h, 97, name, fontsize=7.5, color="#4a5a7a", rotation=90, ha="center", va="top", zorder=4)
        ax_bottom.axvline(h, color="#4a5a7a", linewidth=0.8, linestyle=":", alpha=0.6, zorder=2)

    # ── Solar midnight marker ──────────────────────────────────────────────────
    solar_midnight_dt = midnight(observer, date=day, tzinfo=timezone.utc)
    solar_midnight_h = _dt_to_h(solar_midnight_dt)
    ax_top.axvline(solar_midnight_h, color="#888", linewidth=0.8, linestyle=":", alpha=0.4, zorder=2)
    ax_top.text(solar_midnight_h, 97, "solar midnight", fontsize=7.5, color="#888", rotation=90, ha="center", va="top", zorder=4)
    ax_bottom.axvline(solar_midnight_h, color="#888", linewidth=0.8, linestyle=":", alpha=0.4, zorder=2)

    ax_top.set_xlim(0, 24)
    ax_top.set_ylim(0, 105)
    ax_top.yaxis.set_major_locator(ticker.MultipleLocator(10))
    ax_top.set_ylabel("Brightness (%)", fontsize=11)

    ax_bottom.set_ylim(min(-24, min(elevations) - 2), max(30, max(elevations) + 2))
    ax_bottom.xaxis.set_major_locator(ticker.MultipleLocator(2))
    ax_bottom.xaxis.set_minor_locator(ticker.MultipleLocator(1))
    ax_bottom.yaxis.set_major_locator(ticker.MultipleLocator(6))
    ax_bottom.set_xlabel("Hour of day (UTC)", fontsize=11)
    ax_bottom.set_ylabel("Solar elevation (deg)", fontsize=11)
    subtitle = f"{label}  ·  {day.isoformat()}  ·  {lat:.4f}°N, {lon:.4f}°E"
    ax_top.set_title(
        f"Adaptive Lighting — brightness curves by mode (min=1%, max=100%)\n{subtitle}",
        fontsize=12,
    )
    ax_top.legend(fontsize=10)
    ax_top.grid(axis="y", alpha=0.3)
    ax_bottom.grid(axis="y", alpha=0.25)

    if unavailable:
        note = "Not applicable at this location/date: " + ", ".join(unavailable)
        fig.text(0.5, 0.01, note, ha="center", va="bottom", fontsize=7.5, color="#888", style="italic")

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
