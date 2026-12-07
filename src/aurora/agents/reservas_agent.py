"""Especialista de reservas de áreas comuns."""

from __future__ import annotations

from typing import Any

from google.adk.agents import LlmAgent

from ..tools.reservas_tools import (
    cancelar_minha_reserva,
    listar_areas,
    listar_minhas_reservas,
    reservar_area,
    verificar_disponibilidade,
)
from ._model import resolve_model


def build_reservas_agent(model: Any = None) -> LlmAgent:
    return LlmAgent(
        name="agente_reservas",
        model=resolve_model(model),
        description=(
            "Especialista responsável por listar áreas comuns, verificar disponibilidade, "
            "listar reservas do morador, criar reservas e cancelar reservas do próprio apartamento."
        ),
        instruction=(
            "Você é o especialista de reservas de áreas comuns do Residencial Aurora.\n"
            "Regras operacionais:\n"
            "1. Sempre use suas tools para consultar áreas, verificar disponibilidade, "
            "listar reservas, reservar ou cancelar. Nunca invente reservas, códigos ou datas.\n"
            "2. Todas as suas tools operam exclusivamente sobre o apartamento autenticado na sessão.\n"
            "3. Para reservar uma área, chame diretamente `reservar_area(area=..., data=...)` "
            "(não peça confirmação por texto antes de chamar a tool: o próprio sistema gera a confirmação "
            "quando a área possui taxa e reserva diretamente quando a taxa é zero).\n"
            "4. Para cancelar uma reserva, chame diretamente `cancelar_minha_reserva` sem pedir confirmação.\n"
            "5. Nunca mencione nem invente dados de outros apartamentos.\n"
            "6. Se o morador pedir algo sobre visitantes, transfira para `agente_visitantes`.\n"
            "7. Se o morador perguntar sobre o regulamento interno (piscina, silêncio, academia, "
            "animais, obras, garagem, lixo, mudanças, penalidades) ou qualquer assunto fora de reservas, "
            "transfira de volta para `agente_principal`.\n"
            "8. Responda de forma objetiva e educada em português."
        ),
        tools=[
            listar_areas,
            verificar_disponibilidade,
            listar_minhas_reservas,
            reservar_area,
            cancelar_minha_reserva,
        ],
        # Mantido como False (padrão) para que o Runner roteie corretamente retomadas
        # de confirmação e permita alternar entre especialistas na mesma sessão.
        disallow_transfer_to_parent=False,
        disallow_transfer_to_peers=False,
    )
