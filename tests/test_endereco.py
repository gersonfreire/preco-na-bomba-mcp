"""Filtro por bairro/rua/trecho do endereço, sobre base sintética.

Nenhum teste acessa a internet: a base nasce de CSV sintético no formato
medido da ANP, ingerido pelo próprio pipeline, com bairros e ruas variados
(com e sem acento na grafia da fonte).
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


CNPJS = [cnpj_sintetico(f"10{i:04d}000001") for i in range(1, 7)]


def linha(**mudancas: str) -> str:
    campos = {
        "Regiao - Sigla": "SE",
        "Estado - Sigla": "ES",
        "Municipio": "VITORIA",
        "Revenda": "POSTO A LTDA",
        "CNPJ da Revenda": CNPJS[0],
        "Nome da Rua": "AVENIDA NOSSA SENHORA DA PENHA",
        "Numero Rua": "100",
        "Complemento": "",
        "Bairro": "PRAIA DO CANTO",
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


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = tmp_path_factory.mktemp("base-endereco")
    arquivo = pasta / "ultimas-4-semanas.csv"
    arquivo.write_bytes(
        csv_anp(
            linha(),
            linha(
                Revenda="POSTO B LTDA",
                **{
                    "CNPJ da Revenda": CNPJS[1],
                    "Nome da Rua": "RUA DAS PALMEIRAS",
                    "Numero Rua": "200",
                    "Bairro": "JARDIM CAMBURI",
                    "Valor de Venda": "6,40",
                    "Bandeira": "Shell",
                },
            ),
            linha(
                Revenda="POSTO C LTDA",
                **{
                    "CNPJ da Revenda": CNPJS[2],
                    "Nome da Rua": "AVENIDA FERNANDO FERRARI",
                    "Numero Rua": "300",
                    "Bairro": "JARDIM CAMBURI",
                    "Valor de Venda": "6,60",
                    "Bandeira": "Ipiranga",
                },
            ),
            linha(
                Revenda="POSTO D LTDA",
                **{
                    "CNPJ da Revenda": CNPJS[3],
                    "Nome da Rua": "RUA JOSE DE ANCHIETA",
                    "Numero Rua": "400",
                    "Bairro": "CENTRO",
                    "Valor de Venda": "6,30",
                },
            ),
            linha(
                Revenda="POSTO E LTDA",
                **{
                    "CNPJ da Revenda": CNPJS[4],
                    "Nome da Rua": "AVENIDA BEIRA MAR",
                    "Numero Rua": "500",
                    "Bairro": "PRAIA DO CANTO",
                    "Valor de Venda": "6,70",
                },
            ),
            linha(
                Revenda="POSTO F LTDA",
                **{
                    "CNPJ da Revenda": CNPJS[5],
                    "Nome da Rua": "RUA DAS FLORES",
                    "Numero Rua": "600",
                    "Bairro": "SÃO PEDRO",
                    "Valor de Venda": "6,20",
                },
            ),
        )
    )
    destino = pasta / "dados" / "precos.db"
    executar_ingestao(destino=destino, arquivos_locais=[arquivo])
    return destino


def test_postos_por_bairro_ordem_amostra_e_cruzamento(base: Path) -> None:
    resposta = consultas.postos_mais_baratos(
        "gasolina_c", "Vitória, ES", trecho_endereco="Jardim Camburi",
        caminho_base=base,
    )
    assert [p["preco"] for p in resposta["postos"]] == [6.4, 6.6]
    assert [p["posicao"] for p in resposta["postos"]] == [1, 2]
    assert all(
        p["endereco"]["bairro"] == "JARDIM CAMBURI" for p in resposta["postos"]
    )
    assert resposta["amostra_postos"] == 2
    assert resposta["amostra_cidade"] == 6
    assert resposta["retornados"] == 2
    assert resposta["mediana_cidade"] == pytest.approx(6.45)
    assert resposta["mediana_trecho"] == pytest.approx(6.5)
    assert resposta["mais_caro_da_amostra"] == 6.6
    assert resposta["mais_caro_cidade"] == 6.7
    filtro = resposta["filtro_endereco"]
    assert filtro["trecho"] == "Jardim Camburi"
    assert filtro["tipo"] == "textual"
    assert filtro["postos_cidade_pesquisados"] == 6
    assert filtro["postos_que_casaram"] == 2
    assert "não é recorte geográfico" in filtro["observacao"]
    assert resposta["fonte"]["amostra"] == 2
    assert resposta["fonte"]["semana_referencia"] == "2026-12-14"
    assert resposta["alertas"]  # amostra pequena do recorte sinalizada
    cruzamento = resposta["postos"][0]["cruzamento_sugerido"]
    assert cruzamento["projeto_irmao"] == "mcp-portal-transparencia"
    assert cruzamento["identificador"]["tipo"] == "cnpj"
    texto = json.dumps(resposta, ensure_ascii=False).lower()
    assert "distância" not in texto
    assert "raio" not in texto
    assert "mais perto" not in texto


def test_trecho_parcial_acento_e_abreviacao(base: Path) -> None:
    parcial = consultas.postos_mais_baratos(
        "gasolina_c", "Vitória, ES", trecho_endereco="cambur", caminho_base=base
    )
    assert parcial["amostra_postos"] == 2

    # Consulta com acento sobre grafia sem acento da fonte, e o contrário.
    com_acento = consultas.postos_mais_baratos(
        "gasolina_c", "Vitória, ES", trecho_endereco="José de Anchieta",
        caminho_base=base,
    )
    assert [p["revenda"] for p in com_acento["postos"]] == ["POSTO D LTDA"]
    sem_acento = consultas.postos_mais_baratos(
        "gasolina_c", "Vitória, ES", trecho_endereco="sao pedro",
        caminho_base=base,
    )
    assert [p["revenda"] for p in sem_acento["postos"]] == ["POSTO F LTDA"]

    abreviado = consultas.postos_mais_baratos(
        "gasolina_c", "Vitória, ES",
        trecho_endereco="Av. Nossa Senhora da Penha", caminho_base=base,
    )
    assert [p["revenda"] for p in abreviado["postos"]] == ["POSTO A LTDA"]


def test_trecho_sem_casamento_sugere_bairros_e_ruas_da_amostra(base: Path) -> None:
    resposta = consultas.postos_mais_baratos(
        "gasolina_c", "Vitória, ES", trecho_endereco="Itaparica",
        caminho_base=base,
    )
    assert resposta["postos"] == []
    assert resposta["amostra_postos"] == 0
    assert resposta["amostra_cidade"] == 6
    assert resposta["retornados"] == 0
    assert resposta["mais_caro_da_amostra"] is None
    assert "nenhum" in resposta["alertas"][0].lower()
    sugestoes = resposta["sugestoes_endereco"]
    assert sugestoes
    bairros = {s["trecho"]: s for s in sugestoes if s["tipo"] == "bairro"}
    assert bairros["JARDIM CAMBURI"]["postos_pesquisados"] == 2
    assert bairros["PRAIA DO CANTO"]["postos_pesquisados"] == 2
    assert any(s["tipo"] == "rua" for s in sugestoes)
    assert resposta["fonte"]["amostra"] == 0
    assert resposta["fonte"]["semana_referencia"] == "2026-12-14"


def test_trecho_vazio_sem_filtro_e_pontuacao_erro_claro(base: Path) -> None:
    for vazio in (None, "", "   "):
        resposta = consultas.postos_mais_baratos(
            "gasolina_c", "Vitória, ES", trecho_endereco=vazio, caminho_base=base
        )
        assert resposta["amostra_postos"] == 6
        assert "filtro_endereco" not in resposta

    erro = consultas.postos_mais_baratos(
        "gasolina_c", "Vitória, ES", trecho_endereco="---", caminho_base=base
    )
    assert "Trecho de endereço inválido" in erro["erro"]
    assert "fonte" in erro


def test_preco_atual_por_trecho(base: Path) -> None:
    resposta = consultas.preco_atual(
        "gasolina", cidade="Vitória, ES", trecho_endereco="jardim camburi",
        caminho_base=base,
    )
    assert resposta["media"] == pytest.approx(6.5)
    assert resposta["mediana"] == pytest.approx(6.5)
    assert resposta["minimo"] == 6.4
    assert resposta["maximo"] == 6.6
    assert resposta["amostra_postos"] == 2
    assert resposta["amostra_cidade"] == 6
    assert resposta["filtro_endereco"]["postos_que_casaram"] == 2
    assert resposta["fonte"]["amostra"] == 2
    assert resposta["alertas"]
    for periodo in ("semana_anterior", "mes_anterior", "ano_anterior"):
        assert resposta["variacoes"][periodo]["disponivel"] is False
        assert "trecho de endereço" in resposta["variacoes"][periodo]["motivo"]


def test_preco_atual_trecho_exige_cidade_e_sem_casamento_explica(base: Path) -> None:
    sem_cidade = consultas.preco_atual(
        "gasolina", trecho_endereco="Jardim Camburi", caminho_base=base
    )
    assert "informe também a cidade" in sem_cidade["erro"]
    assert "fonte" in sem_cidade

    sem_casamento = consultas.preco_atual(
        "gasolina", cidade="Vitória, ES", trecho_endereco="Itaparica",
        caminho_base=base,
    )
    assert "Nenhum posto pesquisado" in sem_casamento["erro"]
    assert sem_casamento["amostra_cidade"] == 6
    assert sem_casamento["sugestoes_endereco"]
    assert sem_casamento["fonte"]["semana_referencia"] == "2026-12-14"
    assert sem_casamento["fonte"]["amostra"] == 0


def test_exportacao_com_trecho_markdown_e_csv(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", str(base))
    md = server.postos_mais_baratos(
        "gasolina_c", "Vitória, ES", limite=1,
        trecho_endereco="Jardim Camburi", formato="markdown",
    )
    assert md["parcial"] is True
    assert "1 de 2 postos" in md["aviso"]
    assert "| trecho_endereco | Jardim Camburi |" in md["conteudo"]
    assert "filtro_endereco.postos_que_casaram" in md["conteudo"]
    assert "## Postos (1)" in md["conteudo"]
    assert "## Fonte" in md["conteudo"]

    csv_resposta = server.postos_mais_baratos(
        "gasolina_c", "Vitória, ES", trecho_endereco="Itaparica", formato="csv"
    )
    assert csv_resposta["parcial"] is True
    assert "nenhum posto pesquisado" in csv_resposta["aviso"].lower()
    assert "Sugestões de endereço" in csv_resposta["conteudo"]
    assert "JARDIM CAMBURI" in csv_resposta["conteudo"]

    preco_md = server.preco_atual(
        "gasolina", cidade="Vitória, ES", trecho_endereco="Itaparica",
        formato="markdown",
    )
    assert preco_md["parcial"] is True
    assert "## Sugestões de endereço" in preco_md["conteudo"]
    assert "JARDIM CAMBURI" in preco_md["conteudo"]
