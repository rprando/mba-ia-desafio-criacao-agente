"""Parser granular de `dados/regulamento.md` por capítulos (Garantia 4).

Permite listar apenas o índice de capítulos (títulos) e consultar exatamente
um capítulo específico sob demanda, evitando carregar o texto integral do
regulamento no contexto da conversa ou nos eventos da sessão.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .config import DADOS_DIR

_CAPITULO_RE = re.compile(r"^##\s+(Capítulo\s+([IVXLCDM]+)\s*:\s*(.+))$", re.MULTILINE)

_ARABICO_PARA_ROMANO = {
    "1": "I",
    "2": "II",
    "3": "III",
    "4": "IV",
    "5": "V",
    "6": "VI",
    "7": "VII",
    "8": "VIII",
    "9": "IX",
    "10": "X",
    "11": "XI",
    "12": "XII",
    "13": "XIII",
    "14": "XIV",
}


def _normalizar(texto: str) -> str:
    sem_acento = "".join(
        c
        for c in unicodedata.normalize("NFD", texto.strip().lower())
        if unicodedata.category(c) != "Mn"
    )
    return " ".join(sem_acento.split())


@dataclass(frozen=True)
class CapituloRegulamento:
    numero: str
    titulo_completo: str
    tema: str
    conteudo: str


class RegulamentoStore:
    """Índice em memória dos capítulos de `dados/regulamento.md` (somente leitura)."""

    def __init__(self, arquivo: Path | str | None = None) -> None:
        self.arquivo = (
            Path(arquivo) if arquivo is not None else (DADOS_DIR / "regulamento.md")
        )
        self._capitulos: list[CapituloRegulamento] | None = None

    def _carregar(self) -> list[CapituloRegulamento]:
        if self._capitulos is not None:
            return self._capitulos

        texto = self.arquivo.read_text(encoding="utf-8")
        matches = list(_CAPITULO_RE.finditer(texto))
        capitulos: list[CapituloRegulamento] = []
        for idx, match in enumerate(matches):
            inicio = match.start()
            fim = matches[idx + 1].start() if idx + 1 < len(matches) else len(texto)
            titulo_completo = match.group(1).strip()
            numero = match.group(2).strip().upper()
            tema = match.group(3).strip()
            conteudo = texto[inicio:fim].strip()
            capitulos.append(
                CapituloRegulamento(
                    numero=numero,
                    titulo_completo=titulo_completo,
                    tema=tema,
                    conteudo=conteudo,
                )
            )
        self._capitulos = capitulos
        return capitulos

    def listar_capitulos(self) -> list[dict[str, str]]:
        """Retorna apenas número e título de cada capítulo (sem texto de artigos)."""
        return [
            {"numero": cap.numero, "titulo": cap.titulo_completo}
            for cap in self._carregar()
        ]

    def consultar_capitulo(self, identificador: str) -> dict[str, str]:
        """Retorna exclusivamente o texto de um único capítulo por número ou tema."""
        chave = _normalizar(identificador)
        chave_sem_prefixo = re.sub(r"^capitulo\s+", "", chave).strip()
        romano = _ARABICO_PARA_ROMANO.get(chave_sem_prefixo, chave_sem_prefixo.upper())

        capitulos = self._carregar()
        for cap in capitulos:
            if cap.numero == romano:
                return {
                    "encontrado": "sim",
                    "numero": cap.numero,
                    "titulo": cap.titulo_completo,
                    "conteudo": cap.conteudo,
                }

        # Busca por correspondência no título/tema do capítulo.
        for cap in capitulos:
            tema_norm = _normalizar(cap.tema)
            if chave in tema_norm or any(
                palavra and palavra in tema_norm
                for palavra in chave.split()
                if len(palavra) >= 4
            ):
                return {
                    "encontrado": "sim",
                    "numero": cap.numero,
                    "titulo": cap.titulo_completo,
                    "conteudo": cap.conteudo,
                }

        return {
            "encontrado": "nao",
            "mensagem": "Capítulo não encontrado. Liste os capítulos disponíveis para escolher o número exato.",
        }


_default_store: RegulamentoStore | None = None


def get_regulamento_store() -> RegulamentoStore:
    global _default_store
    if _default_store is None:
        _default_store = RegulamentoStore()
    return _default_store
