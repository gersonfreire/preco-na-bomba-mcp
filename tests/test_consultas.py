"""Consultas do MVP sobre base sintética gerada pelo próprio pipeline.

Nenhum teste acessa a internet: a base nasce de CSVs sintéticos no formato
medido da ANP, ingeridos por `executar_ingestao` como em produção.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from preco_na_bomba_mcp import consultas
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
        "Valor de Venda": "6,40",
        "Valor de Compra": "",
        "Unidade de Medida": "R$ / litro",
        "Bandeira": "BRANCA",
    }
    campos.update(mudancas)
    return ";".join(campos[coluna] for coluna in COLUNAS_ESPERADAS)


def csv_anp(*linhas: str) -> bytes:
    texto = "\r\n".join([";".join(COLUNAS_ESPERADAS), *linhas]) + "\r\n"
    return b"\xef\xbb\xbf" + texto.encode("utf-8")


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = tmp_path_factory.mktemp("base-sintetica")
    arquivo = pasta / "ultimas-4-semanas.csv"
    arquivo.write_bytes(
        csv_anp(
            # Vitória, semana de 14/12/2026: gasolina em 3 postos. O posto A
            # tem duas coletas na semana; vale a mais recente (6,50).
            linha(),
            linha(**{"Data da Coleta": "16/12/2026", "Valor de Venda": "6,50"}),
            linha(Revenda="POSTO B LTDA", **{"CNPJ da Revenda": CNPJ_B,
                  "Valor de Venda": "6,60", "Bandeira": "Shell"}),
            linha(Revenda="POSTO C LTDA", **{"CNPJ da Revenda": CNPJ_C,
                  "Valor de Venda": "6,80", "Bandeira": "Ipiranga"}),
            # Etanol em Vitória.
            linha(Produto="ETANOL", **{"Valor de Venda": "4,20"}),
            linha(Revenda="POSTO B LTDA", Produto="ETANOL",
                  **{"CNPJ da Revenda": CNPJ_B, "Valor de Venda": "4,40",
                     "Bandeira": "Shell"}),
            # GLP em Vitória, semana atual e anterior (média 105 -> 115).
            linha(Revenda="GAS D LTDA", Produto="GLP",
                  **{"CNPJ da Revenda": CNPJ_D, "Valor de Venda": "110,00",
                     "Unidade de Medida": "R$ / 13 kg", "Bandeira": "Liquigas"}),
            linha(Revenda="GAS E LTDA", Produto="GLP",
                  **{"CNPJ da Revenda": CNPJ_E, "Valor de Venda": "120,00",
                     "Unidade de Medida": "R$ / 13 kg", "Bandeira": "Ultragaz"}),
            linha(Revenda="GAS D LTDA", Produto="GLP",
                  **{"CNPJ da Revenda": CNPJ_D, "Valor de Venda": "100,00",
                     "Unidade de Medida": "R$ / 13 kg", "Bandeira": "Liquigas",
                     "Data da Coleta": "08/12/2026"}),
            linha(Revenda="GAS E LTDA", Produto="GLP",
                  **{"CNPJ da Revenda": CNPJ_E, "Valor de Venda": "110,00",
                     "Unidade de Medida": "R$ / 13 kg", "Bandeira": "Ultragaz",
                     "Data da Coleta": "08/12/2026"}),
            # Campinas/SP: gasolina, sem etanol (falha parcial da paridade).
            linha(Municipio="CAMPINAS", Revenda="POSTO F LTDA",
                  **{"Estado - Sigla": "SP", "CNPJ da Revenda": CNPJ_F,
                     "Valor de Venda": "6,10", "Bandeira": "BRANCA"}),
        )
    )
    destino = pasta / "dados" / "precos.db"
    executar_ingestao(destino=destino, arquivos_locais=[arquivo])
    return destino


def test_preco_atual_cidade_com_fonte_e_amostra(base: Path) -> None:
    resposta = consultas.preco_atual("gasolina", cidade="Vitoria, ES", caminho_base=base)
    assert resposta["produto"]["codigo"] == "gasolina_c"
    assert resposta["recorte"] == {
        "tipo": "municipio", "municipio": "Vitória", "uf": "ES",
        "codigo_ibge": "3205309",
    }
    assert resposta["semana_referencia"] == "2026-12-14"
    # Um preço por posto, o da coleta mais recente: 6,50 / 6,60 / 6,80.
    assert resposta["media"] == pytest.approx(6.633, abs=0.001)
    assert resposta["mediana"] == 6.6
    assert resposta["minimo"] == 6.5
    assert resposta["maximo"] == 6.8
    assert resposta["amostra_postos"] == 3
    assert resposta["alertas"]  # amostra pequena sinalizada
    fonte = resposta["fonte"]
    assert "ANP" in fonte["fonte_oficial"]
    assert fonte["semana_referencia"] == "2026-12-14"
    assert fonte["amostra"] == 3
    assert "2026-12-16" in fonte["datas_coleta"]
    assert any("amostra" in texto.lower() for texto in fonte["limitacoes"])


def test_preco_atual_uf_brasil_e_semana_pedida(base: Path) -> None:
    brasil = consultas.preco_atual("gasolina_c", caminho_base=base)
    assert brasil["recorte"] == {"tipo": "brasil"}
    assert brasil["amostra_postos"] == 4  # Vitória (3) + Campinas (1)
    uf = consultas.preco_atual("glp", uf="es", caminho_base=base)
    assert uf["recorte"] == {"tipo": "uf", "uf": "ES"}
    assert uf["media"] == 115.0
    anterior = consultas.preco_atual(
        "glp_p13", cidade="Vitória", uf="ES", semana="08/12/2026", caminho_base=base
    )
    assert anterior["semana_referencia"] == "2026-12-07"
    assert anterior["media"] == 105.0


def test_preco_atual_erros_explicativos(base: Path) -> None:
    fora = consultas.preco_atual("gasolina_c", cidade="Serra, ES", caminho_base=base)
    assert "não está na amostra" in fora["erro"]
    assert "Vitória" in fora["cidades_da_uf_na_amostra"]
    assert "fonte" in fora

    ambigua = consultas.preco_atual("gasolina_c", cidade="Bom Jesus", caminho_base=base)
    assert "informe a UF" in ambigua["erro"]
    assert len(ambigua["candidatos"]) > 1

    inexistente = consultas.preco_atual(
        "gasolina_c", cidade="Cidade Que Nao Existe, ES", caminho_base=base
    )
    assert "não encontrado" in inexistente["erro"]

    produto = consultas.preco_atual("querosene", caminho_base=base)
    assert "Produto desconhecido" in produto["erro"]

    semana = consultas.preco_atual("gasolina_c", semana="2026-01-05", caminho_base=base)
    assert "não tem a semana" in semana["erro"]
    assert "2026-12-14" in semana["semanas_disponiveis"]


def test_postos_mais_baratos_ordem_e_cruzamento(base: Path) -> None:
    resposta = consultas.postos_mais_baratos(
        "gasolina_c", "Vitória, ES", limite=2, caminho_base=base
    )
    assert resposta["amostra_postos"] == 3
    assert resposta["retornados"] == 2
    assert [p["preco"] for p in resposta["postos"]] == [6.5, 6.6]
    assert [p["posicao"] for p in resposta["postos"]] == [1, 2]
    primeiro = resposta["postos"][0]
    assert primeiro["bandeira_branca"] is True
    assert primeiro["endereco"]["municipio"] == "Vitória"
    cruzamento = primeiro["cruzamento_sugerido"]
    assert cruzamento["identificador"] == {
        "tipo": "cnpj", "valor": CNPJ_A.replace(".", "").replace("/", "").replace("-", "")
    }
    assert cruzamento["projeto_irmao"] == "mcp-portal-transparencia"
    assert "pesquisados" in resposta["observacao"]
    assert resposta["fonte"]["amostra"] == 3


def test_etanol_ou_gasolina_paridade_e_tanque(base: Path) -> None:
    resposta = consultas.etanol_ou_gasolina(
        "Vitória, ES", litros_tanque=40, caminho_base=base
    )
    assert resposta["etanol"]["media"] == pytest.approx(4.3)
    assert resposta["gasolina"]["media"] == pytest.approx(6.633, abs=0.001)
    assert resposta["paridade_media"] == pytest.approx(0.648, abs=0.001)
    assert resposta["recomendacao_pelas_medias"] == "etanol"
    assert "70%" in resposta["regra_dos_70"]
    tanque = resposta["tanque"]
    assert tanque["custo_gasolina_media"] == pytest.approx(265.33, abs=0.01)
    assert tanque["economia_etanol"] > 0
    assert resposta["fonte"]["semana_referencia"] == "2026-12-14"


def test_etanol_ou_gasolina_falha_parcial(base: Path) -> None:
    resposta = consultas.etanol_ou_gasolina("Campinas, SP", caminho_base=base)
    assert "Não dá para comparar" in resposta["erro"]
    assert resposta["disponivel"]["gasolina_c"]["media"] == 6.1
    assert "etanol" not in resposta["disponivel"]


def test_botijao_glp_variacao_e_revendas(base: Path) -> None:
    resposta = consultas.botijao_glp(cidade="Vitória, ES", caminho_base=base)
    assert resposta["produto"]["codigo"] == "glp_p13"
    assert resposta["media"] == 115.0
    assert [r["preco"] for r in resposta["revendas_mais_baratas"]] == [110.0, 120.0]
    assert resposta["revendas_mais_baratas"][0]["cruzamento_sugerido"][
        "projeto_irmao"
    ] == "mcp-portal-transparencia"
    variacao = resposta["variacao_semana_anterior"]
    assert variacao["disponivel"] is True
    assert variacao["semana_comparada"] == "2026-12-07"
    assert variacao["diferenca_rs"] == 10.0
    assert variacao["diferenca_pct"] == pytest.approx(9.52, abs=0.01)
    ano = resposta["variacao_ano_anterior"]
    assert ano["disponivel"] is False
    assert "um ano atrás" in ano["motivo"]


def test_consultar_posto_cnpj_ficha_e_posicao(base: Path) -> None:
    resposta = consultas.consultar_posto_cnpj(CNPJ_A, caminho_base=base)
    assert resposta["revenda"] == "POSTO A LTDA"
    assert resposta["endereco"]["municipio"] == "Vitória"
    atuais = {item["produto"]["codigo"]: item for item in resposta["precos_atuais"]}
    assert atuais["gasolina_c"]["preco"] == 6.5
    assert atuais["gasolina_c"]["posicao_na_cidade"] == 1
    assert atuais["gasolina_c"]["amostra_postos_cidade"] == 3
    assert atuais["etanol"]["preco"] == 4.2
    assert resposta["historico_recente"]
    assert resposta["cruzamento_sugerido"]["projeto_irmao"] == "mcp-portal-transparencia"
    assert resposta["fonte"]["semana_referencia"] == "2026-12-14"


def test_consultar_posto_cnpj_erros(base: Path) -> None:
    invalido = consultas.consultar_posto_cnpj("123", caminho_base=base)
    assert "CNPJ inválido" in invalido["erro"]
    ausente = consultas.consultar_posto_cnpj(
        cnpj_sintetico("112223330002"), caminho_base=base
    )
    assert "não consta na amostra" in ausente["erro"]
    assert ausente["cruzamento_sugerido"]["projeto_irmao"] == "mcp-portal-transparencia"


def test_cobertura_com_base(base: Path) -> None:
    resposta = consultas.cobertura_e_metodologia(caminho_base=base)
    assert resposta["semana_vigente"] == "2026-12-14"
    assert resposta["semanas_na_base"] == ["2026-12-07", "2026-12-14"]
    cobertura = resposta["cobertura_semana_vigente"]
    assert cobertura["municipios"] == 2
    assert cobertura["ufs"] == 2
    por_produto = {item["produto"]["codigo"]: item for item in resposta["por_produto"]}
    assert por_produto["gasolina_c"]["municipios"] == 2
    assert resposta["carga"]["total_registros"] > 0
    assert "gasolina_c" in resposta["produtos"]
    assert resposta["fonte"]["semana_referencia"] == "2026-12-14"

    recorte = consultas.cobertura_e_metodologia(uf="ES", caminho_base=base)
    assert recorte["cobertura_semana_vigente"]["municipios"] == 1


def test_sem_base_erro_claro_com_instrucao(tmp_path: Path) -> None:
    ausente = tmp_path / "nao-existe.db"
    resposta = consultas.preco_atual("gasolina_c", caminho_base=ausente)
    assert "não existe" in resposta["erro"]
    assert "preco-na-bomba-atualizar" in resposta["instrucao"]
    assert "PRECO_NA_BOMBA_BASE" in resposta["instrucao"]

    cobertura = consultas.cobertura_e_metodologia(caminho_base=ausente)
    assert "Sem base" in cobertura["estado"]
    assert "preco-na-bomba-atualizar" in cobertura["instrucao"]
    assert "gasolina_c" in cobertura["produtos"]


def test_sem_base_no_caminho_padrao(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    resposta = consultas.postos_mais_baratos("gasolina_c", "Vitória, ES")
    assert "ainda não foi gerada" in resposta["erro"]
    assert "preco-na-bomba-atualizar" in resposta["instrucao"]
