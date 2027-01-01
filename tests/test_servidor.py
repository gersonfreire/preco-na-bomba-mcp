"""Servidor MCP: ferramentas, roteiros e descrições com teto testado."""

import asyncio

import pytest

from preco_na_bomba_mcp import server

FERRAMENTAS = {
    "preco_atual",
    "postos_mais_baratos",
    "cartao_semanal_cidade",
    "etanol_ou_gasolina",
    "botijao_glp",
    "consultar_posto_cnpj",
    "cobertura_e_metodologia",
    "historico_preco",
    "variacao_semana",
    "onde_caiu_o_preco",
    "dossie_posto",
    "raio_x_cidade",
    "preco_governo_vs_bomba",
    "comparar_cidades",
    "ranking_ufs_capitais",
    "dispersao_local",
    "bandeira_vs_branca",
    "cesta_mensal",
    "cesta_combustiveis_da_casa",
    "custo_da_viagem_familia",
    "vale_a_pena_desviar",
    "alinhamento_de_precos_cidade",
    "fronteira_de_preco",
    "criar_vigia",
    "listar_vigias",
    "apagar_vigia",
    "conferir_vigias",
    "resumo_semanal_da_familia",
    "registrar_abastecimento",
    "listar_abastecimentos",
    "remover_abastecimento",
    "diario_do_meu_carro",
}

ROTEIROS = {
    "etanol_ou_gasolina_na_minha_cidade",
    "raio_x_da_minha_cidade",
    "investigar_um_posto_pelo_cnpj",
    "onde_caiu_o_preco_esta_semana",
    "acompanhe_preco_da_minha_familia",
}


def test_cobertura_sem_base_estado_honesto(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", "/tmp/base-que-nao-existe.db")
    resposta = server.cobertura_e_metodologia()
    assert "fonte" in resposta
    assert "gasolina_c" in resposta["produtos"]
    assert "Sem base" in resposta["estado"]
    assert "preco-na-bomba-atualizar" in resposta["instrucao"]


def test_ferramentas_registradas() -> None:
    ferramentas = asyncio.run(server.mcp.list_tools())
    assert {f.name for f in ferramentas} == FERRAMENTAS


def test_roteiros_registrados_e_renderizam() -> None:
    roteiros = asyncio.run(server.mcp.list_prompts())
    assert {r.name for r in roteiros} == ROTEIROS
    resultado = asyncio.run(
        server.mcp.get_prompt(
            "investigar_um_posto_pelo_cnpj", {"cnpj": "11222333000181"}
        )
    )
    texto = resultado.messages[0].content.text
    assert "dossie_posto" in texto
    assert "mcp-portal-transparencia" in texto


def test_descricoes_ricas_com_teto() -> None:
    ferramentas = asyncio.run(server.mcp.list_tools())
    for ferramenta in ferramentas:
        descricao = ferramenta.description or ""
        # O que faz, quando usar, quando não usar e um exemplo.
        assert "Use para" in descricao or "Use quando" in descricao
        assert "Exemplo:" in descricao
        assert len(descricao) <= 400
    assert sum(len(f.description or "") for f in ferramentas) <= 10_800
