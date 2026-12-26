"""Vocabulário fechado de produtos e a correspondência com os nomes da ANP."""

from __future__ import annotations

# Nome interno -> (nome na fonte ANP, unidade, rótulo para a pessoa)
PRODUTOS: dict[str, tuple[str, str, str]] = {
    "gasolina_c": ("GASOLINA", "R$ / litro", "Gasolina C comum"),
    "gasolina_aditivada": ("GASOLINA ADITIVADA", "R$ / litro", "Gasolina aditivada"),
    "etanol": ("ETANOL", "R$ / litro", "Etanol hidratado"),
    "diesel_s500": ("DIESEL", "R$ / litro", "Óleo diesel B S500"),
    "diesel_s10": ("DIESEL S10", "R$ / litro", "Óleo diesel B S10"),
    "gnv": ("GNV", "R$ / m³", "Gás natural veicular"),
    "glp_p13": ("GLP", "R$ / 13 kg", "GLP P13 (botijão de 13 kg)"),
}

POR_NOME_ANP = {nome_anp: interno for interno, (nome_anp, _, _) in PRODUTOS.items()}

# Grafias antigas da série semestral (anteriores a 2023), já sem acento e em
# caixa alta, como a ingestão normaliza o campo Produto antes de consultar.
# Nome fora do vocabulário continua descartado e contado como
# produto_desconhecido: alias não inventa produto novo.
_ALIASES_ANP_ANTIGOS = {
    "ALCOOL": "etanol",
    "ALCOOL HIDRATADO": "etanol",
    "ETANOL HIDRATADO": "etanol",
    "GASOLINA COMUM": "gasolina_c",
    "OLEO DIESEL": "diesel_s500",
    "DIESEL S-500": "diesel_s500",
    "DIESEL S500": "diesel_s500",
    "DIESEL S-10": "diesel_s10",
    "GAS NATURAL VEICULAR": "gnv",
    "GLP P13": "glp_p13",
}
POR_NOME_ANP.update(_ALIASES_ANP_ANTIGOS)
