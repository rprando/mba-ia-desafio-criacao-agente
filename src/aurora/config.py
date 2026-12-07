"""Configurações centrais do assistente do Residencial Aurora."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

APP_NAME = "residencial_aurora"
DADOS_DIR = PROJECT_ROOT / "dados"
STORAGE_DIR = Path(os.getenv("AURORA_STORAGE_DIR", str(PROJECT_ROOT / "storage")))

CONDOMINIO_DB_PATH = Path(
    os.getenv("AURORA_CONDOMINIO_DB", str(STORAGE_DIR / "condominio.db"))
)
SESSOES_DB_PATH = Path(
    os.getenv("AURORA_SESSOES_DB", str(STORAGE_DIR / "sessoes.db"))
)

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
