"""Servidor MCP dos preços de combustíveis e GLP do levantamento semanal da ANP.

Estado atual: esqueleto inicial. A ferramenta de cobertura e metodologia já
responde; as consultas de preço entram com o pipeline de ingestão e a base
tratada (ROADMAP, itens 2 e 3). Nada aqui inventa preço: sem base, a resposta
diz isso.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from . import __version__
from .config import Config
from .fonte import montar_fonte
from .produtos import PRODUTOS

INSTRUCOES = """\
Consulta os preços de combustíveis e do botijão de GLP P13 do Levantamento de
Preços de Combustíveis da ANP: preço atual por cidade, postos mais baratos,
etanol ou gasolina, botijão, histórico e variação da semana.

Como usar:
- Os dados são uma amostra semanal da ANP em cerca de 459 localidades, não um
  censo de postos. Cidade fora da amostra não tem dado; a resposta diz isso.
- O preço é o da data de coleta da semana de referência, não tempo real.
  Toda resposta traz o bloco "fonte" com semana, datas de coleta, tamanho da
  amostra e limitações. Cite a fonte a partir dele ao apresentar um número.
- Médias e medianas são simples, sem peso por volume vendido.
- Respostas com posto ou revenda trazem "cruzamento_sugerido" com o CNPJ:
  com o conector mcp-portal-transparencia instalado, dá para consultar
  contratos com o governo e sanções do mesmo CNPJ.
- Não há chave nem cadastro: a fonte é dado aberto e o servidor não pede
  credencial nenhuma.
"""

LEITURA = ToolAnnotations(
    read_only_hint=True, open_world_hint=False, idempotent_hint=True, destructive_hint=False
)

mcp = MCPServer(
    "preco-na-bomba",
    title="Preço na Bomba",
    instructions=INSTRUCOES,
    version=__version__,
    website_url="https://github.com/gersonfreire/preco-na-bomba-mcp",
)


@mcp.tool(
    name="cobertura_e_metodologia",
    description=(
        "Explica de onde vêm os preços, qual a semana vigente, quantas localidades e postos a "
        "amostra cobre e como média e mediana são calculadas. Use quando a pessoa perguntar "
        "se os preços são de hoje, se são todos os postos, ou antes de afirmar um número. "
        "Não use para consultar preço: para isso servem preco_atual e postos_mais_baratos. "
        "Exemplo: 'Esses preços são de quando? São todos os postos?'"
    ),
    annotations=LEITURA,
)
def cobertura_e_metodologia() -> dict[str, Any]:
    config = Config.do_ambiente()
    return {
        "estado": (
            "Projeto em construção: a fonte foi validada (docs/validacao-fonte-anp.md) e o "
            "pipeline de ingestão semanal está no roadmap (item 2). As consultas de preço "
            "ainda não respondem porque a base tratada não foi publicada."
        ),
        "base_configurada": str(config.caminho_base) if config.caminho_base else None,
        "produtos": {
            interno: {"nome_anp": nome_anp, "unidade": unidade, "rotulo": rotulo}
            for interno, (nome_anp, unidade, rotulo) in PRODUTOS.items()
        },
        "metodo": (
            "Média e mediana simples sobre os preços coletados na semana de referência, "
            "sem peso por volume vendido; a amostra de cada resposta é declarada no bloco fonte."
        ),
        "fonte": montar_fonte(),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="preco-na-bomba-mcp",
        description="Servidor MCP dos preços de combustíveis e GLP da ANP.",
    )
    parser.add_argument(
        "--transporte",
        choices=["stdio", "http"],
        default=None,
        help="stdio (padrão, clientes locais) ou http (streamable-http).",
    )
    args = parser.parse_args(argv)
    config = Config.do_ambiente()
    transporte = args.transporte or config.transporte
    if transporte == "http":
        print(
            "O modo HTTP entra com o servidor completo (ROADMAP, item 3); "
            "por enquanto use o transporte stdio.",
            file=sys.stderr,
        )
        raise SystemExit(2)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
