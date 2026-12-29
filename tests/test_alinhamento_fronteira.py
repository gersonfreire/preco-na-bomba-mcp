"""Alinhamento de preços e fronteira entre UFs, sobre base sintética.

Nenhum teste acessa a internet: a base nasce de CSV sintético no formato
medido da ANP, ingerido pelo próprio pipeline. Vitória tem 10 postos de
gasolina por semana (9 a R$ 6,50 e 1 a R$ 6,80: 90% no preço mais comum)
em quatro semanas seguidas; Serra, na mesma UF, tem 5 preços distintos.
Petrolina/PE e Juazeiro/BA são limítrofes de divisa de UF pela malha do
IBGE guardada no pacote, com medianas de gasolina R$ 6,60 e R$ 6,30 na
semana vigente.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from preco_na_bomba_mcp import consultas, server
from preco_na_bomba_mcp.ingestao import COLUNAS_ESPERADAS, executar_ingestao
from preco_na_bomba_mcp.municipios import vizinhos_outra_uf


def cnpj_sintetico(base12: str) -> str:
    digitos = base12
    for tamanho in (12, 13):
        pesos = list(range(tamanho - 7, 1, -1)) + list(range(9, 1, -1))
        resto = sum(int(d) * p for d, p in zip(digitos, pesos)) % 11
        digitos += str(0 if resto < 2 else 11 - resto)
    return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"


CNPJS = [cnpj_sintetico(f"{100000000000 + i * 11111111111:012d}"[:12]) for i in range(30)]

UNIDADES = {"GASOLINA": "R$ / litro", "GLP": "R$ / 13 kg"}


def linha(produto: str, preco: str, indice: int, **mudancas: str) -> str:
    campos = {
        "Regiao - Sigla": "SE",
        "Estado - Sigla": "ES",
        "Municipio": "VITORIA",
        "Revenda": f"POSTO {indice} LTDA",
        "CNPJ da Revenda": CNPJS[indice % len(CNPJS)],
        "Nome da Rua": "AVENIDA EXEMPLO",
        "Numero Rua": str(100 + indice),
        "Complemento": "",
        "Bairro": "CENTRO",
        "Cep": "29000-000",
        "Produto": produto,
        "Data da Coleta": "15/12/2026",
        "Valor de Venda": preco,
        "Valor de Compra": "",
        "Unidade de Medida": UNIDADES[produto],
        "Bandeira": "BRANCA",
    }
    campos.update(mudancas)
    return ";".join(campos[coluna] for coluna in COLUNAS_ESPERADAS)


def precos_cidade(
    produto: str, precos: list[str], inicio: int, **mudancas: str
) -> list[str]:
    return [
        linha(produto, preco, inicio + i, **mudancas)
        for i, preco in enumerate(precos)
    ]


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = tmp_path_factory.mktemp("base-alinhamento-fronteira")
    linhas: list[str] = []
    # Vitória: 90% no preço mais comum em 4 semanas seguidas.
    for data in ("24/11/2026", "01/12/2026", "08/12/2026", "15/12/2026"):
        linhas += precos_cidade(
            "GASOLINA", ["6,50"] * 9 + ["6,80"], 0,
            **{"Data da Coleta": data},
        )
    # Serra/ES: preços dispersos na semana vigente.
    linhas += precos_cidade(
        "GASOLINA", ["6,10", "6,20", "6,30", "6,40", "6,50"], 10,
        Municipio="SERRA",
    )
    # Campinas/SP: amostra pequena, todos no mesmo preço.
    linhas += precos_cidade(
        "GASOLINA", ["6,00"] * 3, 15,
        Municipio="CAMPINAS", **{"Estado - Sigla": "SP", "Regiao - Sigla": "SE"},
    )
    # Petrolina/PE x Juazeiro/BA: duas semanas, vizinha mais barata nas duas.
    linhas += precos_cidade(
        "GASOLINA", ["6,40", "6,50", "6,60", "6,70", "6,80"], 18,
        Municipio="PETROLINA",
        **{"Estado - Sigla": "PE", "Regiao - Sigla": "NE"},
    )
    linhas += precos_cidade(
        "GASOLINA", ["6,10", "6,20", "6,30", "6,40", "6,50"], 23,
        Municipio="JUAZEIRO",
        **{"Estado - Sigla": "BA", "Regiao - Sigla": "NE"},
    )
    linhas += precos_cidade(
        "GASOLINA", ["6,30", "6,40", "6,50", "6,60", "6,70"], 18,
        Municipio="PETROLINA",
        **{
            "Estado - Sigla": "PE", "Regiao - Sigla": "NE",
            "Data da Coleta": "08/12/2026",
        },
    )
    linhas += precos_cidade(
        "GASOLINA", ["6,20", "6,30", "6,40", "6,50", "6,60"], 23,
        Municipio="JUAZEIRO",
        **{
            "Estado - Sigla": "BA", "Regiao - Sigla": "NE",
            "Data da Coleta": "08/12/2026",
        },
    )
    # GLP dos dois lados da divisa.
    linhas += precos_cidade(
        "GLP", ["110,00", "115,00", "120,00"], 18,
        Municipio="PETROLINA",
        **{"Estado - Sigla": "PE", "Regiao - Sigla": "NE"},
    )
    linhas += precos_cidade(
        "GLP", ["105,00", "110,00", "115,00"], 23,
        Municipio="JUAZEIRO",
        **{"Estado - Sigla": "BA", "Regiao - Sigla": "NE"},
    )
    arquivo = pasta / "ultimas-4-semanas.csv"
    texto = "\r\n".join([";".join(COLUNAS_ESPERADAS), *linhas]) + "\r\n"
    arquivo.write_bytes(b"\xef\xbb\xbf" + texto.encode("utf-8"))
    destino = pasta / "dados" / "precos.db"
    executar_ingestao(destino=destino, arquivos_locais=[arquivo])
    return destino


TERMOS_PROIBIDOS = ("cartel", "conluio", "combinação", "combinacao", "fraude")


def test_alinhamento_cidade_concentrada(base: Path) -> None:
    resposta = consultas.alinhamento_de_precos_cidade(
        "Vitória, ES", produto="gasolina", caminho_base=base
    )
    assert "erro" not in resposta
    produto = resposta["produtos"][0]
    atual = produto["atual"]
    assert atual["amostra_postos"] == 10
    assert atual["preco_mais_comum"] == 6.5
    assert atual["postos_no_preco_mais_comum"] == 9
    assert atual["percentual_no_preco_mais_comum"] == 90.0
    assert atual["precos_distintos"] == 2
    assert atual["minimo"] == 6.5 and atual["maximo"] == 6.8
    assert atual["leitura"] == "concentracao_muito_alta"
    assert len(produto["serie_semanal"]) == 4
    assert produto["semanas_sem_dado_na_serie"] == []
    assert produto["semanas_concentradas_seguidas"] == 4
    assert any("semanas seguidas" in alerta for alerta in resposta["alertas"])
    comparacao = produto["comparacao_uf"]
    assert comparacao["cidades_comparadas"] == 1  # Serra, 20% no mais comum
    assert comparacao["mediana_percentual_no_preco_mais_comum"] == 20.0
    assert comparacao["cidade_acima_da_mediana_da_uf"] is True
    texto = json.dumps(resposta, ensure_ascii=False).lower()
    assert not any(termo in texto for termo in TERMOS_PROIBIDOS)
    assert resposta["fonte"]["amostra"] == 10


def test_alinhamento_disperso_e_amostra_pequena(base: Path) -> None:
    serra = consultas.alinhamento_de_precos_cidade(
        "Serra, ES", produto="gasolina", caminho_base=base
    )
    atual = serra["produtos"][0]["atual"]
    assert atual["percentual_no_preco_mais_comum"] == 20.0
    assert atual["leitura"] == "precos_dispersos"
    campinas = consultas.alinhamento_de_precos_cidade(
        "Campinas, SP", produto="gasolina", caminho_base=base
    )
    atual = campinas["produtos"][0]["atual"]
    assert atual["amostra_postos"] == 3
    assert atual["amostra_pequena"] is True
    assert any("amostra pequena" in a for a in campinas["alertas"])


def test_alinhamento_todos_os_produtos_e_comparacao(base: Path) -> None:
    resposta = consultas.alinhamento_de_precos_cidade(
        "Petrolina, PE",
        cidades_comparacao=["Juazeiro, BA", "Vitória, ES"],
        caminho_base=base,
    )
    codigos = [item["produto"]["codigo"] for item in resposta["produtos"]]
    assert codigos == ["gasolina_c", "glp_p13"]
    comparadas = resposta["produtos"][0]["cidades_comparacao"]
    assert comparadas[0]["municipio"] == "Juazeiro"
    assert comparadas[0]["amostra_postos"] == 5
    # Vitória não tem gasolina na semana de Petrolina? Tem: mesma semana.
    assert comparadas[1]["municipio"] == "Vitória"


def test_alinhamento_cidade_fora_da_amostra(base: Path) -> None:
    resposta = consultas.alinhamento_de_precos_cidade(
        "Vila Velha, ES", produto="gasolina", caminho_base=base
    )
    assert "erro" in resposta
    assert "não está na amostra" in resposta["erro"]
    assert resposta["fonte"]


def test_vizinhos_outra_uf_pela_malha() -> None:
    vizinhos = vizinhos_outra_uf("2611101")  # Petrolina/PE
    nomes = {(v.nome, v.uf) for v in vizinhos}
    assert ("Juazeiro", "BA") in nomes
    assert vizinhos_outra_uf("3205309") == []  # Vitória/ES, sem divisa de UF


def test_fronteira_diferenca_persistencia_e_tanque(base: Path) -> None:
    resposta = consultas.fronteira_de_preco(
        "gasolina", "Petrolina, PE", caminho_base=base
    )
    assert "erro" not in resposta
    assert len(resposta["pares"]) == 1
    par = resposta["pares"][0]
    assert par["vizinha"]["municipio"] == "Juazeiro"
    assert par["cidade"]["mediana"] == 6.6
    assert par["vizinha"]["mediana"] == 6.3
    assert par["cidade"]["amostra_postos"] == 5
    assert par["vizinha"]["amostra_postos"] == 5
    diferenca = par["diferenca_mediana_vizinha_menos_cidade"]
    assert diferenca["diferenca_rs"] == -0.3
    assert par["lado_mais_barato_mediana"] == "vizinha"
    assert par["persistencia"]["semanas_comparadas"] == 2
    assert par["persistencia"]["semanas_vizinha_mais_barata"] == 2
    economia = par["economia_por_tanque"]
    assert economia["economia_bruta_por_tanque_rs"] == 12.0  # 0,30 x 40
    assert economia["distancia_de_equilibrio_km"] == pytest.approx(
        12.0 / (6.3 / 12), abs=0.01
    )
    # Casa Nova e Sobradinho são vizinhas sem dado: declaradas, não estimadas.
    sem_dado = {item["municipio"] for item in resposta["vizinhos_sem_dado"]}
    assert sem_dado == {"Casa Nova", "Sobradinho"}
    assert resposta["falhas_parciais"]
    assert resposta["fonte"]["amostra"] == 10


def test_fronteira_com_deslocamento_informado(base: Path) -> None:
    resposta = consultas.fronteira_de_preco(
        "gasolina", "Petrolina, PE", cidade_vizinha="Juazeiro, BA",
        deslocamento_ida_volta_km=12, caminho_base=base,
    )
    economia = resposta["pares"][0]["economia_por_tanque"]
    assert economia["custo_do_deslocamento_rs"] == 6.3  # 12/12 x 6,30
    assert economia["economia_liquida_por_tanque_rs"] == 5.7


def test_fronteira_glp_sem_conta_de_tanque(base: Path) -> None:
    resposta = consultas.fronteira_de_preco(
        "glp", "Petrolina, PE", cidade_vizinha="Juazeiro, BA",
        caminho_base=base,
    )
    par = resposta["pares"][0]
    assert par["diferenca_mediana_vizinha_menos_cidade"]["diferenca_rs"] == -5.0
    assert par["economia_por_tanque"] is None
    assert "botijão" in par["motivo_sem_economia"]


def test_fronteira_sem_divisa_e_vizinha_errada(base: Path) -> None:
    sem_divisa = consultas.fronteira_de_preco(
        "gasolina", "Vitória, ES", caminho_base=base
    )
    assert "não tem município limítrofe em outra UF" in sem_divisa["erro"]
    errada = consultas.fronteira_de_preco(
        "gasolina", "Petrolina, PE", cidade_vizinha="Vitória, ES",
        caminho_base=base,
    )
    assert "não é município limítrofe" in errada["erro"]
    assert any(
        item["municipio"] == "Juazeiro" for item in errada["vizinhos_outra_uf"]
    )


def test_exportacao_das_duas_ferramentas(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", str(base))
    markdown = server.alinhamento_de_precos_cidade(
        "Vitória, ES", produto="gasolina", formato="markdown"
    )
    assert markdown["formato"] == "markdown"
    assert "Fonte oficial: ANP" in markdown["conteudo"]
    assert "Série semanal" in markdown["conteudo"]
    csv_resposta = server.fronteira_de_preco(
        "gasolina", "Petrolina, PE", formato="csv"
    )
    assert csv_resposta["formato"] == "csv"
    assert csv_resposta["parcial"] is True  # vizinhas sem dado
    assert "Juazeiro" in csv_resposta["conteudo"]
    assert "Fonte oficial: ANP" in csv_resposta["conteudo"]
