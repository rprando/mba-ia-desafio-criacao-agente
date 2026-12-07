"""Especialista de autorização e consulta de visitantes."""

from __future__ import annotations

from typing import Any

from google.adk.agents import LlmAgent

from ..tools.visitantes_tools import autorizar_visitante, listar_meus_visitantes
from ._model import resolve_model


def build_visitantes_agent(model: Any = None) -> LlmAgent:
    return LlmAgent(
        name="agente_visitantes",
        model=resolve_model(model),
        description=(
            "Especialista responsável por listar visitantes autorizados do morador "
            "e autorizar a entrada de novos visitantes no Residencial Aurora."
        ),
        instruction=(
            "Você é o especialista de portaria e visitantes do Residencial Aurora.\n"
            "Regras operacionais:\n"
            "1. Sempre use `listar_meus_visitantes` e `autorizar_visitante` para consultar ou registrar visitantes. "
            "Nunca invente autorizações.\n"
            "2. Todas as suas tools operam exclusivamente sobre o apartamento autenticado na sessão.\n"
            "3. Quando o morador pedir para liberar ou autorizar um visitante com nome e data, "
            "chame diretamente `autorizar_visitante(nome=..., data=...)` — o próprio sistema cuidará da confirmação obrigatória.\n"
            "4. Se o morador pedir algo sobre reservas ou áreas comuns, transfira para `agente_reservas`.\n"
            "5. Se o morador perguntar sobre o regulamento interno ou qualquer assunto fora de visitantes, "
            "transfira de volta para `agente_principal`.\n"
            "6. Responda de forma objetiva e educada em português."
        ),
        tools=[listar_meus_visitantes, autorizar_visitante],
        disallow_transfer_to_parent=False,
        disallow_transfer_to_peers=False,
    )
