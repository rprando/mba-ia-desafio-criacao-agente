"""CLI para restaurar os dados iniciais do Residencial Aurora a partir de `dados/`.

Uso:
    uv run python -m aurora.restore
"""

from __future__ import annotations

from pathlib import Path

from .config import CONDOMINIO_DB_PATH, DADOS_DIR, SESSOES_DB_PATH
from .db import CondominioRepository


def _remover_arquivos_sqlite(db_path: Path) -> None:
    for sufixo in ("", "-wal", "-shm"):
        alvo = Path(f"{db_path}{sufixo}")
        if alvo.exists():
            alvo.unlink()


def restaurar_tudo(
    *,
    condominio_db: Path = CONDOMINIO_DB_PATH,
    sessoes_db: Path = SESSOES_DB_PATH,
    dados_dir: Path = DADOS_DIR,
) -> None:
    """Restaura reservas, visitantes, áreas e apartamentos ao estado original de `dados/`."""
    _remover_arquivos_sqlite(sessoes_db)
    repo = CondominioRepository(db_path=condominio_db, dados_dir=dados_dir)
    repo.restore_from_dados()


def main() -> None:
    restaurar_tudo()
    print(f"Dados restaurados com sucesso a partir de {DADOS_DIR}.")


if __name__ == "__main__":
    main()
