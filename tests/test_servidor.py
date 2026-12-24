import asyncio

from preco_na_bomba_mcp import server


def test_cobertura_responde_com_fonte_e_estado_honesto():
    resposta = server.cobertura_e_metodologia()
    assert "fonte" in resposta
    assert "gasolina_c" in resposta["produtos"]
    assert "construção" in resposta["estado"]


def test_ferramentas_registradas():
    ferramentas = asyncio.run(server.mcp.list_tools())
    nomes = {f.name for f in ferramentas}
    assert "cobertura_e_metodologia" in nomes
    for ferramenta in ferramentas:
        assert ferramenta.description
        assert len(ferramenta.description) <= 400
