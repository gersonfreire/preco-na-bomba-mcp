"""Modo demonstração hospedado (issue #21): somente leitura e limites.

Sem internet: o app ASGI é chamado em processo, como em test_http.py.
Nenhuma hospedagem é contratada aqui — só o código pronto para hospedar.
"""

import asyncio
import json
from datetime import datetime, timezone

import pytest

try:
    import httpx2 as httpx
except ImportError:  # pragma: no cover
    import httpx

from preco_na_bomba_mcp import demonstracao, server, servidor_http
from preco_na_bomba_mcp.demonstracao import (
    ConfigDemonstracao,
    ConfiguracaoDemonstracaoInvalida,
    LimitadorDemonstracao,
)
from preco_na_bomba_mcp.servidor_http import ConfiguracaoInvalida, Protecao

CAB = {"accept": "application/json, text/event-stream", "content-type": "application/json"}


def _rpc(metodo, params=None, id=1):
    return {"jsonrpc": "2.0", "id": id, "method": metodo, "params": params or {}}


INIT = _rpc(
    "initialize",
    {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "teste", "version": "1"},
    },
)


async def _requisitar(config, metodo, caminho, corpo=None, cabecalhos=None):
    app, _ = servidor_http.criar_app(
        server.mcp, host="127.0.0.1", demonstracao=config
    )
    interno = app.app  # o app Starlette, para o lifespan
    async with interno.router.lifespan_context(interno):
        transporte = httpx.ASGITransport(app=app, client=("203.0.113.7", 1234))
        async with httpx.AsyncClient(
            transport=transporte, base_url="http://127.0.0.1:8000"
        ) as cliente:
            if metodo == "GET":
                return await cliente.get(caminho, headers=cabecalhos or {})
            return await cliente.post(
                caminho,
                json=corpo if corpo is not None else INIT,
                headers={**CAB, **(cabecalhos or {})},
            )


def _post(config, corpo=None, cabecalhos=None):
    return asyncio.run(_requisitar(config, "POST", "/mcp", corpo, cabecalhos))


def test_demonstracao_sem_chave_responde_e_avisa():
    resposta = _post(ConfigDemonstracao())
    assert resposta.status_code == 200
    assert resposta.headers["x-preco-na-bomba-demonstracao"] == "somente-leitura"
    instrucoes = resposta.json()["result"]["instructions"]
    assert "Demonstração pública somente leitura" in instrucoes
    assert "instalação local" in instrucoes


def test_tools_list_sem_ferramentas_locais():
    resposta = _post(ConfigDemonstracao(), _rpc("tools/list"))
    assert resposta.status_code == 200
    nomes = {item["name"] for item in resposta.json()["result"]["tools"]}
    assert not nomes & demonstracao.FERRAMENTAS_FORA_DA_DEMONSTRACAO
    # As consultas continuam: 30 ferramentas menos as 9 locais.
    assert len(nomes) == 21
    assert "preco_atual" in nomes and "cobertura_e_metodologia" in nomes


def test_prompts_list_sem_roteiro_da_familia():
    resposta = _post(ConfigDemonstracao(), _rpc("prompts/list"))
    nomes = {item["name"] for item in resposta.json()["result"]["prompts"]}
    assert "acompanhe_preco_da_minha_familia" not in nomes
    assert len(nomes) == 4


@pytest.mark.parametrize(
    "ferramenta,argumentos",
    [
        ("criar_vigia", {"produto": "gasolina", "limite_preco": 6.2}),
        ("listar_vigias", {}),
        ("apagar_vigia", {"vigia_id": "x"}),
        ("conferir_vigias", {}),
        ("resumo_semanal_da_familia", {"cidade": "Vitória"}),
        (
            "registrar_abastecimento",
            {
                "data": "2026-12-20",
                "combustivel": "gasolina",
                "litros": 38.5,
                "valor_total_rs": 232.4,
            },
        ),
        ("listar_abastecimentos", {}),
        ("remover_abastecimento", {"abastecimento_id": "x"}),
        ("diario_do_meu_carro", {}),
    ],
)
def test_ferramenta_local_recusada_sem_tocar_arquivo(
    tmp_path, monkeypatch, ferramenta, argumentos
):
    monkeypatch.setenv("PRECO_NA_BOMBA_VIGIAS", str(tmp_path / "vigias.json"))
    monkeypatch.setenv("PRECO_NA_BOMBA_DIARIO", str(tmp_path / "diario.json"))
    chamada = _rpc(
        "tools/call", {"name": ferramenta, "arguments": argumentos}, id=7
    )
    resposta = _post(ConfigDemonstracao(), chamada)
    assert resposta.status_code == 200
    documento = resposta.json()
    assert documento["id"] == 7
    assert "somente leitura" in documento["error"]["message"]
    assert list(tmp_path.iterdir()) == []


