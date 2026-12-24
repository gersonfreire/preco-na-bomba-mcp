"""Servidor MCP dos preços de combustíveis e GLP do levantamento semanal da ANP.

Expõe as seis ferramentas do MVP (ROADMAP, item 3) sobre a base SQLite
gerada pelo pipeline de ingestão. A lógica de consulta vive em
`consultas.py`; aqui ficam só as descrições e o transporte stdio. Nada aqui
inventa preço: sem base gerada, cada ferramenta diz isso e como gerar.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from . import __version__
from . import consultas
from .config import Config

INSTRUCOES = """\
Consulta os preços de combustíveis e do botijão de GLP P13 do Levantamento de
Preços de Combustíveis da ANP: preço atual por cidade, postos mais baratos,
etanol ou gasolina, botijão e ficha do posto pelo CNPJ.

Como usar:
- Os dados são uma amostra semanal da ANP em cerca de 459 localidades, não um
  censo de postos. Cidade fora da amostra não tem dado; a resposta diz isso e
  lista cidades da mesma UF que têm. "Mais barato" é sempre entre os
  pesquisados naquela semana.
- O preço é o da data de coleta da semana de referência, não tempo real.
  Toda resposta traz o bloco "fonte" com semana, datas de coleta, tamanho da
  amostra e limitações. Cite a fonte a partir dele ao apresentar um número.
- Médias e medianas são simples, sem peso por volume vendido. Amostra
  pequena vem sinalizada em "alertas".
- Respostas com posto ou revenda trazem "cruzamento_sugerido" com o CNPJ:
  com o conector mcp-portal-transparencia instalado, dá para consultar
  contratos com o governo e sanções do mesmo CNPJ.
- Não há chave nem cadastro: a fonte é dado aberto e o servidor não pede
  credencial nenhuma. Sem base gerada, as ferramentas explicam como gerar
  com o comando preco-na-bomba-atualizar.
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


def _caminho_base() -> Path | None:
    return Config.do_ambiente().caminho_base


@mcp.tool(
    name="preco_atual",
    description=(
        "Preço atual de um produto (gasolina_c, gasolina_aditivada, etanol, diesel_s10, "
        "diesel_s500, gnv, glp_p13) na cidade, na UF ou no Brasil: média, mediana, mínimo, "
        "máximo e tamanho da amostra da semana. Use para 'quanto está X em Y?'. Não use "
        "para ranking de postos (postos_mais_baratos). Exemplo: 'Quanto está a gasolina "
        "em Vitória esta semana?'"
    ),
    annotations=LEITURA,
)
def preco_atual(
    produto: str,
    cidade: str | None = None,
    uf: str | None = None,
    semana: str | None = None,
) -> dict[str, Any]:
    return consultas.preco_atual(
        produto, cidade=cidade, uf=uf, semana=semana, caminho_base=_caminho_base()
    )


@mcp.tool(
    name="postos_mais_baratos",
    description=(
        "Postos pesquisados mais baratos de um produto numa cidade, com nome, bandeira, "
        "endereço, CNPJ, preço e data de coleta; declara quantos postos a amostra tem. "
        "Use para 'onde abastecer mais barato em Y?'. Não promete o mais barato da cidade "
        "inteira, só entre os pesquisados. Exemplo: 'Quais os postos de diesel S10 mais "
        "baratos em Curitiba?'"
    ),
    annotations=LEITURA,
)
def postos_mais_baratos(
    produto: str,
    cidade: str,
    uf: str | None = None,
    limite: int = 10,
    semana: str | None = None,
) -> dict[str, Any]:
    return consultas.postos_mais_baratos(
        produto, cidade, uf=uf, limite=limite, semana=semana,
        caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="etanol_ou_gasolina",
    description=(
        "Compara etanol e gasolina numa cidade na mesma semana: médias, paridade, a regra "
        "dos 70% explicada como referência e a economia estimada por tanque. Use para "
        "'etanol ou gasolina em Y?'. Não decide por um posto específico; para preços posto "
        "a posto use postos_mais_baratos. Exemplo: 'Etanol ou gasolina em Belo Horizonte "
        "esta semana?'"
    ),
    annotations=LEITURA,
)
def etanol_ou_gasolina(
    cidade: str,
    uf: str | None = None,
    litros_tanque: float = 40,
    semana: str | None = None,
) -> dict[str, Any]:
    return consultas.etanol_ou_gasolina(
        cidade, uf=uf, litros_tanque=litros_tanque, semana=semana,
        caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="botijao_glp",
    description=(
        "Preço do botijão de GLP P13 na cidade ou na UF: média, mediana, mínimo, revendas "
        "mais baratas com CNPJ e variação contra a semana anterior e o ano anterior, "
        "quando a base guarda. Use para 'quanto está o botijão em Y? Subiu?'. Não use "
        "para combustível de veículo. Exemplo: 'Quanto está o botijão de gás em Fortaleza?'"
    ),
    annotations=LEITURA,
)
def botijao_glp(
    cidade: str | None = None,
    uf: str | None = None,
    limite: int = 10,
    semana: str | None = None,
) -> dict[str, Any]:
    return consultas.botijao_glp(
        cidade=cidade, uf=uf, limite=limite, semana=semana,
        caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="consultar_posto_cnpj",
    description=(
        "Ficha de um posto ou revenda pelo CNPJ: nome, bandeira, endereço, preços atuais "
        "por produto, posição entre os pesquisados da cidade e histórico recente na base. "
        "Use quando a pessoa der o CNPJ. Não use para achar posto por nome ou bairro. "
        "Exemplo: 'O posto de CNPJ tal cobra quanto, e está caro para a cidade?'"
    ),
    annotations=LEITURA,
)
def consultar_posto_cnpj(cnpj: str) -> dict[str, Any]:
    return consultas.consultar_posto_cnpj(cnpj, caminho_base=_caminho_base())


@mcp.tool(
    name="cobertura_e_metodologia",
    description=(
        "Explica de onde vêm os preços, qual a semana vigente, quantas localidades e "
        "revendas a amostra cobre por produto e como média e mediana são calculadas. Use "
        "quando perguntarem se os preços são de hoje ou de todos os postos, ou antes de "
        "afirmar um número. Não use para consultar preço. Exemplo: 'Esses preços são de "
        "quando? São todos os postos?'"
    ),
    annotations=LEITURA,
)
def cobertura_e_metodologia(
    produto: str | None = None,
    uf: str | None = None,
) -> dict[str, Any]:
    return consultas.cobertura_e_metodologia(
        produto=produto, uf=uf, caminho_base=_caminho_base()
    )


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
            "O modo HTTP protegido ainda não entrou (ROADMAP, item 3); "
            "por enquanto use o transporte stdio.",
            file=sys.stderr,
        )
        raise SystemExit(2)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
