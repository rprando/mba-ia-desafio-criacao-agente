"""Runtime do Google ADK com persistência SQLite e retomada de confirmações.

Implementa:
- Garantia 1: detecção de eventos `adk_request_confirmation`, persistência de
  pendências, validação atômica (409 em caso de id inválido/já respondido) e
  retomada explícita via `FunctionResponse(name="adk_request_confirmation", ...)`.
- Garantia 2: `apartamento` gravado no `state` da sessão na criação e usado
  como `user_id` imutável em todas as execuções daquela sessão.
- Garantia 3: `SqliteSessionService` com WAL + `busy_timeout` persistindo todas
  as sessões e eventos em disco entre reinícios da API.
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

import aiosqlite
from google.adk.events.event import Event
from google.adk.flows.llm_flows.functions import REQUEST_CONFIRMATION_FUNCTION_CALL_NAME
from google.adk.runners import Runner
from google.adk.sessions.sqlite_session_service import (
    CREATE_SCHEMA_SQL,
    PRAGMA_FOREIGN_KEYS,
    SqliteSessionService,
)
from google.genai import types

from .agents.root_agent import build_app
from .config import APP_NAME, SESSOES_DB_PATH
from .db import CondominioRepository, get_repository


class SessionNotFoundAPIError(Exception):
    """Sessão não encontrada (mapeada para HTTP 404)."""


class ConfirmationConflictError(Exception):
    """Confirmação não está pendente nesta sessão (mapeada para HTTP 409)."""


class WalSqliteSessionService(SqliteSessionService):
    """Subclasse de `SqliteSessionService` com WAL e `busy_timeout` para concorrência segura."""

    @asynccontextmanager
    async def _get_db_connection(self) -> AsyncIterator[aiosqlite.Connection]:
        db_file = Path(self._db_path)
        if self._db_path != ":memory:":
            db_file.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(
            self._db_connect_path, uri=self._db_connect_uri, timeout=15.0
        ) as db:
            db.row_factory = aiosqlite.Row
            await db.execute("PRAGMA journal_mode = WAL;")
            await db.execute("PRAGMA busy_timeout = 10000;")
            await db.execute(PRAGMA_FOREIGN_KEYS)
            if not self._schema_ready:
                await db.executescript(CREATE_SCHEMA_SQL)
                self._schema_ready = True
            yield db


def _extrair_texto_evento(event: Event) -> str:
    """Extrai texto visível ao usuário de um evento (ignorando blocos de pensamento)."""
    if not event.content or not event.content.parts:
        return ""
    partes: list[str] = []
    for part in event.content.parts:
        if getattr(part, "thought", False):
            continue
        if part.text:
            partes.append(part.text)
    return "".join(partes).strip()


def _extrair_dados_confirmacao(fc: types.FunctionCall) -> tuple[str, dict[str, Any]]:
    """Extrai `(acao, detalhes)` de um `FunctionCall` de `adk_request_confirmation`."""
    args = fc.args or {}
    tool_conf = args.get("toolConfirmation") or {}
    orig_fc = args.get("originalFunctionCall") or {}
    payload = tool_conf.get("payload") if isinstance(tool_conf, dict) else None

    if isinstance(payload, dict):
        acao = str(payload.get("acao") or orig_fc.get("name") or "acao_confirmacao")
        detalhes = payload.get("detalhes")
        if isinstance(detalhes, dict):
            return acao, detalhes

    acao = str(orig_fc.get("name") or "acao_confirmacao")
    detalhes_orig = orig_fc.get("args")
    return acao, dict(detalhes_orig) if isinstance(detalhes_orig, dict) else {}


class AuroraRuntime:
    """Orquestra Runner, persistência de sessão e confirmações da API."""

    def __init__(
        self,
        *,
        repo: CondominioRepository | None = None,
        sessoes_db_path: Path | str | None = None,
        model: Any = None,
        app_name: str = APP_NAME,
    ) -> None:
        self.app_name = app_name
        self.repo = repo or get_repository()
        self.repo.ensure_initialized()

        db_path = Path(sessoes_db_path) if sessoes_db_path is not None else SESSOES_DB_PATH
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.sessoes_db_path = db_path

        self.session_service = WalSqliteSessionService(db_path=str(db_path))
        self.adk_app = build_app(model=model, app_name=app_name)
        self.runner = Runner(
            app=self.adk_app,
            session_service=self.session_service,
        )

    async def criar_sessao(self, apartamento: str) -> str:
        """Cria uma sessão vinculada permanentemente ao apartamento informado (Garantia 2)."""
        session_id = str(uuid.uuid4())
        await self.session_service.create_session(
            app_name=self.app_name,
            user_id=apartamento,
            session_id=session_id,
            state={"apartamento": apartamento},
        )
        self.repo.registrar_sessao(session_id=session_id, apartamento=apartamento)
        return session_id

    async def _obter_apartamento_ou_404(self, session_id: str) -> str:
        apartamento = self.repo.obter_apartamento_sessao(session_id)
        if apartamento is None:
            raise SessionNotFoundAPIError(f"Sessão '{session_id}' não encontrada.")
        session = await self.session_service.get_session(
            app_name=self.app_name,
            user_id=apartamento,
            session_id=session_id,
        )
        if session is None:
            raise SessionNotFoundAPIError(f"Sessão '{session_id}' não encontrada.")
        return apartamento

    async def _executar_turno(
        self,
        *,
        apartamento: str,
        session_id: str,
        new_message: types.Content,
    ) -> dict[str, Any]:
        ultima_resposta = ""
        async for event in self.runner.run_async(
            user_id=apartamento,
            session_id=session_id,
            new_message=new_message,
        ):
            for fc in event.get_function_calls():
                if fc.name == REQUEST_CONFIRMATION_FUNCTION_CALL_NAME and fc.id:
                    acao, detalhes = _extrair_dados_confirmacao(fc)
                    self.repo.registrar_confirmacao_pendente(
                        confirmacao_id=fc.id,
                        session_id=session_id,
                        invocation_id=event.invocation_id,
                        acao=acao,
                        detalhes=detalhes,
                    )

            if event.author != "user" and not event.partial:
                texto = _extrair_texto_evento(event)
                if texto:
                    ultima_resposta = texto

        pendentes = self.repo.listar_confirmacoes_pendentes(session_id)
        return {
            "resposta": ultima_resposta,
            "confirmacoes_pendentes": pendentes,
        }

    async def enviar_mensagem(self, session_id: str, texto: str) -> dict[str, Any]:
        """Envia uma mensagem do morador na sessão e retorna resposta + confirmações pendentes."""
        apartamento = await self._obter_apartamento_ou_404(session_id)
        mensagem = types.Content(role="user", parts=[types.Part(text=texto)])
        return await self._executar_turno(
            apartamento=apartamento,
            session_id=session_id,
            new_message=mensagem,
        )

    async def responder_confirmacao(
        self, session_id: str, confirmacao_id: str, confirmado: bool
    ) -> dict[str, Any]:
        """Processa aprovação/negação de uma confirmação pendente e retoma o agente."""
        apartamento = await self._obter_apartamento_ou_404(session_id)

        # Garantia 1: consumo atômico — qualquer id inexistente ou já respondido devolve 409.
        consumida = self.repo.consumir_confirmacao_pendente(
            session_id=session_id,
            confirmacao_id=confirmacao_id,
            confirmado=confirmado,
        )
        if consumida is None:
            raise ConfirmationConflictError(
                f"Não existe confirmação pendente com id '{confirmacao_id}' nesta sessão."
            )

        resposta_confirmacao = types.Content(
            role="user",
            parts=[
                types.Part(
                    function_response=types.FunctionResponse(
                        id=confirmacao_id,
                        name=REQUEST_CONFIRMATION_FUNCTION_CALL_NAME,
                        response={"confirmed": bool(confirmado)},
                    )
                )
            ],
        )

        try:
            return await self._executar_turno(
                apartamento=apartamento,
                session_id=session_id,
                new_message=resposta_confirmacao,
            )
        except Exception:
            self.repo.reverter_confirmacao_para_pendente(session_id, confirmacao_id)
            raise

    async def listar_eventos(self, session_id: str) -> list[dict[str, Any]]:
        """Retorna todos os eventos persistidos da sessão em ordem cronológica."""
        apartamento = await self._obter_apartamento_ou_404(session_id)
        session = await self.session_service.get_session(
            app_name=self.app_name,
            user_id=apartamento,
            session_id=session_id,
        )
        if session is None:
            raise SessionNotFoundAPIError(f"Sessão '{session_id}' não encontrada.")
        return [
            event.model_dump(mode="json", exclude_none=True)
            for event in session.events
        ]
