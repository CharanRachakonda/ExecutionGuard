"""Bind hosted credentials to one job. Never place them on a Change or in SQLite."""

import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

import httpx

GROQ_DEFAULT = "openai/gpt-oss-120b"
GROQ_GPT_OSS = (GROQ_DEFAULT, "openai/gpt-oss-20b")
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,149}")

PROVIDERS = {
    "groq": (
        "Groq",
        "https://api.groq.com/openai/v1/chat/completions",
        GROQ_DEFAULT,
        "https://console.groq.com/keys",
    ),
    "gemini": (
        "Google Gemini",
        "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        "gemini-2.5-flash-lite",
        "https://aistudio.google.com/apikey",
    ),
    "openai": (
        "OpenAI",
        "https://api.openai.com/v1/chat/completions",
        "gpt-4.1-mini",
        "https://platform.openai.com/api-keys",
    ),
}


@dataclass(frozen=True)
class Connection:
    provider: str
    endpoint: str
    model: str
    key: str = field(repr=False)
    structured: bool = False

    def role_model(self, role):
        if self.provider == "server":
            return os.getenv("EG_" + role.upper() + "_MODEL") or self.model
        return self.model


def browser_connection(headers):
    provider = headers.get("x-eg-provider", "")
    model = headers.get("x-eg-model", "")
    key = headers.get("x-eg-key", "").strip()
    if not (provider or key or model):
        return None
    if provider not in PROVIDERS:
        raise ValueError("Select a supported provider.")
    if not MODEL_ID.fullmatch(model):
        raise ValueError("Enter a valid model ID from your provider.")
    if not re.fullmatch(r"[!-~]{8,2048}", key) or key == model:
        raise ValueError("Enter the API key in the password field.")
    return Connection(
        provider,
        PROVIDERS[provider][1],
        model,
        key,
        structured=provider == "groq" and model in GROQ_GPT_OSS,
    )


def groq_models(connection):
    """Read model IDs on demand. A catalog entry still needs a chat connection test."""
    if not connection or connection.provider != "groq":
        raise ValueError("Select Groq and enter a key to list models.")
    try:
        response = httpx.get(
            "https://api.groq.com/openai/v1/models",
            headers={"Authorization": "Bearer " + connection.key},
            timeout=12,
            follow_redirects=False,
        )
        response.raise_for_status()
        rows = response.json()["data"]
        if not isinstance(rows, list):
            raise ValueError
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        message = {
            401: "Groq rejected the API key.",
            403: "Check your Groq project permissions.",
            429: "Groq rate limit reached. Try again later.",
        }.get(status, "Enter a model ID manually or try again later.")
        raise ValueError(f"Groq model list · HTTP {status}. {message}") from None
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise ValueError("Could not read the Groq model list. Enter a model ID manually.") from None
    ids = {
        row["id"]
        for row in rows
        if isinstance(row, dict)
        and row.get("active", True) is True
        and isinstance(row.get("id"), str)
        and MODEL_ID.fullmatch(row["id"])
        and row["id"] != connection.key
        and not row["id"].lower().startswith(("whisper-", "canopylabs/", "playai-"))
    }
    if not ids:
        raise ValueError("No chat models were listed. Check your Groq project permissions.")
    return [m for m in GROQ_GPT_OSS if m in ids] + sorted(ids.difference(GROQ_GPT_OSS))


_active: ContextVar[Connection | None] = ContextVar("active_provider", default=None)


@contextmanager
def bind(connection):
    token = _active.set(connection)
    try:
        yield
    finally:
        _active.reset(token)


def current():
    connection = _active.get()
    if connection:
        return connection
    return Connection(
        "server",
        os.getenv("EG_MODEL_URL", ""),
        os.getenv("EG_MODEL", ""),
        os.getenv("EG_MODEL_KEY", ""),
        os.getenv("EG_FORMAT") == "schema",
    )


def options():
    return [{"id": k, "label": v[0], "model": v[2], "keys": v[3]} for k, v in PROVIDERS.items()]
