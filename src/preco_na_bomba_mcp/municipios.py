"""Resolução de município para código IBGE, sem rede.

A lista `municipios.json` (5.571 municípios, da API de localidades do IBGE,
mesma base do projeto irmão) acompanha o pacote. A ANP grafa o município em
caixa alta e sem acentos (`AGUAS LINDAS DE GOIAS`), então a comparação
normaliza acentos, caixa e pontuação dos dois lados — o IBGE grafa
"Sant'Ana do Livramento" e a ANP, "SANTANA DO LIVRAMENTO".
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

_ARQUIVO = Path(__file__).with_name("municipios.json")


def normalizar_nome(nome: str) -> str:
    """Caixa alta, sem acentos nem pontuação, espaços simples."""
    decomposto = unicodedata.normalize("NFKD", nome or "")
    sem_acento = "".join(c for c in decomposto if not unicodedata.combining(c))
    sem_pontuacao = re.sub(r"['’]", "", sem_acento)
    sem_pontuacao = re.sub(r"[^A-Za-z0-9]+", " ", sem_pontuacao)
    return re.sub(r"\s+", " ", sem_pontuacao).strip().upper()


# Grafias da ANP que não casam com o nome do IBGE nem normalizando acentos
# e pontuação, medidas nos arquivos semestrais antigos (2004-S1): a ANP
# grafa "SANTO ANTONIO DO LEVERGER" e "ESPIGAO DO OESTE"; o IBGE, "Santo
# Antônio de Leverger" e "Espigão D'Oeste". Chave e valor já normalizados.
_ALIASES_ANP: dict[tuple[str, str], str] = {
    ("SANTO ANTONIO DO LEVERGER", "MT"): "SANTO ANTONIO DE LEVERGER",
    ("ESPIGAO DO OESTE", "RO"): "ESPIGAO DOESTE",
}


@dataclass(frozen=True)
class Municipio:
    codigo_ibge: str
    nome: str
    uf: str


@lru_cache(maxsize=1)
def _indices() -> tuple[dict[tuple[str, str], list[Municipio]], dict[tuple[str, str], list[Municipio]]]:
    dados = json.loads(_ARQUIVO.read_text(encoding="utf-8"))
    exato: dict[tuple[str, str], list[Municipio]] = {}
    sem_espacos: dict[tuple[str, str], list[Municipio]] = {}
    for item in dados["municipios"]:
        municipio = Municipio(
            codigo_ibge=item["codigo_ibge"], nome=item["nome"], uf=item["uf"]
        )
        normalizado = normalizar_nome(municipio.nome)
        exato.setdefault((normalizado, municipio.uf), []).append(municipio)
        sem_espacos.setdefault((normalizado.replace(" ", ""), municipio.uf), []).append(
            municipio
        )
    return exato, sem_espacos


def municipio_por_codigo(codigo_ibge: str) -> Municipio | None:
    """Município do IBGE pelo código de 7 dígitos, ou None."""
    exato, _ = _indices()
    codigo = (codigo_ibge or "").strip()
    for candidatos in exato.values():
        for municipio in candidatos:
            if municipio.codigo_ibge == codigo:
                return municipio
    return None


def candidatos_por_nome(nome: str, uf: str | None = None) -> list[Municipio]:
    """Municípios do IBGE com este nome (com ou sem acento), opcionalmente na UF.

    Nome repetido em várias UFs devolve todos os candidatos: quem chama pede
    a UF em vez de escolher um município no escuro.
    """
    exato, sem_espacos = _indices()
    normalizado = normalizar_nome(nome)
    uf_norm = (uf or "").strip().upper() or None
    encontrados: dict[str, Municipio] = {}
    for indice, chave_nome in (
        (exato, normalizado),
        (sem_espacos, normalizado.replace(" ", "")),
    ):
        for (nome_indice, uf_indice), candidatos in indice.items():
            if nome_indice != chave_nome:
                continue
            if uf_norm and uf_indice != uf_norm:
                continue
            for municipio in candidatos:
                encontrados[municipio.codigo_ibge] = municipio
        if encontrados:
            break
    return sorted(encontrados.values(), key=lambda m: (m.uf, m.nome))


def resolver_municipio(nome: str, uf: str) -> Municipio | None:
    """Município do IBGE para o nome (com ou sem acento) na UF, ou None.

    Nome ambíguo dentro da UF devolve None: quem chama conta o descarte em
    vez de escolher um município no escuro.
    """
    exato, sem_espacos = _indices()
    uf = (uf or "").strip().upper()
    normalizado = normalizar_nome(nome)
    normalizado = _ALIASES_ANP.get((normalizado, uf), normalizado)
    candidatos = exato.get((normalizado, uf), [])
    if len(candidatos) == 1:
        return candidatos[0]
    if candidatos:
        return None
    candidatos = sem_espacos.get((normalizado.replace(" ", ""), uf), [])
    return candidatos[0] if len(candidatos) == 1 else None


_ARQUIVO_FRONTEIRAS = Path(__file__).with_name("fronteiras.json")


@lru_cache(maxsize=1)
def _fronteiras() -> dict[str, list[str]]:
    dados = json.loads(_ARQUIVO_FRONTEIRAS.read_text(encoding="utf-8"))
    return dados["vizinhos"]


def vizinhos_outra_uf(codigo_ibge: str) -> list[Municipio]:
    """Municípios limítrofes em outra UF, pela malha simplificada do IBGE.

    O arquivo `fronteiras.json` guarda só pares entre UFs diferentes,
    derivados de segmento de borda compartilhado na malha municipal do
    IBGE (fonte e método dentro do próprio arquivo). Município sem
    vizinho de outra UF devolve lista vazia.
    """
    vizinhos = []
    for codigo in _fronteiras().get((codigo_ibge or "").strip(), []):
        municipio = municipio_por_codigo(codigo)
        if municipio is not None:
            vizinhos.append(municipio)
    return sorted(vizinhos, key=lambda m: (m.uf, m.nome))
