"""Setup, entities and the action, in a real Home Assistant core."""

from contextlib import contextmanager
import json
from pathlib import Path
import re
from unittest.mock import patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.meal_planner.api import API_URL, TOKEN_URL, parse_key_file
from custom_components.meal_planner.const import DOMAIN

from .conftest import ROWS, SHEET_ID, SHEET_URL

FILE_ID = "0123456789abcdef0123456789abcdef"
TABS = {
    "sheets": [
        {"properties": {"sheetId": 0, "title": "Mum's dishes"}},
        {"properties": {"sheetId": 7, "title": "Categories"}},
    ]
}
META = re.compile(re.escape(f"{API_URL}/{SHEET_ID}?") + ".*")
VALUES = re.compile(re.escape(f"{API_URL}/{SHEET_ID}/values/") + ".*")


def google(aioclient_mock, rows=ROWS, status=200, token_status=200):
    aioclient_mock.clear_requests()
    aioclient_mock.post(
        TOKEN_URL, json={"access_token": "t", "expires_in": 3600}, status=token_status
    )
    aioclient_mock.get(META, json=TABS, status=status)
    aioclient_mock.get(VALUES, json={"values": rows}, status=status)


@pytest.fixture
async def entry(hass, aioclient_mock, key_file):
    google(aioclient_mock)
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Meal planner",
        unique_id=f"{SHEET_ID}_0",
        data={
            "spreadsheet_id": SHEET_ID,
            "tab_id": 0,
            "credentials": parse_key_file(key_file),
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def generate(hass, **data):
    return await hass.services.async_call(
        DOMAIN, "generate", data, blocking=True, return_response=True
    )


@pytest.fixture
def upload(tmp_path: Path, key_file):
    path = tmp_path / "key.json"
    path.write_text(key_file)

    @contextmanager
    def fake(hass, file_id):
        yield path

    with patch(
        "custom_components.meal_planner.config_flow.process_uploaded_file", fake
    ):
        yield path


async def start(hass):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )


async def submit(hass, flow, **data):
    return await hass.config_entries.flow.async_configure(flow["flow_id"], data)


async def test_setup_flow(hass, aioclient_mock, upload):
    google(aioclient_mock)
    flow = await start(hass)
    # A bad link first; the key must not be needed again afterwards.
    flow = await submit(hass, flow, sheet_url="https://example.com", key_file=FILE_ID)
    assert flow["errors"] == {"sheet_url": "invalid_url"}
    flow = await submit(hass, flow, sheet_url=SHEET_URL)
    assert flow["step_id"] == "tab"
    flow = await submit(hass, flow, tab_id="0")
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    assert flow["data"]["spreadsheet_id"] == SHEET_ID
    assert set(flow["data"]["credentials"]) == {
        "client_email",
        "private_key",
        "private_key_id",
    }
    # The token request goes to Google, not to the URL named in the key file.
    hosts = {str(call[1].host) for call in aioclient_mock.mock_calls}
    assert hosts == {"oauth2.googleapis.com", "sheets.googleapis.com"}
    # The apostrophe in the tab name is escaped and the name is encoded once.
    assert any(
        "/values/%27Mum%27%27s%20dishes%27" in str(c[1])
        or "'Mum''s dishes'" in c[1].path
        for c in aioclient_mock.mock_calls
    )


async def test_setup_not_shared(hass, aioclient_mock, upload):
    google(aioclient_mock, status=403)
    flow = await submit(hass, await start(hass), sheet_url=SHEET_URL, key_file=FILE_ID)
    assert flow["errors"] == {"sheet_url": "not_shared"}
    assert flow["description_placeholders"]["email"].startswith("robot@")


async def test_setup_wrong_tab(hass, aioclient_mock, upload):
    google(aioclient_mock, rows=[["תוספת"]])
    flow = await submit(hass, await start(hass), sheet_url=SHEET_URL, key_file=FILE_ID)
    flow = await submit(hass, flow, tab_id="7")
    assert flow["errors"] == {"base": "no_header"}


