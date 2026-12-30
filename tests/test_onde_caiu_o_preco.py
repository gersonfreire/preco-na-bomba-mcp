"""Onde caiu o preço esta semana, sobre base sintética de duas semanas.

Nenhum teste acessa a internet. Vila Velha cai, Vitória sobe, Serra tem
amostra pareada pequena (fora do ranking de cidades, dentro do de
revendas) e um posto só na semana atual não entra na comparação pareada.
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


CNPJS = [cnpj_sintetico(f"{300000000000 + i * 11111111111:012d}"[:12]) for i in range(20)]


def linha(indice: int, preco: str, municipio: str, coleta: str) -> str:
    campos = {
        "Regiao - Sigla": "SE",
        "Estado - Sigla": "ES",
        "Municipio": municipio,
        "Revenda": f"POSTO {indice} LTDA",
        "CNPJ da Revenda": CNPJS[indice],
        "Nome da Rua": "AVENIDA EXEMPLO",
        "Numero Rua": str(100 + indice),
        "Complemento": "",
        "Bairro": "CENTRO",
        "Cep": "29000-000",
        "Produto": "GASOLINA",
        "Data da Coleta": coleta,
        "Valor de Venda": preco,
        "Valor de Compra": "",
        "Unidade de Medida": "R$ / litro",
        "Bandeira": "BRANCA",
    }
    return ";".join(campos[coluna] for coluna in COLUNAS_ESPERADAS)


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = tmp_path_factory.mktemp("base-onde-caiu")
    linhas: list[str] = []
    # Vila Velha (0-5): 6,60 -> 6,30. Vitória (6-11): 6,40 -> 6,50.
    # Serra (12-13): 6,50 -> 6,00, amostra pareada pequena.
    for i in range(6):
        linhas.append(linha(i, "6,60", "VILA VELHA", "08/12/2026"))
        linhas.append(linha(i, "6,30", "VILA VELHA", "15/12/2026"))
    for i in range(6, 12):
        linhas.append(linha(i, "6,40", "VITORIA", "08/12/2026"))
        linhas.append(linha(i, "6,50", "VITORIA", "15/12/2026"))
    for i in range(12, 14):
        linhas.append(linha(i, "6,50", "SERRA", "08/12/2026"))
        linhas.append(linha(i, "6,00", "SERRA", "15/12/2026"))
    # Posto só na semana atual: sem par, não vira queda nem entra na média.
    linhas.append(linha(14, "5,00", "VITORIA", "15/12/2026"))
    arquivo = pasta / "ultimas-4-semanas.csv"
    texto = "\r\n".join([";".join(COLUNAS_ESPERADAS), *linhas]) + "\r\n"
    arquivo.write_bytes(b"\xef\xbb\xbf" + texto.encode("utf-8"))
    destino = pasta / "dados" / "precos.db"
    executar_ingestao(destino=destino, arquivos_locais=[arquivo])
    return destino


def test_quedas_e_altas_por_cidade_e_revenda(base: Path) -> None:
    resposta = consultas.onde_caiu_o_preco("gasolina", uf="ES", caminho_base=base)
    assert "erro" not in resposta
    assert resposta["semana_referencia"] == "2026-12-14"
    assert resposta["semana_comparada"] == "2026-12-07"
    assert resposta["intervalo_dias"] == 7
    assert resposta["postos_comparados"] == 14
    assert resposta["postos_sem_par"] == 1
    assert resposta["cidades_comparadas"] == 2
    assert resposta["cidades_excluidas_amostra_pequena"] == 1

    queda = resposta["cidades_maiores_quedas"][0]
    assert queda["municipio"] == "Vila Velha"
    assert queda["media_anterior"] == 6.6
    assert queda["media_atual"] == 6.3
    assert queda["diferenca_pct"] == pytest.approx(-4.55, abs=0.01)
    assert queda["amostra_pareada"] == 6
    # Serra, com 2 revendas pareadas, não ranqueia como cidade.
    municipios = {
        c["municipio"]
        for c in resposta["cidades_maiores_quedas"] + resposta["cidades_maiores_altas"]
    }
    assert "Serra" not in municipios

    alta = resposta["cidades_maiores_altas"][0]
    assert alta["municipio"] == "Vitória"
    assert alta["diferenca_pct"] > 0
    # O posto sem par a R$ 5,00 não puxa a média pareada de Vitória.
    assert alta["media_atual"] == 6.5
    assert alta["amostra_atual"] == 7
    assert alta["amostra_pareada"] == 6

    posto_queda = resposta["postos_maiores_quedas"][0]
    assert posto_queda["municipio"] == "Serra"
    assert posto_queda["preco_anterior"] == 6.5
    assert posto_queda["preco_atual"] == 6.0
    assert posto_queda["cruzamento_sugerido"]
    assert resposta["fonte"]["semana_referencia"] == "2026-12-14"
    assert resposta["fonte"]["amostra"] == 14


def test_cartao_com_semana_amostra_fonte_e_sem_recomendacao(base: Path) -> None:
    resposta = consultas.onde_caiu_o_preco("gasolina", uf="ES", caminho_base=base)
    cartao = resposta["cartao_compartilhavel"]
    assert len(cartao) <= consultas.LIMITE_CARACTERES_CARTAO
    assert resposta["caracteres_cartao"] == len(cartao)
    assert "Onde caiu o preço: Gasolina em ES" in cartao
    assert "semana de 14/12/2026" in cartao
    assert "contra 07/12/2026" in cartao
    assert "Vila Velha/ES: -4,5%" in cartao
    assert "Amostra: 14 revenda(s)" in cartao
    assert "Fonte: ANP" in cartao
    assert "https://gersonfreire.github.io/" in cartao
    texto = cartao.lower()
    for proibido in (
        "recomendamos", "recomendo", "vá ao", "abasteça", "melhor posto",
        "vale a pena", "imperdível", "aproveite",
    ):
        assert proibido not in texto
    assert "sem recomendação" in texto


def test_uf_sem_dado_e_semana_unica_sao_erro_claro(base: Path) -> None:
    sem_uf = consultas.onde_caiu_o_preco("gasolina", uf="SP", caminho_base=base)
    assert "erro" in sem_uf
    assert "cartao_compartilhavel" not in sem_uf
    assert "fonte" in sem_uf
    primeira = consultas.onde_caiu_o_preco(
        "gasolina", uf="ES", semana="2026-12-07", caminho_base=base
    )
    assert "erro" in primeira
    assert "semana anterior" in primeira["erro"]


def test_exportacao_markdown_e_csv(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", str(base))
    markdown = server.onde_caiu_o_preco("gasolina", uf="ES", formato="markdown")
    assert markdown["formato"] == "markdown"
    assert "onde caiu o preço" in markdown["conteudo"]
    assert "Vila Velha" in markdown["conteudo"]
    assert "Fonte: ANP" in markdown["conteudo"]
    # Cidade excluída e posto sem par: exportação parcial declarada.
    assert markdown["parcial"] is True
    csv = server.onde_caiu_o_preco("gasolina", uf="ES", formato="csv")
    assert csv["formato"] == "csv"
    assert "cidades_maiores_quedas" in csv["conteudo"] or "Vila Velha" in csv["conteudo"]
