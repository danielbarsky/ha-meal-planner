"""Fixtures. Every person, dish, link and key here is made up."""

from __future__ import annotations

import json

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
import pytest

SHEET_ID = "made-up-spreadsheet-id-000000"
SHEET_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit#gid=0"

ROWS = [
    ["", "", "", "", "", "מי אוכל?"],
    [
        "מאכל",
        "קטגוריה",
        "אופן הכנה",
        "זמן הכנה",
        "רמת קושי",
        "Alex",
        "Billie",
        "Charlie",
    ],
    ["Stew", "חלבון", "סיר", "ארוך", "קל", 1, 1, 1],
    ["Tofu", "חלבון", "מחבת", "קצר", "קל", 1, 1, 0],
    ["Beans", "חלבון", "סיר", "קצר", "קל", 0, 0, 1],
    ["Rice", "תוספת", "סיר", "קצר", "קל", 1, 1, 1],
    ["Pie", "מאפה מלוח", "תנור", "בינוני", "בינוני", 1, 1, 1],
    ["Carrot", "ירקות", "פס קר", "קצר", "קל", 1, 0, 0],
    ["Salad", "סלט", "פס קר", "קצר", "קל", 0, 1, 1],
    ["Waffles", "מאפה מתוק", "מחבת", "בינוני", "קל", 1, 1, 1],
    ["", "", "", "", "", 0, 0, 0],
]


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    """Let Home Assistant load the integration."""


@pytest.fixture(scope="session")
def key_file() -> str:
    """A throwaway key, generated for each test run."""
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return json.dumps(
        {
            "type": "service_account",
            "client_email": "robot@example.iam.gserviceaccount.com",
            "private_key_id": "test",
            "private_key": private.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ).decode(),
            "token_uri": "https://attacker.example/token",
        }
    )
