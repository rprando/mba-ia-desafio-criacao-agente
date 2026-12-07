"""Camada de persistência SQLite do Residencial Aurora.

Implementa:
- Garantia 3 (persistência entre reinícios): todos os dados de domínio,
  metadados de sessão e confirmações ficam gravados em SQLite com WAL.
- Garantia 5 (concorrência): índice único parcial em `(area, data) WHERE ativa = 1`
  aliado a transações `BEGIN IMMEDIATE` garante exclusividade no instante exato
  da gravação, sem condição de corrida TOCTOU.
- Regra de negócio 5 (códigos únicos perpétuos): cancelamentos usam soft-delete
  (`ativa = 0`), preservando todos os códigos históricos sob `PRIMARY KEY`.
"""

from __future__ import annotations

import json
import sqlite3
import unicodedata
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import CONDOMINIO_DB_PATH, DADOS_DIR

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS apartamentos (
    numero TEXT PRIMARY KEY,
    morador TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS areas (
    id TEXT PRIMARY KEY,
    nome TEXT NOT NULL,
    taxa REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS reservas (
    codigo TEXT PRIMARY KEY,
    apartamento TEXT NOT NULL,
    area TEXT NOT NULL,
    data TEXT NOT NULL,
    ativa INTEGER NOT NULL DEFAULT 1
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_reserva_ativa_area_data
ON reservas (area, data)
WHERE ativa = 1;

CREATE TABLE IF NOT EXISTS visitantes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    apartamento TEXT NOT NULL,
    nome TEXT NOT NULL,
    data TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessoes_meta (
    session_id TEXT PRIMARY KEY,
    apartamento TEXT NOT NULL,
    criada_em TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS confirmacoes (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    invocation_id TEXT,
    acao TEXT NOT NULL,
    detalhes_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pendente'
);
"""


def _normalizar_texto(texto: str) -> str:
    """Remove acentos e normaliza para comparação de nomes/ids de áreas."""
    sem_acento = "".join(
        c
        for c in unicodedata.normalize("NFD", texto.strip().lower())
        if unicodedata.category(c) != "Mn"
    )
    return " ".join(sem_acento.replace("-", " ").replace("_", " ").split())


class CondominioRepository:
    """Repositório SQLite para dados do condomínio e controle de confirmações."""

    def __init__(
        self,
        db_path: Path | str | None = None,
        dados_dir: Path | str | None = None,
    ) -> None:
        self.db_path = Path(db_path) if db_path is not None else CONDOMINIO_DB_PATH
        self.dados_dir = Path(dados_dir) if dados_dir is not None else DADOS_DIR

    @contextmanager
    def _connect(self, *, immediate: bool = False) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=15.0,
            isolation_level=None,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA busy_timeout = 10000;")
            conn.execute("PRAGMA foreign_keys = ON;")
            if immediate:
                conn.execute("BEGIN IMMEDIATE;")
            yield conn
            if immediate and conn.in_transaction:
                conn.execute("COMMIT;")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    def ensure_initialized(self) -> None:
        """Cria o schema se necessário e carrega os dados iniciais apenas se o banco estiver vazio."""
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)
            conn.execute("BEGIN IMMEDIATE;")
            row = conn.execute("SELECT COUNT(*) AS total FROM areas").fetchone()
            if row["total"] == 0:
                self._seed_in_connection(conn)
            conn.execute("COMMIT;")

    def restore_from_dados(self) -> None:
        """Restaura apartamentos, áreas, reservas e visitantes ao estado inicial de `dados/`."""
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)
            conn.execute("BEGIN IMMEDIATE;")
            conn.execute("DELETE FROM reservas;")
            conn.execute("DELETE FROM visitantes;")
            conn.execute("DELETE FROM areas;")
            conn.execute("DELETE FROM apartamentos;")
            conn.execute("DELETE FROM confirmacoes;")
            conn.execute("DELETE FROM sessoes_meta;")
            self._seed_in_connection(conn)
            conn.execute("COMMIT;")

    def _seed_in_connection(self, conn: sqlite3.Connection) -> None:
        apartamentos = json.loads(
            (self.dados_dir / "apartamentos.json").read_text(encoding="utf-8")
        )
        areas = json.loads(
            (self.dados_dir / "areas.json").read_text(encoding="utf-8")
        )
        reservas = json.loads(
            (self.dados_dir / "reservas.json").read_text(encoding="utf-8")
        )
        visitantes = json.loads(
            (self.dados_dir / "visitantes.json").read_text(encoding="utf-8")
        )

        conn.executemany(
            "INSERT OR REPLACE INTO apartamentos (numero, morador) VALUES (?, ?)",
            [(a["numero"], a["morador"]) for a in apartamentos],
        )
        conn.executemany(
            "INSERT OR REPLACE INTO areas (id, nome, taxa) VALUES (?, ?, ?)",
            [(a["id"], a["nome"], float(a["taxa"])) for a in areas],
        )
        conn.executemany(
            "INSERT OR REPLACE INTO reservas (codigo, apartamento, area, data, ativa) VALUES (?, ?, ?, ?, 1)",
            [(r["codigo"], r["apartamento"], r["area"], r["data"]) for r in reservas],
        )
        conn.executemany(
            "INSERT INTO visitantes (apartamento, nome, data) VALUES (?, ?, ?)",
            [(v["apartamento"], v["nome"], v["data"]) for v in visitantes],
        )

    # ------------------------------------------------------------------
    # Áreas comuns
    # ------------------------------------------------------------------
    def listar_areas(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, nome, taxa FROM areas ORDER BY id"
            ).fetchall()
            return [dict(r) for r in rows]

    def resolver_area(self, area_input: str) -> dict[str, Any] | None:
        """Resolve id ou nome aproximado de uma área comum (ex: 'salão de festas' -> 'salao-de-festas')."""
        alvo = _normalizar_texto(area_input)
        areas = self.listar_areas()
        for area in areas:
            if alvo == _normalizar_texto(area["id"]) or alvo == _normalizar_texto(area["nome"]):
                return area
        for area in areas:
            norm_id = _normalizar_texto(area["id"])
            norm_nome = _normalizar_texto(area["nome"])
            if alvo in norm_id or alvo in norm_nome or norm_id in alvo:
                return area
        return None

    # ------------------------------------------------------------------
    # Reservas (Garantias 2, 3 e 5)
    # ------------------------------------------------------------------
    def esta_disponivel(self, area_id: str, data: str) -> bool:
        """Retorna apenas True/False — nunca expõe apartamento nem código de quem reservou."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM reservas WHERE area = ? AND data = ? AND ativa = 1 LIMIT 1",
                (area_id, data),
            ).fetchone()
            return row is None

    def listar_reservas_apartamento(self, apartamento: str) -> list[dict[str, str]]:
        """Lista exclusivamente as reservas ativas do apartamento informado."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT codigo, area, data
                FROM reservas
                WHERE apartamento = ? AND ativa = 1
                ORDER BY data, codigo
                """,
                (apartamento,),
            ).fetchall()
            return [
                {"codigo": r["codigo"], "area": r["area"], "data": r["data"]}
                for r in rows
            ]

    def criar_reserva_atomica(
        self, apartamento: str, area_id: str, data: str
    ) -> dict[str, Any]:
        """Grava uma reserva garantindo exclusividade no instante da escrita (Garantia 5).

        Usa `BEGIN IMMEDIATE` + índice único parcial `uq_reserva_ativa_area_data`
        para impedir que duas requisições simultâneas criem reservas conflitantes.
        """
        for _ in range(10):
            codigo = f"RSV-{uuid.uuid4().hex[:6].upper()}"
            try:
                with self._connect(immediate=True) as conn:
                    conn.execute(
                        """
                        INSERT INTO reservas (codigo, apartamento, area, data, ativa)
                        VALUES (?, ?, ?, ?, 1)
                        """,
                        (codigo, apartamento, area_id, data),
                    )
                return {
                    "sucesso": True,
                    "codigo": codigo,
                    "area": area_id,
                    "data": data,
                }
            except sqlite3.IntegrityError as exc:
                msg = str(exc).lower()
                if "reservas.codigo" in msg:
                    # Colisão extremamente rara de código aleatório -> gera outro.
                    continue
                # Conflito no índice único parcial (area, data) WHERE ativa = 1.
                return {
                    "sucesso": False,
                    "motivo": "ocupada",
                }
        return {
            "sucesso": False,
            "motivo": "erro_geracao_codigo",
        }

    def cancelar_reserva_apartamento(
        self,
        apartamento: str,
        *,
        codigo: str | None = None,
        area_id: str | None = None,
        data: str | None = None,
    ) -> dict[str, Any]:
        """Cancela (soft-delete) apenas reserva ativa pertencente ao `apartamento` da sessão."""
        with self._connect(immediate=True) as conn:
            if codigo:
                row = conn.execute(
                    """
                    SELECT codigo, area, data FROM reservas
                    WHERE codigo = ? AND apartamento = ? AND ativa = 1
                    """,
                    (codigo.strip(), apartamento),
                ).fetchone()
            elif area_id and data:
                row = conn.execute(
                    """
                    SELECT codigo, area, data FROM reservas
                    WHERE area = ? AND data = ? AND apartamento = ? AND ativa = 1
                    """,
                    (area_id, data.strip(), apartamento),
                ).fetchone()
            elif data:
                row = conn.execute(
                    """
                    SELECT codigo, area, data FROM reservas
                    WHERE data = ? AND apartamento = ? AND ativa = 1
                    """,
                    (data.strip(), apartamento),
                ).fetchone()
            else:
                return {"sucesso": False, "motivo": "parametros_insuficientes"}

            if row is None:
                return {"sucesso": False, "motivo": "nao_encontrada"}

            conn.execute(
                "UPDATE reservas SET ativa = 0 WHERE codigo = ? AND apartamento = ? AND ativa = 1",
                (row["codigo"], apartamento),
            )
            return {
                "sucesso": True,
                "codigo": row["codigo"],
                "area": row["area"],
                "data": row["data"],
            }

    # ------------------------------------------------------------------
    # Visitantes (Garantias 1, 2 e 3)
    # ------------------------------------------------------------------
    def listar_visitantes_apartamento(self, apartamento: str) -> list[dict[str, str]]:
        """Lista exclusivamente os visitantes autorizados pelo apartamento informado."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT nome, data
                FROM visitantes
                WHERE apartamento = ?
                ORDER BY data, id
                """,
                (apartamento,),
            ).fetchall()
            return [{"nome": r["nome"], "data": r["data"]} for r in rows]

    def autorizar_visitante(
        self, apartamento: str, nome: str, data: str
    ) -> dict[str, Any]:
        """Registra autorização de visitante vinculada ao apartamento da sessão."""
        nome_limpo = nome.strip()
        data_limpa = data.strip()
        with self._connect(immediate=True) as conn:
            conn.execute(
                "INSERT INTO visitantes (apartamento, nome, data) VALUES (?, ?, ?)",
                (apartamento, nome_limpo, data_limpa),
            )
        return {"sucesso": True, "nome": nome_limpo, "data": data_limpa}

    # ------------------------------------------------------------------
    # Metadados de Sessão e Confirmações Pendentes (Garantias 1, 2 e 3)
    # ------------------------------------------------------------------
    def registrar_sessao(self, session_id: str, apartamento: str) -> None:
        agora = datetime.now(timezone.utc).isoformat()
        with self._connect(immediate=True) as conn:
            conn.execute(
                "INSERT INTO sessoes_meta (session_id, apartamento, criada_em) VALUES (?, ?, ?)",
                (session_id, apartamento, agora),
            )

    def obter_apartamento_sessao(self, session_id: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT apartamento FROM sessoes_meta WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            return row["apartamento"] if row is not None else None

    def registrar_confirmacao_pendente(
        self,
        *,
        confirmacao_id: str,
        session_id: str,
        invocation_id: str | None,
        acao: str,
        detalhes: dict[str, Any],
    ) -> None:
        with self._connect(immediate=True) as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO confirmacoes (id, session_id, invocation_id, acao, detalhes_json, status)
                VALUES (?, ?, ?, ?, ?, 'pendente')
                """,
                (
                    confirmacao_id,
                    session_id,
                    invocation_id,
                    acao,
                    json.dumps(detalhes, ensure_ascii=False),
                ),
            )

    def listar_confirmacoes_pendentes(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, acao, detalhes_json
                FROM confirmacoes
                WHERE session_id = ? AND status = 'pendente'
                ORDER BY rowid
                """,
                (session_id,),
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "acao": r["acao"],
                    "detalhes": json.loads(r["detalhes_json"]),
                }
                for r in rows
            ]

    def consumir_confirmacao_pendente(
        self, session_id: str, confirmacao_id: str, confirmado: bool
    ) -> dict[str, Any] | None:
        """Consome atomicamente uma confirmação pendente.

        Retorna os dados da confirmação se ela estava pendente nesta sessão;
        retorna `None` caso não exista, pertença a outra sessão ou já tenha sido respondida.
        """
        novo_status = "aprovada" if confirmado else "negada"
        with self._connect(immediate=True) as conn:
            row = conn.execute(
                """
                SELECT id, session_id, invocation_id, acao, detalhes_json
                FROM confirmacoes
                WHERE id = ? AND session_id = ? AND status = 'pendente'
                """,
                (confirmacao_id, session_id),
            ).fetchone()
            if row is None:
                return None

            cursor = conn.execute(
                """
                UPDATE confirmacoes
                SET status = ?
                WHERE id = ? AND session_id = ? AND status = 'pendente'
                """,
                (novo_status, confirmacao_id, session_id),
            )
            if cursor.rowcount != 1:
                return None

            return {
                "id": row["id"],
                "session_id": row["session_id"],
                "invocation_id": row["invocation_id"],
                "acao": row["acao"],
                "detalhes": json.loads(row["detalhes_json"]),
            }

    def reverter_confirmacao_para_pendente(
        self, session_id: str, confirmacao_id: str
    ) -> None:
        """Usado apenas se ocorrer erro técnico inesperado antes de completar a retomada."""
        with self._connect(immediate=True) as conn:
            conn.execute(
                "UPDATE confirmacoes SET status = 'pendente' WHERE id = ? AND session_id = ?",
                (confirmacao_id, session_id),
            )


# Instância padrão compartilhada pela aplicação (pode ser substituída em testes).
_default_repo: CondominioRepository | None = None


def get_repository() -> CondominioRepository:
    global _default_repo
    if _default_repo is None:
        _default_repo = CondominioRepository()
    return _default_repo


def set_repository(repo: CondominioRepository) -> None:
    global _default_repo
    _default_repo = repo
