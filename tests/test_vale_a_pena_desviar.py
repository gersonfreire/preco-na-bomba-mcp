"""Vale a pena desviar? Economia líquida sobre base sintética.

Nenhum teste acessa a internet: a base nasce de CSV sintético no formato
medido da ANP, ingerido pelo próprio pipeline. Preços da semana vigente
em Vitória: gasolina 6,20 / 6,50 / 6,80 (mediana 6,50) e GNV
4,00 / 4,20 / 4,40 (mediana 4,20), para a conta conferir à mão.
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


CNPJ_A = cnpj_sintetico("112223330001")
CNPJ_B = cnpj_sintetico("445556660001")
CNPJ_C = cnpj_sintetico("778889990001")
CNPJ_D = cnpj_sintetico("102030400001")
CNPJ_E = cnpj_sintetico("506070800001")

UNIDADES = {
    "GASOLINA": "R$ / litro",
    "GNV": "R$ / m³",
    "GLP": "R$ / 13 kg",
}


def linha(produto: str, preco: str, **mudancas: str) -> str:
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
        "Data da Coleta": "15/12/2026",
        "Valor de Venda": preco,
        "Valor de Compra": "",
        "Unidade de Medida": UNIDADES[produto],
        "Bandeira": "BRANCA",
    }
    campos.update(mudancas)
    return ";".join(campos[coluna] for coluna in COLUNAS_ESPERADAS)


def posto_b(produto: str, preco: str) -> str:
    return linha(
        produto, preco, Revenda="POSTO B LTDA", Bairro="JARDIM CAMBURI",
        **{"CNPJ da Revenda": CNPJ_B, "Bandeira": "Shell"},
    )


def posto_c(produto: str, preco: str) -> str:
    return linha(
        produto, preco, Revenda="POSTO C LTDA",
        **{"CNPJ da Revenda": CNPJ_C, "Bandeira": "Ipiranga"},
    )


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = tmp_path_factory.mktemp("base-desviar")
    linhas = [
        linha("GASOLINA", "6,20"),
        posto_b("GASOLINA", "6,50"),
        posto_c("GASOLINA", "6,80"),
        linha("GNV", "4,00"),
        posto_b("GNV", "4,20"),
        posto_c("GNV", "4,40"),
        linha("GLP", "110,00", Revenda="GAS A LTDA"),
        posto_b("GLP", "120,00"),
        # Posto habitual D: gasolina só na semana anterior, GLP na vigente.
        linha(
            "GASOLINA", "6,40", Revenda="POSTO D LTDA",
            **{
                "CNPJ da Revenda": CNPJ_D,
                "Data da Coleta": "08/12/2026",
            },
        ),
        linha(
            "GLP", "115,00", Revenda="GAS D LTDA",
            **{"CNPJ da Revenda": CNPJ_D, "Bandeira": "Liquigas"},
        ),
        # Campinas só com gasolina: GNV sem amostra lá.
        linha(
            "GASOLINA", "6,10", Revenda="POSTO E LTDA",
            **{
                "CNPJ da Revenda": CNPJ_E,
                "Municipio": "CAMPINAS",
                "Estado - Sigla": "SP",
            },
        ),
    ]
    arquivo = pasta / "ultimas-4-semanas.csv"
    texto = "\r\n".join([";".join(COLUNAS_ESPERADAS), *linhas]) + "\r\n"
    arquivo.write_bytes(b"\xef\xbb\xbf" + texto.encode("utf-8"))
    destino = pasta / "dados" / "precos.db"
    executar_ingestao(destino=destino, arquivos_locais=[arquivo])
    return destino


def digitos(cnpj: str) -> str:
    return cnpj.replace(".", "").replace("/", "").replace("-", "")


def test_vale_conta_a_mao_mediana_e_cruzamento(base: Path) -> None:
    resposta = consultas.vale_a_pena_desviar(
        "gasolina_c", "Vitória, ES", 40, 10,
        desvio_ida_volta_km=10, caminho_base=base,
    )
    assert resposta["semana_referencia"] == "2026-12-14"
    assert resposta["amostra_postos"] == 3
    referencia = resposta["referencia"]
    assert referencia["tipo"] == "mediana_cidade"
    assert referencia["preco"] == 6.5
    assert referencia["amostra_cidade"] == 3
    premissas = resposta["premissas"]
    assert premissas["quantidade_abastecimento"] == 40
    assert premissas["unidade_quantidade"] == "litro"
    assert premissas["unidade_consumo"] == "km/l"
    assert premissas["desvio_ida_volta_km"] == 10
    assert "informado na consulta" in premissas["origem_desvio_ida_volta_km"]
    assert premissas["margem_empate_rs"] == 0.5
    assert "economia líquida" in premissas["formula"]

    posto_a, posto_b_, posto_c_ = resposta["postos"]
    # A: 40 × (6,50 − 6,20) = 12,00; desvio (10 ÷ 10) × 6,20 = 6,20.
    assert posto_a["cnpj"] == digitos(CNPJ_A)
    assert posto_a["economia_bruta_rs"] == 12.0
    assert posto_a["combustivel_desvio_quantidade"] == 1.0
    assert posto_a["custo_desvio_rs"] == 6.2
    assert posto_a["economia_liquida_rs"] == 5.8
    # Equilíbrio: 12,00 × 10 ÷ 6,20 ≈ 19,35 km.
    assert posto_a["distancia_equilibrio_km"] == pytest.approx(19.35)
    assert posto_a["veredito"] == "vale"
    # B está na mediana: sem economia bruta, o desvio só custa — e o
    # posto continua na lista, com o número negativo à mostra.
    assert posto_b_["economia_bruta_rs"] == 0.0
    assert posto_b_["economia_liquida_rs"] == -6.5
    assert posto_b_["distancia_equilibrio_km"] == 0.0
    assert posto_b_["veredito"] == "nao_vale"
    assert posto_c_["economia_liquida_rs"] == -18.8
    assert posto_c_["veredito"] == "nao_vale"

    cruzamentos = {
        item["identificador"]["valor"]
        for item in resposta["cruzamentos_sugeridos"]
    }
    assert digitos(CNPJ_A) in cruzamentos
    assert posto_a["cruzamento_sugerido"]["projeto_irmao"] == (
        "mcp-portal-transparencia"
    )
    assert "tempo" in premissas["observacao"]
    fonte = resposta["fonte"]
    assert fonte["semana_referencia"] == "2026-12-14"
    assert fonte["amostra"] == 3
    assert "nunca calculado" in fonte["metodo"]
    assert resposta["alertas"]  # amostra pequena sinalizada


def test_empata_e_nao_vale_alem_do_equilibrio(base: Path) -> None:
    # Desvio de 19 km: custo 1,9 × 6,20 = 11,78; líquida 0,22, dentro
    # da margem declarada de R$ 0,50.
    empata = consultas.vale_a_pena_desviar(
        "gasolina_c", "Vitória, ES", 40, 10,
        desvio_ida_volta_km=19, limite=1, caminho_base=base,
    )
    posto = empata["postos"][0]
    assert posto["economia_liquida_rs"] == pytest.approx(0.22)
    assert posto["veredito"] == "empata"
    assert "margem de empate" in posto["veredito_explicacao"]

    # Margem zero informada: os mesmos R$ 0,22 já decidem.
    sem_margem = consultas.vale_a_pena_desviar(
        "gasolina_c", "Vitória, ES", 40, 10,
        desvio_ida_volta_km=19, margem_empate_rs=0, limite=1,
        caminho_base=base,
    )
    assert sem_margem["postos"][0]["veredito"] == "vale"
    assert sem_margem["premissas"]["origem_margem_empate_rs"] == (
        "informado na consulta"
    )

    # Desvio de 25 km, além do equilíbrio de 19,35 km: líquida negativa
    # e o posto segue na lista.
    nao_vale = consultas.vale_a_pena_desviar(
        "gasolina_c", "Vitória, ES", 40, 10,
        desvio_ida_volta_km=25, limite=1, caminho_base=base,
    )
    posto = nao_vale["postos"][0]
    assert posto["economia_liquida_rs"] == -3.5
    assert posto["veredito"] == "nao_vale"
    assert nao_vale["retornados"] == 1


def test_sem_desvio_devolve_distancia_de_equilibrio(base: Path) -> None:
    resposta = consultas.vale_a_pena_desviar(
        "gasolina_c", "Vitória, ES", 40, 10, caminho_base=base
    )
    assert resposta["premissas"]["desvio_ida_volta_km"] is None
    assert "não informado" in resposta["premissas"][
        "origem_desvio_ida_volta_km"
    ]
    posto_a, _, posto_c_ = resposta["postos"]
    assert posto_a["economia_liquida_rs"] is None
    assert posto_a["custo_desvio_rs"] is None
    assert posto_a["distancia_equilibrio_km"] == pytest.approx(19.35)
    assert posto_a["veredito"] == "depende_do_desvio"
    # Mais caro que a referência já não vale, mesmo sem desvio.
    assert posto_c_["veredito"] == "nao_vale"
    assert "distância de equilíbrio" in resposta["fonte"]["metodo"]


def test_referencia_preco_informado_e_cnpj(base: Path) -> None:
    informado = consultas.vale_a_pena_desviar(
        "gasolina_c", "Vitória, ES", 40, 10,
        desvio_ida_volta_km=10, preco_referencia=6.80, limite=1,
        caminho_base=base,
    )
    assert informado["referencia"]["tipo"] == "preco_informado"
    assert informado["referencia"]["preco"] == 6.8
    assert informado["referencia"]["semana_referencia"] is None
    # A: 40 × (6,80 − 6,20) − 6,20 = 17,80.
    assert informado["postos"][0]["economia_liquida_rs"] == 17.8

    por_cnpj = consultas.vale_a_pena_desviar(
        "gasolina_c", "Vitória, ES", 40, 10,
        desvio_ida_volta_km=10, cnpj_referencia=CNPJ_C, limite=1,
        caminho_base=base,
    )
    referencia = por_cnpj["referencia"]
    assert referencia["tipo"] == "cnpj"
    assert referencia["preco"] == 6.8
    assert referencia["semana_referencia"] == "2026-12-14"
    assert referencia["posto"]["cnpj"] == digitos(CNPJ_C)
    assert por_cnpj["postos"][0]["economia_liquida_rs"] == 17.8
    cruzamentos = {
        item["identificador"]["valor"]
        for item in por_cnpj["cruzamentos_sugeridos"]
    }
    assert digitos(CNPJ_C) in cruzamentos


def test_referencia_cnpj_sem_preco_na_semana_falha_declarada(
    base: Path,
) -> None:
    resposta = consultas.vale_a_pena_desviar(
        "gasolina_c", "Vitória, ES", 40, 10,
        desvio_ida_volta_km=10, referencia="cnpj",
        cnpj_referencia=CNPJ_D, caminho_base=base,
    )
    assert "não tem preço" in resposta["erro"]
    assert "não caiu para a mediana" in resposta["erro"]
    assert resposta["referencia"]["disponivel"] is False
    assert resposta["referencia"]["cnpj"] == digitos(CNPJ_D)
    assert resposta["premissas"]["quantidade_abastecimento"] == 40
    assert resposta["cruzamento_sugerido"]["identificador"]["valor"] == (
        digitos(CNPJ_D)
    )
    assert "postos" not in resposta
    assert "fonte" in resposta


def test_gnv_em_m3_empata_no_equilibrio(base: Path) -> None:
    resposta = consultas.vale_a_pena_desviar(
        "gnv", "Vitória, ES", 20, 10,
        desvio_ida_volta_km=10, limite=1, caminho_base=base,
    )
    assert resposta["premissas"]["unidade_quantidade"] == "m³"
    assert resposta["premissas"]["unidade_consumo"] == "km/m³"
    assert resposta["referencia"]["preco"] == 4.2
    posto = resposta["postos"][0]
    # A: 20 × (4,20 − 4,00) = 4,00; desvio (10 ÷ 10) × 4,00 = 4,00.
    assert posto["economia_bruta_rs"] == 4.0
    assert posto["custo_desvio_rs"] == 4.0
    assert posto["economia_liquida_rs"] == 0.0
    assert posto["distancia_equilibrio_km"] == 10.0
    assert posto["veredito"] == "empata"
    assert posto["combustivel_desvio_unidade"] == "m³"


def test_glp_recusa_explicada(base: Path) -> None:
    resposta = consultas.vale_a_pena_desviar(
        "glp", "Vitória, ES", 1, 10, caminho_base=base
    )
    assert "entregue em casa" in resposta["erro"]
    assert "botijao_glp" in resposta["alternativa"]
    assert resposta["produto"]["codigo"] == "glp_p13"
    assert "postos" not in resposta
    assert "fonte" in resposta
    # A recusa não depende de base nem de amostra.
    sem_base = consultas.vale_a_pena_desviar(
        "glp_p13", "Serra, ES", 1, 10,
        caminho_base=Path("/tmp/base-que-nao-existe.db"),
    )
    assert "entregue em casa" in sem_base["erro"]


def test_sem_amostra_cidade_e_produto(base: Path) -> None:
    fora = consultas.vale_a_pena_desviar(
        "gasolina_c", "Serra, ES", 40, 10, caminho_base=base
    )
    assert "não está na amostra" in fora["erro"]
    assert "Vitória" in fora["cidades_da_uf_na_amostra"]
    assert fora["premissas"]["quantidade_abastecimento"] == 40
    assert "fonte" in fora

    sem_produto = consultas.vale_a_pena_desviar(
        "gnv", "Campinas, SP", 20, 10, caminho_base=base
    )
    assert "Sem preço de Gás natural veicular" in sem_produto["erro"]
    assert sem_produto["produto"]["codigo"] == "gnv"
    assert "postos" not in sem_produto
    assert "fonte" in sem_produto


def test_trecho_endereco_e_sem_casamento(base: Path) -> None:
    resposta = consultas.vale_a_pena_desviar(
        "gasolina_c", "Vitória, ES", 40, 10,
        desvio_ida_volta_km=5, trecho_endereco="Jardim Camburi",
        caminho_base=base,
    )
    assert resposta["amostra_postos"] == 1
    assert resposta["amostra_cidade"] == 3
    # A referência segue sendo a mediana da cidade inteira.
    assert resposta["referencia"]["preco"] == 6.5
    assert resposta["postos"][0]["cnpj"] == digitos(CNPJ_B)
    assert resposta["filtro_endereco"]["postos_que_casaram"] == 1

    sem_casamento = consultas.vale_a_pena_desviar(
        "gasolina_c", "Vitória, ES", 40, 10,
        trecho_endereco="Bairro Inexistente", caminho_base=base,
    )
    assert sem_casamento["postos"] == []
    assert sem_casamento["sugestoes_endereco"]
    assert sem_casamento["alertas"]
    assert sem_casamento["referencia"]["preco"] == 6.5


def test_premissas_e_referencias_invalidas(base: Path) -> None:
    casos = [
        {"quantidade_abastecimento": 0},
        {"consumo_km_por_unidade": 0},
        {"desvio_ida_volta_km": -1},
        {"referencia": "media"},
        {"cnpj_referencia": CNPJ_C, "preco_referencia": 6.8},
        {"referencia": "mediana", "preco_referencia": 6.8},
        {"referencia": "cnpj"},
        {"referencia": "preco_informado"},
        {"preco_referencia": 0.65},
        {"cnpj_referencia": "123"},
        {"margem_empate_rs": -1},
    ]
    for mudancas in casos:
        kwargs = {
            "quantidade_abastecimento": 40,
            "consumo_km_por_unidade": 10,
            **mudancas,
        }
        resposta = consultas.vale_a_pena_desviar(
            "gasolina_c", "Vitória, ES", caminho_base=base, **kwargs
        )
        assert "erro" in resposta, mudancas
        assert "fonte" in resposta, mudancas


def test_exportacao_markdown_csv_parcial_e_recusa(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", str(base))
    markdown = server.vale_a_pena_desviar(
        "gasolina_c", "Vitória, ES", 40, 10,
        desvio_ida_volta_km=10, formato="markdown",
    )
    assert markdown["formato"] == "markdown"
    assert markdown["parcial"] is False
    conteudo = markdown["conteudo"]
    assert "vale a pena desviar" in conteudo.lower()
    assert "premissas.quantidade_abastecimento" in conteudo
    assert "referencia.tipo" in conteudo
    assert "Postos avaliados" in conteudo
    assert "economia_liquida_rs" in conteudo
    assert "distancia_equilibrio_km" in conteudo
    assert "ANP" in conteudo
    assert "2026-12-14" in conteudo

    csv_resposta = server.vale_a_pena_desviar(
        "gasolina_c", "Vitória, ES", 40, 10,
        desvio_ida_volta_km=10, formato="csv",
    )
    assert csv_resposta["formato"] == "csv"
    cabecalho = next(
        linha for linha in csv_resposta["conteudo"].splitlines()
        if linha.startswith("secao,")
    )
    assert "economia_liquida_rs" in cabecalho
    assert "Postos avaliados" in csv_resposta["conteudo"]
    assert "# Fonte oficial:" in csv_resposta["conteudo"]

    parcial = server.vale_a_pena_desviar(
        "gasolina_c", "Vitória, ES", 40, 10,
        desvio_ida_volta_km=10, limite=1, formato="markdown",
    )
    assert parcial["parcial"] is True
    assert "cortados pelo limite" in parcial["conteudo"]

    recusa = server.vale_a_pena_desviar(
        "glp_p13", "Vitória, ES", 1, 10, formato="markdown"
    )
    assert recusa["parcial"] is True
    assert "entregue em casa" in recusa["conteudo"]
    assert "botijao_glp" in recusa["conteudo"]
