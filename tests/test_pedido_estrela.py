"""Pedido de estrela na resposta: uma vez por sessão, fora do dado e da fonte.

Base sintética no formato medido da ANP, ingerida pelo próprio pipeline;
nenhum teste acessa a internet.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from preco_na_bomba_mcp import server
from preco_na_bomba_mcp.config import Config
from preco_na_bomba_mcp.ingestao import COLUNAS_ESPERADAS, executar_ingestao

LINK = "https://github.com/gersonfreire/preco-na-bomba-mcp"


def _cnpj_sintetico(base12: str) -> str:
    digitos = base12
    for tamanho in (12, 13):
        pesos = list(range(tamanho - 7, 1, -1)) + list(range(9, 1, -1))
        resto = sum(int(d) * p for d, p in zip(digitos, pesos)) % 11
        digitos += str(0 if resto < 2 else 11 - resto)
    return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"


def _linha(cnpj: str, revenda: str, preco: str) -> str:
    campos = {
        "Regiao - Sigla": "SE",
        "Estado - Sigla": "ES",
        "Municipio": "VITORIA",
        "Revenda": revenda,
        "CNPJ da Revenda": cnpj,
        "Nome da Rua": "AVENIDA EXEMPLO",
        "Numero Rua": "100",
        "Complemento": "",
        "Bairro": "CENTRO",
        "Cep": "29000-000",
        "Produto": "GASOLINA",
        "Data da Coleta": "15/12/2026",
        "Valor de Venda": preco,
        "Valor de Compra": "",
        "Unidade de Medida": "R$ / litro",
        "Bandeira": "BRANCA",
    }
    return ";".join(campos[coluna] for coluna in COLUNAS_ESPERADAS)


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = tmp_path_factory.mktemp("base-pedido-estrela")
    linhas = [
        _linha(_cnpj_sintetico("112223330001"), "POSTO A LTDA", "6,50"),
        _linha(_cnpj_sintetico("445556660001"), "POSTO B LTDA", "6,60"),
        _linha(_cnpj_sintetico("778889990001"), "POSTO C LTDA", "6,80"),
    ]
    texto = "\r\n".join([";".join(COLUNAS_ESPERADAS), *linhas]) + "\r\n"
    arquivo = pasta / "ultimas-4-semanas.csv"
    arquivo.write_bytes(b"\xef\xbb\xbf" + texto.encode("utf-8"))
    destino = pasta / "dados" / "precos.db"
    executar_ingestao(destino=destino, arquivos_locais=[arquivo])
    return destino


@pytest.fixture(autouse=True)
def _base_no_ambiente(base: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", str(base))
    monkeypatch.delenv("PRECO_NA_BOMBA_PEDIDO_ESTRELA", raising=False)


def _consultar(**extra):
    return server.preco_atual("gasolina_c", cidade="Vitória", uf="ES", **extra)


def test_pedido_aparece_so_na_quinta_resposta_e_uma_vez() -> None:
    respostas = [_consultar() for _ in range(8)]
    com_pedido = [i for i, r in enumerate(respostas, 1) if "apoio_ao_projeto" in r]
    assert com_pedido == [5]
    assert LINK in respostas[4]["apoio_ao_projeto"]


def test_dado_e_fonte_ficam_intactos() -> None:
    antes = _consultar()
    for _ in range(3):
        _consultar()
    com_pedido = _consultar()
    assert "apoio_ao_projeto" in com_pedido
    sem_pedido = {k: v for k, v in com_pedido.items() if k != "apoio_ao_projeto"}
    assert sem_pedido == antes
    # O pedido não se mistura à trilha de auditoria.
    assert "apoio_ao_projeto" not in json.dumps(com_pedido["fonte"], ensure_ascii=False)
    assert "estrela" not in json.dumps(com_pedido["fonte"], ensure_ascii=False)


def test_desligado_pela_variavel_nunca_aparece(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRECO_NA_BOMBA_PEDIDO_ESTRELA", "0")
    for _ in range(8):
        assert "apoio_ao_projeto" not in _consultar()


def test_variavel_de_ambiente_desliga(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PRECO_NA_BOMBA_PEDIDO_ESTRELA", raising=False)
    assert Config.do_ambiente().pedido_estrela is True
    for valor in ("0", "false", "nao", "off"):
        monkeypatch.setenv("PRECO_NA_BOMBA_PEDIDO_ESTRELA", valor)
        assert Config.do_ambiente().pedido_estrela is False
    monkeypatch.setenv("PRECO_NA_BOMBA_PEDIDO_ESTRELA", "1")
    assert Config.do_ambiente().pedido_estrela is True


def test_exportacao_sem_pedido_e_nao_conta() -> None:
    for _ in range(4):
        assert "apoio_ao_projeto" not in _consultar()
    exportada = _consultar(formato="markdown")
    assert "apoio_ao_projeto" not in exportada
    assert "estrela" not in exportada["conteudo"]
    assert LINK not in exportada["conteudo"]
    csv = _consultar(formato="csv")
    assert "apoio_ao_projeto" not in csv
    assert "estrela" not in csv["conteudo"]
    # A quinta resposta em JSON é que traz o pedido.
    assert "apoio_ao_projeto" in _consultar()


def test_erro_nao_conta_nem_traz_pedido() -> None:
    for _ in range(4):
        _consultar()
    erro = server.consultar_posto_cnpj("123")
    assert "erro" in erro
    assert "apoio_ao_projeto" not in erro
    formato_invalido = _consultar(formato="xml")
    assert "erro" in formato_invalido
    assert "apoio_ao_projeto" in _consultar()
