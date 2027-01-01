"""Custo da viagem da família sobre base sintética do próprio pipeline.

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


CNPJS = [
    cnpj_sintetico(f"{100000000000 + i * 1111111111:012d}"[:12])
    for i in range(1, 16)
]

UNIDADES = {
    "GASOLINA": "R$ / litro",
    "ETANOL": "R$ / litro",
    "DIESEL S10": "R$ / litro",
    "GNV": "R$ / m³",
    "GLP": "R$ / 13 kg",
}


def linha(
    produto: str,
    preco: str,
    data: str,
    *,
    municipio: str = "VITORIA",
    uf: str = "ES",
    indice: int = 0,
) -> str:
    campos = {
        "Regiao - Sigla": "SE",
        "Estado - Sigla": uf,
        "Municipio": municipio,
        "Revenda": f"POSTO {indice} LTDA",
        "CNPJ da Revenda": CNPJS[indice],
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
    return ";".join(campos[coluna] for coluna in COLUNAS_ESPERADAS)


def precos(
    produto: str,
    data: str,
    valores: list[str],
    *,
    municipio: str = "VITORIA",
    uf: str = "ES",
    inicio: int = 0,
) -> list[str]:
    return [
        linha(
            produto, valor, data, municipio=municipio, uf=uf,
            indice=inicio + posicao,
        )
        for posicao, valor in enumerate(valores)
    ]


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = tmp_path_factory.mktemp("base-viagem")
    linhas: list[str] = []
    # Semana anterior: gasolina nas duas cidades (amostra 3 e 1).
    linhas += precos("GASOLINA", "08/12/2026", ["6,30", "6,40", "6,50"])
    linhas += precos(
        "GASOLINA", "08/12/2026", ["5,90"],
        municipio="CAMPINAS", uf="SP", inicio=3,
    )
    # Diesel S10 só em Campinas na semana anterior e só em Vitória na
    # vigente: nenhuma semana em comum para comparar.
    linhas += precos(
        "DIESEL S10", "08/12/2026", ["6,80", "7,00"],
        municipio="CAMPINAS", uf="SP", inicio=4,
    )
    # Semana vigente (referência 2026-12-14): Vitória gasolina mediana
    # 6,60/mínimo 6,50 (amostra 3, pequena); Campinas mediana 6,25/
    # mínimo 6,00 (amostra 6). Etanol nas duas; GNV só em Vitória.
    linhas += precos("GASOLINA", "15/12/2026", ["6,50", "6,60", "6,80"])
    linhas += precos("ETANOL", "15/12/2026", ["4,20", "4,40"], inicio=6)
    linhas += precos("GNV", "15/12/2026", ["4,00", "4,20"], inicio=8)
    linhas += precos("DIESEL S10", "15/12/2026", ["7,00", "7,20"], inicio=10)
    linhas += precos(
        "GASOLINA", "15/12/2026",
        ["6,00", "6,10", "6,20", "6,30", "6,40", "6,50"],
        municipio="CAMPINAS", uf="SP", inicio=3,
    )
    linhas += precos(
        "ETANOL", "15/12/2026", ["3,90", "4,10"],
        municipio="CAMPINAS", uf="SP", inicio=12,
    )
    arquivo = pasta / "ultimas-4-semanas.csv"
    texto = "\r\n".join([";".join(COLUNAS_ESPERADAS), *linhas]) + "\r\n"
    arquivo.write_bytes(b"\xef\xbb\xbf" + texto.encode("utf-8"))
    destino = pasta / "dados" / "precos.db"
    executar_ingestao(destino=destino, arquivos_locais=[arquivo])
    return destino


def test_viagem_cenario_padrao_e_conta_a_mao(base: Path) -> None:
    resposta = consultas.custo_da_viagem_familia(
        "Vitória, ES", "Campinas, SP", caminho_base=base
    )
    assert resposta["semana_referencia"] == "2026-12-14"
    premissas = resposta["premissas"]
    assert premissas["distancia_km_trecho"] == 300
    assert "cenário padrão declarado" in premissas["origem_distancia_km"]
    assert "não é a distância entre as duas cidades" in (
        premissas["origem_distancia_km"]
    )
    assert premissas["consumo_km_por_unidade"] == 12
    assert premissas["origem_consumo"] == "padrão declarado da ferramenta"
    assert premissas["quantidade_estimada"] == 25
    assert "pedágio" in premissas["fora_da_conta"]

    origem = resposta["origem"]
    assert origem["disponivel"] is True
    assert origem["mediana"] == 6.6
    assert origem["minimo"] == 6.5
    assert origem["amostra_postos"] == 3
    assert origem["amostra_pequena"] is True
    assert origem["datas_coleta"] == ["2026-12-15"]
    # 25 litros × R$ 6,60 = R$ 165,00; × R$ 6,50 = R$ 162,50.
    assert origem["custo_mediana_rs"] == 165.0
    assert origem["custo_mais_barato_pesquisado_rs"] == 162.5
    assert origem["posto_mais_barato_pesquisado"]["cnpj"]

    destino = resposta["destino"]
    assert destino["mediana"] == 6.25
    assert destino["minimo"] == 6.0
    assert destino["amostra_postos"] == 6
    assert destino["amostra_pequena"] is False
    # 25 litros × R$ 6,25 = R$ 156,25; × R$ 6,00 = R$ 150,00.
    assert destino["custo_mediana_rs"] == 156.25
    assert destino["custo_mais_barato_pesquisado_rs"] == 150.0

    diferenca = resposta["diferenca_destino_menos_origem"]
    assert diferenca["mediana_destino_menos_origem_rs"] == -8.75
    assert diferenca["mediana_destino_menos_origem_pct"] == pytest.approx(-5.3)
    assert diferenca["mais_barato_pesquisado_destino_menos_origem_rs"] == -12.5
    assert "mais barato" in diferenca["leitura"]
    assert resposta["falhas_parciais"] == []
    assert any("Amostra pequena na origem" in a for a in resposta["alertas"])
    assert len(resposta["cruzamentos_sugeridos"]) == 2

    cartao = resposta["cartao_compartilhavel"]
    assert len(cartao) <= 600
    assert resposta["caracteres_cartao"] == len(cartao)
    assert "Vitória/ES → Campinas/SP" in cartao
    assert "semana de 14/12/2026" in cartao
    assert "cenário padrão declarado" in cartao
    assert "amostra: 3 posto(s)" in cartao
    assert "amostra: 6 posto(s)" in cartao
    assert "Amostra pequena na origem" in cartao
    assert "Fonte: ANP" in cartao
    assert "Pedágio, tempo e preço no caminho fora da conta" in cartao
    assert "sem recomendação de posto nem de rota" in cartao

    fonte = resposta["fonte"]
    assert fonte["semana_referencia"] == "2026-12-14"
    assert fonte["amostra"] == 9
    assert "300 km" in fonte["metodo"]
    texto = json.dumps(resposta, ensure_ascii=False).lower()
    assert "recomendado" not in texto
    assert "vale a pena" not in texto


def test_viagem_distancia_informada_ida_e_volta(base: Path) -> None:
    resposta = consultas.custo_da_viagem_familia(
        "Vitória, ES",
        "Campinas, SP",
        distancia_km=450,
        consumo_km_por_unidade=10,
        ida_e_volta=True,
        caminho_base=base,
    )
    premissas = resposta["premissas"]
    assert premissas["origem_distancia_km"] == "informada na consulta"
    assert premissas["origem_consumo"] == "informado na consulta"
    assert premissas["distancia_total_km"] == 900
    assert premissas["quantidade_estimada"] == 90
    # 90 litros × R$ 6,60 = R$ 594,00; × R$ 6,25 = R$ 562,50.
    assert resposta["origem"]["custo_mediana_rs"] == 594.0
    assert resposta["destino"]["custo_mediana_rs"] == 562.5
    assert "900 km (ida e volta)" in resposta["cartao_compartilhavel"]
    assert "cenário padrão" not in resposta["cartao_compartilhavel"]


def test_viagem_etanol_consumo_padrao(base: Path) -> None:
    resposta = consultas.custo_da_viagem_familia(
        "Vitória, ES",
        "Campinas, SP",
        distancia_km=252,
        produto="etanol",
        caminho_base=base,
    )
    # 252 km ÷ 8,4 km/l = 30 litros; medianas 4,30 e 4,00.
    assert resposta["premissas"]["consumo_km_por_unidade"] == 8.4
    assert resposta["premissas"]["quantidade_estimada"] == 30
    assert resposta["origem"]["custo_mediana_rs"] == 129.0
    assert resposta["destino"]["custo_mediana_rs"] == 120.0


def test_viagem_produto_ausente_no_destino_parcial(base: Path) -> None:
    resposta = consultas.custo_da_viagem_familia(
        "Vitória, ES", "Campinas, SP", produto="gnv", caminho_base=base
    )
    assert resposta["origem"]["disponivel"] is True
    assert resposta["premissas"]["unidade_quantidade"] == "m³"
    destino = resposta["destino"]
    assert destino["disponivel"] is False
    assert "não está na amostra" in destino["motivo"]
    assert resposta["diferenca_destino_menos_origem"] is None
    assert resposta["falhas_parciais"]
    cartao = resposta["cartao_compartilhavel"]
    assert len(cartao) <= 600
    assert "sem amostra deste produto na semana" in cartao
    assert "diferença não é calculada" in cartao


def test_viagem_cidade_fora_da_amostra_parcial_e_total(base: Path) -> None:
    parcial = consultas.custo_da_viagem_familia(
        "Vitória, ES", "Serra, ES", caminho_base=base
    )
    assert parcial["origem"]["disponivel"] is True
    assert parcial["destino"]["disponivel"] is False
    assert "Vitória" in parcial["destino"]["cidades_da_uf_na_amostra"]
    assert parcial["diferenca_destino_menos_origem"] is None

    erro = consultas.custo_da_viagem_familia(
        "Serra, ES", "Vila Velha, ES", caminho_base=base
    )
    assert "nenhuma das duas está na amostra" in erro["erro"]
    assert "fonte" in erro


def test_viagem_sem_semana_em_comum_nao_compara(base: Path) -> None:
    erro = consultas.custo_da_viagem_familia(
        "Vitória, ES", "Campinas, SP", produto="diesel_s10",
        caminho_base=base,
    )
    assert "sem nenhuma semana em comum" in erro["erro"]
    assert erro["semana_mais_recente_origem"] == "2026-12-14"
    assert erro["semana_mais_recente_destino"] == "2026-12-07"


def test_viagem_semana_pedida_amostra_pequena_dos_dois_lados(
    base: Path,
) -> None:
    resposta = consultas.custo_da_viagem_familia(
        "Vitória, ES", "Campinas, SP", semana="2026-12-07",
        caminho_base=base,
    )
    assert resposta["semana_referencia"] == "2026-12-07"
    assert resposta["origem"]["mediana"] == 6.4
    assert resposta["destino"]["mediana"] == 5.9
    assert resposta["destino"]["amostra_postos"] == 1
    assert len(resposta["alertas"]) == 2
    assert "Amostra pequena na origem e na destino" in (
        resposta["cartao_compartilhavel"]
    )


def test_viagem_recusas_e_validacoes(base: Path) -> None:
    glp = consultas.custo_da_viagem_familia(
        "Vitória, ES", "Campinas, SP", produto="glp", caminho_base=base
    )
    assert "não se aplica ao GLP P13" in glp["erro"]
    assert "cesta_mensal" in glp["alternativa"]

    mesma = consultas.custo_da_viagem_familia(
        "Vitória, ES", "Vitória, ES", caminho_base=base
    )
    assert "mesma cidade" in mesma["erro"]

    for kwargs in (
        {"distancia_km": 0},
        {"distancia_km": -10},
        {"consumo_km_por_unidade": 0},
        {"consumo_km_por_unidade": True},
        {"ida_e_volta": "sim"},
    ):
        erro = consultas.custo_da_viagem_familia(
            "Vitória, ES", "Campinas, SP", caminho_base=base, **kwargs
        )
        assert "erro" in erro, kwargs


def test_viagem_exportacao_markdown_e_csv(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", str(base))
    markdown = server.custo_da_viagem_familia(
        "Vitória, ES", "Campinas, SP", formato="markdown"
    )
    assert markdown["parcial"] is False
    conteudo = markdown["conteudo"]
    assert "# Preço na Bomba — custo da viagem da família" in conteudo
    assert "Fonte oficial: ANP" in conteudo
    assert "## Origem (1)" in conteudo
    assert "## Destino (1)" in conteudo
    assert "cartao_compartilhavel" in conteudo or "Cartão" in conteudo

    csv_resposta = server.custo_da_viagem_familia(
        "Vitória, ES", "Campinas, SP", produto="gnv", formato="csv"
    )
    assert csv_resposta["parcial"] is True
    assert "secao" in csv_resposta["conteudo"]
    assert "Origem" in csv_resposta["conteudo"]
    assert "falha parcial" in csv_resposta["conteudo"].lower()
