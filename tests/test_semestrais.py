"""Arquivos semestrais anteriores a 2023: amostras sintéticas, sem internet."""

from __future__ import annotations

import io
import sqlite3
import zipfile
from pathlib import Path

import pytest

from preco_na_bomba_mcp.consultas import cobertura_e_metodologia, historico_preco
from preco_na_bomba_mcp.ingestao import (
    COLUNAS_ESPERADAS,
    IngestaoError,
    ResultadoLeitura,
    descobrir_arquivos_semestrais,
    executar_ingestao,
    ler_arquivo,
)
from tests.test_ingestao import CNPJ_A, CNPJ_B, csv_anp, gravar, linha

HTML_SEMESTRAL = """
<h2>Dados semanais agrupados por semestre</h2>
<h3>Combustíveis automotivos</h3>
<a href="/anp/arquivos/shpc/dsas/ca/ca-2023-01.zip">1º semestre de 2023</a>
<a href="/anp/arquivos/shpc/dsas/ca/ca-2022-02.zip">2º semestre de 2022</a>
<a href="/anp/arquivos/shpc/dsas/ca/ca-2022-01.csv">1º semestre de 2022</a>
<a href="/anp/arquivos/shpc/dsas/ca/ca-2004-01.csv">1º semestre de 2004</a>
<h3>GLP P13</h3>
<a href="/anp/arquivos/shpc/dsas/glp/glp-2023-01.csv">1º semestre de 2023</a>
<a href="/anp/arquivos/shpc/dsas/glp/glp-2022-02.csv">2° semestre de 2022</a>
<a href="/anp/arquivos/shpc/dsas/glp/glp-2004-01.csv">1º semestre de 2004</a>
<h2>Dados semanais agrupados mensalmente</h2>
<h3>GLP P13</h3>
<a href="/anp/arquivos/shpc/dsan/2026/11-glp.csv">Novembro de 2026</a>
"""


def test_descoberta_semestral_so_anteriores_a_2023() -> None:
    # Sem intervalo entram todos os anteriores a 2023 — e 2022-S1 está sem
    # o grupo GLP neste HTML, então a descoberta aborta em vez de publicar
    # histórico parcial. 2023 nem é considerado: os mensais cobrem.
    with pytest.raises(IngestaoError, match="2022-S1"):
        descobrir_arquivos_semestrais(
            HTML_SEMESTRAL, "https://www.gov.br/anp/pagina"
        )
    recentes = descobrir_arquivos_semestrais(
        HTML_SEMESTRAL, "https://www.gov.br/anp/pagina", semestres=1
    )
    assert [a.periodo for a in recentes] == ["2022-S2", "2022-S2"]
    assert {a.tipo for a in recentes} == {"semestral"}
    assert len({a.grupo for a in recentes}) == 2
    assert any(a.nome.endswith(".zip") for a in recentes)


def test_descoberta_semestral_incompleta_e_fora_da_faixa() -> None:
    with pytest.raises(IngestaoError, match="incompleto"):
        descobrir_arquivos_semestrais(
            HTML_SEMESTRAL,
            "https://www.gov.br/anp/pagina",
            desde="2022-S1",
            ate="2022-S1",
        )
    with pytest.raises(IngestaoError, match="2022-S2"):
        descobrir_arquivos_semestrais(
            HTML_SEMESTRAL, "https://www.gov.br/anp/pagina", desde="2023-S1"
        )
    with pytest.raises(IngestaoError, match="2004-S1"):
        descobrir_arquivos_semestrais(
            HTML_SEMESTRAL, "https://www.gov.br/anp/pagina", desde="2003-S2"
        )


