"""Cartão semanal compartilhável da cidade, sobre base sintética.

Nenhum teste acessa a internet: a base nasce de CSV sintético no formato
medido da ANP, ingerido pelo próprio pipeline. Vitória tem 6 postos de
gasolina (amostra normal) e 2 revendas de GLP (amostra pequena); Serra não
está na amostra.
"""

from __future__ import annotations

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


CNPJS = [cnpj_sintetico(f"{200000000000 + i * 11111111111:012d}"[:12]) for i in range(10)]


def linha(indice: int, preco: str, **mudancas: str) -> str:
    campos = {
        "Regiao - Sigla": "SE",
        "Estado - Sigla": "ES",
        "Municipio": "VITORIA",
        "Revenda": f"POSTO {indice} LTDA",
        "CNPJ da Revenda": CNPJS[indice],
        "Nome da Rua": "AVENIDA EXEMPLO",
        "Numero Rua": str(100 + indice),
        "Complemento": "",
        "Bairro": "CENTRO",
        "Cep": "29000-000",
        "Produto": "GASOLINA",
        "Data da Coleta": "15/12/2026",
        "Valor de Venda": preco,
        "Valor de Compra": "",
        "Unidade de Medida": "R$ / litro",
        "Bandeira": "BRANCA",
    }
    campos.update(mudancas)
    return ";".join(campos[coluna] for coluna in COLUNAS_ESPERADAS)


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = tmp_path_factory.mktemp("base-cartao")
    precos = ["6,29", "6,39", "6,44", "6,44", "6,49", "6,59"]
    linhas = [linha(i, preco) for i, preco in enumerate(precos)]
    linhas += [
        linha(
            6, "110,00", Revenda="GAS SEIS LTDA", Produto="GLP",
            **{"Unidade de Medida": "R$ / 13 kg", "Bandeira": "Liquigas"},
        ),
        linha(
            7, "120,00", Revenda="GAS SETE LTDA", Produto="GLP",
            **{"Unidade de Medida": "R$ / 13 kg", "Bandeira": "Ultragaz"},
        ),
        # Nome de revenda longo: o cartão corta o nome, nunca os dados.
        linha(
            8, "4,20", Revenda="POSTO " + "NOME MUITO LONGO " * 30 + "LTDA",
            Produto="ETANOL",
        ),
    ]
    arquivo = pasta / "ultimas-4-semanas.csv"
    texto = "\r\n".join([";".join(COLUNAS_ESPERADAS), *linhas]) + "\r\n"
    arquivo.write_bytes(b"\xef\xbb\xbf" + texto.encode("utf-8"))
    destino = pasta / "dados" / "precos.db"
    executar_ingestao(destino=destino, arquivos_locais=[arquivo])
    return destino


def test_cartao_com_mediana_minimo_posto_semana_amostra_e_fonte(base: Path) -> None:
    resposta = consultas.cartao_semanal_cidade(
        "gasolina", "Vitória", uf="ES", caminho_base=base
    )
    assert "erro" not in resposta
    assert resposta["mediana"] == 6.44
    assert resposta["minimo"] == 6.29
    assert resposta["amostra_postos"] == 6
    assert resposta["amostra_pequena"] is False
    assert resposta["posto_mais_barato"]["cnpj"] == CNPJS[0].replace(".", "").replace("/", "").replace("-", "")
    cartao = resposta["cartao_compartilhavel"]
    assert "Gasolina em Vitória/ES" in cartao
    assert "semana de 14/12/2026" in cartao
    assert "Mediana: R$ 6,44/litro" in cartao
    assert "Menor preço pesquisado: R$ 6,29/litro" in cartao
    assert "POSTO 0 LTDA" in cartao
    assert CNPJS[0] in cartao
    assert "Amostra: 6 posto(s) pesquisado(s) pela ANP" in cartao
    assert "Fonte: ANP" in cartao
    assert "https://gersonfreire.github.io/" in cartao
    assert "https://github.com/gersonfreire/preco-na-bomba-mcp" in cartao
    assert "Amostra pequena" not in cartao
    assert resposta["fonte"]["semana_referencia"] == "2026-12-14"
    assert resposta["fonte"]["amostra"] == 6


def test_cartao_cabe_no_whatsapp_e_nao_recomenda(base: Path) -> None:
    for produto in ("gasolina", "glp", "etanol"):
        resposta = consultas.cartao_semanal_cidade(
            produto, "Vitória", uf="ES", caminho_base=base
        )
        cartao = resposta["cartao_compartilhavel"]
        assert len(cartao) <= consultas.LIMITE_CARACTERES_CARTAO
        assert resposta["caracteres_cartao"] == len(cartao)
        assert resposta["limite_caracteres_cartao"] == 600
        texto = cartao.lower()
        for proibido in (
            "recomendamos", "recomendo", "vá ao", "abasteça", "melhor posto",
            "vale a pena", "imperdível", "aproveite",
        ):
            assert proibido not in texto
        assert "sem recomendação" in texto


def test_cartao_amostra_pequena_declarada_no_texto(base: Path) -> None:
    resposta = consultas.cartao_semanal_cidade(
        "glp", "Vitória", uf="ES", caminho_base=base
    )
    assert resposta["amostra_postos"] == 2
    assert resposta["amostra_pequena"] is True
    assert resposta["alertas"]
    cartao = resposta["cartao_compartilhavel"]
    assert "Botijão GLP P13 em Vitória/ES" in cartao
    assert "Mediana: R$ 115,00 (botijão de 13 kg)" in cartao
    assert "Amostra pequena" in cartao


def test_cartao_nome_longo_cortado_sem_perder_dados(base: Path) -> None:
    resposta = consultas.cartao_semanal_cidade(
        "etanol", "Vitória", uf="ES", caminho_base=base
    )
    cartao = resposta["cartao_compartilhavel"]
    assert len(cartao) <= 600
    assert "…" in cartao
    assert CNPJS[8] in cartao
    assert "R$ 4,20/litro" in cartao
    assert "Fonte: ANP" in cartao


def test_cidade_sem_dado_nao_gera_cartao(base: Path) -> None:
    resposta = consultas.cartao_semanal_cidade(
        "gasolina", "Serra", uf="ES", caminho_base=base
    )
    assert "erro" in resposta
    assert "cartao_compartilhavel" not in resposta
    assert "não está na amostra" in resposta["erro"]
    assert "fonte" in resposta


def test_cartao_exportacao_markdown_e_csv(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", str(base))
    markdown = server.cartao_semanal_cidade(
        "gasolina", "Vitória", uf="ES", formato="markdown"
    )
    assert markdown["formato"] == "markdown"
    assert markdown["parcial"] is False
    assert "cartão semanal da cidade" in markdown["conteudo"]
    assert "Menor preço pesquisado: R$ 6,29/litro" in markdown["conteudo"]
    csv = server.cartao_semanal_cidade(
        "gasolina", "Vitória", uf="ES", formato="csv"
    )
    assert csv["formato"] == "csv"
    assert "cartao_compartilhavel" in csv["conteudo"] or "Cartão" in csv["conteudo"]
