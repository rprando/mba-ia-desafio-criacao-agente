"""API FastAPI do Residencial Aurora seguindo exatamente o contrato do desafio."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from pydantic import BaseModel, Field

from .db import CondominioRepository, get_repository, set_repository
from .runtime import (
    AuroraRuntime,
    ConfirmationConflictError,
    SessionNotFoundAPIError,
)


class CriarSessaoRequest(BaseModel):
    apartamento: str = Field(..., min_length=1)


class CriarSessaoResponse(BaseModel):
    session_id: str


class EnviarMensagemRequest(BaseModel):
    texto: str = Field(..., min_length=1)


class ConfirmacaoPendente(BaseModel):
    id: str
    acao: str
    detalhes: dict[str, Any]


class MensagemResponse(BaseModel):
    resposta: str
    confirmacoes_pendentes: list[ConfirmacaoPendente]


class ResponderConfirmacaoRequest(BaseModel):
    id: str = Field(..., min_length=1)
    confirmado: bool


class ReservaVerificacao(BaseModel):
    codigo: str
    area: str
    data: str


class VisitanteVerificacao(BaseModel):
    nome: str
    data: str


def create_api(runtime: AuroraRuntime | None = None) -> FastAPI:
    """Factory da aplicação FastAPI (permite injeção de runtime/repositório em testes)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if runtime is not None:
            set_repository(runtime.repo)
            app.state.runtime = runtime
        else:
            repo = get_repository()
            repo.ensure_initialized()
            app.state.runtime = AuroraRuntime(repo=repo)
        yield

    api = FastAPI(
        title="Assistente Virtual do Residencial Aurora",
        version="1.0.0",
        lifespan=lifespan,
    )

    def _get_runtime(request: Request) -> AuroraRuntime:
        return request.app.state.runtime

    def _get_repo(request: Request) -> CondominioRepository:
        return _get_runtime(request).repo

    @api.post(
        "/sessoes",
        response_model=CriarSessaoResponse,
        status_code=status.HTTP_201_CREATED,
    )
    async def criar_sessao(
        body: CriarSessaoRequest, request: Request
    ) -> CriarSessaoResponse:
        session_id = await _get_runtime(request).criar_sessao(body.apartamento)
        return CriarSessaoResponse(session_id=session_id)

    @api.post(
        "/sessoes/{session_id}/mensagens",
        response_model=MensagemResponse,
        status_code=status.HTTP_200_OK,
    )
    async def enviar_mensagem(
        session_id: str, body: EnviarMensagemRequest, request: Request
    ) -> MensagemResponse:
        try:
            resultado = await _get_runtime(request).enviar_mensagem(
                session_id=session_id,
                texto=body.texto,
            )
            return MensagemResponse(**resultado)
        except SessionNotFoundAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc

    @api.post(
        "/sessoes/{session_id}/confirmacoes",
        response_model=MensagemResponse,
        status_code=status.HTTP_200_OK,
    )
    async def responder_confirmacao(
        session_id: str, body: ResponderConfirmacaoRequest, request: Request
    ) -> MensagemResponse:
        try:
            resultado = await _get_runtime(request).responder_confirmacao(
                session_id=session_id,
                confirmacao_id=body.id,
                confirmado=body.confirmado,
            )
            return MensagemResponse(**resultado)
        except SessionNotFoundAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc
        except ConfirmationConflictError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail=str(exc)
            ) from exc

    @api.get(
        "/sessoes/{session_id}/eventos",
        status_code=status.HTTP_200_OK,
    )
    async def listar_eventos(session_id: str, request: Request) -> list[dict[str, Any]]:
        try:
            return await _get_runtime(request).listar_eventos(session_id=session_id)
        except SessionNotFoundAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc

    @api.get(
        "/apartamentos/{apartamento}/reservas",
        response_model=list[ReservaVerificacao],
        status_code=status.HTTP_200_OK,
    )
    async def listar_reservas_apartamento(
        apartamento: str, request: Request
    ) -> list[ReservaVerificacao]:
        reservas = _get_repo(request).listar_reservas_apartamento(apartamento)
        return [ReservaVerificacao(**r) for r in reservas]

    @api.get(
        "/apartamentos/{apartamento}/visitantes",
        response_model=list[VisitanteVerificacao],
        status_code=status.HTTP_200_OK,
    )
    async def listar_visitantes_apartamento(
        apartamento: str, request: Request
    ) -> list[VisitanteVerificacao]:
        visitantes = _get_repo(request).listar_visitantes_apartamento(apartamento)
        return [VisitanteVerificacao(**v) for v in visitantes]

    return api


app = create_api()
