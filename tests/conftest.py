"""Fixtures da suíte. Nenhum teste da rodada normal acessa a internet."""

import pytest

from preco_na_bomba_mcp import server


@pytest.fixture(autouse=True)
def _pedido_estrela_limpo():
    """Cada teste começa uma sessão nova do pedido de estrela."""
    server._respostas_por_sessao.clear()
    yield
    server._respostas_por_sessao.clear()
