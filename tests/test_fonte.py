from preco_na_bomba_mcp.fonte import cruzamento_sugerido, montar_fonte


def test_fonte_traz_oficial_url_e_limitacoes():
    fonte = montar_fonte(semana_referencia="2026-12-14", amostra=42)
    assert "ANP" in fonte["fonte_oficial"]
    assert fonte["url_fonte"].startswith("https://www.gov.br/anp/")
    assert fonte["semana_referencia"] == "2026-12-14"
    assert fonte["amostra"] == 42
    assert any("amostra" in texto.lower() for texto in fonte["limitacoes"])


def test_fonte_sem_semana_nao_inventa():
    fonte = montar_fonte()
    assert "semana_referencia" not in fonte
    assert "amostra" not in fonte


def test_cruzamento_pelo_cnpj_so_digitos():
    bloco = cruzamento_sugerido("08.220.930/0001-62")
    assert bloco["identificador"] == {"tipo": "cnpj", "valor": "08220930000162"}
    assert bloco["projeto_irmao"] == "mcp-portal-transparencia"
    assert "verificar_sancoes" in bloco["consultas_sugeridas"]
