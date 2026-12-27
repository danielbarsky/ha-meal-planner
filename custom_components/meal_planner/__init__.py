"""The Meal Planner integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType
import voluptuous as vol

from .const import ATTR_CONFIG_ENTRY_ID, DOMAIN, SERVICE_GENERATE
from .engine import DIFFICULTIES, TASTES, TIMES
from .planner import MealPlanner, MealPlannerConfigEntry, get_store

PLATFORMS = [Platform.BUTTON, Platform.SELECT, Platform.SENSOR, Platform.SWITCH]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

GENERATE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Optional("taste"): vol.In(TASTES),
        vol.Optional("protein_for_everyone"): cv.boolean,
        vol.Optional("vegetable_for_everyone"): cv.boolean,
        vol.Optional("max_time"): vol.In(TIMES),
        vol.Optional("max_difficulty"): vol.In(DIFFICULTIES),
    }
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the generate action."""

    async def async_generate(call: ServiceCall) -> ServiceResponse:
        overrides = dict(call.data)
        entry_id = overrides.pop(ATTR_CONFIG_ENTRY_ID, None)
        entries: list[MealPlannerConfigEntry] = [
            entry
            for entry in hass.config_entries.async_entries(DOMAIN)
            if entry.state is ConfigEntryState.LOADED
            and entry_id in (None, entry.entry_id)
        ]
        if len(entries) != 1:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="choose_entry" if entries else "not_loaded",
            )
        meal = await entries[0].runtime_data.async_generate(overrides)
        return meal if call.return_response else None

    hass.services.async_register(
        DOMAIN,
        SERVICE_GENERATE,
        async_generate,
        schema=GENERATE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: MealPlannerConfigEntry) -> bool:
    """Set up from a config entry. The sheet is only read on request."""
    planner = MealPlanner(hass, entry)
    await planner.async_load()
    entry.runtime_data = planner
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: MealPlannerConfigEntry
) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(
    hass: HomeAssistant, entry: MealPlannerConfigEntry
) -> None:
    """Delete the saved dish list and history with the entry."""
    await get_store(hass, entry.entry_id).async_remove()
