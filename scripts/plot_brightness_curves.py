"""
Generate docs/brightness-curves.png.

Plots brightness per BrightnessMode over a full day using real solar events
computed from a geographic location via astral.

Usage:
    uv run python scripts/plot_brightness_curves.py [options]

Options:
    --lat FLOAT       Latitude  (default: 46.6167, Klagenfurt AT)
    --lon FLOAT       Longitude (default: 14.3000, Klagenfurt AT)
    --timezone TEXT   IANA timezone for visible sunrise/sunset (default: UTC)
    --date DATE       ISO date, e.g. 2026-06-21 (default: today UTC)
    --label TEXT      Description shown in chart subtitle, e.g. "Oslo at summer solstice"
    --out PATH        Output file (default: docs/brightness-curves.png)
"""

from __future__ import annotations

import argparse
import asyncio
import math
import sys
import types as _types
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import aiohttp
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
from astral import Depression, Observer, SunDirection
from astral.sun import (
    blue_hour,
    dawn,
    dusk,
    golden_hour,
    midnight,
)
from astral.sun import (
    elevation as solar_elevation,
)
from astral.sun import (
    noon as astral_noon,
)
from astral.sun import (
    sunrise as astral_sunrise,
)
from astral.sun import (
    sunset as astral_sunset,
)
from matplotlib.axes import Axes

# Stub out the HA-importing package __init__ so the pure submodules are importable directly.
_repo_root = Path(__file__).parent.parent
sys.path.insert(0, str(_repo_root))
for _stub_name, _stub_path in (
    ("custom_components", str(_repo_root / "custom_components")),
    ("custom_components.adaptive_lighting_redux", str(_repo_root / "custom_components" / "adaptive_lighting_redux")),
):
    if _stub_name not in sys.modules:
        _stub = _types.ModuleType(_stub_name)
        _stub.__path__ = [_stub_path]  # type: ignore[attr-defined]
        sys.modules[_stub_name] = _stub

from custom_components.adaptive_lighting_redux.horizon import (  # noqa: E402
    HorizonDataError,
    HorizonError,
    HorizonProfile,
    HorizonRequestError,
    VisibleSunEvents,
    async_fetch_pvgis_horizon,
    deserialize_horizon_profile,
    serialize_horizon_profile,
    visible_sun_events_from_horizon,
)
from custom_components.adaptive_lighting_redux.sun_tracker import (  # noqa: E402
    CurveConfig,
    SolarEvents,
    SunTracker,
)

# ── Defaults ──────────────────────────────────────────────────────────────────
DEFAULT_LAT = 46.6167  # Klagenfurt, Austria
DEFAULT_LON = 14.3000
DEFAULT_LABEL = "Klagenfurt, Austria"


DEFAULT_TIMEZONE = "UTC"

_PVGIS_CACHE_DIR = Path.home() / ".cache" / "adaptive_lighting_redux"


def _fetch_horizon_cached(lat: float, lon: float) -> HorizonProfile:
    cache_file = _PVGIS_CACHE_DIR / f"pvgis_{round(lat, 6)}_{round(lon, 6)}.csv"
    if cache_file.exists():
        try:
            return deserialize_horizon_profile(cache_file.read_text(encoding="utf-8"))
        except HorizonDataError, OSError:
            pass

    async def _fetch() -> HorizonProfile:
        async with aiohttp.ClientSession() as session:
            return await async_fetch_pvgis_horizon(session, lat, lon)

    profile = asyncio.run(_fetch())
    try:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(serialize_horizon_profile(profile), encoding="utf-8")
    except OSError:
        pass
    return profile


@dataclass(frozen=True)
class SolarEventCandidates:
    dawn: datetime | None
    sunrise: datetime | None
    noon: datetime
    sunset: datetime | None
    dusk: datetime | None


