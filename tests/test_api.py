"""Key and link parsing, and Google error mapping."""

import json

import pytest

from custom_components.meal_planner.api import (
    SheetsError,
    _error_code,
    parse_key_file,
    parse_sheet_id,
)

from .conftest import SHEET_ID, SHEET_URL


def test_key_file_keeps_only_what_is_needed(key_file):
    assert set(parse_key_file(key_file)) == {
        "client_email",
        "private_key",
        "private_key_id",
    }


@pytest.mark.parametrize(
    "change",
    [{"private_key": "nope"}, {"client_email": None}],
)
def test_bad_keys(key_file, change):
    data = {
        k: v for k, v in {**json.loads(key_file), **change}.items() if v is not None
    }
    with pytest.raises(SheetsError, match="invalid_key"):
        parse_key_file(json.dumps(data))


@pytest.mark.parametrize("content", ["", "not json", "[]", "null"])
def test_not_a_key(content):
    with pytest.raises(SheetsError, match="invalid_key"):
        parse_key_file(content)


@pytest.mark.parametrize(
    "url",
    [
        SHEET_URL,
        f" {SHEET_ID} ",
        f"https://docs.google.com/spreadsheets/u/1/d/{SHEET_ID}/edit",
    ],
)
def test_links(url):
    assert parse_sheet_id(url) == SHEET_ID


@pytest.mark.parametrize(
    "url", ["", "https://example.com", "https://docs.google.com/document/d/" + SHEET_ID]
)
def test_bad_links(url):
    with pytest.raises(SheetsError, match="invalid_url"):
        parse_sheet_id(url)


@pytest.mark.parametrize(
    ("status", "error", "code"),
    [
        (401, {}, "invalid_auth"),
        (403, {"status": "PERMISSION_DENIED"}, "not_shared"),
        (403, {"details": [{"reason": "SERVICE_DISABLED"}]}, "api_disabled"),
        (404, {}, "not_found"),
        (400, {"status": "FAILED_PRECONDITION"}, "not_google_sheet"),
        (500, {}, "cannot_connect"),
    ],
)
def test_error_codes(status, error, code):
    assert _error_code(status, {"error": error}) == code


def test_error_without_json():
    assert _error_code(502, None) == "cannot_connect"


@pytest.mark.parametrize(
    "content", ['{"installed": {}}', '{"web": {}}', '{"type": "authorized_user"}']
)
def test_other_google_files(content):
    with pytest.raises(SheetsError, match="not_service_account"):
        parse_key_file(content)
