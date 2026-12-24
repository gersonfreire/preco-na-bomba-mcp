"""Histórico, variação e combinadas sobre base sintética, sem internet.

A base nasce da ingestão histórica de CSVs sintéticos com retenção curta de
detalhe (4 semanas), para exercitar agregado mensal, poda do detalhe e as
ferramentas combinadas do mesmo jeito que em produção.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from preco_na_bomba_mcp import consultas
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
CNPJS_SP = [cnpj_sintetico(f"20{i:04d}000001") for i in range(1, 6)]
CNPJS_BH = [cnpj_sintetico(f"30{i:04d}000001") for i in range(1, 3)]


def linha(**mudancas: str) -> str:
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
        "Produto": "GASOLINA",
        "Data da Coleta": "15/12/2026",
        "Valor de Venda": "6,50",
        "Valor de Compra": "",
        "Unidade de Medida": "R$ / litro",
        "Bandeira": "BRANCA",
    }
    campos.update(mudancas)
    return ";".join(campos[coluna] for coluna in COLUNAS_ESPERADAS)


def csv_anp(*linhas: str) -> bytes:
    texto = "\r\n".join([";".join(COLUNAS_ESPERADAS), *linhas]) + "\r\n"
    return b"\xef\xbb\xbf" + texto.encode("utf-8")


def gasolina_vitoria(data: str, precos: tuple[str, str, str]) -> list[str]:
    return [
        linha(**{"Data da Coleta": data, "Valor de Venda": precos[0]}),
        linha(
            Revenda="POSTO B LTDA",
            Bandeira="Shell",
            **{
                "CNPJ da Revenda": CNPJ_B,
                "Data da Coleta": data,
                "Valor de Venda": precos[1],
            },
        ),
        linha(
            Revenda="POSTO C LTDA",
            Bandeira="Ipiranga",
            **{
                "CNPJ da Revenda": CNPJ_C,
                "Data da Coleta": data,
                "Valor de Venda": precos[2],
            },
        ),
    ]


def outras_cidades(data: str, campinas: str, sao_paulo: str, bh: str) -> list[str]:
    linhas = [
        linha(
            Municipio="CAMPINAS",
            Revenda="POSTO F LTDA",
            **{
                "Estado - Sigla": "SP",
                "CNPJ da Revenda": CNPJ_F,
                "Data da Coleta": data,
                "Valor de Venda": campinas,
            },
        )
    ]
    for indice, cnpj in enumerate(CNPJS_SP, start=1):
        linhas.append(
            linha(
                Municipio="SAO PAULO",
                Revenda=f"POSTO SP {indice} LTDA",
                **{
                    "Estado - Sigla": "SP",
                    "CNPJ da Revenda": cnpj,
                    "Data da Coleta": data,
                    "Valor de Venda": sao_paulo,
                },
            )
        )
    for indice, cnpj in enumerate(CNPJS_BH, start=1):
        linhas.append(
            linha(
                Municipio="BELO HORIZONTE",
                Revenda=f"POSTO BH {indice} LTDA",
                **{
                    "Estado - Sigla": "MG",
                    "CNPJ da Revenda": cnpj,
                    "Data da Coleta": data,
                    "Valor de Venda": bh,
                },
            )
        )
    return linhas


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = tmp_path_factory.mktemp("base-historico")
    linhas: list[str] = []
    # Dezembro de 2025: vira agregado mensal (fora da retenção de detalhe).
    linhas += gasolina_vitoria("16/12/2025", ("6,00", "6,20", "6,40"))
    # Novembro de 2026: também agregado com a retenção de 4 semanas.
    linhas += gasolina_vitoria("17/11/2026", ("6,20", "6,40", "6,60"))
    linhas += outras_cidades("17/11/2026", "5,90", "6,00", "6,30")
    # Semana de 07/12/2026: detalhe.
    linhas += gasolina_vitoria("08/12/2026", ("6,40", "6,60", "6,80"))
    linhas += outras_cidades("08/12/2026", "6,00", "6,10", "6,20")
    # Semana de 14/12/2026: detalhe, com etanol, diesel S10 e GLP em Vitória.
    linhas += gasolina_vitoria("15/12/2026", ("6,40", "6,60", "6,80"))
    linhas.append(linha(**{"Data da Coleta": "16/12/2026", "Valor de Venda": "6,50"}))
    linhas += outras_cidades("15/12/2026", "6,30", "6,00", "6,40")
    linhas += [
        linha(Produto="ETANOL", **{"Valor de Venda": "4,20"}),
        linha(
            Revenda="POSTO B LTDA",
            Produto="ETANOL",
            Bandeira="Shell",
            **{"CNPJ da Revenda": CNPJ_B, "Valor de Venda": "4,40"},
        ),
        linha(Produto="DIESEL S10", **{"Valor de Venda": "7,10"}),
        linha(
            Revenda="POSTO B LTDA",
            Produto="DIESEL S10",
            Bandeira="Shell",
            **{"CNPJ da Revenda": CNPJ_B, "Valor de Venda": "7,30"},
        ),
        linha(
            Revenda="GAS D LTDA",
            Produto="GLP",
            Bandeira="Liquigas",
            **{
                "CNPJ da Revenda": CNPJ_D,
                "Valor de Venda": "110,00",
                "Unidade de Medida": "R$ / 13 kg",
            },
        ),
        linha(
            Revenda="GAS E LTDA",
            Produto="GLP",
            Bandeira="Ultragaz",
            **{
                "CNPJ da Revenda": CNPJ_E,
                "Valor de Venda": "120,00",
                "Unidade de Medida": "R$ / 13 kg",
            },
        ),
        # GLP em dezembro de 2025, para a variação anual pelo agregado.
        linha(
            Revenda="GAS D LTDA",
            Produto="GLP",
            Bandeira="Liquigas",
            **{
                "CNPJ da Revenda": CNPJ_D,
                "Valor de Venda": "100,00",
                "Unidade de Medida": "R$ / 13 kg",
                "Data da Coleta": "16/12/2025",
            },
        ),
        linha(
            Revenda="GAS E LTDA",
            Produto="GLP",
            Bandeira="Ultragaz",
            **{
                "CNPJ da Revenda": CNPJ_E,
                "Valor de Venda": "110,00",
                "Unidade de Medida": "R$ / 13 kg",
                "Data da Coleta": "16/12/2025",
            },
        ),
    ]
    arquivo = pasta / "historico.csv"
    arquivo.write_bytes(csv_anp(*linhas))
    destino = pasta / "dados" / "precos.db"
    metadados = executar_ingestao(
        destino=destino,
        arquivos_locais=[arquivo],
        historico=True,
        semanas_detalhe=4,
    )
    assert metadados["detalhe_desde"] == "2026-11-23"
    assert metadados["periodo_agregado"] == {"desde": "2025-12", "ate": "2026-12"}
    return destino


def test_historico_mensal_agregado_e_anual(base: Path) -> None:
    resposta = consultas.historico_preco(
        "gasolina", cidade="Vitória, ES", periodo="12_meses", caminho_base=base
    )
    assert resposta["agregacao"] == "mensal"
    pontos = {ponto["ano_mes"]: ponto for ponto in resposta["serie"]}
    assert pontos["2025-12"]["media"] == pytest.approx(6.2)
    assert pontos["2026-11"]["media"] == pytest.approx(6.4)
    assert pontos["2026-12"]["media"] == pytest.approx(6.617, abs=0.001)
    assert resposta["resumo"]["diferenca_pct"] == pytest.approx(6.72, abs=0.05)
    assert resposta["alertas"]  # menos meses guardados que os 12 pedidos
    assert "agregados mensais" in resposta["fonte"]["metodo"]


def test_historico_semanal_so_detalhe_retido(base: Path) -> None:
    resposta = consultas.historico_preco(
        "gasolina_c", cidade="Vitória, ES", periodo="52_semanas", caminho_base=base
    )
    assert [p["semana_referencia"] for p in resposta["serie"]] == [
        "2026-12-07",
        "2026-12-14",
    ]
    assert resposta["serie"][1]["variacao_periodo_anterior"]["diferenca_rs"] == (
        pytest.approx(0.033, abs=0.001)
    )
    assert any("historico-meses" in alerta for alerta in resposta["alertas"])


def test_preco_atual_variacoes_semana_mes_ano(base: Path) -> None:
    resposta = consultas.preco_atual("gasolina", cidade="Vitória, ES", caminho_base=base)
    variacoes = resposta["variacoes"]
    assert variacoes["semana_anterior"]["disponivel"] is True
    assert variacoes["mes_anterior"]["periodo_comparado"] == "2026-11"
    assert variacoes["mes_anterior"]["diferenca_rs"] == pytest.approx(0.233, abs=0.001)
    assert variacoes["ano_anterior"]["periodo_comparado"] == "2025-12"
    assert variacoes["ano_anterior"]["diferenca_pct"] == pytest.approx(6.99, abs=0.05)


def test_botijao_variacao_anual_pelo_agregado(base: Path) -> None:
    resposta = consultas.botijao_glp(cidade="Vitória, ES", caminho_base=base)
    ano = resposta["variacao_ano_anterior"]
    assert ano["disponivel"] is True
    assert ano["base_comparacao"] == "agregado_mensal"
    assert ano["diferenca_rs"] == pytest.approx(10.0)


def test_variacao_semana_cidades_e_capitais(base: Path) -> None:
    resposta = consultas.variacao_semana(
        "gasolina_c", recorte="cidades", amostra_minima=1, caminho_base=base
    )
    assert resposta["semana_referencia"] == "2026-12-14"
    assert resposta["semana_comparada"] == "2026-12-07"
    assert resposta["maiores_altas"][0]["municipio"] == "Campinas"
    assert resposta["maiores_altas"][0]["diferenca_pct"] == pytest.approx(5.0)
    assert resposta["maiores_quedas"][0]["municipio"] == "São Paulo"
    pareada = resposta["maiores_altas"][0]["comparacao_pareada"]
    assert pareada["revendas_nas_duas_semanas"] == 1

    capitais = consultas.variacao_semana(
        "gasolina_c", recorte="capitais", amostra_minima=1, caminho_base=base
    )
    municipios = {item["municipio"] for item in capitais["maiores_altas"]}
    assert "Campinas" not in municipios
    assert {"Vitória", "São Paulo", "Belo Horizonte"} <= municipios


def test_variacao_semana_amostra_minima_exclui(base: Path) -> None:
    resposta = consultas.variacao_semana("gasolina_c", caminho_base=base)
    # Só São Paulo tem 5 preços nas duas semanas; o resto é excluído e contado.
    assert resposta["recortes_comparados"] == 1
    assert resposta["recortes_excluidos_amostra_pequena"] >= 3
    assert resposta["maiores_quedas"][0]["municipio"] == "São Paulo"


def test_dossie_posto_bandeira_historico_e_falha_parcial(base: Path) -> None:
    resposta = consultas.dossie_posto(CNPJ_A, caminho_base=base)
    assert resposta["revenda"] == "POSTO A LTDA"
    assert resposta["presenca_na_base"]["semanas_com_coleta"] == 2
    gasolina = next(
        item
        for item in resposta["comparacao_bandeira"]
        if item["produto"]["codigo"] == "gasolina_c"
    )
    assert gasolina["mesma_bandeira_na_cidade"]["amostra_precos"] == 1
    assert gasolina["bandeiradas_na_cidade"]["media"] == pytest.approx(6.7)
    historico = resposta["historico_por_produto"]["gasolina_c"]
    assert [p["preco"] for p in historico["pontos"]] == [6.4, 6.5]
    assert historico["variacao_no_periodo"]["diferenca_rs"] == pytest.approx(0.1)
    assert resposta["falhas_parciais"]
    assert resposta["cruzamento_sugerido"]["projeto_irmao"] == (
        "mcp-portal-transparencia"
    )


def test_raio_x_cidade_secoes_ranking_e_falhas(base: Path) -> None:
    resposta = consultas.raio_x_cidade("Vitória, ES", caminho_base=base)
    assert resposta["semana_referencia"] == "2026-12-14"
    assert resposta["resumo_medias"]["gasolina_c"] == pytest.approx(6.633, abs=0.001)
    assert resposta["paridade_etanol_gasolina"]["recomendacao_pelas_medias"] == "etanol"
    gasolina = resposta["produtos"]["gasolina_c"]
    assert gasolina["ranking"]["posicao_nacional"] == 4
    assert gasolina["ranking"]["posicao_estadual"] == 1
    assert gasolina["tendencia_ultimas_semanas"]["semanas"] == 2
    assert resposta["produtos"]["gnv"]["disponivel"] is False
    assert resposta["falhas_parciais"]
    assert resposta["cruzamentos_sugeridos"]
    assert resposta["fonte"]["semana_referencia"] == "2026-12-14"


def test_governo_vs_bomba_comparavel_com_ressalvas(base: Path) -> None:
    resposta = consultas.preco_governo_vs_bomba(
        "diesel_s10",
        cidade="Vitória, ES",
        preco_governo=7.90,
        unidade_governo="R$ / litro",
        data_governo="2026-12-15",
        produto_governo="diesel s10",
        quantidade=10000,
        inclui_entrega=False,
        impostos_incluidos=True,
        fonte_governo="item de contrato informado na chamada",
        caminho_base=base,
    )
    assert resposta["comparavel"] is True
    assert resposta["comparacao"]["referencia_mercado"] == pytest.approx(7.2)
    assert resposta["comparacao"]["diferenca_pct"] == pytest.approx(9.72, abs=0.01)
    assert resposta["comparacao"]["leitura"] == "acima_da_referencia"
    assert "não é, sozinha, prova" in resposta["comparacao"]["aviso"]


def test_governo_vs_bomba_recusa_sem_forcar_numero(base: Path) -> None:
    sem_preco = consultas.preco_governo_vs_bomba(
        "diesel_s10", cidade="Vitória, ES", cnpj=CNPJ_A, caminho_base=base
    )
    assert sem_preco["comparavel"] is False
    assert "comparacao" not in sem_preco
    assert sem_preco["motivos_recusa"]
    assert sem_preco["cruzamento_sugerido"]["projeto_irmao"] == (
        "mcp-portal-transparencia"
    )

    lote = consultas.preco_governo_vs_bomba(
        "diesel_s10",
        cidade="Vitória, ES",
        preco_governo=79000,
        unidade_governo="lote",
        data_governo="2025-01-10",
        produto_governo="gasolina",
        inclui_entrega=True,
        impostos_incluidos=False,
        caminho_base=base,
    )
    assert lote["comparavel"] is False
    assert "comparacao" not in lote
    assert len(lote["motivos_recusa"]) >= 4
    status = {c["criterio"]: c["status"] for c in lote["criterios_comparabilidade"]}
    assert status["mesma_unidade"] == "nao_atendido"
    assert status["mesmo_periodo"] == "nao_atendido"


def test_cobertura_mostra_historico(base: Path) -> None:
    resposta = consultas.cobertura_e_metodologia(caminho_base=base)
    historico = resposta["historico"]
    assert historico["periodo_agregado"] == {"desde": "2025-12", "ate": "2026-12"}
    assert "2025-12" in historico["meses_agregados"]
    assert resposta["carga"]["retencao_detalhe_semanas"] == 4
