"""Pipeline de ingestão: amostras sintéticas, sem internet."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from preco_na_bomba_mcp.ingestao import (
    COLUNAS_ESPERADAS,
    IngestaoError,
    ResultadoLeitura,
    cnpj_valido,
    descobrir_arquivos,
    executar_ingestao,
    ler_arquivo,
    ler_metadados,
    semana_de_referencia,
)
from preco_na_bomba_mcp.municipios import resolver_municipio


def cnpj_sintetico(base12: str) -> str:
    """CNPJ formatado com dígitos verificadores corretos, para as amostras."""
    digitos = base12
    for tamanho in (12, 13):
        pesos = list(range(tamanho - 7, 1, -1)) + list(range(9, 1, -1))
        resto = sum(int(d) * p for d, p in zip(digitos, pesos)) % 11
        digitos += str(0 if resto < 2 else 11 - resto)
    return f" {digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"


CNPJ_A = cnpj_sintetico("112223330001")
CNPJ_B = cnpj_sintetico("445556660001")


def linha(**mudancas: str) -> str:
    campos = {
        "Regiao - Sigla": "SE",
        "Estado - Sigla": "ES",
        "Municipio": "VITORIA",
        "Revenda": "POSTO EXEMPLO LTDA",
        "CNPJ da Revenda": CNPJ_A,
        "Nome da Rua": "AVENIDA EXEMPLO",
        "Numero Rua": "100",
        "Complemento": "",
        "Bairro": "CENTRO",
        "Cep": "29000-000",
        "Produto": "GASOLINA",
        "Data da Coleta": "15/12/2026",  # terça-feira
        "Valor de Venda": "6,49",
        "Valor de Compra": "",
        "Unidade de Medida": "R$ / litro",
        "Bandeira": "BRANCA",
    }
    campos.update(mudancas)
    return ";".join(campos[coluna] for coluna in COLUNAS_ESPERADAS)


def csv_anp(*linhas: str) -> bytes:
    """CSV no formato medido da fonte: BOM, separador ';', CRLF."""
    texto = "\r\n".join([";".join(COLUNAS_ESPERADAS), *linhas]) + "\r\n"
    return b"\xef\xbb\xbf" + texto.encode("utf-8")


def gravar(tmp_path: Path, nome: str, conteudo: bytes) -> Path:
    caminho = tmp_path / nome
    caminho.write_bytes(conteudo)
    return caminho


def test_normalizacao_completa(tmp_path: Path) -> None:
    arquivo = gravar(
        tmp_path,
        "ultimas-4-semanas-gasolina-etanol.csv",
        csv_anp(
            linha(),
            linha(
                Municipio="AGUAS LINDAS DE GOIAS",
                **{
                    "Estado - Sigla": "GO",
                    "Regiao - Sigla": "CO",
                    "CNPJ da Revenda": CNPJ_B,
                    "Produto": "GLP",
                    "Valor de Venda": "115,00",
                    "Unidade de Medida": "R$ / 13 kg",
                    "Bandeira": "Liquigas",
                },
            ),
        ),
    )
    destino = tmp_path / "dados" / "precos.db"
    metadados = executar_ingestao(destino=destino, arquivos_locais=[arquivo])

    assert metadados["linhas_lidas"] == 2
    assert metadados["registros_aceitos"] == 2
    assert metadados["descartes_por_motivo"] == {}
    assert metadados["semana_mais_recente"] == "2026-12-14"  # segunda da coleta

    conexao = sqlite3.connect(destino)
    conexao.row_factory = sqlite3.Row
    registros = {
        linha_db["produto"]: dict(linha_db)
        for linha_db in conexao.execute("SELECT * FROM precos")
    }
    gasolina = registros["gasolina_c"]
    assert gasolina["preco"] == 6.49  # vírgula decimal virou número
    assert gasolina["cnpj"] == "11222333000181"  # só dígitos
    assert gasolina["municipio"] == "Vitória"  # nome oficial do IBGE
    assert gasolina["codigo_ibge"] == "3205309"
    assert gasolina["bandeira_branca"] == 1
    assert gasolina["data_coleta"] == "2026-12-15"
    glp = registros["glp_p13"]
    assert glp["municipio"] == "Águas Lindas de Goiás"  # acento resolvido
    assert glp["unidade"] == "R$ / 13 kg"
    assert glp["bandeira_branca"] == 0

    # Metadados da carga ficam gravados na própria base.
    assert ler_metadados(destino)["total_registros"] == 2


def test_descartes_contados_por_motivo() -> None:
    resultado = ResultadoLeitura()
    ler_arquivo(
        "amostra.csv",
        csv_anp(
            linha(),
            linha(Produto="QUEROSENE"),  # produto_desconhecido
            linha(**{"CNPJ da Revenda": " 11.222.333/0001-00"}),  # cnpj_invalido
            linha(**{"Valor de Venda": ""}),  # preco_invalido
            linha(**{"Valor de Venda": "99,99"}),  # preco_fora_da_faixa
            linha(**{"Data da Coleta": "32/12/2026"}),  # data_invalida
            linha(Municipio="CIDADE QUE NAO EXISTE"),  # municipio_nao_resolvido
            linha(Revenda=""),  # linha_incompleta
        ),
        resultado,
    )
    assert len(resultado.registros) == 1
    assert dict(resultado.descartes) == {
        "produto_desconhecido": 1,
        "cnpj_invalido": 1,
        "preco_invalido": 1,
        "preco_fora_da_faixa": 1,
        "data_invalida": 1,
        "municipio_nao_resolvido": 1,
        "linha_incompleta": 1,
    }


def test_deduplicacao_entre_arquivos(tmp_path: Path) -> None:
    """Sobreposição mensal × quatro semanas: mesma chave entra uma vez só."""
    semanal = gravar(tmp_path, "ultimas-4-semanas-gasolina-etanol.csv", csv_anp(linha()))
    mensal = gravar(
        tmp_path,
        "12-gasolina-etanol.csv",
        csv_anp(linha(**{"Valor de Venda": "6,59"})),  # mesma chave, preço novo
    )
    destino = tmp_path / "precos.db"
    metadados = executar_ingestao(destino=destino, arquivos_locais=[semanal, mensal])
    assert metadados["duplicadas"] == 1
    assert metadados["total_registros"] == 1
    preco = sqlite3.connect(destino).execute("SELECT preco FROM precos").fetchone()[0]
    assert preco == 6.59  # a leitura mais recente vence


def test_schema_inesperado_aborta_e_preserva_base(tmp_path: Path) -> None:
    destino = tmp_path / "precos.db"
    bom = gravar(tmp_path, "bom.csv", csv_anp(linha()))
    executar_ingestao(destino=destino, arquivos_locais=[bom])
    conteudo_antes = destino.read_bytes()

    colunas_erradas = ";".join(COLUNAS_ESPERADAS[:-1])  # falta Bandeira
    ruim = gravar(tmp_path, "ruim.csv", (colunas_erradas + "\r\n").encode("utf-8"))
    with pytest.raises(IngestaoError, match="Schema inesperado"):
        executar_ingestao(destino=destino, arquivos_locais=[ruim])
    assert destino.read_bytes() == conteudo_antes  # base vigente intacta


def test_sem_registro_valido_nao_publica(tmp_path: Path) -> None:
    destino = tmp_path / "precos.db"
    arquivo = gravar(tmp_path, "vazio.csv", csv_anp(linha(Produto="QUEROSENE")))
    with pytest.raises(IngestaoError, match="Nenhum registro válido"):
        executar_ingestao(destino=destino, arquivos_locais=[arquivo])
    assert not destino.exists()


def test_publicacao_atomica_preserva_historico(tmp_path: Path) -> None:
    destino = tmp_path / "precos.db"
    semana_antiga = gravar(
        tmp_path, "antiga.csv", csv_anp(linha(**{"Data da Coleta": "17/11/2026"}))
    )
    executar_ingestao(destino=destino, arquivos_locais=[semana_antiga])

    semana_nova = gravar(tmp_path, "nova.csv", csv_anp(linha()))
    metadados = executar_ingestao(destino=destino, arquivos_locais=[semana_nova])

    assert metadados["registros_preservados_da_base_anterior"] == 1
    assert metadados["total_registros"] == 2
    assert metadados["semanas_na_base"] == ["2026-11-16", "2026-12-14"]
    # Nenhum temporário sobra no diretório depois da troca.
    assert [p.name for p in tmp_path.iterdir() if p.suffix == ".tmp"] == []


def test_descoberta_na_pagina_oficial() -> None:
    html = """
    <a href="/anp/arquivos/shpc/ultimas-4-semanas-gasolina-etanol.csv">a</a>
    <a href="https://www.gov.br/anp/arquivos/ultimas-4-semanas-diesel-gnv.csv">b</a>
    <a href="/anp/arquivos/ultimas-4-semanas-glp.csv">c</a>
    <a href="/anp/arquivos/11-gasolina-etanol.csv">mensal, fora da janela</a>
    <a href="/anp/metadados.pdf">pdf</a>
    """
    arquivos = descobrir_arquivos(html, "https://www.gov.br/anp/pagina")
    assert [a.nome for a in arquivos] == [
        "ultimas-4-semanas-diesel-gnv.csv",
        "ultimas-4-semanas-gasolina-etanol.csv",
        "ultimas-4-semanas-glp.csv",
    ]
    assert arquivos[0].url == "https://www.gov.br/anp/arquivos/ultimas-4-semanas-diesel-gnv.csv"


def test_descoberta_sem_arquivos_falha_alto() -> None:
    with pytest.raises(IngestaoError, match="Nenhum arquivo"):
        descobrir_arquivos("<p>página mudou</p>", "https://www.gov.br/anp/pagina")


def test_cnpj_e_semana() -> None:
    assert cnpj_valido(CNPJ_A)
    assert not cnpj_valido("11.111.111/1111-11")
    assert not cnpj_valido("123")
    assert semana_de_referencia(date(2026, 12, 18)) == date(2026, 12, 14)  # sexta
    assert semana_de_referencia(date(2026, 12, 14)) == date(2026, 12, 14)  # segunda


def test_resolver_municipio_sem_acento() -> None:
    vitoria = resolver_municipio("VITORIA", "ES")
    assert vitoria is not None and vitoria.codigo_ibge == "3205309"
    assert resolver_municipio("Vitória", "ES") == vitoria
    assert resolver_municipio("VITORIA", "XX") is None
    # A ANP grafa sem apóstrofo o que o IBGE grafa "Sant'Ana do Livramento".
    livramento = resolver_municipio("SANTANA DO LIVRAMENTO", "RS")
    assert livramento is not None and livramento.nome == "Sant'Ana do Livramento"
    # Grafias dos semestrais antigos da ANP (medidas em 2004-S1) que não
    # casam com o IBGE nem normalizando: "DO" por "de" e por "D'".
    leverger = resolver_municipio("SANTO ANTONIO DO LEVERGER", "MT")
    assert leverger is not None and leverger.codigo_ibge == "5107800"
    espigao = resolver_municipio("ESPIGAO DO OESTE", "RO")
    assert espigao is not None and espigao.codigo_ibge == "1100098"


HTML_HISTORICO = """
<h2>Dados semanais agrupados mensalmente</h2>
<h3>Óleo Diesel (S-500 e S-10) + GNV</h3>
<a href="/anp/arquivos/shpc/dsan/2026/11-dados-abertos-precos-diesel-gnv.csv">Novembro de 2026</a>
<a href="/anp/arquivos/shpc/dsan/2026/10-dados-abertos-precos-diesel-gnv.csv">Outubro de 2026</a>
<h3>Etanol Hidratado + Gasolina C</h3>
<a href="/anp/arquivos/shpc/dsan/2026/11-dados-abertos-precos-gasolina-etanol.csv">Novembro de 2026</a>
<a href="/anp/arquivos/shpc/dsan/2026/10-dados-abertos-precos-gasolina-etanol.csv">Outubro de 2026</a>
<h3>GLP P13</h3>
<a href="/anp/arquivos/shpc/dsan/2026/11-dados-abertos-precos-glp.csv">Novembro de 2026</a>
<h2>Quatro últimas semanas</h2>
<a href="/anp/arquivos/shpc/qus/ultimas-4-semanas-glp.csv">GLP P13</a>
"""


def test_descoberta_historica_mensal() -> None:
    from preco_na_bomba_mcp.ingestao import descobrir_arquivos_historicos

    arquivos = descobrir_arquivos_historicos(
        HTML_HISTORICO, "https://www.gov.br/anp/pagina", meses=1
    )
    assert [a.periodo for a in arquivos] == ["2026-11"] * 3
    assert {a.tipo for a in arquivos} == {"mensal"}
    assert len({a.grupo for a in arquivos}) == 3

    intervalo = descobrir_arquivos_historicos(
        HTML_HISTORICO,
        "https://www.gov.br/anp/pagina",
        desde="2026-11",
        ate="2026-11",
    )
    assert len(intervalo) == 3


def test_descoberta_historica_incompleta_e_antiga_falha_alto() -> None:
    from preco_na_bomba_mcp.ingestao import descobrir_arquivos_historicos

    # Outubro não tem o grupo GLP no HTML de exemplo: mês incompleto aborta.
    with pytest.raises(IngestaoError, match="Histórico incompleto"):
        descobrir_arquivos_historicos(
            HTML_HISTORICO, "https://www.gov.br/anp/pagina", meses=2
        )
    with pytest.raises(IngestaoError, match="2023-01"):
        descobrir_arquivos_historicos(
            HTML_HISTORICO, "https://www.gov.br/anp/pagina", desde="2020-01"
        )


def test_historico_agrega_antigo_e_preserva_entre_cargas(tmp_path: Path) -> None:
    destino = tmp_path / "precos.db"
    historico = gravar(
        tmp_path,
        "historico.csv",
        csv_anp(
            linha(**{"Data da Coleta": "16/12/2025", "Valor de Venda": "6,00"}),
            linha(),  # 15/12/2026, detalhe recente
            linha(),  # duplicata exata: deduplicada na passagem
        ),
    )
    metadados = executar_ingestao(
        destino=destino,
        arquivos_locais=[historico],
        historico=True,
        semanas_detalhe=4,
    )
    assert metadados["duplicadas"] == 1
    assert metadados["total_registros"] == 1  # só o detalhe recente
    assert metadados["periodo_agregado"] == {"desde": "2025-12", "ate": "2026-12"}

    conexao = sqlite3.connect(destino)
    agregado = conexao.execute(
        "SELECT media, origem, completo FROM agregados_mensais "
        "WHERE produto = 'gasolina_c' AND ano_mes = '2025-12' "
        "AND recorte_tipo = 'brasil'"
    ).fetchone()
    assert agregado == (6.0, "arquivo_local", 0)
    conexao.close()

    # Carga semanal seguinte preserva o agregado antigo.
    semanal = gravar(
        tmp_path,
        "semanal.csv",
        csv_anp(linha(**{"Data da Coleta": "22/12/2026", "Valor de Venda": "6,59"})),
    )
    metadados = executar_ingestao(
        destino=destino, arquivos_locais=[semanal], semanas_detalhe=4
    )
    assert metadados["periodo_agregado"]["desde"] == "2025-12"
    conexao = sqlite3.connect(destino)
    assert conexao.execute(
        "SELECT COUNT(*) FROM agregados_mensais WHERE ano_mes = '2025-12'"
    ).fetchone()[0] > 0
    conexao.close()


def test_agregado_do_mes_de_fronteira_cobre_o_mes_inteiro(tmp_path: Path) -> None:
    """Corte no meio do mês não marca agregado parcial como mês inteiro."""
    destino = tmp_path / "precos.db"
    arquivo = gravar(
        tmp_path,
        "fronteira.csv",
        csv_anp(
            linha(**{"Data da Coleta": "17/11/2026", "Valor de Venda": "6,00"}),
            linha(**{"Data da Coleta": "24/11/2026", "Valor de Venda": "7,00"}),
            linha(),  # 15/12/2026; retenção de 4 semanas corta em 23/11
        ),
    )
    executar_ingestao(
        destino=destino,
        arquivos_locais=[arquivo],
        historico=True,
        semanas_detalhe=4,
    )
    conexao = sqlite3.connect(destino)
    media, semanas = conexao.execute(
        "SELECT media, semanas FROM agregados_mensais "
        "WHERE produto = 'gasolina_c' AND ano_mes = '2026-11' "
        "AND recorte_tipo = 'brasil'"
    ).fetchone()
    assert media == 6.5
    assert semanas == 2
    # A semana retida continua no detalhe.
    assert conexao.execute(
        "SELECT COUNT(*) FROM precos WHERE semana = '2026-11-23'"
    ).fetchone()[0] == 1
    conexao.close()
