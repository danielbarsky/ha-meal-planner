"""The key upload, through Home Assistant's real upload and flow endpoints."""

import aiohttp
from homeassistant.setup import async_setup_component
import pytest

from custom_components.meal_planner.const import DOMAIN

from .conftest import SHEET_URL
from .test_integration import google

FLOW_URL = "/api/config/config_entries/flow"


@pytest.fixture
async def client(hass, hass_client):
    assert await async_setup_component(hass, "file_upload", {})
    assert await async_setup_component(hass, "config", {})
    return await hass_client()


async def upload(client, content):
    form = aiohttp.FormData()
    form.add_field(
        "file", content, filename="key.json", content_type="application/json"
    )
    response = await client.post("/api/file_upload", data=form)
    assert response.status == 200
    return (await response.json())["file_id"]


async def start(client):
    response = await client.post(FLOW_URL, json={"handler": DOMAIN})
    return (await response.json())["flow_id"]


async def submit(client, flow_id, file_id):
    response = await client.post(
        f"{FLOW_URL}/{flow_id}", json={"sheet_url": SHEET_URL, "key_file": file_id}
    )
    assert response.status == 200, await response.text()
    return await response.json()


async def test_upload(client, aioclient_mock, key_file):
    google(aioclient_mock)
    result = await submit(client, await start(client), await upload(client, key_file))
    assert result["step_id"] == "tab"


async def test_retry_sends_the_same_file_again(client, aioclient_mock, key_file):
    """The form keeps the file ID after an error, though the file is gone."""
    google(aioclient_mock, status=403)
    flow_id, file_id = await start(client), await upload(client, key_file)
    for _ in range(2):
        result = await submit(client, flow_id, file_id)
        assert result["errors"] == {"sheet_url": "not_shared"}
    google(aioclient_mock)
    assert (await submit(client, flow_id, file_id))["step_id"] == "tab"


async def test_wrong_file_then_right_file(client, aioclient_mock, key_file):
    google(aioclient_mock)
    flow_id = await start(client)
    wrong = await upload(client, '{"installed": {}}')
    for _ in range(2):
        result = await submit(client, flow_id, wrong)
        assert result["errors"] == {"key_file": "not_service_account"}
    result = await submit(client, flow_id, await upload(client, key_file))
    assert result["step_id"] == "tab"


async def test_upload_lost_before_submit(client, aioclient_mock):
    result = await submit(client, await start(client), "0" * 32)
    assert result["errors"] == {"key_file": "upload_expired"}


async def test_byte_order_mark(client, aioclient_mock, key_file):
    google(aioclient_mock)
    file_id = await upload(client, "\ufeff" + key_file)
    assert (await submit(client, await start(client), file_id))["step_id"] == "tab"
