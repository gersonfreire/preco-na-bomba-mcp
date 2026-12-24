"""Comparações e rankings (item 6) sobre base sintética, sem internet.

A base tem capitais com amostra suficiente para ranquear (São Paulo,
Curitiba e Rio de Janeiro, 5 revendas cada) e recortes pequenos de propósito
(Vitória, Belo Horizonte e Campinas), para conferir que amostra pequena é
sinalizada e fica fora do ranking em vez de virar manchete.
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


_contador = 0


def proximo_cnpj() -> str:
    global _contador
    _contador += 1
    return cnpj_sintetico(f"{100000000000 + _contador * 10000:012d}")


def linha(municipio: str, uf: str, preco: str, bandeira: str = "BRANCA") -> str:
    campos = {
        "Regiao - Sigla": "SE",
        "Estado - Sigla": uf,
        "Municipio": municipio,
        "Revenda": f"POSTO {municipio} {preco} LTDA",
        "CNPJ da Revenda": proximo_cnpj(),
        "Nome da Rua": "AVENIDA EXEMPLO",
        "Numero Rua": "100",
        "Complemento": "",
        "Bairro": "CENTRO",
        "Cep": "29000-000",
        "Produto": "GASOLINA",
        "Data da Coleta": "15/12/2026",
        "Valor de Venda": preco,
        "Valor de Compra": "",
        "Unidade de Medida": "R$ / litro",
        "Bandeira": bandeira,
    }
    return ";".join(campos[coluna] for coluna in COLUNAS_ESPERADAS)


def csv_anp(*linhas: str) -> bytes:
    texto = "\r\n".join([";".join(COLUNAS_ESPERADAS), *linhas]) + "\r\n"
    return b"\xef\xbb\xbf" + texto.encode("utf-8")


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = tmp_path_factory.mktemp("base-comparacoes")
    linhas: list[str] = []
    # São Paulo/SP: 5 revendas, média 6,08; branca mais barata que bandeirada.
    linhas += [
        linha("SAO PAULO", "SP", "5,80"),
        linha("SAO PAULO", "SP", "6,00"),
        linha("SAO PAULO", "SP", "6,10", "Shell"),
        linha("SAO PAULO", "SP", "6,20", "Shell"),
        linha("SAO PAULO", "SP", "6,30", "Ipiranga"),
    ]
    # Curitiba/PR: 5 revendas, média 6,20.
    linhas += [linha("CURITIBA", "PR", "6,20", "Shell") for _ in range(5)]
    # Rio de Janeiro/RJ: 5 revendas, média 6,90.
    linhas += [linha("RIO DE JANEIRO", "RJ", "6,90", "Ipiranga") for _ in range(5)]
    # Vitória/ES: 3 revendas, média 6,60 — amostra pequena.
    linhas += [
        linha("VITORIA", "ES", "6,40"),
        linha("VITORIA", "ES", "6,60", "Shell"),
        linha("VITORIA", "ES", "6,80", "Ipiranga"),
    ]
    # Belo Horizonte/MG: 2 revendas — amostra pequena.
    linhas += [linha("BELO HORIZONTE", "MG", "6,40") for _ in range(2)]
    # Campinas/SP: 1 revenda, fora da amostra mínima de qualquer ranking.
    linhas += [linha("CAMPINAS", "SP", "6,30")]
    arquivo = pasta / "ultimas-4-semanas.csv"
    arquivo.write_bytes(csv_anp(*linhas))
    destino = pasta / "dados" / "precos.db"
    executar_ingestao(destino=destino, arquivos_locais=[arquivo])
    return destino


def test_comparar_cidades_mesma_semana_e_ranking_so_elegivel(base: Path) -> None:
    resposta = consultas.comparar_cidades(
        "gasolina",
        ["Vitória, ES", "São Paulo, SP", "Rio de Janeiro, RJ", "Curitiba, PR"],
        caminho_base=base,
    )
    assert resposta["semana_referencia"] == "2026-12-14"
    cidades = {item["municipio"]: item for item in resposta["cidades"]}
    assert cidades["São Paulo"]["media"] == pytest.approx(6.08)
    assert cidades["São Paulo"]["posicao_ranking"] == 1
    assert cidades["Curitiba"]["posicao_ranking"] == 2
    assert cidades["Rio de Janeiro"]["posicao_ranking"] == 3
    # Vitória tem média menor que a do Rio, mas amostra pequena: sem posição.
    assert cidades["Vitória"]["amostra_pequena"] is True
    assert cidades["Vitória"]["posicao_ranking"] is None
    assert cidades["Vitória"]["diferenca_vs_menor_media"]["diferenca_rs"] == (
        pytest.approx(0.52)
    )
    assert resposta["mais_barata_elegivel"]["municipio"] == "São Paulo"
    assert resposta["mais_cara_elegivel"]["municipio"] == "Rio de Janeiro"
    assert resposta["amplitude_entre_elegiveis"]["diferenca_rs"] == pytest.approx(0.82)
    assert any("Vitória" in alerta for alerta in resposta["alertas"])
    assert cidades["São Paulo"]["posto_mais_barato"]["cruzamento_sugerido"][
        "projeto_irmao"
    ] == "mcp-portal-transparencia"
    assert resposta["cruzamentos_sugeridos"]
    assert resposta["fonte"]["amostra"] == 18


def test_comparar_cidades_falha_parcial_e_erros(base: Path) -> None:
    resposta = consultas.comparar_cidades(
        "gasolina_c",
        ["São Paulo, SP", "Curitiba, PR", "Manaus, AM", "Cidade Inventada, ES"],
        caminho_base=base,
    )
    assert [item["municipio"] for item in resposta["cidades"]] == [
        "São Paulo",
        "Curitiba",
    ]
    assert resposta["cidades_sem_dado"][0]["municipio"] == "Manaus"
    assert resposta["cidades_nao_resolvidas"]
    assert len(resposta["falhas_parciais"]) == 2

    poucas = consultas.comparar_cidades(
        "gasolina_c", ["São Paulo, SP"], caminho_base=base
    )
    assert "erro" in poucas and "fonte" in poucas

    sem_par = consultas.comparar_cidades(
        "gasolina_c", ["São Paulo, SP", "Manaus, AM"], caminho_base=base
    )
    assert "erro" in sem_par
    assert sem_par["cidades_sem_dado"][0]["municipio"] == "Manaus"


def test_ranking_capitais_e_ufs_com_posicao_da_cidade(base: Path) -> None:
    resposta = consultas.ranking_ufs_capitais(
        "gasolina_c", recorte="ambos", cidade="Vitória, ES", caminho_base=base
    )
    capitais = resposta["rankings"]["capitais"]
    assert [item["municipio"] for item in capitais["ranking"]] == [
        "São Paulo",
        "Curitiba",
        "Rio de Janeiro",
    ]
    excluidas = {
        item["municipio"] for item in capitais["excluidos_amostra_pequena"]
    }
    assert {"Vitória", "Belo Horizonte"} <= excluidas
    assert all(
        item["posicao"] is None
        for item in capitais["excluidos_amostra_pequena"]
    )
    assert capitais["extremos"]["mais_baratos"][0]["municipio"] == "São Paulo"
    assert capitais["extremos"]["mais_caros"][0]["municipio"] == "Rio de Janeiro"

    ufs = resposta["rankings"]["ufs"]
    # SP soma São Paulo e Campinas: 6 preços, média ponderada pela amostra.
    assert ufs["ranking"][0]["uf"] == "SP"
    assert ufs["ranking"][0]["amostra_postos"] == 6
    assert ufs["ranking"][0]["municipios_amostrados"] == 2
    assert {item["uf"] for item in ufs["excluidos_amostra_pequena"]} == {"ES", "MG"}

    cidade = resposta["cidade"]
    assert cidade["disponivel"] is True
    assert cidade["amostra_pequena"] is True
    assert cidade["posicoes"]["capitais"] is None
    assert cidade["posicoes"]["ufs"] is None
    assert cidade["diferenca_vs_media_nacional"]["diferenca_rs"] > 0
    assert resposta["falhas_parciais"]
    assert resposta["fonte"]["metodo"]


def test_ranking_cidade_capital_elegivel_e_recorte_invalido(base: Path) -> None:
    resposta = consultas.ranking_ufs_capitais(
        "gasolina", cidade="Curitiba, PR", caminho_base=base
    )
    assert resposta["recorte"] == "capitais"
    assert resposta["cidade"]["posicoes"]["capitais"] == {"posicao": 2, "de": 3}

    invalido = consultas.ranking_ufs_capitais(
        "gasolina", recorte="bairros", caminho_base=base
    )
    assert "erro" in invalido and "fonte" in invalido


def test_dispersao_local_extremos_quartis_e_economia(base: Path) -> None:
    resposta = consultas.dispersao_local(
        "gasolina", "São Paulo, SP", litros_tanque=40, caminho_base=base
    )
    assert resposta["minimo"] == 5.8
    assert resposta["maximo"] == 6.3
    dispersao = resposta["dispersao"]
    assert dispersao["diferenca_max_min_rs"] == pytest.approx(0.5)
    assert dispersao["percentil_25"] == pytest.approx(6.0)
    assert dispersao["percentil_75"] == pytest.approx(6.2)
    assert dispersao["amplitude_interquartil_rs"] == pytest.approx(0.2)
    economia = resposta["economia_potencial"]
    assert economia["do_mais_caro_para_o_mais_barato"]["por_tanque_rs"] == (
        pytest.approx(20.0)
    )
    # Premissa declarada: 4 tanques de 40 litros por mês.
    assert economia["premissas"]["quantidade_mes"] == 160
    assert economia["do_mais_caro_para_o_mais_barato"]["por_mes_rs"] == (
        pytest.approx(80.0)
    )
    assert resposta["posto_mais_barato"]["cruzamento_sugerido"][
        "identificador"
    ]["tipo"] == "cnpj"
    assert resposta["cruzamentos_sugeridos"]
    assert resposta["fonte"]["amostra"] == 5

    mensal = consultas.dispersao_local(
        "gasolina", "São Paulo, SP", litros_mes=100, caminho_base=base
    )
    assert mensal["economia_potencial"]["premissas"]["quantidade_mes"] == 100
    assert mensal["economia_potencial"]["do_mais_caro_para_o_mais_barato"][
        "por_mes_rs"
    ] == pytest.approx(50.0)


def test_dispersao_amostra_pequena_e_unica(base: Path) -> None:
    vitoria = consultas.dispersao_local(
        "gasolina", "Vitória, ES", caminho_base=base
    )
    assert vitoria["amostra_pequena"] is True
    assert vitoria["alertas"]
    assert vitoria["dispersao"]["diferenca_max_min_rs"] == pytest.approx(0.4)

    campinas = consultas.dispersao_local(
        "gasolina", "Campinas, SP", caminho_base=base
    )
    assert campinas["economia_potencial"] is None
    assert "Só uma revenda" in campinas["motivo_sem_economia"]

    invalido = consultas.dispersao_local(
        "gasolina", "Vitória, ES", litros_tanque=0, caminho_base=base
    )
    assert "erro" in invalido


def test_bandeira_vs_branca_cidade_e_por_bandeira(base: Path) -> None:
    resposta = consultas.bandeira_vs_branca(
        "gasolina", cidade="São Paulo, SP", caminho_base=base
    )
    assert resposta["bandeira_branca"]["media"] == pytest.approx(5.9)
    assert resposta["bandeira_branca"]["amostra_postos"] == 2
    assert resposta["bandeiradas"]["media"] == pytest.approx(6.2)
    comparacao = resposta["comparacao"]
    assert comparacao["leitura"] == "branca_mais_barata_na_media"
    assert comparacao["diferenca_media_branca_menos_bandeiradas"][
        "diferenca_rs"
    ] == pytest.approx(-0.3)
    # Grupo branco com 2 postos: confiança declarada como baixa.
    assert comparacao["confianca_amostra"] == "baixa_amostra_pequena"
    por_bandeira = {item["bandeira"]: item for item in resposta["por_bandeira"]}
    assert por_bandeira["BRANCA"]["bandeira_branca"] is True
    assert por_bandeira["Shell"]["amostra_postos"] == 2
    # Nenhuma bandeira atinge a amostra mínima: ninguém recebe posição.
    assert all(
        item["posicao_ranking"] is None for item in resposta["por_bandeira"]
    )
    assert resposta["bandeira_branca"]["posto_mais_barato"][
        "cruzamento_sugerido"
    ]["projeto_irmao"] == "mcp-portal-transparencia"
    assert resposta["fonte"]["amostra"] == 5


def test_bandeira_vs_branca_uf_sem_grupo_e_brasil(base: Path) -> None:
    curitiba = consultas.bandeira_vs_branca(
        "gasolina", cidade="Curitiba, PR", caminho_base=base
    )
    # Só bandeiradas na amostra: comparação declarada como impossível.
    assert curitiba["bandeira_branca"] is None
    assert curitiba["comparacao"] is None
    assert curitiba["falhas_parciais"]

    brasil = consultas.bandeira_vs_branca("gasolina", caminho_base=base)
    assert brasil["recorte"] == {"tipo": "brasil"}
    assert brasil["amostra_postos"] == 21
    assert brasil["comparacao"] is not None
    # Shell e Ipiranga têm amostra suficiente no Brasil e recebem posição.
    posicoes = {
        item["bandeira"]: item["posicao_ranking"]
        for item in brasil["por_bandeira"]
    }
    assert posicoes["Shell"] is not None
    assert posicoes["Ipiranga"] is not None
