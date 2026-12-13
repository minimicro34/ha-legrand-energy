"""Exercise absent, disconnected and recovering TIC links."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant.common import MockConfigEntry

from custom_components.legrand_energy import tic_monitor
from custom_components.legrand_energy.const import DOMAIN
from custom_components.legrand_energy.models import LegrandModule
from custom_components.legrand_energy.private_api import (
    LegrandPrivateApiError,
    LegrandPrivateApiRateLimitError,
)
from custom_components.legrand_energy.tic_monitor import TicMonitor, TicState

START = datetime(2026, 12, 13, 12, tzinfo=UTC)


def observe(state, value, minutes):
    now = START + timedelta(minutes=minutes)
    return state.observe(value, int(now.timestamp()), now)


@pytest.mark.parametrize("value", [False, None, "false", 0])
def test_never_connected_tic_does_not_raise_issue(value):
    state = TicState()
    for minutes in range(0, 60, 5):
        assert observe(state, value, minutes) is None
    assert not state.armed
    assert not state.active


def test_loss_and_recovery_use_first_fresh_observation():
    state = TicState()
    assert observe(state, True, 0) is None
    assert observe(state, False, 5) is True
    assert state.active
    assert observe(state, False, 10) is None
    assert observe(state, True, 15) is False
    assert not state.active


def test_missing_or_stale_status_never_changes_issue():
    state = TicState()
    observe(state, True, 0)
    assert observe(state, None, 5) is None
    stale = int(START.timestamp())
    assert state.observe(False, stale, START + timedelta(minutes=20)) is None
    assert not state.active
    assert observe(state, False, 25) is True
    assert observe(state, None, 30) is None
    assert state.observe(True, stale, START + timedelta(minutes=35)) is None
    assert state.active
    assert observe(state, True, 40) is False


def test_duplicate_timestamps_do_not_change_link_state():
    state = TicState()
    observe(state, True, 0)
    duplicate = int(START.timestamp())
    assert state.observe(False, duplicate, START + timedelta(minutes=5)) is None
    assert not state.active
    assert observe(state, False, 10) is True
    duplicate = int((START + timedelta(minutes=10)).timestamp())
    assert state.observe(True, duplicate, START + timedelta(minutes=15)) is None
    assert state.active
    assert observe(state, True, 20) is False


def payload(home_id, meter_id, value, now):
    item = {
        "id": meter_id,
        "type": "NLE",
        "timestamp": int(now.timestamp()),
    }
    if value is not None:
        item["tic_link_state"] = value
    return {"body": {"home": {"id": home_id, "modules": [item]}}}


@pytest.mark.asyncio
async def test_real_issue_registry_lifecycle(hass, monkeypatch):
    entry = MockConfigEntry(domain=DOMAIN, title="EcoMeter")
    entry.add_to_hass(hass)
    registry = ir.async_get(hass)
    api = AsyncMock()
    monitor = TicMonitor(hass, entry.entry_id, api)
    module = LegrandModule(id="meter", name="EcoMeter", type="NLE", home_id="home")
    modules = {module.id: module}
    now = START
    monkeypatch.setattr(tic_monitor.dt_util, "utcnow", lambda: now)
    issue_id = monitor._issue_id("home", "meter")

    for minutes, value, active in (
        (0, False, False),
        (5, None, False),
        (10, True, False),
        (15, False, True),
        (20, False, True),
        (25, False, True),
        (30, None, True),
        (35, True, False),
        (40, True, False),
    ):
        now = START + timedelta(minutes=minutes)
        api.homestatus.return_value = payload("home", "meter", value, now)
        await monitor.async_poll("home", modules)
        issue = registry.async_get_issue(DOMAIN, issue_id)
        assert (issue is not None) is active
        await monitor.async_poll("home", modules)
    assert api.homestatus.await_count == 9


@pytest.mark.asyncio
async def test_poll_errors_backoff_and_do_not_create_repairs(hass, monkeypatch):
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    api = AsyncMock()
    monitor = TicMonitor(hass, entry.entry_id, api)
    module = LegrandModule(id="meter", name="EcoMeter", type="NLE")
    modules = {module.id: module}
    now = START
    monkeypatch.setattr(tic_monitor.dt_util, "utcnow", lambda: now)
    api.homestatus.side_effect = LegrandPrivateApiError("unavailable")
    await monitor.async_poll("home", {})
    assert api.homestatus.await_count == 0
    await monitor.async_poll("home", modules)
    now += timedelta(minutes=5)
    await monitor.async_poll("home", modules)
    assert api.homestatus.await_count == 1
    now += timedelta(minutes=10)
    api.homestatus.side_effect = LegrandPrivateApiRateLimitError("quota")
    await monitor.async_poll("home", modules)
    now += timedelta(minutes=5)
    await monitor.async_poll("other", modules)
    assert api.homestatus.await_count == 2
    assert not monitor._states


def test_cached_reading_distinguishes_all_four_states_and_expires():
    state = TicState()
    assert state.reading(START).status == "unknown"
    observe(state, False, 0)
    assert state.reading(START).status == "not_detected"
    observe(state, True, 5)
    assert state.reading(START + timedelta(minutes=5)).status == "connected"
    observe(state, False, 10)
    assert state.reading(START + timedelta(minutes=10)).status == "disconnected"
    observe(state, None, 15)
    assert state.reading(START + timedelta(minutes=15)).status == "unknown"
    assert state.active
    observe(state, True, 20)
    assert state.reading(START + timedelta(minutes=20)).status == "connected"
    assert state.reading(START + timedelta(minutes=36)).status == "unknown"
    assert not state.active


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["wrong_home", "missing_modules", "api_error"])
async def test_invalid_status_preserves_repair_and_recovers(hass, monkeypatch, failure):
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    registry = ir.async_get(hass)
    api = AsyncMock()
    monitor = TicMonitor(hass, entry.entry_id, api)
    module = LegrandModule(id="meter", name="EcoMeter", type="NLE", home_id="home")
    modules = {module.id: module}
    now = START
    monkeypatch.setattr(tic_monitor.dt_util, "utcnow", lambda: now)
    issue_id = monitor._issue_id("home", "meter")

    assert monitor.reading("home", "meter").status == "unknown"
    api.homestatus.return_value = payload("home", "meter", True, now)
    await monitor.async_poll("home", modules)
    assert monitor.reading("home", "meter").status == "connected"
    now += timedelta(minutes=5)
    api.homestatus.return_value = payload("home", "meter", False, now)
    await monitor.async_poll("home", modules)
    assert registry.async_get_issue(DOMAIN, issue_id) is not None

    now += timedelta(minutes=5)
    if failure == "wrong_home":
        api.homestatus.return_value = payload("other", "meter", True, now)
    elif failure == "missing_modules":
        api.homestatus.return_value = {"body": {"home": {"id": "home"}}}
    else:
        api.homestatus.side_effect = LegrandPrivateApiError("unavailable")
    await monitor.async_poll("home", modules)
    assert monitor.reading("home", "meter").status == "unknown"
    assert monitor.reading("home", "meter").checked_at == now
    assert registry.async_get_issue(DOMAIN, issue_id) is not None

    # Reload restores an existing persistent repair, even before a true reading.
    monitor = TicMonitor(hass, entry.entry_id, api)
    now += timedelta(minutes=15)
    api.homestatus.side_effect = None
    api.homestatus.return_value = payload("home", "meter", False, now)
    await monitor.async_poll("home", modules)
    assert monitor.reading("home", "meter").status == "disconnected"
    assert registry.async_get_issue(DOMAIN, issue_id) is not None
    now += timedelta(minutes=5)
    api.homestatus.return_value = payload("home", "meter", True, now)
    await monitor.async_poll("home", modules)
    assert monitor.reading("home", "meter").status == "connected"
    assert registry.async_get_issue(DOMAIN, issue_id) is None
