"""Proveniência: bloco `fonte` e `cruzamento_sugerido` de toda resposta.

Mesmas convenções do projeto irmão mcp-portal-transparencia: dá para citar e
repetir a consulta fora do servidor, e o CNPJ da revenda aponta para o
cruzamento com o conector do Portal da Transparência.
"""

from __future__ import annotations

import re
from typing import Any

from .config import URL_FONTE_OFICIAL

FONTE_OFICIAL = "ANP — Levantamento de Preços de Combustíveis (LPC), série histórica"

LIMITACOES = [
    "Amostra semanal da ANP em cerca de 459 localidades; não é censo de postos.",
    "Preço da data de coleta da semana de referência; não é tempo real.",
    "Médias e medianas são simples, sem peso por volume vendido.",
]


def montar_fonte(
    *,
    semana_referencia: str | None = None,
    datas_coleta: list[str] | None = None,
    amostra: int | None = None,
    metodo: str | None = None,
) -> dict[str, Any]:
    """Bloco de proveniência que acompanha toda resposta de consulta."""
    fonte: dict[str, Any] = {
        "fonte_oficial": FONTE_OFICIAL,
        "url_fonte": URL_FONTE_OFICIAL,
        "limitacoes": list(LIMITACOES),
    }
    if semana_referencia:
        fonte["semana_referencia"] = semana_referencia
    if datas_coleta:
        fonte["datas_coleta"] = sorted(set(datas_coleta))
    if amostra is not None:
        fonte["amostra"] = amostra
    if metodo:
        fonte["metodo"] = metodo
    return fonte


def cruzamento_sugerido(cnpj: str) -> dict[str, Any]:
    """Handoff estruturado para o projeto irmão, pelo CNPJ da revenda.

    Nenhum servidor chama o outro: quem cruza é o assistente, com os dois
    conectores instalados.
    """
    digitos = re.sub(r"\D", "", cnpj or "")
    return {
        "identificador": {"tipo": "cnpj", "valor": digitos},
        "projeto_irmao": "mcp-portal-transparencia",
        "consultas_sugeridas": [
            "dossie_fornecedor",
            "verificar_sancoes",
            "contratos_do_fornecedor",
        ],
        "pergunta": (
            "Consultar este CNPJ no conector do Portal da Transparência: "
            "contratos com o governo e sanções."
        ),
    }