def solar_events_for(observer: Observer, day: date) -> SolarEvents:
    s = _sun_individual(observer, day)
    noon_dt = s.noon
    sunrise_dt = s.sunrise
    sunset_dt = s.sunset
    dawn_dt = s.dawn or sunrise_dt or noon_dt
    dusk_dt = s.dusk or sunset_dt or noon_dt
    # Circadian ramp windows: morning = [civil_dawn, sunrise], evening = [sunset, nautical_dusk].
    # Built from the same s.dawn (civil) and a separate nautical-dusk lookup.
    nautical_dusk_dt = _try_datetime(lambda: dusk(observer, date=day, depression=Depression.NAUTICAL, tzinfo=UTC))
    morning_ramp_start: datetime | None = s.dawn if (s.dawn is not None and s.sunrise is not None) else None
    morning_ramp_end: datetime | None = s.sunrise if (s.dawn is not None and s.sunrise is not None) else None
    evening_ramp_start: datetime | None = s.sunset if (s.sunset is not None and nautical_dusk_dt is not None) else None
    evening_ramp_end: datetime | None = (
        nautical_dusk_dt if (s.sunset is not None and nautical_dusk_dt is not None) else None
    )
    if (
        morning_ramp_start is not None
        and morning_ramp_end is not None
        and (morning_ramp_end - morning_ramp_start).total_seconds() <= 0.0
    ):
        morning_ramp_start = morning_ramp_end = None
    if (
        evening_ramp_start is not None
        and evening_ramp_end is not None
        and (evening_ramp_end - evening_ramp_start).total_seconds() <= 0.0
    ):
        evening_ramp_start = evening_ramp_end = None
    return SolarEvents(
        dawn=dawn_dt,
        sunrise=sunrise_dt,
        noon=noon_dt,
        sunset=sunset_dt,
        dusk=dusk_dt,
        raw_sunrise=s.sunrise,
        raw_sunset=s.sunset,
        morning_ramp_start=morning_ramp_start,
        morning_ramp_end=morning_ramp_end,
        evening_ramp_start=evening_ramp_start,
        evening_ramp_end=evening_ramp_end,
    )


def _try_datetime(fn: Callable[[], datetime]) -> datetime | None:
    try:
        return fn()
    except ValueError:
        return None


def _try_window(fn: Callable[[], tuple[datetime, datetime]]) -> tuple[datetime, datetime] | None:
    try:
        return fn()
    except ValueError:
        return None


def _sun_individual(observer: Observer, day: date) -> SolarEventCandidates:
    noon_dt: datetime = astral_noon(observer, date=day, tzinfo=UTC)
    return SolarEventCandidates(
        dawn=_try_datetime(lambda: dawn(observer, date=day, tzinfo=UTC)),
        sunrise=_try_datetime(lambda: astral_sunrise(observer, date=day, tzinfo=UTC)),
        noon=noon_dt,
        sunset=_try_datetime(lambda: astral_sunset(observer, date=day, tzinfo=UTC)),
        dusk=_try_datetime(lambda: dusk(observer, date=day, tzinfo=UTC)),
    )


def twilight_bands(
    observer: Observer, day: date, plot_tz: ZoneInfo
) -> tuple[list[tuple[float, float, str]], dict[str, datetime], list[str]]:
    civil_dawn_dt = _try_datetime(lambda: dawn(observer, date=day, depression=Depression.CIVIL, tzinfo=UTC))
    nautical_dawn_dt = _try_datetime(lambda: dawn(observer, date=day, depression=Depression.NAUTICAL, tzinfo=UTC))
    astro_dawn_dt = _try_datetime(lambda: dawn(observer, date=day, depression=Depression.ASTRONOMICAL, tzinfo=UTC))
    civil_dusk_dt = _try_datetime(lambda: dusk(observer, date=day, depression=Depression.CIVIL, tzinfo=UTC))
    nautical_dusk_dt = _try_datetime(lambda: dusk(observer, date=day, depression=Depression.NAUTICAL, tzinfo=UTC))
    astro_dusk_dt = _try_datetime(lambda: dusk(observer, date=day, depression=Depression.ASTRONOMICAL, tzinfo=UTC))
    s_indiv = _sun_individual(observer, day)
    sunrise_dt_tb = s_indiv.sunrise
    sunset_dt_tb = s_indiv.sunset

    def h(dt: datetime) -> float:
        return _dt_to_h_adjusted(dt, day, plot_tz)

    spans: list[tuple[float, float, str]] = []
    for left_dt, right_dt, color in [
        (astro_dawn_dt, nautical_dawn_dt, "#a0b0d0"),
        (nautical_dawn_dt, civil_dawn_dt, "#b8cce4"),
        (civil_dawn_dt, sunrise_dt_tb, "#d6e8f5"),
        (sunset_dt_tb, civil_dusk_dt, "#d6e8f5"),
        (civil_dusk_dt, nautical_dusk_dt, "#b8cce4"),
        (nautical_dusk_dt, astro_dusk_dt, "#a0b0d0"),
    ]:
        if left_dt is None or right_dt is None:
            continue
        left_h = h(left_dt)
        right_h = h(right_dt)
        if left_h < right_h:
            spans.append((left_h, right_h, color))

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


