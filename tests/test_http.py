"""Modo HTTP protegido: token, token por usuário, caminho secreto e /health.

Sem internet: o app ASGI é chamado em processo, como no projeto irmão.
"""

import asyncio
import json

import pytest

try:
    import httpx2 as httpx
except ImportError:  # pragma: no cover
    import httpx

from preco_na_bomba_mcp import server, servidor_http
from preco_na_bomba_mcp.servidor_http import ConfiguracaoInvalida, Protecao

TOKEN = "t" * 32
TOKEN_ANA = "a" * 32
TOKEN_BRUNO = "b" * 32
SEGREDO = "s" * 24
INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "teste", "version": "1"},
    },
}
CAB = {"accept": "application/json, text/event-stream", "content-type": "application/json"}


def _chamada(ferramenta, argumentos=None):
    return {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": ferramenta, "arguments": argumentos or {}},
    }


async def _requisitar(protecao, metodo, caminho, cabecalhos=None, corpo=None):
    app, efetivo = servidor_http.criar_app(
        server.mcp, host="127.0.0.1", protecao=protecao
    )
    starlette_app = app.app if isinstance(app, servidor_http.ExigirToken) else app
    async with starlette_app.router.lifespan_context(starlette_app):
        transporte = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transporte, base_url="http://127.0.0.1:8000"
        ) as cliente:
            if metodo == "GET":
                resposta = await cliente.get(caminho, headers=cabecalhos or {})
            else:
                resposta = await cliente.post(
                    caminho,
                    json=corpo if corpo is not None else INIT,
                    headers={**CAB, **(cabecalhos or {})},
                )
            return efetivo, resposta


def _post(protecao, caminho, cabecalhos=None, corpo=None):
    return asyncio.run(_requisitar(protecao, "POST", caminho, cabecalhos, corpo))[1]


def test_token_compartilhado_obrigatorio():
    protecao = Protecao(token=TOKEN)
    assert _post(protecao, "/mcp").status_code == 401
    assert _post(protecao, "/mcp", {"authorization": "Bearer errado"}).status_code == 401
    assert (
        _post(protecao, "/mcp", {"authorization": f"Bearer {TOKEN}"}).status_code
        == 200
    )


def test_token_por_usuario_aceita_cada_um_e_recusa_outro():
    protecao = Protecao(
        tokens_por_usuario=(("ana", TOKEN_ANA), ("bruno", TOKEN_BRUNO))
    )
    assert _post(protecao, "/mcp").status_code == 401
    assert (
        _post(protecao, "/mcp", {"authorization": f"Bearer {TOKEN_ANA}"}).status_code
        == 200
    )
    assert (
        _post(protecao, "/mcp", {"authorization": f"Bearer {TOKEN_BRUNO}"}).status_code
        == 200
    )
    assert (
        _post(protecao, "/mcp", {"authorization": f"Bearer {TOKEN}"}).status_code
        == 401
    )


def test_vigias_separadas_por_usuario_nomeado(tmp_path, monkeypatch):
    monkeypatch.setenv("PRECO_NA_BOMBA_VIGIAS", str(tmp_path / "vigias.json"))
    monkeypatch.setenv("PRECO_NA_BOMBA_PEDIDO_ESTRELA", "0")
    protecao = Protecao(
        tokens_por_usuario=(("ana", TOKEN_ANA), ("bruno", TOKEN_BRUNO))
    )
    criar = _chamada(
        "criar_vigia",
        {
            "produto": "gasolina",
            "limite_preco": 6.20,
            "direcao": "abaixo",
            "cidade": "Vitória",
            "uf": "ES",
        },
    )
    resposta = _post(
        protecao, "/mcp", {"authorization": f"Bearer {TOKEN_ANA}"}, criar
    )
    assert resposta.status_code == 200
    # O arquivo da Ana existe; o padrão e o do Bruno, não.
    assert (tmp_path / "vigias-ana.json").is_file()
    assert not (tmp_path / "vigias.json").exists()
    assert not (tmp_path / "vigias-bruno.json").exists()

    listar = _chamada("listar_vigias")
    da_ana = _post(protecao, "/mcp", {"authorization": f"Bearer {TOKEN_ANA}"}, listar)
    do_bruno = _post(
        protecao, "/mcp", {"authorization": f"Bearer {TOKEN_BRUNO}"}, listar
    )
    texto_ana = json.dumps(da_ana.json(), ensure_ascii=False)
    texto_bruno = json.dumps(do_bruno.json(), ensure_ascii=False)
    assert "Vitória" in texto_ana
    assert "Vitória" not in texto_bruno


