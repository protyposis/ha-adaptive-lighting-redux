"""Pytest configuration and shared fixtures for Adaptive Lighting Redux tests."""

# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false, reportMissingParameterType=false, reportMissingTypeArgument=false, reportAttributeAccessIssue=false, reportUnknownLambdaType=false, reportUntypedFunctionDecorator=false
from __future__ import annotations

import sys
import types
from datetime import UTC, datetime
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
for path in (PROJECT_ROOT, PROJECT_ROOT / "custom_components"):
    path_str = str(path)
    if path_str not in sys.path:
        sys.path.insert(0, path_str)


def _install_homeassistant_stubs() -> None:
    try:
        from homeassistant.config_entries import ConfigEntry

        return
    except ImportError:
        pass

    homeassistant = types.ModuleType("homeassistant")
    config_entries = types.ModuleType("homeassistant.config_entries")
    const = types.ModuleType("homeassistant.const")
    core = types.ModuleType("homeassistant.core")
    helpers = types.ModuleType("homeassistant.helpers")
    helpers_event = types.ModuleType("homeassistant.helpers.event")
    helpers_sun = types.ModuleType("homeassistant.helpers.sun")
    helpers_cv = types.ModuleType("homeassistant.helpers.config_validation")
    helpers_typing = types.ModuleType("homeassistant.helpers.typing")
    util = types.ModuleType("homeassistant.util")
    util_dt = types.ModuleType("homeassistant.util.dt")

    SOURCE_IMPORT = "import"

    class ConfigEntry:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    class ConfigSubentry:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    class Context:
        def __init__(self, id: str = "") -> None:
            self.id = id

    class State:
        def __init__(
            self,
            entity_id: str,
            state: str,
            attributes: dict | None = None,
            context: Context | None = None,
        ) -> None:
            self.entity_id = entity_id
            self.state = state
            self.attributes = attributes or {}
            self.context = context

    class Event:
        def __init__(self, data: dict | None = None) -> None:
            self.data = data or {}

    class ServiceCall:
        def __init__(self, data: dict | None = None) -> None:
            self.data = data or {}

    class HomeAssistant:
        pass

    def callback(func):
        return func

    def ensure_list(value):
        if value is None:
            return []
        return value if isinstance(value, list) else [value]

    config_entries.ConfigEntry = ConfigEntry
    config_entries.ConfigSubentry = ConfigSubentry
    config_entries.SOURCE_IMPORT = SOURCE_IMPORT
    const.STATE_ON = "on"
    core.Context = Context
    core.Event = Event
    core.HomeAssistant = HomeAssistant
    core.ServiceCall = ServiceCall
    core.State = State
    core.callback = callback
    helpers_event.async_track_state_change_event = lambda *args, **kwargs: lambda: None
    helpers_event.async_track_time_interval = lambda *args, **kwargs: lambda: None
    helpers_sun.get_astral_location = lambda hass: (_ for _ in ()).throw(NotImplementedError)
    helpers_cv.ensure_list = ensure_list
    helpers_cv.entity_id = str
    helpers_cv.boolean = bool
    helpers_cv.string = str
    helpers_typing.ConfigType = dict
    util_dt.as_utc = lambda dt: dt
    util_dt.utcnow = lambda: datetime.now(tz=UTC)

    sys.modules["homeassistant"] = homeassistant
    sys.modules["homeassistant.config_entries"] = config_entries
    sys.modules["homeassistant.const"] = const
    sys.modules["homeassistant.core"] = core
    sys.modules["homeassistant.helpers"] = helpers
    sys.modules["homeassistant.helpers.event"] = helpers_event
    sys.modules["homeassistant.helpers.sun"] = helpers_sun
    sys.modules["homeassistant.helpers.config_validation"] = helpers_cv
    sys.modules["homeassistant.helpers.typing"] = helpers_typing
    sys.modules["homeassistant.util"] = util
    sys.modules["homeassistant.util.dt"] = util_dt

    homeassistant.config_entries = config_entries
    homeassistant.const = const
    homeassistant.core = core
    homeassistant.helpers = helpers
    homeassistant.util = util
    helpers.event = helpers_event
    helpers.sun = helpers_sun
    helpers.config_validation = helpers_cv
    helpers.typing = helpers_typing
    util.dt = util_dt


_install_homeassistant_stubs()


@pytest.fixture
def mock_solar_events():
    """Return a fixed set of solar events for deterministic testing."""
    from datetime import datetime

    from adaptive_lighting_redux.sun_tracker import SolarEvents

    base = datetime(2024, 6, 21, tzinfo=UTC)
    return SolarEvents(
        dawn=base.replace(hour=3, minute=30),
        sunrise=base.replace(hour=4, minute=0),
        noon=base.replace(hour=12, minute=0),
        sunset=base.replace(hour=20, minute=0),
        dusk=base.replace(hour=20, minute=30),
    )


@pytest.fixture
def default_sun_config():
    """Return a default SunConfig for testing."""
    from adaptive_lighting_redux.sun_tracker import SunConfig

    return SunConfig(
        min_color_temp=2700,
        max_color_temp=6500,
        min_brightness=1,
        max_brightness=100,
        sleep_color_temp=1000,
        sleep_brightness=1,
        sunrise_offset_minutes=0,
        sunset_offset_minutes=0,
        brightness_mode="default",
    )
