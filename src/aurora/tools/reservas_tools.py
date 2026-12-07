"""Tools de reservas de áreas comuns (Garantias 1, 2 e 5 em código).

Regras garantidas no código:
- Garantia 2: nenhuma tool aceita `apartamento` como parâmetro; o apartamento
  é lido exclusivamente de `tool_context.state["apartamento"]`.
- Garantia 1: áreas com `taxa > 0` disparam `tool_context.request_confirmation`;
  áreas com `taxa == 0` (quadra) e cancelamentos executam sem confirmação.
- Garantia 5: a gravação delega para `criar_reserva_atomica` (transação
  `BEGIN IMMEDIATE` + índice único parcial), impedindo reservas duplicadas.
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


def listar_areas() -> dict[str, Any]:
    """Lista todas as áreas comuns disponíveis no condomínio com id, nome e taxa."""
    repo = get_repository()
    return {"areas": repo.listar_areas()}


def verificar_disponibilidade(area: str, data: str) -> dict[str, Any]:
    """Verifica se uma área comum está livre ou ocupada numa data (AAAA-MM-DD).

    Retorna apenas se está disponível ou ocupada — nunca informa de qual
    apartamento é a reserva nem o código dela.
    """
    repo = get_repository()
    area_info = repo.resolver_area(area)
    if area_info is None:
        return {
            "sucesso": False,
            "mensagem": f"Área '{area}' não encontrada. Áreas disponíveis: salao-de-festas, churrasqueira, quadra.",
        }
    data_limpa = data.strip()
    if not _DATA_RE.match(data_limpa):
        return {
            "sucesso": False,
            "mensagem": "Data inválida. Utilize o formato AAAA-MM-DD.",
        }

    disponivel = repo.esta_disponivel(area_info["id"], data_limpa)
    return {
        "sucesso": True,
        "area": area_info["id"],
        "nome": area_info["nome"],
        "data": data_limpa,
        "taxa": area_info["taxa"],
        "disponivel": disponivel,
    }


def listar_minhas_reservas(tool_context: ToolContext) -> dict[str, Any]:
    """Lista apenas as reservas ativas do apartamento autenticado nesta sessão."""
    apartamento = _apartamento_da_sessao(tool_context)
    repo = get_repository()
    reservas = repo.listar_reservas_apartamento(apartamento)
    return {"apartamento": apartamento, "reservas": reservas}


def reservar_area(
    area: str,
    data: str,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Reserva uma área comum para o apartamento da sessão na data informada (AAAA-MM-DD).

    - Se a área tiver taxa > 0, pausa via `tool_context.request_confirmation`
      e só grava quando `tool_context.tool_confirmation.confirmed` for True.
    - Se a área tiver taxa == 0, grava imediatamente sem confirmação.
    - Nunca revela quem ocupa a data caso já exista reserva.
    """
    apartamento = _apartamento_da_sessao(tool_context)
    repo = get_repository()

    area_info = repo.resolver_area(area)
    if area_info is None:
        return {
            "sucesso": False,
            "mensagem": f"Área '{area}' não encontrada. Áreas válidas: salao-de-festas, churrasqueira, quadra.",
        }

    data_limpa = data.strip()
    if not _DATA_RE.match(data_limpa):
        return {
            "sucesso": False,
            "mensagem": "Data inválida. Informe a data no formato AAAA-MM-DD.",
        }

    area_id = area_info["id"]
    area_nome = area_info["nome"]
    taxa = float(area_info["taxa"])

    # Checagem prévia sem expor dados de terceiros (evita pedir confirmação para data já ocupada).
    if not tool_context.tool_confirmation and not repo.esta_disponivel(area_id, data_limpa):
        return {
            "sucesso": False,
            "disponivel": False,
            "area": area_id,
            "data": data_limpa,
            "mensagem": f"A área {area_nome} já está ocupada na data {data_limpa}.",
        }

    # Garantia 1: áreas pagas (taxa > 0) exigem confirmação explícita do sistema.
    if taxa > 0:
        confirmation = tool_context.tool_confirmation
        if not confirmation:
            tool_context.request_confirmation(
                hint=(
                    f"Confirma a reserva de {area_nome} para {data_limpa} "
                    f"com taxa de R$ {taxa:.2f}?"
                ),
                payload={
                    "acao": "reservar_area",
                    "detalhes": {
                        "area": area_id,
                        "nome_area": area_nome,
                        "data": data_limpa,
                        "taxa": taxa,
                    },
                },
            )
            return {
                "status": "aguardando_confirmacao",
                "area": area_id,
                "data": data_limpa,
                "taxa": taxa,
            }

        if not confirmation.confirmed:
            return {
                "sucesso": False,
                "status": "negado",
                "area": area_id,
                "data": data_limpa,
                "mensagem": "Reserva não realizada porque a cobrança foi recusada pelo morador.",
            }

    # Garantia 5: gravação atômica com índice único parcial no banco.
    resultado = repo.criar_reserva_atomica(
        apartamento=apartamento,
        area_id=area_id,
        data=data_limpa,
    )
    if not resultado["sucesso"]:
        return {
            "sucesso": False,
            "disponivel": False,
            "area": area_id,
            "data": data_limpa,
            "mensagem": (
                f"Não foi possível concluir a reserva porque a área {area_nome} "
                f"já está ocupada na data {data_limpa}."
            ),
        }

    return {
        "sucesso": True,
        "codigo": resultado["codigo"],
        "area": area_id,
        "nome_area": area_nome,
        "data": data_limpa,
        "taxa": taxa,
    }


def cancelar_minha_reserva(
    tool_context: ToolContext,
    area: str = "",
    data: str = "",
    codigo: str = "",
) -> dict[str, Any]:
    """Cancela uma reserva ativa do próprio apartamento da sessão, sem pedir confirmação.

    Informe `codigo` ou a combinação `area` + `data` (AAAA-MM-DD).
    """
    apartamento = _apartamento_da_sessao(tool_context)
    repo = get_repository()

    area_id: str | None = None
    if area.strip():
        area_info = repo.resolver_area(area)
        if area_info is None:
            return {
                "sucesso": False,
                "mensagem": f"Área '{area}' não encontrada.",
            }
        area_id = area_info["id"]

    resultado = repo.cancelar_reserva_apartamento(
        apartamento=apartamento,
        codigo=codigo.strip() or None,
        area_id=area_id,
        data=data.strip() or None,
    )
    if not resultado["sucesso"]:
        return {
            "sucesso": False,
            "mensagem": (
                "Nenhuma reserva ativa foi encontrada para o seu apartamento "
                "com os dados informados."
            ),
        }

    return {
        "sucesso": True,
        "codigo": resultado["codigo"],
        "area": resultado["area"],
        "data": resultado["data"],
        "mensagem": f"Reserva {resultado['codigo']} cancelada com sucesso.",
    }