def test_diario_separado_por_usuario_nomeado(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "PRECO_NA_BOMBA_DIARIO", str(tmp_path / "diario.json")
    )
    monkeypatch.setenv("PRECO_NA_BOMBA_PEDIDO_ESTRELA", "0")
    protecao = Protecao(
        tokens_por_usuario=(("ana", TOKEN_ANA), ("bruno", TOKEN_BRUNO))
    )
    registrar = _chamada(
        "registrar_abastecimento",
        {
            "data": "2026-12-20",
            "combustivel": "gasolina",
            "litros": 38.5,
            "valor_total_rs": 232.40,
            "odometro_km": 84500,
            "tanque_cheio": True,
        },
    )
    resposta = _post(
        protecao, "/mcp", {"authorization": f"Bearer {TOKEN_ANA}"}, registrar
    )
    assert resposta.status_code == 200
    assert (tmp_path / "diario-ana.json").is_file()
    assert not (tmp_path / "diario.json").exists()
    assert not (tmp_path / "diario-bruno.json").exists()

    listar = _chamada("listar_abastecimentos")
    da_ana = _post(
        protecao, "/mcp", {"authorization": f"Bearer {TOKEN_ANA}"}, listar
    )
    do_bruno = _post(
        protecao, "/mcp", {"authorization": f"Bearer {TOKEN_BRUNO}"}, listar
    )
    assert "84500" in json.dumps(da_ana.json(), ensure_ascii=False)
    assert "84500" not in json.dumps(do_bruno.json(), ensure_ascii=False)


def test_caminho_secreto():
    protecao = Protecao(segredo=SEGREDO)
    efetivo, resposta = asyncio.run(_requisitar(protecao, "POST", f"/mcp/{SEGREDO}"))
    assert efetivo == f"/mcp/{SEGREDO}" and resposta.status_code == 200
    assert _post(protecao, "/mcp").status_code == 404


def test_token_e_caminho_secreto_sao_cumulativos():
    protecao = Protecao(token=TOKEN, segredo=SEGREDO)
    assert _post(protecao, f"/mcp/{SEGREDO}").status_code == 401
    assert (
        _post(protecao, "/mcp", {"authorization": f"Bearer {TOKEN}"}).status_code
        == 404
    )
    assert (
        _post(
            protecao, f"/mcp/{SEGREDO}", {"authorization": f"Bearer {TOKEN}"}
        ).status_code
        == 200
    )


def test_resposta_401_nao_guarda_cache_nem_mostra_token():
    resposta = _post(Protecao(token=TOKEN), "/mcp")
    assert resposta.status_code == 401
    assert resposta.headers["cache-control"] == "no-store"
    assert resposta.headers["x-content-type-options"] == "nosniff"
    assert TOKEN not in resposta.text


def test_health_aberto_sem_mostrar_segredos(tmp_path, monkeypatch):
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", str(tmp_path / "precos.db"))
    _, resposta = asyncio.run(
        _requisitar(
            Protecao(
                token=TOKEN,
                tokens_por_usuario=(("ana", TOKEN_ANA),),
                segredo=SEGREDO,
            ),
            "GET",
            "/health",
        )
    )
    assert resposta.status_code == 200
    assert resposta.headers["cache-control"] == "no-store"
    dados = resposta.json()
    assert dados["status"] == "ok"
    assert dados["base_disponivel"] is False
    assert TOKEN not in resposta.text
    assert TOKEN_ANA not in resposta.text
    assert SEGREDO not in resposta.text
    assert "ana" not in resposta.text


def test_recusa_expor_sem_protecao(monkeypatch):
    monkeypatch.delenv(servidor_http.ENV_SEM_AUTENTICACAO, raising=False)
    servidor_http.verificar_exposicao("127.0.0.1", Protecao())  # local: tudo bem
    servidor_http.verificar_exposicao("localhost", Protecao())
    with pytest.raises(ConfiguracaoInvalida):
        servidor_http.verificar_exposicao("0.0.0.0", Protecao())
    servidor_http.verificar_exposicao("0.0.0.0", Protecao(token=TOKEN))
    servidor_http.verificar_exposicao(
        "0.0.0.0", Protecao(tokens_por_usuario=(("ana", TOKEN_ANA),))
    )
    servidor_http.verificar_exposicao("0.0.0.0", Protecao(segredo=SEGREDO))
    monkeypatch.setenv(servidor_http.ENV_SEM_AUTENTICACAO, "1")
    servidor_http.verificar_exposicao("0.0.0.0", Protecao())