def all_solar_events(observer: Observer, day: date) -> tuple[dict[str, datetime], list[str]]:
    s = _sun_individual(observer, day)
    bh_rise = _try_window(lambda: blue_hour(observer, date=day, direction=SunDirection.RISING, tzinfo=UTC))
    bh_set = _try_window(lambda: blue_hour(observer, date=day, direction=SunDirection.SETTING, tzinfo=UTC))
    gh_rise = _try_window(lambda: golden_hour(observer, date=day, direction=SunDirection.RISING, tzinfo=UTC))
    gh_set = _try_window(lambda: golden_hour(observer, date=day, direction=SunDirection.SETTING, tzinfo=UTC))

    unavailable: list[str] = []
    timed: list[tuple[str, datetime]] = [("solar noon", s.noon)]

    def _add(name: str, dt: datetime | None) -> None:
        if dt is not None:
            timed.append((name, dt))
        else:
            unavailable.append(name)

    _add("civil dawn", s.dawn)
    _add("blue hour end", bh_rise[1] if bh_rise else None)
    _add("standard sunrise", s.sunrise)
    _add("golden hour end", gh_rise[1] if gh_rise else None)
    _add("golden hour start", gh_set[0] if gh_set else None)
    _add("blue hour start", bh_set[0] if bh_set else None)
    _add("standard sunset", s.sunset)
    _add("civil dusk", s.dusk)

    timed.sort(key=lambda x: x[1])
    return dict(timed), unavailable


def _dt_to_h_adjusted(dt: datetime, day: date, tz: ZoneInfo) -> float:
    local = dt.astimezone(tz)
    raw = local.hour + local.minute / 60 + local.second / 3600
    if local.date() == day:
        return raw
    delta = (local.date() - day).days
    return raw + delta * 24


def _compute_x_bounds(observer: Observer, day: date, plot_tz: ZoneInfo) -> tuple[float, float]:
    candidate_dts: list[datetime] = []
    for fn in [
        lambda: dawn(observer, date=day, depression=Depression.ASTRONOMICAL, tzinfo=UTC),
        lambda: dawn(observer, date=day, depression=Depression.NAUTICAL, tzinfo=UTC),
        lambda: dawn(observer, date=day, depression=Depression.CIVIL, tzinfo=UTC),
        lambda: astral_sunrise(observer, date=day, tzinfo=UTC),
        lambda: astral_noon(observer, date=day, tzinfo=UTC),
        lambda: astral_sunset(observer, date=day, tzinfo=UTC),
        lambda: dusk(observer, date=day, depression=Depression.CIVIL, tzinfo=UTC),
        lambda: dusk(observer, date=day, depression=Depression.NAUTICAL, tzinfo=UTC),
        lambda: dusk(observer, date=day, depression=Depression.ASTRONOMICAL, tzinfo=UTC),
        lambda: midnight(observer, date=day, tzinfo=UTC),
    ]:
        dt = _try_datetime(fn)
        if dt is not None:
            candidate_dts.append(dt)
    if not candidate_dts:
        return 0.0, 24.0
    adj_hours = [_dt_to_h_adjusted(dt, day, plot_tz) for dt in candidate_dts]
    return float(math.floor(min(adj_hours))), float(math.ceil(max(adj_hours)))


