from preco_na_bomba_mcp.produtos import POR_NOME_ANP, PRODUTOS


def test_vocabulario_fechado_cobre_a_fonte():
    # Nomes medidos nos arquivos reais da ANP em 24/12/2026
    # (docs/validacao-fonte-anp.md), mais as grafias antigas da série
    # semestral anterior a 2023, que apontam para os mesmos produtos.
    assert set(POR_NOME_ANP) == {
        "GASOLINA",
        "GASOLINA ADITIVADA",
        "ETANOL",
        "DIESEL",
        "DIESEL S10",
        "GNV",
        "GLP",
        "ALCOOL",
        "ALCOOL HIDRATADO",
        "ETANOL HIDRATADO",
        "GASOLINA COMUM",
        "OLEO DIESEL",
        "DIESEL S-500",
        "DIESEL S500",
        "DIESEL S-10",
        "GAS NATURAL VEICULAR",
        "GLP P13",
    }
    assert POR_NOME_ANP["DIESEL"] == "diesel_s500"
    assert POR_NOME_ANP["ALCOOL"] == "etanol"
    assert set(POR_NOME_ANP.values()) == set(PRODUTOS)
    assert PRODUTOS["glp_p13"][1] == "R$ / 13 kg"