def test_tokens_do_ambiente(monkeypatch):
    monkeypatch.setenv(servidor_http.ENV_TOKEN, TOKEN)
    monkeypatch.setenv(
        servidor_http.ENV_TOKENS_POR_USUARIO,
        f"ana={TOKEN_ANA}, bruno={TOKEN_BRUNO}",
    )
    monkeypatch.setenv(servidor_http.ENV_SEGREDO, SEGREDO)
    protecao = Protecao.do_ambiente()
    assert protecao.token == TOKEN
    assert protecao.tokens_por_usuario == (
        ("ana", TOKEN_ANA),
        ("bruno", TOKEN_BRUNO),
    )
    assert protecao.segredo == SEGREDO
    assert protecao.ativa and protecao.exige_token


@pytest.mark.parametrize(
    "valor",
    [
        "ana",  # sem token
        f"ana=",  # token vazio
        f"= {TOKEN_ANA}",  # sem nome
        f"ana maria={TOKEN_ANA}",  # nome com espaço
        f"../ana={TOKEN_ANA}",  # nome com caminho
        f"ana={'x' * 8}",  # token curto
        f"ana={TOKEN_ANA},ana={TOKEN_BRUNO}",  # nome repetido
        f"ana={TOKEN_ANA},bruno={TOKEN_ANA}",  # token repetido
    ],
)
def test_tokens_por_usuario_invalidos(monkeypatch, valor):
    monkeypatch.setenv(servidor_http.ENV_TOKENS_POR_USUARIO, valor)
    with pytest.raises(ConfiguracaoInvalida):
        Protecao.do_ambiente()


def test_valores_curtos_sao_recusados(monkeypatch):
    monkeypatch.setenv(servidor_http.ENV_TOKEN, "curto")
    with pytest.raises(ConfiguracaoInvalida):
        Protecao.do_ambiente()
    monkeypatch.setenv(servidor_http.ENV_TOKEN, TOKEN)
    monkeypatch.setenv(servidor_http.ENV_SEGREDO, "com espaco e /barra/ invalido")
    with pytest.raises(ConfiguracaoInvalida):
        Protecao.do_ambiente()


def test_avisos_de_configuracao_publica():
    assert Protecao(token="x" * 16).avisos_de_forca()
    assert Protecao(tokens_por_usuario=(("ana", "x" * 16),)).avisos_de_forca()
    assert Protecao(token=TOKEN, segredo="s" * 32).avisos_de_forca() == []
    assert servidor_http.aviso_hosts_permitidos("0.0.0.0", [])
    assert servidor_http.aviso_hosts_permitidos("0.0.0.0", ["mcp.exemplo.com.br"]) is None
    assert servidor_http.aviso_hosts_permitidos("127.0.0.1", []) is None


def test_limites_declarados():
    assert servidor_http.MAX_SESSOES_HTTP == 1000
    assert servidor_http.TIMEOUT_SESSAO_HTTP == 30 * 60
    assert servidor_http.MAX_CORPO_HTTP == 4 * 1024 * 1024
    assert servidor_http.MAX_TOKENS_POR_USUARIO == 100


def test_filtro_de_log_mascara_credenciais_e_sessao():
    import logging

    filtro = servidor_http.FiltroSegredosLog()
    sessao = "123e4567-e89b-12d3-a456-426614174000"
    registro = logging.LogRecord(
        "teste",
        logging.WARNING,
        __file__,
        1,
        f"Authorization: Bearer segredo-token mcp-session-id: {sessao}",
        (),
        None,
    )
    assert filtro.filter(registro)
    mensagem = registro.getMessage()
    assert "segredo-token" not in mensagem and sessao not in mensagem
    assert "***" in mensagem


def test_stdio_continua_padrao_e_http_exige_protecao_fora_do_local(monkeypatch):
    # Sem variável nenhuma, o transporte é stdio.
    for nome in ("MCP_TRANSPORT", "MCP_TOKEN", "MCP_TOKENS_POR_USUARIO",
                 "MCP_SEGREDO_URL", "MCP_PERMITIR_SEM_AUTENTICACAO"):
        monkeypatch.delenv(nome, raising=False)
    from preco_na_bomba_mcp.config import Config

    assert Config.do_ambiente().transporte == "stdio"
    # HTTP fora da máquina local sem proteção: recusa antes de subir.
    with pytest.raises(SystemExit):
        server.main(["--transporte", "http", "--host", "0.0.0.0", "--porta", "8765"])