def _kelvin_to_rgb_unit(kelvin: float) -> tuple[float, float, float]:
    # Tanner Helland approximation, returns 0..1 sRGB triples. Accurate enough
    # for a visual color-temperature band; not colorimetrically calibrated.
    t = max(1000.0, min(40000.0, kelvin)) / 100.0
    r = 255.0 if t <= 66.0 else 329.698727446 * (t - 60.0) ** (-0.1332047592)
    g = 99.4708025861 * math.log(t) - 161.1195681661 if t <= 66.0 else 288.1221695283 * (t - 60.0) ** (-0.0755148492)
    if t >= 66.0:
        b = 255.0
    elif t <= 19.0:
        b = 0.0
    else:
        b = 138.5177312231 * math.log(t - 10.0) - 305.0447927307
    return (
        max(0.0, min(255.0, r)) / 255.0,
        max(0.0, min(255.0, g)) / 255.0,
        max(0.0, min(255.0, b)) / 255.0,
    )


def plot(
    *,
    lat: float = DEFAULT_LAT,
    lon: float = DEFAULT_LON,
    timezone_name: str = DEFAULT_TIMEZONE,
    day: date | None = None,
    label: str = DEFAULT_LABEL,
    out: Path = Path("docs/brightness-curves.png"),
) -> None:
    day = day or date.today()
    plot_tz = ZoneInfo(timezone_name)
    observer = Observer(latitude=lat, longitude=lon)
    events = solar_events_for(observer, day)
    event_map, unavailable_solar = all_solar_events(observer, day)
    spans, twilight_boundaries, unavailable_twilight = twilight_bands(observer, day, plot_tz)
    unavailable = unavailable_twilight + unavailable_solar
    visible_events: VisibleSunEvents | None = None
    horizon_azimuths: tuple[float, ...] = ()
    horizon_heights: tuple[float, ...] = ()
    try:
        horizon = _fetch_horizon_cached(lat, lon)
        visible_events = visible_sun_events_from_horizon(
            latitude=lat,
            longitude=lon,
            day=day,
            timezone_name=timezone_name,
            horizon=horizon,
            step_seconds=60,
        )
        horizon_azimuths = horizon.azimuths_deg
        horizon_heights = horizon.heights_deg
    except HorizonRequestError, HorizonDataError, HorizonError:
        unavailable.append("PVGIS visible sunrise/sunset")

    # ── Sample every minute over the x range ──────────────────────────────────
    local_midnight = datetime(day.year, day.month, day.day, 0, 0, tzinfo=plot_tz)
    x_start, x_end = _compute_x_bounds(observer, day, plot_tz)
    x_start = min(x_start, 0.0)
    x_end = max(x_end, 24.0)
    n_minutes = round((x_end - x_start) * 60) + 1
    times = [local_midnight + timedelta(hours=x_start) + timedelta(minutes=m) for m in range(n_minutes)]
    hours = [x_start + m / 60 for m in range(n_minutes)]

    cfg_base = dict(
        min_color_temp=2000,
        max_color_temp=6500,
        min_brightness=1,
        max_brightness=100,
        sleep_color_temp=1000,
        sleep_brightness=1,
    )

    modes: tuple[Literal["natural", "linear", "tanh", "circadian"], ...] = (
        "natural",
        "linear",
        "tanh",
        "circadian",
    )
    colors = ["#e6a817", "#4a90d9", "#5cb85c", "#c060c0"]
    mode_labels = [
        "natural  (flat day, linear night)",
        "linear  (proportional to sun position)",
        "tanh  (S-curve)",
        "circadian  (flat day, smoothstep twilight ramps)",
    ]

    fig, (ax_top, ax_ct, ax_bottom, ax_horizon) = plt.subplots(
        4,
        1,
        figsize=(14, 12),
        gridspec_kw={"height_ratios": [1, 0.18, 1, 1]},
    )

    # ── Twilight band shading ──────────────────────────────────────────────────
    for start_h, end_h, band_color in spans:
        ax_top.axvspan(start_h, end_h, color=band_color, alpha=0.35, zorder=1)

    # ── Bottom chart data: true solar elevation angle (precomputed for both charts) ──
    elevations = [float(solar_elevation(observer, t)) for t in times]
    sun_positions = [SunTracker.sun_position(t, events) for t in times]

    for mode, color, mode_label in zip(modes, colors, mode_labels, strict=True):
        cfg = CurveConfig(
            min_color_temp=cfg_base["min_color_temp"],
            max_color_temp=cfg_base["max_color_temp"],
            min_brightness=cfg_base["min_brightness"],
            max_brightness=cfg_base["max_brightness"],
            sleep_color_temp=cfg_base["sleep_color_temp"],
            sleep_brightness=cfg_base["sleep_brightness"],
            brightness_mode=mode,
        )
        tracker = SunTracker(cfg)
        brightness = [
            tracker.compute_from_position(pos, elev, now=t, events=events).brightness_pct
            for pos, elev, t in zip(sun_positions, elevations, times, strict=True)
        ]
        ax_top.plot(hours, brightness, label=mode_label, color=color, linewidth=2, zorder=3)

    # ── Color-temperature band ─────────────────────────────────────────────────
    _ct_color_modes: tuple[tuple[Literal["circadian", "elevation"], str], ...] = (
        ("circadian", "circadian"),
        ("elevation", "elevation"),
    )
    n_ct = len(_ct_color_modes)
    band_rows: list[list[tuple[float, float, float]]] = []
    for ct_mode, _ in _ct_color_modes:
        ct_cfg = CurveConfig(
            min_color_temp=cfg_base["min_color_temp"],
            max_color_temp=cfg_base["max_color_temp"],
            min_brightness=cfg_base["min_brightness"],
            max_brightness=cfg_base["max_brightness"],
            sleep_color_temp=cfg_base["sleep_color_temp"],
            sleep_brightness=cfg_base["sleep_brightness"],
            color_mode=ct_mode,
        )
        ct_tracker = SunTracker(ct_cfg)
        color_temps = [
            ct_tracker.compute_from_position(pos, elev, now=t, events=events).color_temp_kelvin
            for pos, elev, t in zip(sun_positions, elevations, times, strict=True)
        ]
        band_rows.append([_kelvin_to_rgb_unit(k) for k in color_temps])
    ax_ct.imshow(
        band_rows,
        aspect="auto",
        origin="upper",
        extent=(x_start, x_end, n_ct - 0.5, -0.5),
        interpolation="bilinear",
        zorder=1,
    )
    for row_idx, (_, mode_label) in enumerate(_ct_color_modes):
        ax_ct.text(
            x_start + (x_end - x_start) * 0.01,
            row_idx,
            mode_label,
            fontsize=8,
            color="white",
            va="center",
            ha="left",
            fontweight="bold",
            zorder=2,
        )
    ax_ct.axhline(0.5, color="black", linewidth=1.0, zorder=3)

    # ── Bottom chart: true solar elevation angle ──────────────────────────────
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
        ax_bottom.text(x_end - 0.1, level + 0.35, label_text, fontsize=7, color=color, ha="right", va="bottom")

    # Requested semantic labels relative to the horizon line.
    noon_h = _dt_to_h_adjusted(events.noon, day, plot_tz)
    ax_bottom.text(noon_h, 1.5, "day", fontsize=9, color="#333", ha="center", va="bottom")
    ax_bottom.text(noon_h, -1.5, "night", fontsize=9, color="#333", ha="center", va="top")

    # ── Solar event markers ────────────────────────────────────────────────────
    _sunrise_sunset = {"standard sunrise", "standard sunset"}
    for name, dt in event_map.items():
        if name in _sunrise_sunset:
            continue
        h = _dt_to_h_adjusted(dt, day, plot_tz)
        ax_top.axvline(h, color="gray", linewidth=0.8, linestyle="--", alpha=0.5, zorder=2)
        ax_top.text(h, 97, name, fontsize=7.5, color="gray", rotation=90, ha="center", va="top", zorder=4)
        ax_bottom.axvline(h, color="gray", linewidth=0.8, linestyle="--", alpha=0.5, zorder=2)

    _mark_sun_event_times([ax_top, ax_bottom], event_map, visible_events, "sunrise", plot_tz, day)
    _mark_sun_event_times([ax_top, ax_bottom], event_map, visible_events, "sunset", plot_tz, day)

    # ── Twilight boundary markers ──────────────────────────────────────────────
    for name, dt in twilight_boundaries.items():
        h = _dt_to_h_adjusted(dt, day, plot_tz)
        ax_top.axvline(h, color="#4a5a7a", linewidth=0.8, linestyle=":", alpha=0.6, zorder=2)
        ax_top.text(h, 97, name, fontsize=7.5, color="#4a5a7a", rotation=90, ha="center", va="top", zorder=4)
        ax_bottom.axvline(h, color="#4a5a7a", linewidth=0.8, linestyle=":", alpha=0.6, zorder=2)

    # ── Solar midnight marker ──────────────────────────────────────────────────
    solar_midnight_dt = midnight(observer, date=day, tzinfo=UTC)
    solar_midnight_h = _dt_to_h_adjusted(solar_midnight_dt, day, plot_tz)
    ax_top.axvline(solar_midnight_h, color="#888", linewidth=0.8, linestyle=":", alpha=0.4, zorder=2)
    ax_top.text(
        solar_midnight_h,
        97,
        "solar midnight",
        fontsize=7.5,
        color="#888",
        rotation=90,
        ha="center",
        va="top",
        zorder=4,
    )
    ax_bottom.axvline(solar_midnight_h, color="#888", linewidth=0.8, linestyle=":", alpha=0.4, zorder=2)

    # ── Horizon plot: PVGIS terrain height by compass azimuth ─────────────────
    if horizon_azimuths and horizon_heights:
        closed_azimuths = (*horizon_azimuths, 360.0)
        closed_heights = (*horizon_heights, horizon_heights[0])
        ax_horizon.plot(closed_azimuths, closed_heights, color="#8a5a2b", linewidth=1.8, marker="o", markersize=3)
        _mark_sun_event_angles(ax_horizon, visible_events, "sunrise")
        _mark_sun_event_angles(ax_horizon, visible_events, "sunset")
        handles, labels = ax_horizon.get_legend_handles_labels()
        if handles and labels:
            ax_horizon.legend(fontsize=8, loc="upper right")
    else:
        ax_horizon.text(180, 0.5, "PVGIS horizon unavailable", fontsize=9, color="#888", ha="center")

    ax_horizon.set_xlim(0, 360)
    if horizon_heights:
        ax_horizon.set_ylim(0, max(15.0, max(horizon_heights) + 2.0))
    else:
        ax_horizon.set_ylim(0, 15)
    ax_horizon.xaxis.set_major_locator(ticker.MultipleLocator(45))
    ax_horizon.xaxis.set_minor_locator(ticker.MultipleLocator(15))
    ax_horizon.set_xlabel("Compass azimuth (degree)", fontsize=11)
    ax_horizon.set_ylabel("Horizon height (deg)", fontsize=11)
    ax_horizon.set_title("Terrain horizon (PVGIS)", fontsize=11)
    ax_horizon.grid(axis="both", alpha=0.25)

    hour_label = f"Hour of day ({timezone_name})"

    for ax in (ax_top, ax_ct, ax_bottom):
        ax.set_xlim(x_start, x_end)
        ax.xaxis.set_major_locator(ticker.MultipleLocator(2))
        ax.xaxis.set_minor_locator(ticker.MultipleLocator(1))
        ax.xaxis.set_major_formatter(ticker.FuncFormatter(lambda v, _: str(int(v) % 24 or int(v))))

    ax_ct.set_ylim(n_ct - 0.5, -0.5)
    ax_ct.set_yticks([])
    ax_ct.set_title(
        f"Color temperature ({cfg_base['min_color_temp']}-{cfg_base['max_color_temp']} K)",
        fontsize=11,
    )

    ax_top.set_ylim(0, 105)
    ax_top.yaxis.set_major_locator(ticker.MultipleLocator(10))
    ax_top.set_ylabel("Brightness (%)", fontsize=11)
    ax_top.set_xlabel(hour_label, fontsize=11)
    ax_top.set_title("Brightness by mode", fontsize=11)

    ax_bottom.set_ylim(min(-24, min(elevations) - 2), max(30, max(elevations) + 2))
    ax_bottom.yaxis.set_major_locator(ticker.MultipleLocator(6))
    ax_bottom.set_xlabel(hour_label, fontsize=11)
    ax_bottom.set_ylabel("Solar elevation (deg)", fontsize=11)
    ax_bottom.set_title("Solar elevation", fontsize=11)

    subtitle = f"{label}  ·  {day.isoformat()}  ·  {lat:.4f}°N, {lon:.4f}°E  ·  timezone: {timezone_name}"
    fig.suptitle(
        f"Adaptive Lighting Redux — min=1%, max=100%\n{subtitle}",
        fontsize=14,
        y=0.995,
    )
    ax_top.legend(fontsize=10)
    ax_top.grid(axis="y", alpha=0.3)
    ax_bottom.grid(axis="y", alpha=0.25)

    if unavailable:
        note = "Not applicable at this location/date: " + ", ".join(unavailable)
        fig.text(0.5, 0.95, note, ha="center", va="top", fontsize=7.5, color="#888", style="italic")

    out.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.subplots_adjust(top=0.91)
    fig.savefig(out, dpi=150)
    print(f"Saved {out}")
    if visible_events is not None:
        print(f"Ideal sunrise: {_format_optional_dt(visible_events.sunrise.ideal_time)}")
        print(f"Visible sunrise: {_format_optional_dt(visible_events.sunrise.visible_time)}")
        print(f"Ideal sunset: {_format_optional_dt(visible_events.sunset.ideal_time)}")
        print(f"Visible sunset: {_format_optional_dt(visible_events.sunset.visible_time)}")