def test_consulta_de_leitura_continua_respondendo(tmp_path, monkeypatch):
    # Sem base, a ferramenta explica como gerar — mas responde, não é
    # recusada pela demonstração.
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", str(tmp_path / "precos.db"))
    chamada = _rpc(
        "tools/call",
        {"name": "cobertura_e_metodologia", "arguments": {}},
        id=3,
    )
    resposta = _post(ConfigDemonstracao(), chamada)
    assert resposta.status_code == 200
    assert "error" not in resposta.json()


def test_limite_por_origem_429_com_retry_after():
    config = ConfigDemonstracao(limite_por_minuto=2, limite_global_por_minuto=100)
    assert _post(config).status_code == 200
    # Cada _post sobe um app novo; o limite vale dentro do mesmo app.
    async def tres():
        app, _ = servidor_http.criar_app(
            server.mcp, host="127.0.0.1", demonstracao=config
        )
        interno = app.app
        async with interno.router.lifespan_context(interno):
            transporte = httpx.ASGITransport(app=app, client=("203.0.113.7", 1))
            async with httpx.AsyncClient(
                transport=transporte, base_url="http://127.0.0.1:8000"
            ) as cliente:
                return [
                    await cliente.post("/mcp", json=INIT, headers=CAB)
                    for _ in range(3)
                ]

    respostas = asyncio.run(tres())
    assert [r.status_code for r in respostas] == [200, 200, 429]
    assert int(respostas[2].headers["retry-after"]) >= 1
    assert "limite de taxa" in respostas[2].json()["erro"]


def test_health_livre_e_declara_limites(tmp_path, monkeypatch):
    monkeypatch.setenv("MCP_DEMO", "1")
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", str(tmp_path / "precos.db"))
    resposta = asyncio.run(
        _requisitar(ConfigDemonstracao(), "GET", "/health")
    )
    assert resposta.status_code == 200
    demo = resposta.json()["demonstracao"]
    assert demo["somente_leitura"] is True
    assert demo["limite_por_minuto_por_origem"] == 30
    assert demo["teto_requisicoes_mes"] == 100_000
    assert "criar_vigia" in demo["ferramentas_fora_da_demonstracao"]


def test_demonstracao_nao_combina_com_protecao():
    with pytest.raises(ConfiguracaoInvalida):
        servidor_http.criar_app(
            server.mcp,
            host="0.0.0.0",
            protecao=Protecao(token="t" * 32),
            demonstracao=ConfigDemonstracao(),
        )
    with pytest.raises(ConfiguracaoInvalida):
        servidor_http.verificar_exposicao(
            "0.0.0.0", Protecao(segredo="s" * 24), ConfigDemonstracao()
        )
    # Pública de propósito: fora da máquina local, a demonstração basta.
    servidor_http.verificar_exposicao("0.0.0.0", Protecao(), ConfigDemonstracao())


