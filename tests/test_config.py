from pathlib import Path

from preco_na_bomba_mcp.config import Config


def test_padrao_sem_variaveis(monkeypatch):
    for nome in ("PRECO_NA_BOMBA_BASE", "MCP_TRANSPORT", "PORT"):
        monkeypatch.delenv(nome, raising=False)
    config = Config.do_ambiente()
    assert config.caminho_base is None
    assert config.transporte == "stdio"
    assert config.porta == 8000


def test_variaveis_do_ambiente(monkeypatch):
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", "/tmp/precos.db")
    monkeypatch.setenv("PRECO_NA_BOMBA_DIARIO", "/tmp/diario.json")
    monkeypatch.setenv("MCP_TRANSPORT", "HTTP")
    monkeypatch.setenv("PORT", "9000")
    config = Config.do_ambiente()
    assert config.caminho_base == Path("/tmp/precos.db")
    assert config.caminho_diario == Path("/tmp/diario.json")
    assert config.transporte == "http"
    assert config.porta == 9000


def test_porta_invalida_cai_no_padrao(monkeypatch):
    monkeypatch.setenv("PORT", "abc")
    assert Config.do_ambiente().porta == 8000


def test_http_host_porta_e_caminho(monkeypatch):
    monkeypatch.setenv("MCP_HOST", "0.0.0.0")
    monkeypatch.setenv("MCP_PORT", "9001")
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.setenv("MCP_HTTP_PATH", "/conector")
    config = Config.do_ambiente()
    assert config.host == "0.0.0.0"
    assert config.porta == 9001
    assert config.caminho_http == "/conector"
    # PORT (plataformas de deploy) ganha do MCP_PORT.
    monkeypatch.setenv("PORT", "9002")
    assert Config.do_ambiente().porta == 9002
