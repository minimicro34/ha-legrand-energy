"""The Legrand Energy integration."""

from __future__ import annotations

from pathlib import Path

import aiohttp
import voluptuous as vol
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
    ServiceValidationError,
)
from homeassistant.helpers import config_entry_oauth2_flow
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import (
    async_create_clientsession,
    async_get_clientsession,
)
from homeassistant.util import dt as dt_util

from .api import LegrandEnergyApi
from .authentication import AuthenticationManager
from .authentication_store import (
    PRIVATE_COOKIE_NAMES,
    ConfigEntryAuthenticationStore,
)
from .const import DOMAIN, MANUFACTURER
from .coordinator import LegrandEnergyCoordinator
from .entity import get_main_module_ids
from .models.auth import PrivateSession
from .oauth2 import async_get_session
from .private_api import LegrandPrivateApi
from .services.private import PrivateAuthService
from .websocket import async_register as async_register_websocket

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

CARD_URL = "/legrand_energy/legrand-energy-card.js"


async def async_setup(hass: HomeAssistant, _config: dict[str, object]) -> bool:
    """Expose the bundled Lovelace card as a static frontend resource."""
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                CARD_URL,
                str(Path(__file__).parent / "www" / "legrand-energy-card.js"),
                False,
            )
        ]
    )
    async_register_websocket(hass)
    # Register the card in storage-managed Lovelace resources when available.
    lovelace = hass.data.get("lovelace")
    resources = getattr(lovelace, "resources", None)
    if resources is not None and hasattr(resources, "async_load"):
        await resources.async_load()
        if not any(
            item.get("url", "").split("?")[0] == CARD_URL
            for item in resources.async_items()
        ):
            await resources.async_create_item({"res_type": "module", "url": CARD_URL})
    return True


PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> bool:
    """Set up Legrand Energy from a config entry."""
    session = async_get_clientsession(hass)
    private_http_session = async_create_clientsession(hass)

    def private_value(key: str) -> str | None:
        """Return a private authentication value."""
        data_value = entry.data.get(key)

        if isinstance(data_value, str) and data_value:
            return data_value

        option_value = entry.options.get(key)

        if isinstance(option_value, str) and option_value:
            return option_value

        return None

    try:
        oauth_session = await async_get_session(
            hass,
            entry,
        )
    except config_entry_oauth2_flow.ImplementationUnavailableError as err:
        raise ConfigEntryNotReady(
            "OAuth2 implementation temporarily unavailable"
        ) from err

    try:
        await oauth_session.async_ensure_token_valid()
    except aiohttp.ClientResponseError as err:
        if 400 <= err.status < 500:
            raise ConfigEntryAuthFailed from err

        raise ConfigEntryNotReady(
            "Unable to validate OAuth2 token, will retry"
        ) from err
    except aiohttp.ClientError as err:
        raise ConfigEntryNotReady(
            "Unable to validate OAuth2 token, will retry"
        ) from err

    private_service = PrivateAuthService(
        session=private_http_session,
    )

    web_token = private_value("web_token")
    private_session: PrivateSession | None = None

    if web_token is not None:
        private_cookies: dict[str, str] = {}

        for config_key, cookie_name in PRIVATE_COOKIE_NAMES.items():
            value = private_value(config_key)

            if value is not None:
                private_cookies[cookie_name] = value

        private_session = PrivateSession(
            web_token=web_token,
            cookies=private_cookies,
        )

    authentication_store = ConfigEntryAuthenticationStore(
        hass=hass,
        entry=entry,
    )

    authentication = AuthenticationManager(
        oauth_session=oauth_session,
        private_service=private_service,
        private_session=private_session,
        store=authentication_store,
    )

    if private_session is None:
        username = entry.data.get("username")
        password = entry.data.get("password")

        if (
            isinstance(username, str)
            and username
            and isinstance(password, str)
            and password
        ):
            private_session = await authentication.login_private(
                username=username,
                password=password,
            )

    api = LegrandEnergyApi(
        session=session,
        authentication=authentication,
    )

    private_api = (
        LegrandPrivateApi(
            session=private_http_session,
            authentication=authentication,
        )
        if private_session is not None
        else None
    )

    coordinator = LegrandEnergyCoordinator(
        hass=hass,
        config_entry=entry,
        api=api,
        private_api=private_api,
    )

    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    coordinator.enable_tic_monitor()

    # Register the physical EcoMeter before platforms create circuit entities.
    # This also works on a fresh install with an empty device registry.
    for main_module_id in get_main_module_ids(coordinator):
        main_module = coordinator.data.modules[main_module_id]
        dr.async_get(hass).async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, main_module_id)},
            manufacturer=MANUFACTURER,
            model="EcoMeter",
            name=main_module.name,
        )

    await hass.config_entries.async_forward_entry_setups(
        entry,
        PLATFORMS,
    )

    async def debug_homestatus(_call: ServiceCall) -> None:
        """Run a sanitized private Home + Control status probe."""
        await coordinator.async_debug_homestatus()

    hass.services.async_register(
        DOMAIN,
        "debug_homestatus",
        debug_homestatus,
    )

    async def debug_tariff_fields(_call: ServiceCall) -> None:
        """Log tariff configuration and midnight boundary checks."""
        await coordinator.async_debug_tariff_fields()
        await coordinator.async_debug_native_price_fields()

    hass.services.async_register(
        DOMAIN,
        "debug_tariff_fields",
        debug_tariff_fields,
    )

    _async_register_history_service(hass, coordinator)

    return True


def _async_register_history_service(
    hass: HomeAssistant, coordinator: LegrandEnergyCoordinator
) -> None:
    """Register the on-demand history diagnostic action."""

    async def debug_history(call: ServiceCall) -> None:
        """Run an explicit bounded historical measurement probe."""
        try:
            data = vol.Schema(
                {vol.Required("start"): cv.datetime, vol.Required("end"): cv.datetime}
            )(dict(call.data))
        except vol.Invalid as err:
            raise ServiceValidationError("Invalid diagnostic dates") from err
        try:
            await coordinator.async_debug_history(
                dt_util.as_utc(data["start"]), dt_util.as_utc(data["end"])
            )
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err

    hass.services.async_register(DOMAIN, "debug_history", debug_history)


async def async_unload_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> bool:
    """Unload a Legrand Energy config entry."""
    return await hass.config_entries.async_unload_platforms(
        entry,
        PLATFORMS,
    )
