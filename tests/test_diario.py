"""Diário local de abastecimento sobre base sintética do próprio pipeline.

Nenhum teste acessa a internet: a base nasce de CSV sintético no formato
medido da ANP e o diário vive num arquivo temporário fora da base.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from preco_na_bomba_mcp import diario, server
from preco_na_bomba_mcp.ingestao import COLUNAS_ESPERADAS, executar_ingestao


def cnpj_sintetico(base12: str) -> str:
    digitos = base12
    for tamanho in (12, 13):
        pesos = list(range(tamanho - 7, 1, -1)) + list(range(9, 1, -1))
        resto = sum(int(d) * p for d, p in zip(digitos, pesos)) % 11
        digitos += str(0 if resto < 2 else 11 - resto)
    return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"


CNPJS = [
    cnpj_sintetico(base)
    for base in ("112223330001", "445556660001", "778889990001")
]
UNIDADES = {"GASOLINA": "R$ / litro", "ETANOL": "R$ / litro"}


def linha(indice: int, produto: str, preco: str, data: str) -> str:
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
        "Produto": produto,
        "Data da Coleta": data,
        "Valor de Venda": preco,
        "Valor de Compra": "",
        "Unidade de Medida": UNIDADES[produto],
        "Bandeira": "BRANCA",
    }
    return ";".join(campos[coluna] for coluna in COLUNAS_ESPERADAS)


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = tmp_path_factory.mktemp("base-diario")
    # Semana de 14/12/2026 em Vitória: mediana gasolina 6,10 e etanol
    # 4,20, três revendas de cada (amostra pequena).
    linhas = [
        linha(i, "GASOLINA", preco, "15/12/2026")
        for i, preco in enumerate(("6,00", "6,10", "6,20"))
    ] + [
        linha(i, "ETANOL", preco, "15/12/2026")
        for i, preco in enumerate(("4,10", "4,20", "4,30"))
    ]
    arquivo = pasta / "ultimas-4-semanas.csv"
    arquivo.write_text(
        ";".join(COLUNAS_ESPERADAS) + "\n" + "\n".join(linhas) + "\n",
        encoding="utf-8-sig",
    )
    destino = pasta / "precos.db"
    executar_ingestao(destino=destino, arquivos_locais=[arquivo])
    return destino


@pytest.fixture()
def arquivo_diario(tmp_path: Path) -> Path:
    return tmp_path / "diario.json"


def registrar(arquivo_diario: Path, *args, **kwargs) -> dict:
    resposta = diario.registrar_abastecimento(
        *args, caminho_diario=arquivo_diario, **kwargs
    )
    assert "erro" not in resposta, resposta
    return resposta["abastecimento_registrado"]


def diario_medido(arquivo_diario: Path) -> None:
    """Gasolina a 12 km/l e etanol a 8,4 km/l, medidos em pares válidos."""
    registrar(
        arquivo_diario, "2026-11-02", "gasolina", 40, 240.0,
        odometro_km=10000, tanque_cheio=True,
    )
    registrar(
        arquivo_diario, "2026-11-16", "gasolina", 40, 244.0,
        odometro_km=10480, tanque_cheio=True,
    )
    # Troca de combustível: o trecho misturado é descartado e declarado.
    registrar(
        arquivo_diario, "2026-11-18", "etanol", 35, 147.0,
        odometro_km=10500, tanque_cheio=True,
    )
    registrar(
        arquivo_diario, "2026-12-02", "etanol", 40, 168.0,
        odometro_km=10836, tanque_cheio=True,
    )
    registrar(arquivo_diario, "2026-12-10", "gasolina", 20, 122.0)


def test_registrar_listar_remover(arquivo_diario: Path) -> None:
    criado = registrar(
        arquivo_diario, "20/12/2026", "gasolina", 38.5, 232.40,
        odometro_km=84500, tanque_cheio=True,
    )
    assert criado["data"] == "2026-12-20"
    assert criado["combustivel"]["codigo"] == "gasolina_c"
    assert criado["preco_unitario_rs"] == pytest.approx(6.036, abs=0.001)
    guardado = json.loads(arquivo_diario.read_text(encoding="utf-8"))
    assert guardado["abastecimentos"][0]["id"] == criado["id"]

    registrar(arquivo_diario, "2026-12-22", "etanol", 30, 126.0)
    listagem = diario.listar_abastecimentos(caminho_diario=arquivo_diario)
    assert listagem["total_registros"] == 2
    assert listagem["abastecimentos"][0]["data"] == "2026-12-22"
    filtrada = diario.listar_abastecimentos(
        combustivel="gasolina", mes="12/2026", limite=1,
        caminho_diario=arquivo_diario,
    )
    assert filtrada["total_filtrados"] == 1
    assert filtrada["truncado"] is False
    assert "fonte" in filtrada

    removido = diario.remover_abastecimento(
        criado["id"], caminho_diario=arquivo_diario
    )
    assert removido["total_registros"] == 1
    erro = diario.remover_abastecimento(
        criado["id"], caminho_diario=arquivo_diario
    )
    assert "não encontrado" in erro["erro"]


def test_registrar_invalido_nao_grava(arquivo_diario: Path) -> None:
    for args in (
        ("2026-12-20", "glp", 1, 115.0),
        ("2026-12-20", "gasolina", 0, 100.0),
        ("2026-12-20", "gasolina", 40, -1.0),
        ("20-12-2026", "gasolina", 40, 240.0),
        ("2999-01-01", "gasolina", 40, 240.0),
        ("2026-12-20", "querosene", 40, 240.0),
    ):
        resposta = diario.registrar_abastecimento(
            *args, caminho_diario=arquivo_diario
        )
        assert "erro" in resposta, args
    resposta = diario.registrar_abastecimento(
        "2026-12-20", "gasolina", 40, 240.0, odometro_km=-5,
        caminho_diario=arquivo_diario,
    )
    assert "erro" in resposta
    assert not arquivo_diario.exists()


def test_consumo_custo_gasto_e_paridade_medidos(
    base: Path, arquivo_diario: Path
) -> None:
    diario_medido(arquivo_diario)
    resposta = diario.diario_do_meu_carro(
        cidade="Vitória", uf="ES", mes="2026-12",
        caminho_base=base, caminho_diario=arquivo_diario,
    )
    assert "erro" not in resposta, resposta
    por_combustivel = {
        item["combustivel"]["codigo"]: item
        for item in resposta["consumo"]["por_combustivel"]
    }
    gasolina = por_combustivel["gasolina_c"]
    assert gasolina["pares_validos"] == 1
    assert gasolina["km_total"] == 480
    assert gasolina["litros_denominador"] == 40
    assert gasolina["consumo_km_por_unidade"] == 12.0
    etanol = por_combustivel["etanol"]
    assert etanol["consumo_km_por_unidade"] == 8.4
    # O trecho da troca de combustível foi descartado e declarado.
    descartados = resposta["consumo"]["intervalos_descartados"]
    assert len(descartados) == 1
    assert "misturado" in descartados[0]["motivo"]

    custo = resposta["custo_por_km_registrado"]
    assert custo["km_denominador"] == 816
    assert custo["valor_denominador_rs"] == 412.0
    assert custo["custo_por_km_rs"] == pytest.approx(412 / 816, abs=0.0001)

    gasto = resposta["gasto_mes"]
    assert gasto["periodo"] == {"inicio": "2026-12-01", "fim": "2026-12-31"}
    assert gasto["abastecimentos"] == 2
    assert gasto["valor_total_rs"] == 290.0

    paridade = resposta["paridade_etanol_gasolina"]
    assert paridade["origem"] == "medido_no_diario"
    assert paridade["razao_etanol_gasolina"] == pytest.approx(0.70)

    comparacao = resposta["comparacao_anp"]
    assert comparacao["disponivel"] is True
    assert comparacao["semana_referencia"] == "2026-12-14"
    assert comparacao["gasolina"]["mediana"] == 6.10
    assert comparacao["etanol"]["mediana"] == 4.20
    assert comparacao["gasolina"]["amostra_postos"] == 3
    custo_km = comparacao["custo_por_km_calculado"]
    assert custo_km["gasolina_rs"] == pytest.approx(6.10 / 12, abs=0.0001)
    assert custo_km["etanol_rs"] == pytest.approx(4.20 / 8.4, abs=0.0001)
    assert custo_km["diferenca_estimada_1000km_rs"] == pytest.approx(
        8.33, abs=0.01
    )
    assert resposta["fonte"]["semana_referencia"] == "2026-12-14"
    assert resposta["fonte"]["amostra"] == 6
    assert resposta["falhas_parciais"] == []

    cartao = resposta["cartao_compartilhavel"]
    assert len(cartao) <= 600
    assert resposta["caracteres_cartao"] == len(cartao)
    assert "semana de 14/12/2026" in cartao
    assert "Amostra ANP: gasolina 3, etanol 3" in cartao
    assert "Pequena: indicativo" in cartao
    assert "Fonte: ANP" in cartao
    assert "Fórmula:" in cartao
    assert "R$ 290,00" in cartao

    texto = json.dumps(resposta, ensure_ascii=False).lower()
    for proibido in (
        "recomendamos", "recomendo", "vá ao", "abasteça", "melhor posto",
        "vale a pena", "imperdível", "aproveite", "prefira",
        "deve abastecer", "escolha o posto", "compensa abastecer",
    ):
        assert proibido not in texto


def test_parcial_entre_tanques_cheios_soma_no_denominador(
    arquivo_diario: Path,
) -> None:
    registrar(
        arquivo_diario, "2026-11-02", "gasolina", 40, 240.0,
        odometro_km=10000, tanque_cheio=True,
    )
    registrar(arquivo_diario, "2026-11-09", "gasolina", 10, 61.0)
    registrar(
        arquivo_diario, "2026-11-16", "gasolina", 30, 183.0,
        odometro_km=10480, tanque_cheio=True,
    )
    resposta = diario.diario_do_meu_carro(caminho_diario=arquivo_diario)
    intervalo = resposta["consumo"]["intervalos_validos"][0]
    assert intervalo["litros_denominador"] == 40
    assert intervalo["abastecimentos_no_denominador"] == 2
    assert intervalo["consumo_km_por_unidade"] == 12.0
    # Sem cidade, sem cartão e sem preço consultado.
    assert resposta["cartao_compartilhavel"] is None
    assert resposta["comparacao_anp"]["disponivel"] is False


def test_par_implausivel_e_odometro_parado_descartados(
    arquivo_diario: Path,
) -> None:
    registrar(
        arquivo_diario, "2026-11-02", "gasolina", 40, 240.0,
        odometro_km=10000, tanque_cheio=True,
    )
    # 480 km com 4 litros: consumo implausível, par descartado.
    registrar(
        arquivo_diario, "2026-11-16", "gasolina", 4, 24.0,
        odometro_km=10480, tanque_cheio=True,
    )
    # Odômetro que não avança: também descartado.
    registrar(
        arquivo_diario, "2026-11-20", "gasolina", 40, 240.0,
        odometro_km=10480, tanque_cheio=True,
    )
    resposta = diario.diario_do_meu_carro(caminho_diario=arquivo_diario)
    assert resposta["consumo"]["por_combustivel"] == []
    motivos = [
        item["motivo"]
        for item in resposta["consumo"]["intervalos_descartados"]
    ]
    assert any("plausível" in motivo for motivo in motivos)
    assert any("não é maior" in motivo for motivo in motivos)
    assert resposta["custo_por_km_registrado"]["disponivel"] is False


def test_sem_medicao_usa_referencia_rotulada(
    base: Path, arquivo_diario: Path
) -> None:
    registrar(arquivo_diario, "2026-12-10", "gasolina", 20, 122.0)
    resposta = diario.diario_do_meu_carro(
        cidade="Vitória", uf="ES",
        caminho_base=base, caminho_diario=arquivo_diario,
    )
    paridade = resposta["paridade_etanol_gasolina"]
    assert paridade["origem"] == "regra_de_referencia_70"
    assert paridade["razao_etanol_gasolina"] == 0.70
    assert "referência" in paridade["declaracao"]
    custo = resposta["comparacao_anp"]["custo_por_km_calculado"]
    assert custo["disponivel"] is False
    cartao = resposta["cartao_compartilhavel"]
    assert "regra de referência de 70%" in cartao
    assert len(cartao) <= 600


def test_um_lado_medido_deriva_o_outro_pela_referencia(
    base: Path, arquivo_diario: Path
) -> None:
    registrar(
        arquivo_diario, "2026-11-02", "gasolina", 40, 240.0,
        odometro_km=10000, tanque_cheio=True,
    )
    registrar(
        arquivo_diario, "2026-11-16", "gasolina", 40, 244.0,
        odometro_km=10480, tanque_cheio=True,
    )
    resposta = diario.diario_do_meu_carro(
        cidade="Vitória", uf="ES",
        caminho_base=base, caminho_diario=arquivo_diario,
    )
    paridade = resposta["paridade_etanol_gasolina"]
    assert paridade["origem"] == "regra_de_referencia_70_com_um_medidos"
    assert paridade["consumo_gasolina_km_l"] == 12.0
    assert paridade["consumo_etanol_km_l"] == 8.4
    assert resposta["comparacao_anp"]["custo_por_km_calculado"][
        "disponivel"
    ] is True


def test_cidade_fora_da_amostra_sem_preco_estimado(
    base: Path, arquivo_diario: Path
) -> None:
    diario_medido(arquivo_diario)
    resposta = diario.diario_do_meu_carro(
        cidade="Serra", uf="ES", mes="2026-12",
        caminho_base=base, caminho_diario=arquivo_diario,
    )
    # O diário responde; só a comparação ANP fica indisponível.
    assert resposta["gasto_mes"]["valor_total_rs"] == 290.0
    comparacao = resposta["comparacao_anp"]
    assert comparacao["disponivel"] is False
    assert "não está na amostra" in comparacao["motivo"]
    assert comparacao["cidades_da_uf_na_amostra"]
    assert "mediana" not in json.dumps(comparacao)
    assert resposta["cartao_compartilhavel"] is None
    assert resposta["falhas_parciais"]


def test_arquivo_corrompido_erro_claro(
    base: Path, arquivo_diario: Path
) -> None:
    arquivo_diario.write_text("{não é json", encoding="utf-8")
    for resposta in (
        diario.listar_abastecimentos(caminho_diario=arquivo_diario),
        diario.registrar_abastecimento(
            "2026-12-20", "gasolina", 40, 240.0,
            caminho_diario=arquivo_diario,
        ),
        diario.diario_do_meu_carro(
            cidade="Vitória", uf="ES",
            caminho_base=base, caminho_diario=arquivo_diario,
        ),
    ):
        assert "corrompido" in resposta["erro"]
    assert arquivo_diario.read_text(encoding="utf-8") == "{não é json"

    arquivo_diario.write_text(
        json.dumps({"abastecimentos": [{"id": "x"}]}), encoding="utf-8"
    )
    assert "corrompido" in diario.listar_abastecimentos(
        caminho_diario=arquivo_diario
    )["erro"]


def test_duplicado_avisa_sem_bloquear(arquivo_diario: Path) -> None:
    registrar(arquivo_diario, "2026-12-10", "gasolina", 20, 122.0)
    resposta = diario.registrar_abastecimento(
        "2026-12-10", "gasolina", 20, 122.0, caminho_diario=arquivo_diario
    )
    assert resposta["total_registros"] == 2
    assert any("idêntico" in alerta for alerta in resposta["alertas"])


def test_exportacao_diario(
    base: Path, arquivo_diario: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", str(base))
    monkeypatch.setenv("PRECO_NA_BOMBA_DIARIO", str(arquivo_diario))
    diario_medido(arquivo_diario)
    markdown = server.diario_do_meu_carro(
        cidade="Vitória", uf="ES", mes="2026-12", formato="markdown"
    )
    assert "diário do meu carro" in markdown["conteudo"]
    assert "Consumo — por combustível" in markdown["conteudo"]
    assert "Cartão compartilhável" in markdown["conteudo"]
    assert "Fonte oficial" in markdown["conteudo"]
    assert markdown["parcial"] is False

    fora = server.diario_do_meu_carro(
        cidade="Serra", uf="ES", formato="markdown"
    )
    assert fora["parcial"] is True
    assert "Comparação ANP" in fora["conteudo"]

    csv = server.listar_abastecimentos(formato="csv")
    assert "secao" in csv["conteudo"]
    assert "Abastecimentos" in csv["conteudo"]


def test_base_ausente_nao_derruba_diario(
    tmp_path: Path, arquivo_diario: Path
) -> None:
    diario_medido(arquivo_diario)
    resposta = diario.diario_do_meu_carro(
        cidade="Vitória", uf="ES",
        caminho_base=tmp_path / "sem-base.db",
        caminho_diario=arquivo_diario,
    )
    assert resposta["gasto_mes"]["valor_total_rs"] == 290.0
    assert resposta["comparacao_anp"]["disponivel"] is False
    assert resposta["cartao_compartilhavel"] is None
    assert resposta["falhas_parciais"]


def test_cartao_cidade_nome_longo_cabe_no_limite() -> None:
    cartao = diario._montar_cartao(
        municipio="Santa Maria do Longo Nome de Exemplo do Norte",
        uf="ES",
        semana="2026-12-14",
        gasto_mes={
            "mes": "2026-12", "valor_total_rs": 1234.56,
            "abastecimentos": 9,
        },
        paridade={
            "origem": "medido_no_diario",
            "consumo_gasolina_km_l": 12.0,
            "consumo_etanol_km_l": 8.4,
            "razao_etanol_gasolina": 0.70,
        },
        comparacao={
            "gasolina": {"mediana": 6.10, "amostra_postos": 3},
            "etanol": {"mediana": 4.20, "amostra_postos": 3},
            "amostra_pequena": True,
            "paridade_preco_mediana": 4.20 / 6.10,
            "custo_por_km_calculado": {
                "disponivel": True,
                "gasolina_rs": 0.5083,
                "etanol_rs": 0.50,
                "diferenca_estimada_1000km_rs": 8.33,
            },
        },
    )
    assert len(cartao) <= 600
    assert "semana de 14/12/2026" in cartao
    assert "Amostra ANP" in cartao
    assert "Fonte: ANP" in cartao
