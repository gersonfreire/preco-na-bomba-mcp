"""Configuração lida de variáveis de ambiente. Nenhuma chave é necessária."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ENV_BASE = "PRECO_NA_BOMBA_BASE"
ENV_VIGIAS = "PRECO_NA_BOMBA_VIGIAS"
ENV_TRANSPORTE = "MCP_TRANSPORT"
ENV_PORTA = "PORT"

URL_FONTE_OFICIAL = (
    "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/"
    "serie-historica-de-precos-de-combustiveis"
)


def _int(nome: str, padrao: int) -> int:
    try:
        return int(os.environ.get(nome, padrao))
    except ValueError:
        return padrao


def _ligado(nome: str, padrao: bool = True) -> bool:
    bruto = os.environ.get(nome)
    if bruto is None:
        return padrao
    return bruto.strip().lower() not in ("0", "false", "nao", "não", "no", "off")


@dataclass(frozen=True)
class Config:
    # Arquivo SQLite com a base tratada de preços. None = procura a base no
    # caminho padrão do pipeline (dados/precos.db); sem base, as ferramentas
    # explicam como gerar com preco-na-bomba-atualizar.
    caminho_base: Path | None = None
    # Arquivo JSON das vigias locais de preço, fora da base de preços.
    # None = caminho padrão do vigia (dados/vigias.json).
    caminho_vigias: Path | None = None
    transporte: str = "stdio"
    porta: int = 8000
    # Teto de caracteres por resposta, no padrão do projeto irmão.
    max_caracteres: int = 60_000
    # Pedido de estrela no GitHub, uma vez por sessão, fora do dado e do bloco fonte.
    # PRECO_NA_BOMBA_PEDIDO_ESTRELA=0 desliga.
    pedido_estrela: bool = True

    @classmethod
    def do_ambiente(cls) -> "Config":
        base = os.environ.get(ENV_BASE, "").strip()
        vigias = os.environ.get(ENV_VIGIAS, "").strip()
        return cls(
            caminho_base=Path(base) if base else None,
            caminho_vigias=Path(vigias) if vigias else None,
            transporte=os.environ.get(ENV_TRANSPORTE, "stdio").strip().lower() or "stdio",
            porta=_int(ENV_PORTA, 8000),
            pedido_estrela=_ligado("PRECO_NA_BOMBA_PEDIDO_ESTRELA"),
        )