_SUNRISE_COLOR = "#d98c00"
_SUNSET_COLOR = "#7a4fd9"
_STANDARD_LINESTYLE = ":"
_VISIBLE_LINESTYLE = "--"
_EVENT_LINEWIDTH = 0.9
_EVENT_ALPHA = 0.75


def _sun_event_color(event_name: str) -> str:
    return _SUNRISE_COLOR if event_name == "sunrise" else _SUNSET_COLOR


def _mark_sun_event_angles(ax: Axes, visible_events: VisibleSunEvents | None, event_name: str) -> None:
    if visible_events is None:
        return
    color = _sun_event_color(event_name)
    event = visible_events.sunrise if event_name == "sunrise" else visible_events.sunset
    _mark_angle(
        ax=ax,
        azimuth=event.visible_azimuth_deg,
        height=event.horizon_height_deg,
        label=f"visible {event_name}",
        color=color,
        linestyle=_VISIBLE_LINESTYLE,
    )
    _mark_angle(
        ax=ax,
        azimuth=event.ideal_azimuth_deg,
        height=event.ideal_horizon_height_deg,
        label=f"standard {event_name}",
        color=color,
        linestyle=_STANDARD_LINESTYLE,
    )


def _mark_sun_event_times(
    axes: list[Axes],
    event_map: dict[str, datetime],
    visible_events: VisibleSunEvents | None,
    event_name: str,
    plot_tz: ZoneInfo,
    day: date,
) -> None:
    color = _sun_event_color(event_name)
    standard_label = f"standard {event_name}"
    if standard_label in event_map:
        h = _dt_to_h_adjusted(event_map[standard_label], day, plot_tz)
        for ax in axes:
            ax.axvline(
                h, color=color, linewidth=_EVENT_LINEWIDTH, linestyle=_STANDARD_LINESTYLE, alpha=_EVENT_ALPHA, zorder=2
            )
        axes[0].text(h, 97, standard_label, fontsize=7.5, color=color, rotation=90, ha="center", va="top", zorder=4)

    if visible_events is None:
        return
    event = visible_events.sunrise if event_name == "sunrise" else visible_events.sunset
    if event.visible_time is None:
        return
    h = _dt_to_h_adjusted(event.visible_time, day, plot_tz)
    visible_label = f"visible {event_name}"
    for ax in axes:
        ax.axvline(
            h, color=color, linewidth=_EVENT_LINEWIDTH, linestyle=_VISIBLE_LINESTYLE, alpha=_EVENT_ALPHA, zorder=2
        )
    axes[0].text(h, 97, visible_label, fontsize=7.5, color=color, rotation=90, ha="center", va="top", zorder=4)


