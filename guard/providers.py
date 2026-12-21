"""Bind hosted credentials to one job. Never place them on a Change or in SQLite."""

import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

PROVIDERS = {
    "groq": (
        "Groq",
        "https://api.groq.com/openai/v1/chat/completions",
        "llama-3.3-70b-versatile",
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
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,149}", model):
        raise ValueError("Enter a valid model ID from your provider.")
    if not re.fullmatch(r"[!-~]{8,2048}", key) or key == model:
        raise ValueError("Enter the API key in the password field.")
    return Connection(provider, PROVIDERS[provider][1], model, key)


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
