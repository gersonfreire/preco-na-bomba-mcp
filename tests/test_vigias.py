"""Vigia local de preço sobre base sintética gerada pelo próprio pipeline.

Nenhum teste acessa a internet: a base nasce de CSV sintético no formato
medido da ANP e as vigias vivem num arquivo temporário fora da base.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from preco_na_bomba_mcp import server, vigias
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

UNIDADES = {"GASOLINA": "R$ / litro", "GLP": "R$ / 13 kg"}


def linha(produto: str, preco: str, data: str, **mudancas: str) -> str:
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
        "Data da Coleta": data,
        "Valor de Venda": preco,
        "Valor de Compra": "",
        "Unidade de Medida": UNIDADES[produto],
        "Bandeira": "BRANCA",
    }
    campos.update(mudancas)
    return ";".join(campos[coluna] for coluna in COLUNAS_ESPERADAS)


def semana(data: str, gasolina: tuple[str, str, str], glp: tuple[str, str]) -> list[str]:
    return [
        linha("GASOLINA", gasolina[0], data),
        linha(
            "GASOLINA", gasolina[1], data, Revenda="POSTO B LTDA",
            **{"CNPJ da Revenda": CNPJ_B, "Bandeira": "Shell"},
        ),
        linha(
            "GASOLINA", gasolina[2], data, Revenda="POSTO C LTDA",
            **{"CNPJ da Revenda": CNPJ_C, "Bandeira": "Ipiranga"},
        ),
        linha("GLP", glp[0], data, Revenda="GAS A LTDA", Bandeira="Liquigas"),
        linha(
            "GLP", glp[1], data, Revenda="GAS B LTDA",
            **{"CNPJ da Revenda": CNPJ_B, "Bandeira": "Ultragaz"},
        ),
    ]


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = tmp_path_factory.mktemp("base-vigias")
    linhas: list[str] = []
    # Semana anterior: mediana gasolina 6,60 e GLP 115.
    linhas += semana("08/12/2026", ("6,50", "6,60", "6,80"), ("110,00", "120,00"))
    # Campinas só na semana anterior: sem amostra na vigente.
    linhas.append(
        linha(
            "GASOLINA", "6,10", "08/12/2026", Municipio="CAMPINAS",
            **{"Estado - Sigla": "SP", "CNPJ da Revenda": CNPJ_D},
        )
    )
    # Semana vigente: mediana gasolina 6,10 e GLP 135.
    linhas += semana("15/12/2026", ("6,00", "6,10", "6,20"), ("130,00", "140,00"))
    arquivo = pasta / "ultimas-4-semanas.csv"
    arquivo.write_text(
        ";".join(COLUNAS_ESPERADAS) + "\n" + "\n".join(linhas) + "\n",
        encoding="utf-8-sig",
    )
    destino = pasta / "precos.db"
    executar_ingestao(destino=destino, arquivos_locais=[arquivo])
    return destino


@pytest.fixture()
def arquivo_vigias(tmp_path: Path) -> Path:
    return tmp_path / "vigias.json"


def criar_gasolina(arquivo_vigias: Path) -> dict:
    resposta = vigias.criar_vigia(
        "gasolina", 6.20, direcao="abaixo", cidade="Vitória, ES",
        caminho_vigias=arquivo_vigias,
    )
    assert "erro" not in resposta, resposta
    return resposta["vigia_criada"]


def test_criar_listar_apagar(arquivo_vigias: Path) -> None:
    criada = criar_gasolina(arquivo_vigias)
    assert criada["produto"]["codigo"] == "gasolina_c"
    assert criada["recorte"]["municipio"] == "Vitória"
    assert criada["ultima_conferencia"] is None
    # O arquivo guarda a vigia fora da base de preços.
    guardado = json.loads(arquivo_vigias.read_text(encoding="utf-8"))
    assert guardado["vigias"][0]["id"] == criada["id"]

    listagem = vigias.listar_vigias(caminho_vigias=arquivo_vigias)
    assert listagem["total_vigias"] == 1
    assert "fonte" in listagem

    apagada = vigias.apagar_vigia(criada["id"], caminho_vigias=arquivo_vigias)
    assert apagada["total_vigias"] == 0
    assert vigias.listar_vigias(caminho_vigias=arquivo_vigias)["vigias"] == []
    erro = vigias.apagar_vigia(criada["id"], caminho_vigias=arquivo_vigias)
    assert "não encontrada" in erro["erro"]


def test_criar_invalido_nao_grava(arquivo_vigias: Path) -> None:
    for kwargs in (
        {"produto": "gasolina", "limite_preco": 0, "cidade": "Vitória, ES"},
        {"produto": "gasolina", "limite_preco": 6.2, "direcao": "perto",
         "cidade": "Vitória, ES"},
        {"produto": "gasolina", "limite_preco": 6.2},
        {"produto": "querosene", "limite_preco": 6.2, "cidade": "Vitória, ES"},
        {"produto": "gasolina", "limite_preco": 6.2, "cidade": "Vitória, ES",
         "metrica": "moda"},
    ):
        resposta = vigias.criar_vigia(**kwargs, caminho_vigias=arquivo_vigias)
        assert "erro" in resposta, kwargs
    assert not arquivo_vigias.exists()


def test_cruzamento_abaixo_uma_unica_vez(
    base: Path, arquivo_vigias: Path
) -> None:
    criar_gasolina(arquivo_vigias)
    # Semana anterior (mediana 6,60): ainda não cruzou o limite de 6,20.
    antes = vigias.conferir_vigias(
        semana="2026-12-07", caminho_base=base,
        caminho_vigias=arquivo_vigias,
    )
    assert antes["conferencias"][0]["estado"] == "nao_cruzou"
    assert antes["avisos_novos"] == 0

    # Semana vigente (mediana 6,10): cruzou, com preço, semana e amostra.
    depois = vigias.conferir_vigias(
        caminho_base=base, caminho_vigias=arquivo_vigias
    )
    conferencia = depois["conferencias"][0]
    assert conferencia["estado"] == "cruzou"
    assert conferencia["aviso_novo"] is True
    assert conferencia["preco_referencia"] == 6.10
    assert conferencia["amostra_postos"] == 3
    assert depois["avisos_novos"] == 1
    assert depois["marcado_como_visto"] is True

    # Conferir de novo não repete o aviso.
    repetida = vigias.conferir_vigias(
        caminho_base=base, caminho_vigias=arquivo_vigias
    )
    assert repetida["conferencias"][0]["estado"] == "continua_cruzado"
    assert repetida["avisos_novos"] == 0


def test_cruzamento_acima_e_sem_marcar_como_visto(
    base: Path, arquivo_vigias: Path
) -> None:
    vigias.criar_vigia(
        "glp", 125, direcao="acima", uf="ES",
        caminho_vigias=arquivo_vigias,
    )
    # Sem marcar como visto, o aviso não é consumido.
    for _ in range(2):
        resposta = vigias.conferir_vigias(
            marcar_como_visto=False, caminho_base=base,
            caminho_vigias=arquivo_vigias,
        )
        assert resposta["conferencias"][0]["estado"] == "cruzou"
        assert resposta["conferencias"][0]["preco_referencia"] == 135.0
        assert resposta["marcado_como_visto"] is False
    marcada = vigias.conferir_vigias(
        caminho_base=base, caminho_vigias=arquivo_vigias
    )
    assert marcada["avisos_novos"] == 1
    assert vigias.conferir_vigias(
        caminho_base=base, caminho_vigias=arquivo_vigias
    )["avisos_novos"] == 0


def test_sem_amostra_declarada(base: Path, arquivo_vigias: Path) -> None:
    vigias.criar_vigia(
        "gasolina", 6.20, cidade="Campinas, SP",
        caminho_vigias=arquivo_vigias,
    )
    resposta = vigias.conferir_vigias(
        caminho_base=base, caminho_vigias=arquivo_vigias
    )
    conferencia = resposta["conferencias"][0]
    assert conferencia["estado"] == "sem_amostra"
    assert conferencia["cruzou"] is None
    assert conferencia["aviso_novo"] is False
    assert resposta["vigias_sem_amostra"]
    assert any("Sem amostra" in alerta for alerta in resposta["alertas"])
    # Sem amostra não marca como visto: segue declarada na próxima.
    assert resposta["marcado_como_visto"] is False


def test_arquivo_corrompido_erro_claro(
    base: Path, arquivo_vigias: Path
) -> None:
    arquivo_vigias.write_text("{não é json", encoding="utf-8")
    for resposta in (
        vigias.listar_vigias(caminho_vigias=arquivo_vigias),
        vigias.criar_vigia(
            "gasolina", 6.2, cidade="Vitória, ES",
            caminho_vigias=arquivo_vigias,
        ),
        vigias.conferir_vigias(
            caminho_base=base, caminho_vigias=arquivo_vigias
        ),
    ):
        assert "corrompido" in resposta["erro"]
    # Nada foi sobrescrito.
    assert arquivo_vigias.read_text(encoding="utf-8") == "{não é json"

    arquivo_vigias.write_text(
        json.dumps({"vigias": [{"id": "x"}]}), encoding="utf-8"
    )
    assert "corrompido" in vigias.listar_vigias(
        caminho_vigias=arquivo_vigias
    )["erro"]


def test_exportacao_conferencia(
    base: Path, arquivo_vigias: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", str(base))
    monkeypatch.setenv("PRECO_NA_BOMBA_VIGIAS", str(arquivo_vigias))
    criada = server.criar_vigia(
        "gasolina", 6.20, cidade="Vitória, ES", formato="markdown"
    )
    assert "vigia local criada" in criada["conteudo"]
    vigias.criar_vigia(
        "gasolina", 6.20, cidade="Campinas, SP",
        caminho_vigias=arquivo_vigias,
    )
    markdown = server.conferir_vigias(formato="markdown")
    assert markdown["parcial"] is True  # Campinas sem amostra
    assert "Conferências" in markdown["conteudo"]
    assert "Vigias sem amostra" in markdown["conteudo"]
    assert "Fonte oficial" in markdown["conteudo"]
    csv = server.listar_vigias(formato="csv")
    assert "secao" in csv["conteudo"].splitlines()[-3] or "Vigias" in csv["conteudo"]
