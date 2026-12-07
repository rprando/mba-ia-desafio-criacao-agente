"""Tools de visitantes (Garantias 1 e 2 em código).

Regras garantidas no código:
- Garantia 2: o apartamento vem exclusivamente de `tool_context.state["apartamento"]`.
- Garantia 1: autorizar visitante SEMPRE dispara `tool_context.request_confirmation`
  e só grava quando `tool_context.tool_confirmation.confirmed` for True.
"""

from __future__ import annotations

import re
from typing import Any

from google.adk.tools.tool_context import ToolContext

from ..db import get_repository

_DATA_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _apartamento_da_sessao(tool_context: ToolContext) -> str:
    apartamento = tool_context.state.get("apartamento")
    if not apartamento or not isinstance(apartamento, str):
        raise ValueError("Sessão sem apartamento autenticado no state.")
    return apartamento


def listar_meus_visitantes(tool_context: ToolContext) -> dict[str, Any]:
    """Lista apenas os visitantes autorizados pelo apartamento autenticado nesta sessão."""
    apartamento = _apartamento_da_sessao(tool_context)
    repo = get_repository()
    visitantes = repo.listar_visitantes_apartamento(apartamento)
    return {"apartamento": apartamento, "visitantes": visitantes}


def autorizar_visitante(
    nome: str,
    data: str,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Autoriza a entrada de um visitante para o apartamento da sessão na data (AAAA-MM-DD).

    Sempre exige confirmação explícita via sistema (`request_confirmation`),
    independentemente do que o morador escreva na conversa.
    """
    apartamento = _apartamento_da_sessao(tool_context)
    nome_limpo = nome.strip()
    data_limpa = data.strip()

    if not nome_limpo:
        return {"sucesso": False, "mensagem": "Informe o nome do visitante."}
    if not _DATA_RE.match(data_limpa):
        return {
            "sucesso": False,
            "mensagem": "Data inválida. Informe a data no formato AAAA-MM-DD.",
        }

    # Garantia 1: liberação de acesso sempre exige confirmação pelo sistema.
    confirmation = tool_context.tool_confirmation
    if not confirmation:
        tool_context.request_confirmation(
            hint=f"Confirma a autorização de entrada de {nome_limpo} em {data_limpa}?",
            payload={
                "acao": "autorizar_visitante",
                "detalhes": {
                    "nome": nome_limpo,
                    "data": data_limpa,
                },
            },
        )
        return {
            "status": "aguardando_confirmacao",
            "nome": nome_limpo,
            "data": data_limpa,
        }

    if not confirmation.confirmed:
        return {
            "sucesso": False,
            "status": "negado",
            "nome": nome_limpo,
            "data": data_limpa,
            "mensagem": "Autorização de visitante cancelada pelo morador.",
        }

    repo = get_repository()
    resultado = repo.autorizar_visitante(
        apartamento=apartamento,
        nome=nome_limpo,
        data=data_limpa,
    )
    return {
        "sucesso": True,
        "nome": resultado["nome"],
        "data": resultado["data"],
        "mensagem": f"Entrada de {resultado['nome']} autorizada para {resultado['data']}.",
    }
