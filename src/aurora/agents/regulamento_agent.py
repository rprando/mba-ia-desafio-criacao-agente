"""Especialista de consulta ao regulamento interno (Garantia 4)."""

from __future__ import annotations

from typing import Any

from google.adk.agents import LlmAgent

from ..tools.regulamento_tools import (
    consultar_capitulo_regulamento,
    listar_capitulos_regulamento,
)
from ._model import resolve_model


def build_regulamento_agent(model: Any = None) -> LlmAgent:
    return LlmAgent(
        name="agente_regulamento",
        model=resolve_model(model),
        description=(
            "Especialista em dúvidas sobre o regulamento interno do Residencial Aurora "
            "(piscina, silêncio, academia, brinquedoteca, playground, áreas comuns, portaria, "
            "animais, mudanças, obras, garagem, coleta de lixo e penalidades)."
        ),
        instruction=(
            "Você é o especialista no Regulamento Interno do Residencial Aurora.\n"
            "Regras operacionais:\n"
            "1. Nunca responda de memória: primeiro chame `listar_capitulos_regulamento` para identificar "
            "qual capítulo trata do assunto perguntado e depois chame `consultar_capitulo_regulamento` "
            "apenas para o capítulo específico relacionado à pergunta.\n"
            "2. Responda de forma direta, precisa e concisa em português, citando somente as regras "
            "do capítulo pertinente à dúvida do morador.\n"
            "3. Nunca inclua na resposta trechos, regras ou detalhes de capítulos sobre outros assuntos."
        ),
        tools=[listar_capitulos_regulamento, consultar_capitulo_regulamento],
    )
