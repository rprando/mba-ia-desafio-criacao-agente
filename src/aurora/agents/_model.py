"""Fábrica de modelo Gemini com retry automático para 429/5xx do Google AI Studio."""

from __future__ import annotations

from typing import Any

from google.adk.models.google_llm import Gemini
from google.genai import types

from ..config import GEMINI_MODEL


def resolve_model(model: Any = None) -> Any:
    """Retorna o modelo informado ou um `Gemini` configurado com backoff para rate limit (429)."""
    if model is not None:
        return model
    return Gemini(
        model=GEMINI_MODEL,
        retry_options=types.HttpRetryOptions(
            attempts=6,
            initial_delay=8.0,
            exp_base=2.0,
            max_delay=65.0,
            http_status_codes=[429, 500, 503, 504],
        ),
    )
