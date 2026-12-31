"""Resumo semanal da família sobre base sintética, sem internet.

Vitória tem gasolina e etanol com 6 revendas pareadas nas duas semanas
(mais uma só na atual e outra só na anterior, para a variação pareada
não confundir composição da amostra com preço) e GLP com 2 revendas
(amostra pequena). Campinas só tem dado na semana anterior (vigia sem
amostra) e Serra não está na amostra.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from preco_na_bomba_mcp import resumo, server, vigias
from preco_na_bomba_mcp.ingestao import COLUNAS_ESPERADAS, executar_ingestao


def cnpj_sintetico(base12: str) -> str:
    digitos = base12
    for tamanho in (12, 13):
        pesos = list(range(tamanho - 7, 1, -1)) + list(range(9, 1, -1))
        resto = sum(int(d) * p for d, p in zip(digitos, pesos)) % 11
        digitos += str(0 if resto < 2 else 11 - resto)
    return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"


CNPJS = [
    cnpj_sintetico(f"{300000000000 + i * 11111111111:012d}"[:12])
    for i in range(12)
]
UNIDADES = {
    "GASOLINA": "R$ / litro",
    "ETANOL": "R$ / litro",
    "GLP": "R$ / 13 kg",
}


def linha(
    indice: int, produto: str, preco: str, data: str, **mudancas: str
) -> str:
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
    campos.update(mudancas)
    return ";".join(campos[coluna] for coluna in COLUNAS_ESPERADAS)


def semana(
    data: str,
    gasolina: list[str],
    etanol: list[str],
    glp: list[str],
) -> list[str]:
    linhas = [
        linha(i, "GASOLINA", preco, data) for i, preco in enumerate(gasolina)
    ]
    linhas += [
        linha(i, "ETANOL", preco, data) for i, preco in enumerate(etanol)
    ]
    linhas += [
        linha(
            6 + i, "GLP", preco, data,
            Revenda=f"GAS {6 + i} LTDA", Bandeira="Liquigas",
        )
        for i, preco in enumerate(glp)
    ]
    return linhas


def gerar_base(pasta: Path, linhas: list[str]) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / "ultimas-4-semanas.csv"
    arquivo.write_text(
        ";".join(COLUNAS_ESPERADAS) + "\n" + "\n".join(linhas) + "\n",
        encoding="utf-8-sig",
    )
    destino = pasta / "precos.db"
    executar_ingestao(destino=destino, arquivos_locais=[arquivo])
    return destino


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    linhas: list[str] = []
    # Semana anterior (coleta 08/12): medianas gasolina 6,75 (pareada),
    # etanol 4,75 e GLP 115.
    linhas += semana(
        "08/12/2026",
        ["6,50", "6,60", "6,70", "6,80", "6,90", "7,00"],
        ["4,50", "4,60", "4,70", "4,80", "4,90", "5,00"],
        ["110,00", "120,00"],
    )
    # Revenda só na semana anterior e Campinas só na anterior.
    linhas.append(linha(9, "GASOLINA", "6,00", "08/12/2026"))
    linhas.append(
        linha(
            10, "GASOLINA", "6,10", "08/12/2026", Municipio="CAMPINAS",
            **{"Estado - Sigla": "SP"},
        )
    )
    # Semana vigente (coleta 15/12): medianas gasolina 6,44, etanol
    # 4,725 e GLP 117; revenda 8 só na vigente.
    linhas += semana(
        "15/12/2026",
        ["6,20", "6,40", "6,44", "6,44", "6,60", "7,20"],
        ["4,60", "4,65", "4,70", "4,75", "4,80", "4,85"],
        ["112,00", "122,00"],
    )
    linhas.append(linha(8, "GASOLINA", "6,90", "15/12/2026"))
    return gerar_base(tmp_path_factory.mktemp("base-resumo"), linhas)


@pytest.fixture()
def arquivo_vigias(tmp_path: Path) -> Path:
    return tmp_path / "vigias.json"


def chamar(base: Path, arquivo_vigias: Path, **kwargs) -> dict:
    return resumo.resumo_semanal_da_familia(
        "Vitória", uf="ES", caminho_base=base,
        caminho_vigias=arquivo_vigias, **kwargs,
    )


def test_sem_vigia_responde_cesta_e_explica_primeiro(
    base: Path, arquivo_vigias: Path
) -> None:
    resposta = chamar(base, arquivo_vigias)
    assert "erro" not in resposta, resposta
    assert resposta["semana_referencia"] == "2026-12-14"
    bloco = resposta["vigias"]
    assert bloco["disponivel"] is True
    assert bloco["total_vigias"] == 0
    assert "criar_vigia" in bloco["como_criar_primeiro_vigia"]
    assert "Vigias: nenhum" in resposta["cartao_compartilhavel"]
    # Cesta com padrões declarados: 1.000 km/mês, 12 e 8,4 km/l, 1 botijão.
    premissas = resposta["cesta"]["premissas"]
    assert premissas["km_por_mes"] == 1000
    assert premissas["origem_km_por_mes"] == "padrão declarado da ferramenta"
    cenarios = {c["cenario"]: c for c in resposta["cesta"]["cenarios"]}
    assert cenarios["gasolina"]["total_casa_rs"] == 653.67
    assert cenarios["etanol"]["total_casa_rs"] == 679.50
    assert resposta["cesta"]["botijao"]["custo_rs"] == 117.0
    assert resposta["fonte"]["semana_referencia"] == "2026-12-14"
    assert resposta["fonte"]["amostra"] == 7 + 6 + 2
    assert "explícita e local" in resposta["observacao"]
    assert "sem alerta automático" in resposta["observacao"]


def test_premissas_informadas_e_botijao_zero(
    base: Path, arquivo_vigias: Path
) -> None:
    resposta = chamar(
        base, arquivo_vigias, km_por_mes=600, consumo_gasolina_km_l=10,
        botijoes_por_mes=0,
    )
    premissas = resposta["cesta"]["premissas"]
    assert premissas["km_por_mes"] == 600
    assert premissas["origem_km_por_mes"] == "informado na consulta"
    assert resposta["cesta"]["botijao"]["incluido"] is False
    assert resposta["variacao_pareada_cesta"]["botijao"]["incluido"] is False
    acompanhados = {
        item["produto"]["codigo"]
        for item in resposta["produtos_acompanhados"]
    }
    assert "glp_p13" not in acompanhados
    assert "GLP" not in resposta["cartao_compartilhavel"]


def test_variacao_pareada_so_revendas_nas_duas_semanas(
    base: Path, arquivo_vigias: Path
) -> None:
    resposta = chamar(base, arquivo_vigias)
    variacao = resposta["variacao_pareada_cesta"]
    assert variacao["disponivel"] is True
    assert variacao["semana_comparada"] == "2026-12-07"
    por_cenario = {i["cenario"]: i for i in variacao["por_cenario"]}
    gasolina = por_cenario["gasolina"]
    # 6 pareadas: a revenda só na vigente e a só na anterior ficam fora,
    # e a mediana anterior pareada (6,75) não é a da amostra toda (6,70).
    assert gasolina["amostra_pareada"] == 6
    assert gasolina["mediana_anterior_pareada"] == 6.75
    assert gasolina["mediana_atual_pareada"] == 6.44
    assert gasolina["custo_veiculo_anterior_pareado_rs"] == 562.50
    assert gasolina["total_casa_anterior_pareado_rs"] == 677.50
    assert gasolina["total_casa_atual_pareado_rs"] == 653.67
    assert gasolina["diferenca_total_casa_rs"] == -23.83
    assert gasolina["diferenca_total_casa_pct"] == -3.52
    etanol = por_cenario["etanol"]
    assert etanol["diferenca_total_casa_rs"] == -0.98
    botijao = variacao["botijao"]
    assert botijao["amostra_pareada"] == 2
    assert botijao["amostra_pequena_pareada"] is True
    assert botijao["diferenca_rs"] == 2.0
    assert any(
        "Amostra pareada pequena do botijão" in alerta
        for alerta in resposta["alertas"]
    )


def test_maior_queda_e_alta_e_economia_com_formula_e_limites(
    base: Path, arquivo_vigias: Path
) -> None:
    resposta = chamar(base, arquivo_vigias)
    extremos = resposta["maior_queda_e_alta"]
    assert extremos["disponivel"] is True
    assert extremos["revendas_pareadas"] == 6 + 6 + 2
    queda = extremos["maior_queda"]
    assert queda["produto"]["codigo"] == "gasolina_c"
    assert queda["preco_anterior"] == 6.80
    assert queda["preco_atual"] == 6.44
    assert queda["diferenca_pct"] == -5.29
    assert queda["semana_anterior"] == "2026-12-07"
    assert queda["cruzamento_sugerido"]["identificador"]["valor"] in (
        queda["cnpj"]
    )
    alta = extremos["maior_alta"]
    assert alta["produto"]["codigo"] == "gasolina_c"
    assert alta["diferenca_pct"] == 2.86
    assert any(
        item["identificador"]["valor"] == queda["cnpj"]
        for item in resposta["cruzamentos_sugeridos"]
    )

    economia = resposta["economia_estimada"]
    assert "quantidade do mês" in economia["formula"]
    assert "mediana" in economia["formula"]
    assert any("deslocamento" in limite for limite in economia["limites"])
    assert any(
        "sem indicar posto" in limite for limite in economia["limites"]
    )
    por_cenario = {i["cenario"]: i for i in economia["por_cenario"]}
    # Gasolina: 83,333 l × (6,44 − 6,20) + 1 × (117 − 112) = 25,00.
    assert por_cenario["gasolina"]["economia_estimada_mes_rs"] == 25.0
    assert por_cenario["etanol"]["economia_estimada_mes_rs"] == 19.88


def test_vigias_estados_transicao_e_sem_amostra(
    base: Path, arquivo_vigias: Path
) -> None:
    vigias.criar_vigia(
        "gasolina", 6.50, direcao="abaixo", cidade="Vitória, ES",
        caminho_vigias=arquivo_vigias,
    )
    vigias.criar_vigia(
        "glp", 130, direcao="acima", uf="ES",
        caminho_vigias=arquivo_vigias,
    )
    vigias.criar_vigia(
        "gasolina", 6.20, cidade="Campinas, SP",
        caminho_vigias=arquivo_vigias,
    )
    resposta = chamar(base, arquivo_vigias)
    bloco = resposta["vigias"]
    assert bloco["total_vigias"] == 3
    assert bloco["avisos_novos"] == 1
    assert bloco["resumo_por_estado"] == {
        "cruzou": 1, "nao_cruzou": 1, "sem_amostra": 1,
    }
    sem_amostra = bloco["vigias_sem_amostra"]
    assert len(sem_amostra) == 1
    assert "não cruzou nem deixou de cruzar" in sem_amostra[0]["motivo"]
    assert any(
        "Sem amostra" in falha for falha in resposta["falhas_parciais"]
    )
    cartao = resposta["cartao_compartilhavel"]
    assert "3 no total, 1 aviso(s) novo(s), 1 sem amostra" in cartao

    # Segunda conferência: aviso não se repete, sem amostra segue declarada.
    repetida = chamar(base, arquivo_vigias)
    assert repetida["vigias"]["avisos_novos"] == 0
    assert repetida["vigias"]["resumo_por_estado"] == {
        "continua_cruzado": 1, "nao_cruzou": 1, "sem_amostra": 1,
    }


def test_produto_de_vigia_entra_nos_acompanhados(
    base: Path, arquivo_vigias: Path
) -> None:
    vigias.criar_vigia(
        "diesel_s10", 6.00, cidade="Vitória, ES",
        caminho_vigias=arquivo_vigias,
    )
    resposta = chamar(base, arquivo_vigias)
    acompanhados = {
        item["produto"]["codigo"]: item["origem"]
        for item in resposta["produtos_acompanhados"]
    }
    assert acompanhados["gasolina_c"] == ["cesta"]
    assert acompanhados["diesel_s10"] == ["vigia"]
    por_produto = {
        item["produto"]["codigo"]: item
        for item in resposta["maior_queda_e_alta"]["por_produto"]
    }
    assert por_produto["diesel_s10"]["disponivel"] is False
    assert por_produto["diesel_s10"]["motivo"]


def test_cartao_limite_semana_amostra_fonte_e_sem_recomendacao(
    base: Path, arquivo_vigias: Path
) -> None:
    resposta = chamar(base, arquivo_vigias)
    cartao = resposta["cartao_compartilhavel"]
    assert len(cartao) <= 600
    assert resposta["caracteres_cartao"] == len(cartao)
    assert resposta["limite_caracteres_cartao"] == 600
    assert "Resumo da família em Vitória/ES" in cartao
    assert "semana de 14/12/2026" in cartao
    assert "Amostra ANP" in cartao
    assert "GLP 2" in cartao
    assert "Amostra pequena" in cartao  # GLP com 2 revendas
    assert "Fonte: ANP" in cartao
    assert "https://gersonfreire.github.io/" in cartao
    assert "https://github.com/gersonfreire/preco-na-bomba-mcp" in cartao
    assert "sem alerta automático" in cartao
    assert "nem recomendação" in cartao

    texto = json.dumps(resposta, ensure_ascii=False).lower()
    for proibido in (
        "recomendamos", "recomendo", "vá ao", "abasteça", "melhor posto",
        "vale a pena", "imperdível", "aproveite", "prefira",
        "deve abastecer", "escolha o posto",
    ):
        assert proibido not in texto


def test_cidade_fora_da_amostra_sem_cartao_nem_preco(
    base: Path, arquivo_vigias: Path
) -> None:
    resposta = resumo.resumo_semanal_da_familia(
        "Serra", uf="ES", caminho_base=base, caminho_vigias=arquivo_vigias
    )
    assert "erro" in resposta
    assert "cartao_compartilhavel" not in resposta
    assert "não está na amostra" in resposta["erro"]
    assert resposta["cidades_da_uf_na_amostra"]
    assert "fonte" in resposta


def test_arquivo_de_vigias_corrompido_nao_derruba_cesta(
    base: Path, arquivo_vigias: Path
) -> None:
    arquivo_vigias.write_text("{não é json", encoding="utf-8")
    resposta = chamar(base, arquivo_vigias)
    assert "erro" not in resposta
    assert resposta["vigias"]["disponivel"] is False
    assert "corrompido" in resposta["vigias"]["motivo"]
    assert resposta["falhas_parciais"]
    assert "indisponível" in resposta["cartao_compartilhavel"]
    assert arquivo_vigias.read_text(encoding="utf-8") == "{não é json"


def test_sem_semana_anterior_variacao_e_extremos_indisponiveis(
    tmp_path: Path, arquivo_vigias: Path
) -> None:
    linhas = semana(
        "15/12/2026",
        ["6,20", "6,40", "6,44", "6,44", "6,60", "7,20"],
        ["4,60", "4,65", "4,70", "4,75", "4,80", "4,85"],
        ["112,00", "122,00"],
    )
    base_uma_semana = gerar_base(tmp_path / "uma-semana", linhas)
    resposta = chamar(base_uma_semana, arquivo_vigias)
    assert "erro" not in resposta, resposta
    assert resposta["variacao_pareada_cesta"]["disponivel"] is False
    assert resposta["variacao_pareada_cesta"]["motivo"]
    extremos = resposta["maior_queda_e_alta"]
    assert extremos["disponivel"] is False
    assert extremos["maior_queda"] is None
    assert extremos["maior_alta"] is None
    assert "sem semana anterior comparável" in (
        resposta["cartao_compartilhavel"]
    )
    # Economia da semana continua calculável, com fórmula e limites.
    assert resposta["economia_estimada"]["por_cenario"][0]["disponivel"]


def test_exportacao_markdown_e_csv_com_fonte_e_parcialidade(
    base: Path, arquivo_vigias: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", str(base))
    monkeypatch.setenv("PRECO_NA_BOMBA_VIGIAS", str(arquivo_vigias))
    vigias.criar_vigia(
        "gasolina", 6.20, cidade="Campinas, SP",
        caminho_vigias=arquivo_vigias,
    )
    markdown = server.resumo_semanal_da_familia(
        "Vitória", uf="ES", formato="markdown"
    )
    assert markdown["formato"] == "markdown"
    assert markdown["parcial"] is True  # vigia de Campinas sem amostra
    conteudo = markdown["conteudo"]
    assert "resumo semanal da família" in conteudo
    assert "Fonte oficial" in conteudo
    assert "Cartão compartilhável" in conteudo
    assert "Variação pareada da cesta" in conteudo
    assert "Economia estimada" in conteudo
    assert "Vigias sem amostra" in conteudo
    csv = server.resumo_semanal_da_familia(
        "Vitória", uf="ES", formato="csv"
    )
    assert csv["formato"] == "csv"
    assert csv["parcial"] is True
    assert "secao" in csv["conteudo"]
    assert "Fonte oficial" in csv["conteudo"]


def test_roteiro_acompanhe_familia_renderiza() -> None:
    resultado = asyncio.run(
        server.mcp.get_prompt(
            "acompanhe_preco_da_minha_familia",
            {"cidade": "Vitória", "uf": "ES"},
        )
    )
    texto = resultado.messages[0].content.text
    assert "resumo_semanal_da_familia" in texto
    assert "explícita e local" in texto
    assert "não há notificação em segundo plano" in texto
    assert "não é tempo real" in texto
    assert "sem amostra nunca é" in texto