def _zip_csv(nome_interno: str, conteudo: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as pacote:
        pacote.writestr(nome_interno, conteudo)
        pacote.writestr("leiame.txt", "ignorado")
    return buffer.getvalue()


def test_zip_e_codificacao_legada_e_cabecalho_acentuado() -> None:
    colunas_antigas = [
        coluna.replace("Regiao", "Região").replace("Municipio", "Município")
        .replace("Cep", "CEP")
        for coluna in COLUNAS_ESPERADAS
    ]
    campos = linha(
        **{"Data da Coleta": "10/08/2022", "Valor de Venda": "5,49"}
    ).split(";")
    texto = "\r\n".join([";".join(colunas_antigas), ";".join(campos)]) + "\r\n"
    legado = texto.encode("cp1252")  # sem BOM, acento legado
    resultado = ResultadoLeitura()
    ler_arquivo("ca-2022-02.zip", _zip_csv("ca-2022-02.csv", legado), resultado)
    assert len(resultado.registros) == 1
    registro = next(iter(resultado.registros.values()))
    assert registro["preco"] == 5.49
    assert registro["semana"] == "2022-08-08"
    assert resultado.arquivos[0].linhas_lidas == 1


def test_zip_sem_csv_e_schema_errado_abortam() -> None:
    resultado = ResultadoLeitura()
    with pytest.raises(IngestaoError, match="Nenhum CSV"):
        ler_arquivo("vazio.zip", _zip_csv("leiame.txt", b"x"), resultado)
    with pytest.raises(IngestaoError, match="Schema inesperado"):
        ler_arquivo(
            "ruim.zip",
            _zip_csv("ruim.csv", b"a;b;c\r\n1;2;3\r\n"),
            ResultadoLeitura(),
        )


def test_preco_antigo_na_faixa_da_era_e_aliases() -> None:
    resultado = ResultadoLeitura()
    ler_arquivo(
        "ca-2004-01.csv",
        csv_anp(
            # Gasolina de 2004 abaixo do piso atual: entra pela faixa da era.
            linha(**{"Data da Coleta": "12/01/2004", "Valor de Venda": "1,99"}),
            linha(
                Produto="ALCOOL",
                **{
                    "CNPJ da Revenda": CNPJ_B,
                    "Data da Coleta": "12/01/2004",
                    "Valor de Venda": "1,19",
                },
            ),
            # Erro grosseiro continua fora, em qualquer era.
            linha(
                **{
                    "CNPJ da Revenda": CNPJ_B,
                    "Data da Coleta": "12/01/2004",
                    "Valor de Venda": "0,19",
                }
            ),
            # O mesmo preço baixo em coleta atual é descartado.
            linha(**{"Valor de Venda": "1,99"}),
        ),
        resultado,
    )
    produtos = {r["produto"]: r["preco"] for r in resultado.registros.values()}
    assert produtos == {"gasolina_c": 1.99, "etanol": 1.19}
    assert resultado.descartes["preco_fora_da_faixa"] == 2


def test_semestral_agrega_com_origem_e_cobertura_declaradas(
    tmp_path: Path,
) -> None:
    destino = tmp_path / "precos.db"
    semestral = gravar(
        tmp_path,
        "ca-2022-02.zip",
        _zip_csv(
            "ca-2022-02.csv",
            csv_anp(
                linha(**{"Data da Coleta": "10/08/2022", "Valor de Venda": "5,49"}),
                linha(**{"Data da Coleta": "10/08/2022", "Valor de Venda": "5,59"}),
                linha(Produto="QUEROSENE", **{"Data da Coleta": "10/08/2022"}),
            ),
        ),
    )
    semanal = gravar(tmp_path, "semanal.csv", csv_anp(linha()))
    metadados = executar_ingestao(
        destino=destino,
        arquivos_locais=[semestral, semanal],
        historico=True,
        semanas_detalhe=4,
    )
    # Mesma dedupe e mesmos descartes contados dos mensais.
    assert metadados["duplicadas"] == 1
    assert metadados["descartes_por_motivo"] == {"produto_desconhecido": 1}
    assert metadados["periodo_agregado"] == {"desde": "2022-08", "ate": "2026-12"}
    assert metadados["cobertura_historico"]["arquivos_por_tipo"] == {
        "mensal": 2
    }  # arquivos locais: o tipo oficial vem da descoberta

    conexao = sqlite3.connect(destino)
    media = conexao.execute(
        "SELECT media FROM agregados_mensais WHERE produto = 'gasolina_c' "
        "AND ano_mes = '2022-08' AND recorte_tipo = 'brasil'"
    ).fetchone()[0]
    assert media == 5.59  # leitura mais recente da chave duplicada
    conexao.close()

    serie = historico_preco(
        "gasolina", agregacao="mensal", periodo=60, caminho_base=destino
    )
    assert serie["serie"][0]["ano_mes"] == "2022-08"
    cobertura = cobertura_e_metodologia(caminho_base=destino)
    origens = {
        item["origem"]: item
        for item in cobertura["historico"]["agregados_por_origem"]
    }
    assert origens["arquivo_local"]["desde"] == "2022-08"
