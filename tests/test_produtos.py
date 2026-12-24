from preco_na_bomba_mcp.produtos import POR_NOME_ANP, PRODUTOS


def test_vocabulario_fechado_cobre_a_fonte():
    # Nomes medidos nos arquivos reais da ANP em 24/12/2026
    # (docs/validacao-fonte-anp.md).
    assert set(POR_NOME_ANP) == {
        "GASOLINA",
        "GASOLINA ADITIVADA",
        "ETANOL",
        "DIESEL",
        "DIESEL S10",
        "GNV",
        "GLP",
    }
    assert POR_NOME_ANP["DIESEL"] == "diesel_s500"
    assert PRODUTOS["glp_p13"][1] == "R$ / 13 kg"
