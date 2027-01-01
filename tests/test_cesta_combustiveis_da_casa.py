"""Cesta de combustíveis da casa sobre base sintética do pipeline.

Nenhum teste acessa a internet: a base nasce de CSV sintético no formato
medido da ANP, ingerido por `executar_ingestao` como em produção.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from preco_na_bomba_mcp import consultas, server
from preco_na_bomba_mcp.ingestao import COLUNAS_ESPERADAS, executar_ingestao
from test_cesta_mensal import CNPJ_A, CNPJ_B, CNPJ_C, CNPJ_D, CNPJ_E, CNPJ_F, linha


def _semana(
    data: str,
    *,
    gasolina: tuple[str, str, str],
    etanol: tuple[str, str],
    glp: tuple[str, str],
) -> list[str]:
    return [
        linha("GASOLINA", gasolina[0], data),
        linha(
            "GASOLINA", gasolina[1], data, Revenda="POSTO B LTDA",
            **{"CNPJ da Revenda": CNPJ_B, "Bandeira": "Shell"},
        ),
        linha(
            "GASOLINA", gasolina[2], data, Revenda="POSTO C LTDA",
            **{"CNPJ da Revenda": CNPJ_C, "Bandeira": "Ipiranga"},
        ),
        linha("ETANOL", etanol[0], data),
        linha(
            "ETANOL", etanol[1], data, Revenda="POSTO B LTDA",
            **{"CNPJ da Revenda": CNPJ_B, "Bandeira": "Shell"},
        ),
        linha(
            "GLP", glp[0], data, Revenda="GAS D LTDA",
            **{"CNPJ da Revenda": CNPJ_D, "Bandeira": "Liquigas"},
        ),
        linha(
            "GLP", glp[1], data, Revenda="GAS E LTDA",
            **{"CNPJ da Revenda": CNPJ_E, "Bandeira": "Ultragaz"},
        ),
    ]


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = tmp_path_factory.mktemp("base-cesta-casa")
    linhas: list[str] = []
    # Mês anterior agregado (2026-11): medianas gasolina 6,10 e GLP 105.
    linhas += _semana(
        "10/11/2026",
        gasolina=("6,00", "6,10", "6,20"),
        etanol=("3,80", "4,00"),
        glp=("100,00", "110,00"),
    )
    # Semana anterior: medianas gasolina 6,40 e GLP 105.
    linhas += _semana(
        "08/12/2026",
        gasolina=("6,30", "6,40", "6,50"),
        etanol=("4,00", "4,20"),
        glp=("100,00", "110,00"),
    )
    # Semana vigente: medianas gasolina 6,60, etanol 4,30 e GLP 115.
    linhas += _semana(
        "15/12/2026",
        gasolina=("6,50", "6,60", "6,80"),
        etanol=("4,20", "4,40"),
        glp=("110,00", "120,00"),
    )
    # Campinas na semana vigente, sem GLP: parte ausente declarada.
    campinas = {
        "Municipio": "CAMPINAS",
        "Estado - Sigla": "SP",
        "Revenda": "POSTO F LTDA",
        "CNPJ da Revenda": CNPJ_F,
    }
    linhas += [
        linha("GASOLINA", "6,10", "15/12/2026", **campinas),
        linha("ETANOL", "3,90", "15/12/2026", **campinas),
    ]
    arquivo = pasta / "ultimas-4-semanas.csv"
    texto = "\r\n".join([";".join(COLUNAS_ESPERADAS), *linhas]) + "\r\n"
    arquivo.write_bytes(b"\xef\xbb\xbf" + texto.encode("utf-8"))
    destino = pasta / "dados" / "precos.db"
    executar_ingestao(destino=destino, arquivos_locais=[arquivo])
    return destino


def test_cesta_casa_padrao_declarado_conta_e_variacoes(base: Path) -> None:
    resposta = consultas.cesta_combustiveis_da_casa(
        "Vitória, ES", caminho_base=base
    )
    assert resposta["semana_referencia"] == "2026-12-14"
    premissas = resposta["premissas"]
    assert premissas["litros_por_mes"] == 80
    assert premissas["origem_litros_por_mes"] == (
        "padrão declarado da ferramenta"
    )
    assert premissas["combustivel"] == "gasolina_c"
    assert premissas["botijoes_por_mes"] == 1
    assert "litros_por_mes × preço mediano" in premissas["formula"]

    carro = resposta["carro"]
    assert carro["preco_mediana"] == 6.6
    assert carro["amostra_precos"] == 3
    assert carro["revendas_pesquisadas"] == 3
    assert carro["amostra_pequena"] is True
    assert carro["custo_rs"] == 528.0
    assert carro["custo_mais_barato_rs"] == 520.0
    botijao = resposta["botijao"]
    assert botijao["preco_mediana"] == 115.0
    assert botijao["revendas_pesquisadas"] == 2
    assert botijao["custo_rs"] == 115.0
    assert resposta["total_disponivel"] is True
    assert resposta["total_casa_rs"] == 643.0
    assert resposta["total_casa_mais_barato_rs"] == 630.0
    assert resposta["falhas_parciais"] == []
    assert resposta["alertas"]

    semana = resposta["variacoes"]["semana_anterior"]
    assert semana["disponivel"] is True
    assert semana["semana_comparada"] == "2026-12-07"
    assert semana["total_casa_semana_anterior_rs"] == 617.0
    assert semana["diferenca_atual_menos_comparado_rs"] == 26.0
    mes = resposta["variacoes"]["mes_anterior"]
    assert mes["disponivel"] is True
    assert mes["ano_mes_comparado"] == "2026-11"
    assert mes["total_casa_mes_anterior_rs"] == 593.0
    assert mes["diferenca_atual_menos_comparado_rs"] == 50.0

    cartao = resposta["cartao_compartilhavel"]
    assert len(cartao) <= 600
    assert resposta["caracteres_cartao"] == len(cartao)
    assert "80 litros" in cartao
    assert "R$ 643,00/mês" in cartao
    assert "amostra 3" in cartao
    assert "amostra 2" in cartao
    assert "Fonte: ANP" in cartao
    assert "sem recomendação" in cartao
    texto = json.dumps(resposta, ensure_ascii=False).lower()
    assert "recomendado" not in texto
    assert resposta["fonte"]["semana_referencia"] == "2026-12-14"
    assert resposta["fonte"]["datas_coleta"] == ["2026-12-15"]
    assert "não" in resposta["fonte"]["metodo"]
    assert "tempo real" in resposta["fonte"]["metodo"]


def test_cesta_casa_cenario_informado_etanol(base: Path) -> None:
    resposta = consultas.cesta_combustiveis_da_casa(
        "Vitória, ES",
        litros_por_mes=50,
        combustivel="etanol",
        botijoes_por_mes=2,
        caminho_base=base,
    )
    assert resposta["premissas"]["origem_litros_por_mes"] == (
        "informado na consulta"
    )
    assert resposta["premissas"]["origem_combustivel"] == (
        "informado na consulta"
    )
    # 50 × R$ 4,30 + 2 × R$ 115 = R$ 445.
    assert resposta["carro"]["custo_rs"] == 215.0
    assert resposta["botijao"]["custo_rs"] == 230.0
    assert resposta["total_casa_rs"] == 445.0


def test_cesta_casa_glp_ausente_nao_estima_total(base: Path) -> None:
    resposta = consultas.cesta_combustiveis_da_casa(
        "Campinas, SP", caminho_base=base
    )
    assert resposta["carro"]["disponivel"] is True
    assert resposta["carro"]["custo_rs"] == 488.0
    assert resposta["botijao"]["disponivel"] is False
    assert resposta["botijao"]["custo_rs"] is None
    assert resposta["total_disponivel"] is False
    assert resposta["total_casa_rs"] is None
    assert resposta["produtos_sem_amostra"][0]["item"] == "botijao"
    assert "sem preço estimado" in resposta["falhas_parciais"][0]
    assert "Botijão: sem amostra" in resposta["cartao_compartilhavel"]
    assert "Total: não calculado" in resposta["cartao_compartilhavel"]
    assert len(resposta["cartao_compartilhavel"]) <= 600


def test_cesta_casa_cidade_fora_e_historico_insuficiente(base: Path) -> None:
    fora = consultas.cesta_combustiveis_da_casa("Serra, ES", caminho_base=base)
    assert "não está na amostra" in fora["erro"]
    assert fora["premissas"]["litros_por_mes"] == 80
    assert "Vitória" in fora["cidades_da_uf_na_amostra"]
    assert "fonte" in fora

    antiga = consultas.cesta_combustiveis_da_casa(
        "Vitória, ES", semana="2026-11-09", caminho_base=base
    )
    assert antiga["semana_referencia"] == "2026-11-09"
    assert antiga["variacoes"]["semana_anterior"]["disponivel"] is False
    assert "semana anterior" in antiga["variacoes"]["semana_anterior"]["motivo"]
    assert antiga["variacoes"]["mes_anterior"]["disponivel"] is False
    assert antiga["variacoes"]["mes_anterior"]["ano_mes_comparado"] == "2026-10"


def test_cesta_casa_premissas_invalidas_e_sem_botijao(base: Path) -> None:
    for kwargs in (
        {"litros_por_mes": 0},
        {"litros_por_mes": -1},
        {"botijoes_por_mes": -1},
        {"combustivel": "diesel_s10"},
        {"combustivel": "glp"},
        {"combustivel": "desconhecido"},
    ):
        resposta = consultas.cesta_combustiveis_da_casa(
            "Vitória, ES", caminho_base=base, **kwargs
        )
        assert "erro" in resposta, kwargs
        assert "fonte" in resposta

    sem_botijao = consultas.cesta_combustiveis_da_casa(
        "Campinas, SP", botijoes_por_mes=0, caminho_base=base
    )
    assert sem_botijao["botijao"]["incluido"] is False
    assert sem_botijao["total_casa_rs"] == 488.0


def test_cesta_casa_exportacao_markdown_csv_e_parcial(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", str(base))
    markdown = server.cesta_combustiveis_da_casa(
        "Vitória, ES", formato="markdown"
    )
    assert markdown["formato"] == "markdown"
    assert markdown["parcial"] is False
    conteudo = markdown["conteudo"]
    assert "cesta de combustíveis da casa" in conteudo.lower()
    assert "premissas.litros_por_mes" in conteudo
    assert "padrão declarado" in conteudo
    assert "## Carro" in conteudo
    assert "## Botijão" in conteudo
    assert "Variação — semana anterior" in conteudo
    assert "Variação — mês anterior" in conteudo
    assert "Cartão compartilhável" in conteudo
    assert "ANP" in conteudo
    assert "2026-12-14" in conteudo

    csv_resposta = server.cesta_combustiveis_da_casa(
        "Vitória, ES", formato="csv"
    )
    assert csv_resposta["formato"] == "csv"
    cabecalho = next(
        linha_csv
        for linha_csv in csv_resposta["conteudo"].splitlines()
        if linha_csv.startswith("secao,")
    )
    assert "premissas.litros_por_mes" in cabecalho
    assert "Carro" in csv_resposta["conteudo"]
    assert "# Fonte oficial:" in csv_resposta["conteudo"]

    parcial = server.cesta_combustiveis_da_casa(
        "Campinas, SP", formato="markdown"
    )
    assert parcial["parcial"] is True
    assert "sem amostra" in parcial["conteudo"].lower()
    assert "Aviso" in parcial["conteudo"]
