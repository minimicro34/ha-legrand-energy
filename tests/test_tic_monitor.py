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


def test_loss_and_recovery_require_distinct_observations():
    state = TicState()
    assert observe(state, True, 0) is None
    assert observe(state, False, 5) is None
    assert observe(state, False, 10) is None
    assert observe(state, False, 15) is True
    assert state.active
    assert observe(state, False, 20) is None
    assert observe(state, True, 25) is None
    assert observe(state, True, 30) is False
    assert not state.active


def test_missing_or_stale_status_interrupts_confirmation():
    state = TicState()
    observe(state, True, 0)
    observe(state, False, 5)
    assert observe(state, None, 10) is None
    assert observe(state, False, 15) is None
    assert observe(state, False, 20) is None
    stale = int(START.timestamp())
    assert state.observe(False, stale, START + timedelta(minutes=25)) is None
    assert observe(state, False, 30) is None
    assert observe(state, False, 35) is None
    assert observe(state, False, 40) is True
    assert observe(state, True, 45) is None
    assert observe(state, None, 50) is None
    assert state.active
    assert observe(state, True, 55) is None
    assert observe(state, True, 60) is False


def test_duplicate_timestamps_do_not_confirm_loss_or_recovery():
    state = TicState()
    observe(state, True, 0)
    observe(state, False, 5)
    duplicate = int((START + timedelta(minutes=5)).timestamp())
    for minutes in (10, 15, 20):
        now = START + timedelta(minutes=minutes)
        assert state.observe(False, duplicate, now) is None
    assert not state.active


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
        (15, False, False),
        (20, False, False),
        (25, False, True),
        (30, None, True),
        (35, True, True),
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