def _mark_angle(
    *,
    ax: Axes,
    azimuth: float | None,
    height: float | None,
    label: str,
    color: str,
    linestyle: str,
) -> None:
    if azimuth is None or height is None:
        return
    ax.axvline(
        azimuth,
        color=color,
        linewidth=1.0,
        linestyle=linestyle,
        alpha=0.8,
        label=f"{label} ({azimuth:.1f}°)",
    )
    ax.scatter([azimuth], [height], color=color, zorder=4)


def _format_optional_dt(value: datetime | None) -> str:
    if value is None:
        return "unavailable"
    return value.isoformat()


@dataclass(frozen=True)
class _Demo:
    out: Path
    lat: float = DEFAULT_LAT
    lon: float = DEFAULT_LON
    timezone_name: str = DEFAULT_TIMEZONE
    day: date | None = None
    label: str = DEFAULT_LABEL


_DEMOS: list[_Demo] = [
    _Demo(
        lat=48.2082,
        lon=16.3738,
        timezone_name="Europe/Vienna",
        day=date(2026, 3, 20),
        label="Vienna, spring equinox",
        out=Path("docs/vienna-spring.png"),
    ),
    _Demo(
        lat=47.3769,
        lon=8.5417,
        timezone_name="Europe/Zurich",
        day=date(2026, 6, 21),
        label="Zurich, summer solstice",
        out=Path("docs/zurich-summer-solstice.png"),
    ),
    _Demo(
        lat=71.1695,
        lon=25.7830,
        timezone_name="Europe/Oslo",
        day=date(2026, 6, 21),
        label="North Cape, summer solstice",
        out=Path("docs/north-cape-summer.png"),
    ),
    _Demo(
        lat=71.1695,
        lon=25.7830,
        timezone_name="Europe/Oslo",
        day=date(2026, 12, 21),
        label="North Cape, winter solstice",
        out=Path("docs/north-cape-winter.png"),
    ),
    _Demo(
        lat=-0.1807,
        lon=-78.4678,
        timezone_name="America/Guayaquil",
        day=date(2026, 3, 20),
        label="Quito, Ecuador (spring equinox)",
        out=Path("docs/quito.png"),
    ),
    _Demo(
        lat=-90.0,
        lon=0.0,
        timezone_name="Antarctica/South_Pole",
        day=date(2026, 6, 21),
        label="South Pole Station, winter solstice",
        out=Path("docs/south-pole-winter-solstice.png"),
    ),
    _Demo(
        lat=36.105,
        lon=-112.095,
        timezone_name="America/Phoenix",
        day=date(2026, 6, 21),
        label="Phantom Ranch (Grand Canyon), summer solstice",
        out=Path("docs/phantom-ranch-summer-solstice.png"),
    ),
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--all-demos", action="store_true")
    parser.add_argument("--lat", type=float, default=DEFAULT_LAT)
    parser.add_argument("--lon", type=float, default=DEFAULT_LON)
    parser.add_argument("--timezone", dest="timezone_name", type=str, default=DEFAULT_TIMEZONE)
    parser.add_argument("--date", dest="day", type=date.fromisoformat, default=None)
    parser.add_argument("--label", type=str, default=DEFAULT_LABEL)
    parser.add_argument("--out", type=Path, default=Path("docs/brightness-curves.png"))
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Override the output directory for --all-demos (filenames preserved).",
    )
    args = parser.parse_args()

    if args.all_demos:
        for demo in _DEMOS:
            out = demo.out if args.output_dir is None else args.output_dir / demo.out.name
            plot(
                lat=demo.lat,
                lon=demo.lon,
                timezone_name=demo.timezone_name,
                day=demo.day,
                label=demo.label,
                out=out,
            )
        return

    plot(
        lat=args.lat,
        lon=args.lon,
        timezone_name=args.timezone_name,
        day=args.day,
        label=args.label,
        out=args.out,
    )


if __name__ == "__main__":
    main()
