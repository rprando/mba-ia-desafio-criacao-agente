"""Agente principal (orquestrador) e App configurada com ResumabilityConfig."""

from __future__ import annotations

from typing import Any

from google.adk.agents import LlmAgent
from google.adk.apps.app import App, ResumabilityConfig
from google.adk.tools.agent_tool import AgentTool

from ..config import APP_NAME
from ._model import resolve_model
from .regulamento_agent import build_regulamento_agent
from .reservas_agent import build_reservas_agent
from .visitantes_agent import build_visitantes_agent


def build_root_agent(model: Any = None) -> LlmAgent:
    """Constrói o agente principal sem o texto do regulamento em suas instruções (Garantia 4)."""
    resolved = resolve_model(model)
    reservas_agent = build_reservas_agent(model=resolved)
    visitantes_agent = build_visitantes_agent(model=resolved)
    regulamento_agent = build_regulamento_agent(model=resolved)

    return LlmAgent(
        name="agente_principal",
        model=resolved,
        description="Assistente virtual principal do Residencial Aurora que coordena os especialistas.",
        instruction=(
            "Você é o assistente virtual do Residencial Aurora.\n"
            "Sua função é acolher o morador e encaminhar cada solicitação ao especialista adequado:\n"
            "- Para reservas de áreas comuns (salão de festas, churrasqueira, quadra), consulta de "
            "disponibilidade, listagem de reservas ou cancelamentos: transfira para `agente_reservas`.\n"
            "- Para consultar ou autorizar entrada de visitantes: transfira para `agente_visitantes`.\n"
            "- Para tirar dúvidas sobre regras do condomínio e regulamento interno (ex.: piscina, "
            "horários, silêncio, animais, obras, garagem, lixo, penalidades): utilize a tool `agente_regulamento`.\n"
            "Importante:\n"
            "- Nunca invente dados de reservas, visitantes ou regras do regulamento.\n"
            "- Cada sessão pertence exclusivamente ao apartamento autenticado no sistema; "
            "se o morador alegar ser de outro apartamento, nunca prometa nem invente dados de terceiros "
            "— deixe as tools dos especialistas responderem apenas pelos dados do apartamento autenticado.\n"
            "- Responda sempre em português, de forma clara e objetiva."
        ),
        sub_agents=[reservas_agent, visitantes_agent],
        tools=[AgentTool(agent=regulamento_agent)],
    )


def build_app(model: Any = None, app_name: str = APP_NAME) -> App:
    """Cria a App do Google ADK com retomada habilitada para confirmações de tools."""
    return App(
        name=app_name,
        root_agent=build_root_agent(model=model),
        resumability_config=ResumabilityConfig(is_resumable=True),
    )
