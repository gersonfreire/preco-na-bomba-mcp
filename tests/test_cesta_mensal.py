"""Cesta mensal da casa sobre base sintética gerada pelo próprio pipeline.

Nenhum teste acessa a internet: a base nasce de CSV sintético no formato
medido da ANP, ingerido por `executar_ingestao` como em produção.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from preco_na_bomba_mcp import consultas, server
from preco_na_bomba_mcp.ingestao import COLUNAS_ESPERADAS, executar_ingestao


def cnpj_sintetico(base12: str) -> str:
    digitos = base12
    for tamanho in (12, 13):
        pesos = list(range(tamanho - 7, 1, -1)) + list(range(9, 1, -1))
        resto = sum(int(d) * p for d, p in zip(digitos, pesos)) % 11
        digitos += str(0 if resto < 2 else 11 - resto)
    return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"


CNPJ_A = cnpj_sintetico("112223330001")
CNPJ_B = cnpj_sintetico("445556660001")
CNPJ_C = cnpj_sintetico("778889990001")
CNPJ_D = cnpj_sintetico("102030400001")
CNPJ_E = cnpj_sintetico("506070800001")
CNPJ_F = cnpj_sintetico("908070600001")

UNIDADES = {
    "GASOLINA": "R$ / litro",
    "ETANOL": "R$ / litro",
    "DIESEL": "R$ / litro",
    "DIESEL S10": "R$ / litro",
    "GNV": "R$ / m³",
    "GLP": "R$ / 13 kg",
}


def linha(produto: str, preco: str, data: str, **mudancas: str) -> str:
    campos = {
        "Regiao - Sigla": "SE",
        "Estado - Sigla": "ES",
        "Municipio": "VITORIA",
        "Revenda": "POSTO A LTDA",
        "CNPJ da Revenda": CNPJ_A,
        "Nome da Rua": "AVENIDA EXEMPLO",
        "Numero Rua": "100",
        "Complemento": "",
        "Bairro": "CENTRO",
        "Cep": "29000-000",
        "Produto": produto,
        "Data da Coleta": data,
        "Valor de Venda": preco,
        "Valor de Compra": "",
        "Unidade de Medida": UNIDADES[produto],
        "Bandeira": "BRANCA",
    }
    campos.update(mudancas)
    return ";".join(campos[coluna] for coluna in COLUNAS_ESPERADAS)


def par(
    produto: str, data: str, preco_a: str, preco_b: str
) -> list[str]:
    return [
        linha(produto, preco_a, data),
        linha(
            produto, preco_b, data, Revenda="POSTO B LTDA",
            **{"CNPJ da Revenda": CNPJ_B, "Bandeira": "Shell"},
        ),
    ]


def semana_vitoria(
    data: str,
    *,
    gasolina: tuple[str, str, str],
    etanol: tuple[str, str],
    glp: tuple[str, str],
    gnv: tuple[str, str],
    diesel_s10: tuple[str, str],
) -> list[str]:
    linhas = [
        linha("GASOLINA", gasolina[0], data),
        linha(
            "GASOLINA", gasolina[1], data, Revenda="POSTO B LTDA",
            **{"CNPJ da Revenda": CNPJ_B, "Bandeira": "Shell"},
        ),
        linha(
            "GASOLINA", gasolina[2], data, Revenda="POSTO C LTDA",
            **{"CNPJ da Revenda": CNPJ_C, "Bandeira": "Ipiranga"},
        ),
    ]
    linhas += par("ETANOL", data, *etanol)
    linhas += [
        linha(
            "GLP", glp[0], data, Revenda="GAS D LTDA",
            **{"CNPJ da Revenda": CNPJ_D, "Bandeira": "Liquigas"},
        ),
        linha(
            "GLP", glp[1], data, Revenda="GAS E LTDA",
            **{"CNPJ da Revenda": CNPJ_E, "Bandeira": "Ultragaz"},
        ),
    ]
    linhas += par("GNV", data, *gnv)
    linhas += par("DIESEL S10", data, *diesel_s10)
    return linhas


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = tmp_path_factory.mktemp("base-cesta")
    linhas: list[str] = []
    # Mesmo mês do ano anterior (agregado mensal de 2025-12).
    linhas += semana_vitoria(
        "15/12/2025",
        gasolina=("5,40", "5,60", "5,80"),
        etanol=("3,40", "3,60"),
        glp=("90,00", "100,00"),
        gnv=("3,40", "3,60"),
        diesel_s10=("6,40", "6,60"),
    )
    # Semana anterior guardada.
    linhas += semana_vitoria(
        "08/12/2026",
        gasolina=("6,30", "6,40", "6,50"),
        etanol=("4,00", "4,20"),
        glp=("100,00", "110,00"),
        gnv=("3,80", "4,00"),
        diesel_s10=("6,80", "7,00"),
    )
    # Semana vigente: medianas gasolina 6,60, etanol 4,30, GLP 115,
    # GNV 4,10 e diesel S10 7,10; mínimos 6,50 / 4,20 / 110 / 4,00 / 7,00.
    linhas += semana_vitoria(
        "15/12/2026",
        gasolina=("6,50", "6,60", "6,80"),
        etanol=("4,20", "4,40"),
        glp=("110,00", "120,00"),
        gnv=("4,00", "4,20"),
        diesel_s10=("7,00", "7,20"),
    )
    linhas += par("DIESEL", "15/12/2026", "6,90", "7,10")
    # Campinas na semana vigente, sem GNV nem diesel (falha parcial).
    campinas = {
        "Municipio": "CAMPINAS",
        "Estado - Sigla": "SP",
        "Revenda": "POSTO F LTDA",
        "CNPJ da Revenda": CNPJ_F,
    }
    linhas += [
        linha("GASOLINA", "6,10", "15/12/2026", **campinas),
        linha("ETANOL", "3,90", "15/12/2026", **campinas),
        linha("GLP", "100,00", "15/12/2026", **campinas),
    ]
    arquivo = pasta / "ultimas-4-semanas.csv"
    texto = "\r\n".join([";".join(COLUNAS_ESPERADAS), *linhas]) + "\r\n"
    arquivo.write_bytes(b"\xef\xbb\xbf" + texto.encode("utf-8"))
    destino = pasta / "dados" / "precos.db"
    executar_ingestao(destino=destino, arquivos_locais=[arquivo])
    return destino


def cenarios(resposta: dict) -> dict:
    return {cenario["cenario"]: cenario for cenario in resposta["cenarios"]}


def test_cesta_padroes_declarados_e_conta_a_mao(base: Path) -> None:
    resposta = consultas.cesta_mensal("Vitória, ES", caminho_base=base)
    assert resposta["semana_referencia"] == "2026-12-14"
    premissas = resposta["premissas"]
    assert premissas["km_por_mes"] == 1000
    assert premissas["origem_km_por_mes"] == "padrão declarado da ferramenta"
    assert premissas["consumo_gasolina_km_l"] == 12
    assert premissas["consumo_etanol_km_l"] == pytest.approx(8.4)
    assert "70%" in premissas["origem_consumo_etanol_km_l"]
    assert premissas["consumo_gnv_km_m3"] is None
    assert premissas["consumo_diesel_km_l"] is None
    assert premissas["botijoes_por_mes"] == 1
    assert premissas["base_preco"] == "mediana"

    por_cenario = cenarios(resposta)
    assert set(por_cenario) == {"gasolina", "etanol"}
    gasolina = por_cenario["gasolina"]
    # 1000 km ÷ 12 km/l × R$ 6,60 + 1 × R$ 115 = R$ 665,00.
    assert gasolina["quantidade_mes"] == pytest.approx(1000 / 12)
    assert gasolina["preco_mediana"] == 6.6
    assert gasolina["preco_mais_barato_pesquisado"] == 6.5
    assert gasolina["custo_veiculo_mediana_rs"] == 550.0
    assert gasolina["custo_veiculo_mais_barato_rs"] == pytest.approx(541.67)
    assert gasolina["botijao_rs"] == 115.0
    assert gasolina["total_casa_mediana_rs"] == 665.0
    assert gasolina["total_casa_mais_barato_rs"] == pytest.approx(651.67)
    assert gasolina["total_casa_rs"] == 665.0
    assert gasolina["amostra_precos"] == 3
    assert gasolina["posto_mais_barato_pesquisado"]["cnpj"] == (
        CNPJ_A.replace(".", "").replace("/", "").replace("-", "")
    )
    etanol = por_cenario["etanol"]
    # 1000 km ÷ 8,4 km/l × R$ 4,30 + R$ 115 = R$ 626,90.
    assert etanol["total_casa_rs"] == pytest.approx(626.90)
    assert etanol["total_casa_mais_barato_rs"] == pytest.approx(610.0)

    botijao = resposta["botijao"]
    assert botijao["preco_mediana"] == 115.0
    assert botijao["custo_rs"] == 115.0
    assert botijao["revendas_pesquisadas"] == 2
    paridade = resposta["paridade_etanol_gasolina"]
    assert paridade["paridade_mediana"] == pytest.approx(4.3 / 6.6, abs=0.001)
    assert "70%" in paridade["regra_dos_70"]
    # Cenários lado a lado, sem indicação de combustível ou posto.
    texto = json.dumps(resposta, ensure_ascii=False).lower()
    assert "recomendacao" not in texto
    assert "recomendado" not in texto
    assert resposta["falhas_parciais"] == []
    assert resposta["alertas"]  # amostras pequenas sinalizadas
    fonte = resposta["fonte"]
    assert fonte["semana_referencia"] == "2026-12-14"
    assert "1000 km/mês" in fonte["metodo"]
    assert "botijão" in fonte["metodo"]


def test_cesta_premissas_informadas_gnv_diesel_e_mais_barato(
    base: Path,
) -> None:
    resposta = consultas.cesta_mensal(
        "Vitória, ES",
        km_por_mes=600,
        consumo_gasolina_km_l=10,
        consumo_etanol_km_l=7,
        consumo_gnv_km_m3=12,
        consumo_diesel_km_l=15,
        botijoes_por_mes=2,
        base_preco="mais_barato_pesquisado",
        caminho_base=base,
    )
    premissas = resposta["premissas"]
    assert premissas["origem_km_por_mes"] == "informado na consulta"
    assert premissas["base_preco"] == "mais_barato_pesquisado"
    por_cenario = cenarios(resposta)
    assert set(por_cenario) == {"gasolina", "etanol", "gnv", "diesel"}
    # Botijão pelo mais barato: 2 × R$ 110 = R$ 220 em todos os totais.
    assert resposta["botijao"]["custo_rs"] == 220.0
    assert resposta["botijao"]["custo_mediana_rs"] == 230.0
    # Gasolina: 600 ÷ 10 × 6,50 + 220 = 610; mediana: 60 × 6,60 + 230.
    assert por_cenario["gasolina"]["total_casa_rs"] == 610.0
    assert por_cenario["gasolina"]["total_casa_mediana_rs"] == 626.0
    # GNV: 600 ÷ 12 m³ × R$ 4,00 + 220 = 420.
    gnv = por_cenario["gnv"]
    assert gnv["unidade_quantidade"] == "m³"
    assert gnv["quantidade_mes"] == 50
    assert gnv["total_casa_rs"] == 420.0
    # Diesel S10 (padrão declarado): 600 ÷ 15 × 7,00 + 220 = 500.
    diesel = por_cenario["diesel"]
    assert diesel["produto"]["codigo"] == "diesel_s10"
    assert diesel["total_casa_rs"] == 500.0

    derivado = consultas.cesta_mensal(
        "Vitória, ES", consumo_gasolina_km_l=10, caminho_base=base
    )
    assert derivado["premissas"]["consumo_etanol_km_l"] == pytest.approx(7.0)
    assert "70%" in derivado["premissas"]["origem_consumo_etanol_km_l"]

    s500 = consultas.cesta_mensal(
        "Vitória, ES", consumo_diesel_km_l=15, tipo_diesel="diesel_s500",
        caminho_base=base,
    )
    assert cenarios(s500)["diesel"]["produto"]["codigo"] == "diesel_s500"
    assert cenarios(s500)["diesel"]["preco_mediana"] == pytest.approx(7.0)


def test_cesta_falha_parcial_sem_estimativa(base: Path) -> None:
    resposta = consultas.cesta_mensal(
        "Campinas, SP",
        consumo_gnv_km_m3=12,
        consumo_diesel_km_l=15,
        caminho_base=base,
    )
    por_cenario = cenarios(resposta)
    assert por_cenario["gasolina"]["disponivel"] is True
    for nome in ("gnv", "diesel"):
        cenario = por_cenario[nome]
        assert cenario["disponivel"] is False
        assert cenario["total_casa_rs"] is None
        assert "preco_mediana" not in cenario
        assert "sem preço estimado" in cenario["motivo"]
    assert {item["cenario"] for item in resposta["produtos_sem_amostra"]} == {
        "gnv", "diesel",
    }
    assert len(resposta["falhas_parciais"]) == 2
    assert resposta["botijao"]["custo_rs"] == 100.0

    fora = consultas.cesta_mensal("Serra, ES", caminho_base=base)
    assert "não está na amostra" in fora["erro"]
    assert fora["premissas"]["km_por_mes"] == 1000
    assert "Vitória" in fora["cidades_da_uf_na_amostra"]
    assert "fonte" in fora


def test_cesta_comparacao_outra_cidade_mesma_semana(base: Path) -> None:
    resposta = consultas.cesta_mensal(
        "Vitória, ES", cidade_comparacao="Campinas, SP", caminho_base=base
    )
    comparacao = resposta["comparacao_outra_cidade"]
    assert comparacao["disponivel"] is True
    assert comparacao["semana_referencia"] == "2026-12-14"
    diferencas = {
        item["cenario"]: item
        for item in comparacao["diferencas_por_cenario"]
    }
    # Campinas: 1000 ÷ 12 × 6,10 + 100 = 608,33; Vitória: 665,00.
    gasolina = diferencas["gasolina"]
    assert gasolina["total_casa_comparacao_rs"] == pytest.approx(608.33)
    assert gasolina["total_casa_cidade_rs"] == 665.0
    assert gasolina["diferenca_comparacao_menos_cidade_rs"] == (
        pytest.approx(-56.67)
    )
    assert comparacao["diferenca_botijao"][
        "diferenca_comparacao_menos_cidade_rs"
    ] == -15.0

    mesma = consultas.cesta_mensal(
        "Vitória, ES", cidade_comparacao="Vitória, ES", caminho_base=base
    )
    assert mesma["comparacao_outra_cidade"]["disponivel"] is False
    assert mesma["falhas_parciais"]


def test_cesta_variacoes_semana_anterior_e_ano_anterior(base: Path) -> None:
    resposta = consultas.cesta_mensal("Vitória, ES", caminho_base=base)
    variacoes = resposta["variacoes_cesta"]

    anterior = variacoes["semana_anterior"]
    assert anterior["disponivel"] is True
    assert anterior["semana_comparada"] == "2026-12-07"
    assert anterior["intervalo_dias"] == 7
    diferencas = {
        item["cenario"]: item for item in anterior["diferencas_por_cenario"]
    }
    # Semana anterior: 1000 ÷ 12 × 6,40 + 105 = 638,33; atual: 665,00.
    assert diferencas["gasolina"]["total_casa_semana_anterior_rs"] == (
        pytest.approx(638.33)
    )
    assert diferencas["gasolina"][
        "diferenca_atual_menos_semana_anterior_rs"
    ] == pytest.approx(26.67)
    assert anterior["diferenca_botijao"][
        "diferenca_atual_menos_semana_anterior_rs"
    ] == 10.0

    ano = variacoes["mesmo_mes_ano_anterior"]
    assert ano["disponivel"] is True
    assert ano["base_comparacao"] == "agregado_mensal"
    assert ano["ano_mes_comparado"] == "2025-12"
    diferencas_ano = {
        item["cenario"]: item for item in ano["diferencas_por_cenario"]
    }
    # Agregado de 2025-12: 1000 ÷ 12 × 5,60 + 95 = 561,67; atual: 665,00.
    assert diferencas_ano["gasolina"][
        "total_casa_mesmo_mes_ano_anterior_rs"
    ] == pytest.approx(561.67)
    assert diferencas_ano["gasolina"][
        "diferenca_atual_menos_mesmo_mes_ano_anterior_rs"
    ] == pytest.approx(103.33)
    cenario_ano = cenarios(ano)["gasolina"]
    assert cenario_ano["origem_precos"] == "agregado_mensal"
    assert cenario_ano["posto_mais_barato_pesquisado"] is None


def test_cesta_premissas_invalidas(base: Path) -> None:
    for kwargs in (
        {"km_por_mes": 0},
        {"km_por_mes": -10},
        {"consumo_gasolina_km_l": 0},
        {"consumo_gnv_km_m3": -1},
        {"botijoes_por_mes": -1},
        {"base_preco": "media"},
        {"tipo_diesel": "gasolina_c", "consumo_diesel_km_l": 15},
    ):
        resposta = consultas.cesta_mensal(
            "Vitória, ES", caminho_base=base, **kwargs
        )
        assert "erro" in resposta, kwargs
        assert "fonte" in resposta

    sem_botijao = consultas.cesta_mensal(
        "Vitória, ES", botijoes_por_mes=0, caminho_base=base
    )
    assert sem_botijao["botijao"]["incluido"] is False
    assert cenarios(sem_botijao)["gasolina"]["total_casa_rs"] == 550.0


def test_cesta_exportacao_markdown_csv_e_parcial(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", str(base))
    markdown = server.cesta_mensal(
        "Vitória, ES", cidade_comparacao="Campinas, SP", formato="markdown"
    )
    assert markdown["formato"] == "markdown"
    assert markdown["parcial"] is False
    conteudo = markdown["conteudo"]
    assert "cesta mensal" in conteudo.lower()
    assert "premissas.km_por_mes" in conteudo
    assert "padrão declarado" in conteudo
    assert "Cenários" in conteudo
    assert "Comparação — diferenças por cenário" in conteudo
    assert "Variação — semana anterior" in conteudo
    assert "ANP" in conteudo
    assert "2026-12-14" in conteudo

    csv_resposta = server.cesta_mensal("Vitória, ES", formato="csv")
    assert csv_resposta["formato"] == "csv"
    cabecalho = next(
        linha for linha in csv_resposta["conteudo"].splitlines()
        if linha.startswith("secao,")
    )
    assert "premissas.km_por_mes" in cabecalho
    assert "Cenários" in csv_resposta["conteudo"]
    assert "# Fonte oficial:" in csv_resposta["conteudo"]

    parcial = server.cesta_mensal(
        "Campinas, SP", consumo_gnv_km_m3=12, formato="markdown"
    )
    assert parcial["parcial"] is True
    assert "sem amostra" in parcial["conteudo"].lower()
    assert "Aviso" in parcial["conteudo"]
