"""Exportação Markdown/CSV no padrão do irmão, sobre base sintética.

Nenhum teste acessa a internet: a base nasce de CSVs sintéticos no formato
medido da ANP, ingeridos pelo próprio pipeline, e as chamadas passam pelas
ferramentas do servidor com o parâmetro ``formato``.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest

from preco_na_bomba_mcp import exportacao, server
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


def gasolina(data: str, vitoria: tuple[str, str, str], campinas: str,
             sao_paulo: str, bh: str) -> list[str]:
    linhas = [
        linha(**{"Data da Coleta": data, "Valor de Venda": vitoria[0]}),
        linha(Revenda="POSTO B LTDA", Bandeira="Shell",
              **{"CNPJ da Revenda": CNPJ_B, "Data da Coleta": data,
                 "Valor de Venda": vitoria[1]}),
        linha(Revenda="POSTO C LTDA", Bandeira="Ipiranga",
              **{"CNPJ da Revenda": CNPJ_C, "Data da Coleta": data,
                 "Valor de Venda": vitoria[2]}),
        linha(Municipio="CAMPINAS", Revenda="POSTO F LTDA",
              **{"Estado - Sigla": "SP", "CNPJ da Revenda": CNPJ_F,
                 "Data da Coleta": data, "Valor de Venda": campinas}),
    ]
    for indice, cnpj in enumerate(CNPJS_SP, start=1):
        linhas.append(linha(
            Municipio="SAO PAULO", Revenda=f"POSTO SP {indice} LTDA",
            **{"Estado - Sigla": "SP", "CNPJ da Revenda": cnpj,
               "Data da Coleta": data, "Valor de Venda": sao_paulo},
        ))
    for indice, cnpj in enumerate(CNPJS_BH, start=1):
        linhas.append(linha(
            Municipio="BELO HORIZONTE", Revenda=f"POSTO BH {indice} LTDA",
            **{"Estado - Sigla": "MG", "CNPJ da Revenda": cnpj,
               "Data da Coleta": data, "Valor de Venda": bh},
        ))
    return linhas


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = tmp_path_factory.mktemp("base-exportacao")
    linhas = gasolina("08/12/2026", ("6,40", "6,60", "6,80"), "6,00", "6,10", "6,20")
    linhas += gasolina("15/12/2026", ("6,50", "6,60", "6,80"), "6,30", "6,00", "6,40")
    linhas += [
        linha(Produto="ETANOL", **{"Valor de Venda": "4,20"}),
        linha(Revenda="POSTO B LTDA", Produto="ETANOL", Bandeira="Shell",
              **{"CNPJ da Revenda": CNPJ_B, "Valor de Venda": "4,40"}),
        linha(Produto="DIESEL S10", **{"Valor de Venda": "7,10"}),
        linha(Revenda="POSTO B LTDA", Produto="DIESEL S10", Bandeira="Shell",
              **{"CNPJ da Revenda": CNPJ_B, "Valor de Venda": "7,30"}),
        linha(Revenda="GAS D LTDA", Produto="GLP", Bandeira="Liquigas",
              **{"CNPJ da Revenda": CNPJ_D, "Valor de Venda": "110,00",
                 "Unidade de Medida": "R$ / 13 kg"}),
        linha(Revenda="GAS E LTDA", Produto="GLP", Bandeira="Ultragaz",
              **{"CNPJ da Revenda": CNPJ_E, "Valor de Venda": "120,00",
                 "Unidade de Medida": "R$ / 13 kg"}),
        linha(Revenda="GAS D LTDA", Produto="GLP", Bandeira="Liquigas",
              **{"CNPJ da Revenda": CNPJ_D, "Valor de Venda": "100,00",
                 "Unidade de Medida": "R$ / 13 kg",
                 "Data da Coleta": "08/12/2026"}),
        linha(Revenda="GAS E LTDA", Produto="GLP", Bandeira="Ultragaz",
              **{"CNPJ da Revenda": CNPJ_E, "Valor de Venda": "110,00",
                 "Unidade de Medida": "R$ / 13 kg",
                 "Data da Coleta": "08/12/2026"}),
    ]
    arquivo = pasta / "ultimas-4-semanas.csv"
    arquivo.write_bytes(csv_anp(*linhas))
    destino = pasta / "dados" / "precos.db"
    executar_ingestao(destino=destino, arquivos_locais=[arquivo])
    return destino


@pytest.fixture(autouse=True)
def _base_no_ambiente(base: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", str(base))


def ler_csv(conteudo: str) -> list[dict[str, str]]:
    linhas = [l for l in conteudo.splitlines() if not l.startswith("#")]
    return list(csv.DictReader(io.StringIO("\n".join(linhas))))


# ---------------------------------------------------------------- unidades


def test_achatar_aninhado_lista_e_numero_cru() -> None:
    plano = exportacao.achatar(
        {"revenda": "POSTO | A", "preco": 6.5,
         "endereco": {"municipio": "Vitória"}, "tags": [1, 2]}
    )
    assert plano["endereco.municipio"] == "Vitória"
    assert plano["tags"] == "[1,2]"
    texto = exportacao.para_csv_secoes(
        [("Postos", [{"revenda": "POSTO | A", "preco": 6.5}])],
        {"fonte_oficial": "ANP", "semana_referencia": "2026-12-14",
         "amostra": 3, "limitacoes": ["Amostra, não censo."]},
        "Aviso de teste.",
    )
    assert texto.startswith("# Fonte oficial: ANP\n")
    assert "# Semana de referência: 2026-12-14" in texto
    assert "# Limitação: Amostra, não censo." in texto
    assert "# Aviso: Aviso de teste." in texto
    leitor = ler_csv(texto)
    assert leitor[0]["secao"] == "Postos"
    assert leitor[0]["preco"] == "6.5"  # ponto decimal, sem moeda formatada
    md = exportacao.para_markdown_secoes(
        "Título", {"cidade": "Vitória, ES"},
        [("Postos", [{"revenda": "POSTO | A", "preco": 6.5}])],
        {"fonte_oficial": "ANP"},
    )
    assert "POSTO \\| A" in md  # pipe escapado não quebra a tabela
    assert "| cidade | Vitória, ES |" in md


def test_formato_invalido_erro_claro_sem_consultar() -> None:
    resposta = server.preco_atual("gasolina", formato="xml")
    assert "Formato desconhecido" in resposta["erro"]
    assert "markdown" in resposta["erro"] and "csv" in resposta["erro"]
    assert "fonte" in resposta


def test_formato_json_padrao_nao_muda_a_resposta() -> None:
    resposta = server.postos_mais_baratos("gasolina_c", "Vitória, ES", limite=2)
    assert [p["preco"] for p in resposta["postos"]] == [6.5, 6.6]
    assert "conteudo" not in resposta and "parcial" not in resposta
    maiusculo = server.postos_mais_baratos(
        "gasolina_c", "Vitória, ES", limite=2, formato="JSON"
    )
    assert maiusculo["postos"][0]["preco"] == 6.5


# ---------------------------------------------------------------- listas


def test_postos_markdown_com_fonte_e_parcial_pelo_limite() -> None:
    resposta = server.postos_mais_baratos(
        "gasolina_c", "Vitória, ES", limite=2, formato="markdown"
    )
    assert resposta["formato"] == "markdown"
    assert resposta["parcial"] is True
    assert "2 de 3 postos" in resposta["aviso"]
    conteudo = resposta["conteudo"]
    assert conteudo.startswith("# Preço na Bomba — postos mais baratos\n")
    assert "## Parâmetros da consulta" in conteudo
    assert "| cidade | Vitória, ES |" in conteudo
    assert "## Fonte" in conteudo
    assert "Semana de referência: 2026-12-14" in conteudo
    assert "Amostra: 3 preço(s) coletado(s)" in conteudo
    assert "Limitação:" in conteudo and "459 localidades" in conteudo
    assert "> **Aviso:**" in conteudo and "2 de 3 postos" in conteudo
    assert "## Postos (2)" in conteudo
    assert "6.5" in conteudo and "6,50" not in conteudo
    assert resposta["fonte"]["semana_referencia"] == "2026-12-14"


def test_postos_csv_coluna_secao_e_cruzamento() -> None:
    resposta = server.postos_mais_baratos(
        "gasolina_c", "Vitória, ES", limite=10, formato="csv"
    )
    assert resposta["parcial"] is False
    assert resposta["conteudo"].startswith("# Fonte oficial: ANP")
    leitor = ler_csv(resposta["conteudo"])
    postos = [linha for linha in leitor if linha["secao"] == "Postos"]
    assert [linha["preco"] for linha in postos] == ["6.5", "6.6", "6.8"]
    assert postos[0]["endereco.municipio"] == "Vitória"
    assert "mcp-portal-transparencia" in postos[0]["cruzamento_sugerido.projeto_irmao"]
    assert resposta["registros"] == len(leitor)


def test_historico_e_variacao_exportam_serie_e_rankings() -> None:
    historico = server.historico_preco(
        "gasolina", cidade="Vitória, ES", periodo="52_semanas",
        formato="markdown",
    )
    assert "## Série (2)" in historico["conteudo"]
    assert "2026-12-07" in historico["conteudo"]
    assert historico["parcial"] is True  # série guardada menor que a pedida
    assert "mais curta" in historico["aviso"]

    variacao = server.variacao_semana(
        "gasolina_c", recorte="cidades", amostra_minima=1, formato="csv"
    )
    leitor = ler_csv(variacao["conteudo"])
    secoes = {linha["secao"] for linha in leitor}
    assert {"Resumo", "Maiores altas", "Maiores quedas"} <= secoes
    altas = [linha for linha in leitor if linha["secao"] == "Maiores altas"]
    assert altas[0]["municipio"] == "Campinas"


def test_ranking_excluidos_sinalizam_parcial() -> None:
    resposta = server.ranking_ufs_capitais(
        "gasolina_c", recorte="capitais", cidade="Vitória, ES",
        formato="markdown",
    )
    conteudo = resposta["conteudo"]
    assert "## Ranking — capitais" in conteudo
    assert "## Excluídos por amostra pequena — capitais" in conteudo
    assert "## Cidade pedida (1)" in conteudo
    assert resposta["parcial"] is True
    assert "fora do ranking" in resposta["aviso"]


# ---------------------------------------------------------------- combinadas


def test_raio_x_markdown_cola_em_documento_com_fonte_e_semana() -> None:
    resposta = server.raio_x_cidade("Vitória, ES", formato="markdown")
    conteudo = resposta["conteudo"]
    assert conteudo.startswith("# Preço na Bomba — raio-X da cidade\n")
    assert "## Fonte" in conteudo
    assert "Semana de referência: 2026-12-14" in conteudo
    assert "## Resumo (1)" in conteudo
    assert "## Produto — Gasolina C comum (1)" in conteudo
    assert "## Mais baratos — Gasolina C comum" in conteudo
    assert "## Falhas parciais" in conteudo and "gnv" in conteudo
    assert resposta["parcial"] is True
    assert "> **Aviso:**" in conteudo and "Falha parcial" in conteudo


def test_raio_x_csv_coluna_secao() -> None:
    resposta = server.raio_x_cidade("Vitória, ES", formato="csv")
    leitor = ler_csv(resposta["conteudo"])
    secoes = {linha["secao"] for linha in leitor}
    assert "Resumo" in secoes
    assert "Produto — Gasolina C comum" in secoes
    assert "Falhas parciais" in secoes
    assert "Cruzamentos sugeridos" in secoes
    assert resposta["registros"] == len(leitor)


def test_comparar_cidades_sem_dado_parcial_no_conteudo() -> None:
    resposta = server.comparar_cidades(
        "gasolina_c", ["Vitória, ES", "Campinas, SP", "Serra, ES"], formato="csv"
    )
    assert resposta["parcial"] is True
    assert "# Aviso:" in resposta["conteudo"]
    leitor = ler_csv(resposta["conteudo"])
    secoes = {linha["secao"] for linha in leitor}
    assert "Cidades" in secoes and "Cidades sem dado" in secoes
    sem_dado = [linha for linha in leitor if linha["secao"] == "Cidades sem dado"]
    assert sem_dado[0]["municipio"] == "Serra"


def test_dossie_markdown_por_secoes() -> None:
    resposta = server.dossie_posto(CNPJ_A, formato="markdown")
    conteudo = resposta["conteudo"]
    assert conteudo.startswith("# Preço na Bomba — dossiê do posto\n")
    assert "## Ficha (1)" in conteudo and "POSTO A LTDA" in conteudo
    assert "## Preços atuais" in conteudo
    assert "## Comparação de bandeira" in conteudo
    assert "## Histórico — Gasolina C comum" in conteudo
    assert "## Cruzamento sugerido (1)" in conteudo


def test_governo_vs_bomba_recusa_exportada_sem_diferenca() -> None:
    resposta = server.preco_governo_vs_bomba(
        "diesel_s10", cidade="Vitória, ES", cnpj=CNPJ_A, formato="markdown"
    )
    conteudo = resposta["conteudo"]
    assert resposta["parcial"] is True
    assert "## Critérios de comparabilidade" in conteudo
    assert "## Motivos da recusa" in conteudo
    assert "## Comparação" not in conteudo
    assert "diferenca_rs" not in conteudo
    assert "Comparação recusada" in resposta["aviso"]


def test_governo_vs_bomba_comparavel_csv() -> None:
    resposta = server.preco_governo_vs_bomba(
        "diesel_s10", cidade="Vitória, ES", preco_governo=7.90,
        unidade_governo="R$ / litro", data_governo="2026-12-15",
        produto_governo="diesel s10", inclui_entrega=False,
        impostos_incluidos=True, formato="csv",
    )
    assert resposta["parcial"] is False
    leitor = ler_csv(resposta["conteudo"])
    comparacao = [linha for linha in leitor if linha["secao"] == "Comparação"]
    assert comparacao[0]["referencia_mercado"] == "7.2"
    assert comparacao[0]["diferenca_pct"] == "9.72"


# ---------------------------------------------------------------- demais


def test_todas_as_ferramentas_aceitam_formato() -> None:
    chamadas = [
        server.preco_atual("gasolina", cidade="Vitória, ES", formato="markdown"),
        server.etanol_ou_gasolina("Vitória, ES", formato="markdown"),
        server.botijao_glp(cidade="Vitória, ES", formato="csv"),
        server.consultar_posto_cnpj(CNPJ_A, formato="markdown"),
        server.cobertura_e_metodologia(formato="markdown"),
        server.dispersao_local("gasolina_c", "Vitória, ES", formato="csv"),
        server.bandeira_vs_branca("gasolina_c", cidade="Vitória, ES",
                                  formato="markdown"),
    ]
    for resposta in chamadas:
        assert resposta["formato"] in ("markdown", "csv")
        assert resposta["registros"] > 0
        assert "Fonte oficial: ANP" in resposta["conteudo"]
        assert "fonte" in resposta
    cobertura = chamadas[4]["conteudo"]
    assert "## Por produto" in cobertura
    assert "## Cobertura da semana vigente (1)" in cobertura


def test_erro_exportado_com_explicacao_e_fonte() -> None:
    resposta = server.preco_atual(
        "gasolina_c", cidade="Serra, ES", formato="markdown"
    )
    assert resposta["parcial"] is True
    conteudo = resposta["conteudo"]
    assert "## Erro (1)" in conteudo
    assert "não está na amostra" in conteudo
    assert "## Cidades da UF na amostra" in conteudo
    assert "Vitória" in conteudo
    assert "## Fonte" in conteudo


def test_cobertura_sem_base_exportada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", str(tmp_path / "nao-existe.db"))
    resposta = server.cobertura_e_metodologia(formato="csv")
    assert resposta["parcial"] is True
    assert "ainda não foi gerada" in resposta["aviso"]
    leitor = ler_csv(resposta["conteudo"])
    assert any(linha["secao"] == "Produtos" for linha in leitor)