async def test_already_configured(hass, entry, upload):
    flow = await submit(hass, await start(hass), sheet_url=SHEET_URL, key_file=FILE_ID)
    flow = await submit(hass, flow, tab_id="0")
    assert flow["reason"] == "already_configured"


async def test_reconfigure_keeps_key(hass, entry):
    key = entry.data["credentials"]
    flow = await entry.start_reconfigure_flow(hass)
    flow = await submit(hass, flow, sheet_url=SHEET_URL)
    flow = await submit(hass, flow, tab_id="7")
    assert flow["reason"] == "reconfigure_successful"
    assert (entry.data["tab_id"], entry.data["credentials"]) == (7, key)
    await hass.async_block_till_done()


async def test_nothing_is_read_until_asked(hass, entry, aioclient_mock):
    assert aioclient_mock.call_count == 0
    assert hass.states.get("sensor.meal_planner_meal").state == "unknown"


async def test_button_and_sensor(hass, entry):
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": "button.meal_planner_generate_meal"},
        blocking=True,
    )
    state = hass.states.get("sensor.meal_planner_meal")
    assert state.state == " + ".join(d["name"] for d in state.attributes["dishes"])
    assert set(state.attributes["people"]) == {"Alex", "Billie", "Charlie"}
    assert state.attributes["from_cached_sheet"] is False


async def test_overrides_do_not_change_defaults(hass, entry):
    meal = await generate(hass, taste="sweet", protein_for_everyone=False)
    assert meal["meal"] == "Waffles"
    assert hass.states.get("select.meal_planner_sweet_or_savory").state == "savory"
    assert hass.states.get("switch.meal_planner_protein_for_everyone").state == "on"


async def test_defaults_apply_and_survive_reload(hass, entry):
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.meal_planner_sweet_or_savory", "option": "sweet"},
        blocking=True,
    )
    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.meal_planner_protein_for_everyone"},
        blocking=True,
    )
    assert (await generate(hass))["meal"] == "Waffles"
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("select.meal_planner_sweet_or_savory").state == "sweet"
    assert hass.states.get("switch.meal_planner_protein_for_everyone").state == "off"
    assert hass.states.get("sensor.meal_planner_meal").state == "Waffles"


async def test_cached_sheet_when_google_is_down(hass, entry, aioclient_mock):
    google(aioclient_mock, status=500)
    with pytest.raises(HomeAssistantError):
        await generate(hass)
    google(aioclient_mock)
    await generate(hass)
    google(aioclient_mock, status=500)
    assert (await generate(hass))["from_cached_sheet"] is True


async def test_rejected_key_asks_for_a_new_one(hass, entry, aioclient_mock, upload):
    google(aioclient_mock, token_status=400)
    with pytest.raises(HomeAssistantError):
        await generate(hass)
    await hass.async_block_till_done()
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["context"]["source"] == "reauth"
    google(aioclient_mock)
    result = await submit(hass, flow, sheet_url=SHEET_URL, key_file=FILE_ID)
    result = await submit(hass, result, tab_id="0")
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done()


async def test_no_meal_names_the_blocker(hass, entry, aioclient_mock):
    google(aioclient_mock, rows=[r for r in ROWS if r[0] not in ("Stew", "Beans")])
    with pytest.raises(ServiceValidationError) as err:
        await generate(hass)
    assert err.value.translation_placeholders == {"blockers": "protein for everyone"}


async def test_removal_deletes_saved_data(hass, entry, hass_storage):
    await generate(hass)
    key = f"{DOMAIN}.{entry.entry_id}"
    assert key in hass_storage
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert key not in hass_storage


def test_translations_match():
    root = Path(__file__).parents[1] / "custom_components" / DOMAIN
    assert json.loads((root / "strings.json").read_text()) == json.loads(
        (root / "translations" / "en.json").read_text()
    )