def test_config_do_ambiente(monkeypatch):
    for nome in (
        "MCP_DEMO",
        demonstracao.ENV_LIMITE_ORIGEM,
        demonstracao.ENV_LIMITE_GLOBAL,
        demonstracao.ENV_TETO_MENSAL,
        demonstracao.ENV_SIMULTANEAS,
        demonstracao.ENV_CONFIAR_PROXY,
    ):
        monkeypatch.delenv(nome, raising=False)
    assert ConfigDemonstracao.do_ambiente() is None
    monkeypatch.setenv("MCP_DEMO", "1")
    padrao = ConfigDemonstracao.do_ambiente()
    assert padrao.limite_por_minuto == 30
    assert padrao.limite_global_por_minuto == 300
    assert padrao.teto_requisicoes_mes == 100_000
    assert padrao.max_simultaneas == 8
    assert padrao.confiar_proxy is False
    monkeypatch.setenv(demonstracao.ENV_LIMITE_ORIGEM, "10")
    monkeypatch.setenv(demonstracao.ENV_CONFIAR_PROXY, "1")
    ajustada = ConfigDemonstracao.do_ambiente()
    assert ajustada.limite_por_minuto == 10 and ajustada.confiar_proxy


@pytest.mark.parametrize("valor", ["0", "-1", "abc", "999999999"])
def test_limite_invalido_recusado(monkeypatch, valor):
    monkeypatch.setenv("MCP_DEMO", "1")
    monkeypatch.setenv(demonstracao.ENV_TETO_MENSAL, valor)
    with pytest.raises(ConfiguracaoDemonstracaoInvalida):
        ConfigDemonstracao.do_ambiente()


def test_limitador_global_mensal_simultaneas_e_virada_de_mes():
    relogio = [1000.0]
    agora = [datetime(2026, 12, 31, 12, tzinfo=timezone.utc)]
    config = ConfigDemonstracao(
        limite_por_minuto=100,
        limite_global_por_minuto=2,
        teto_requisicoes_mes=3,
        max_simultaneas=1,
    )
    limitador = LimitadorDemonstracao(
        config, relogio=lambda: relogio[0], agora_utc=lambda: agora[0]
    )
    assert limitador.tentar("a") is None
    # Simultâneas: a segunda, de outra origem, espera.
    recusa = limitador.tentar("b")
    assert recusa[0] == 503 and "simultâneas" in recusa[2]
    limitador.terminou()
    assert limitador.tentar("b") is None
    limitador.terminou()
    # Global por minuto estourou (2 admitidas na janela).
    recusa = limitador.tentar("c")
    assert recusa[0] == 429 and "global" in recusa[2]
    relogio[0] += 61
    assert limitador.tentar("c") is None
    limitador.terminou()
    # Teto mensal: 3 admitidas em dezembro.
    recusa = limitador.tentar("d")
    assert recusa[0] == 503 and "teto de uso mensal" in recusa[2]
    assert recusa[1] > 0
    # Virada de mês zera o teto.
    agora[0] = datetime(2027, 1, 1, tzinfo=timezone.utc)
    assert limitador.tentar("d") is None
    limitador.terminou()
    assert limitador.requisicoes_no_mes == 1


def test_origem_proxy_so_quando_confiado():
    escopo = {
        "client": ("10.0.0.1", 1),
        "headers": [(b"x-forwarded-for", b"203.0.113.9, 10.0.0.1")],
    }
    assert demonstracao._origem(escopo, False) == "10.0.0.1"
    assert demonstracao._origem(escopo, True) == "203.0.113.9"
    escopo["headers"] = [(b"x-forwarded-for", b"nao-e-ip")]
    assert demonstracao._origem(escopo, True) == "10.0.0.1"


def test_demo_no_stdio_recusada(monkeypatch):
    monkeypatch.setenv("MCP_DEMO", "1")
    monkeypatch.delenv("MCP_TRANSPORT", raising=False)
    with pytest.raises(SystemExit):
        server.main([])


def test_sem_pedido_de_estrela_na_demonstracao(monkeypatch):
    monkeypatch.setenv("MCP_DEMO", "1")
    monkeypatch.setenv("PRECO_NA_BOMBA_PEDIDO_ESTRELA", "1")
    server._respostas_por_sessao.clear()
    for _ in range(6):
        resposta = {}
        server._talvez_pedido_estrela(resposta)
        assert "apoio_ao_projeto" not in resposta
    # O resumo da configuração não carrega dado de visitante nenhum.
    assert json.dumps(ConfigDemonstracao().resumo())
