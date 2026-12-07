"""Tools de consulta granular ao regulamento interno (Garantia 4)."""

from __future__ import annotations

from typing import Any

from ..regulamento_store import get_regulamento_store


def listar_capitulos_regulamento() -> dict[str, Any]:
    """Lista apenas os números e títulos dos capítulos do regulamento interno (sem artigos)."""
    store = get_regulamento_store()
    return {"capitulos": store.listar_capitulos()}


def consultar_capitulo_regulamento(capitulo: str) -> dict[str, str]:
    """Consulta exclusivamente um único capítulo do regulamento por número (ex: 'IV') ou tema (ex: 'piscina')."""
    store = get_regulamento_store()
    return store.consultar_capitulo(capitulo)
