"""Pipeline de ingestão dos arquivos da ANP para a base tratada.

Descoberta dos arquivos oficiais na página da série histórica, download,
validação de schema (16 colunas) com descarte contado, normalização
(município para código IBGE, preço com vírgula decimal, CNPJ só dígitos,
produto para o vocabulário fechado), deduplicação por CNPJ + produto + data
da coleta e carga em SQLite com publicação atômica: a base nova só substitui
a vigente depois de validar; falha mantém a anterior intacta.

Além da janela semanal, o modo histórico baixa os arquivos mensais oficiais
(desde janeiro de 2023 na página atual) e, quando pedido, os arquivos
semestrais anteriores a 2023 (a página os lista desde 2004, em dois grupos:
combustíveis automotivos e GLP P13; parte deles vem em ZIP). As semanas
recentes ficam no
detalhe por revenda; os meses mais antigos viram agregados mensais por
produto e recorte (município, UF e Brasil), sem guardar a série longa linha
a linha. Agregados e detalhe preservados sobrevivem às cargas semanais.

Os arquivos baixados e a base gerada não fazem parte do repositório: a
licença de redistribuição da base derivada ainda está por confirmar
(ver docs/validacao-fonte-anp.md). O pipeline roda onde o servidor roda.

Uso:
    preco-na-bomba-atualizar [--destino dados/precos.db]
    preco-na-bomba-atualizar --historico-meses 24
    python -m preco_na_bomba_mcp.ingestao --arquivo ultimas-4-semanas-glp.csv
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import statistics
import sys
import tempfile
import unicodedata
import urllib.request
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urljoin, urlparse

from .config import ENV_BASE, URL_FONTE_OFICIAL
from .municipios import resolver_municipio
from .produtos import POR_NOME_ANP, PRODUTOS

COLUNAS_ESPERADAS = [
    "Regiao - Sigla",
    "Estado - Sigla",
    "Municipio",
    "Revenda",
    "CNPJ da Revenda",
    "Nome da Rua",
    "Numero Rua",
    "Complemento",
    "Bairro",
    "Cep",
    "Produto",
    "Data da Coleta",
    "Valor de Venda",
    "Valor de Compra",
    "Unidade de Medida",
    "Bandeira",
]

# Faixa de sanidade por produto (R$ na unidade da fonte). Larga de propósito:
# só barra erro de coleta/digitação, nunca preço regional legítimo. Extremos
# medidos no spike: gasolina até R$ 8,99, GLP de R$ 79,99 a R$ 161,00.
FAIXA_PLAUSIVEL: dict[str, tuple[float, float]] = {
    "gasolina_c": (2.0, 15.0),
    "gasolina_aditivada": (2.0, 15.0),
    "etanol": (1.5, 12.0),
    "diesel_s500": (2.0, 15.0),
    "diesel_s10": (2.0, 15.0),
    "gnv": (1.0, 15.0),
    "glp_p13": (40.0, 300.0),
}

# Antes de 2023 os preços nominais eram bem menores (a série semestral vai a
# 2004): o piso atual descartaria a história legítima como erro de coleta.
# Para coleta anterior a 2023 vale um piso largo por produto, ainda capaz de
# barrar zero, negativo e erro grosseiro de casa decimal; o teto é o mesmo.
FAIXA_PLAUSIVEL_ANTES_2023: dict[str, tuple[float, float]] = {
    "gasolina_c": (0.8, 15.0),
    "gasolina_aditivada": (0.8, 15.0),
    "etanol": (0.4, 12.0),
    "diesel_s500": (0.6, 15.0),
    "diesel_s10": (0.6, 15.0),
    "gnv": (0.3, 15.0),
    "glp_p13": (8.0, 300.0),
}

UFS = {
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS",
    "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC",
    "SP", "SE", "TO",
}

DESTINO_PADRAO = Path("dados/precos.db")
USER_AGENT = "preco-na-bomba-mcp (ingestao semanal; fonte: ANP LPC)"


class IngestaoError(RuntimeError):
    """Falha que impede publicar base nova; a vigente fica como está."""


# ---------------------------------------------------------------- descoberta


@dataclass(frozen=True)
class ArquivoFonte:
    nome: str
    url: str | None = None
    caminho: Path | None = None
    tipo: str = "semanal"
    periodo: str | None = None
    grupo: str | None = None


def _normalizar_texto(texto: str) -> str:
    sem_acento = "".join(
        caractere
        for caractere in unicodedata.normalize("NFKD", texto or "")
        if not unicodedata.combining(caractere)
    )
    return re.sub(r"\s+", " ", sem_acento).strip().lower()


class _ParserLinks(HTMLParser):
    """Links da página oficial com a seção (h2) e o grupo (h3) de cada um."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.secao = ""
        self.grupo = ""
        self.links: list[dict[str, str]] = []
        self._tag: str | None = None
        self._href = ""
        self._texto: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"h2", "h3", "a"}:
            self._tag = tag
            self._texto = []
            self._href = dict(attrs).get("href") or "" if tag == "a" else ""

    def handle_data(self, data: str) -> None:
        if self._tag:
            self._texto.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag != self._tag:
            return
        texto = re.sub(r"\s+", " ", "".join(self._texto)).strip()
        if tag == "h2":
            self.secao = texto
            self.grupo = ""
        elif tag == "h3":
            self.grupo = texto
        elif tag == "a" and self._href:
            self.links.append(
                {
                    "secao": self.secao,
                    "grupo": self.grupo,
                    "texto": texto,
                    "href": self._href,
                }
            )
        self._tag = None
        self._href = ""
        self._texto = []


def _links_pagina(html: str) -> list[dict[str, str]]:
    parser = _ParserLinks()
    parser.feed(html)
    return parser.links


def descobrir_arquivos(html: str, url_pagina: str = URL_FONTE_OFICIAL) -> list[ArquivoFonte]:
    """Localiza os CSVs das quatro últimas semanas nos links da página oficial.

    Não depende de nome fixo além do padrão publicado ("ultimas-4-semanas-*");
    se a ANP mudar o padrão, a descoberta falha alto em vez de baixar o
    arquivo errado.
    """
    encontrados: dict[str, ArquivoFonte] = {}
    for link in _links_pagina(html):
        url = urljoin(url_pagina, link["href"])
        nome = Path(urlparse(url).path).name
        if not nome.lower().endswith(".csv"):
            continue
        if "ultimas-4-semanas" not in nome.lower() and "ultimas_4_semanas" not in nome.lower():
            continue
        encontrados[nome] = ArquivoFonte(
            nome=nome, url=url, tipo="semanal", grupo=link["grupo"] or None
        )
    if not encontrados:
        raise IngestaoError(
            "Nenhum arquivo 'ultimas-4-semanas-*.csv' encontrado na página "
            f"oficial ({url_pagina}). O layout pode ter mudado; nada foi publicado."
        )
    return [encontrados[nome] for nome in sorted(encontrados)]


_MESES_PT = {
    "janeiro": 1,
    "fevereiro": 2,
    "marco": 3,
    "abril": 4,
    "maio": 5,
    "junho": 6,
    "julho": 7,
    "agosto": 8,
    "setembro": 9,
    "outubro": 10,
    "novembro": 11,
    "dezembro": 12,
}

# A página oficial agrupa mensalmente a partir de janeiro de 2023; antes
# disso há os arquivos semestrais (ver descobrir_arquivos_semestrais).
PRIMEIRO_MES_HISTORICO = "2023-01"


def _validar_ano_mes(valor: str | None, campo: str) -> str | None:
    if valor is None:
        return None
    texto = str(valor).strip()
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", texto):
        raise IngestaoError(f"{campo} inválido: {valor!r}. Use AAAA-MM, como 2025-01.")
    return texto


def descobrir_arquivos_historicos(
    html: str,
    url_pagina: str = URL_FONTE_OFICIAL,
    *,
    desde: str | None = None,
    ate: str | None = None,
    meses: int | None = None,
) -> list[ArquivoFonte]:
    """Localiza os CSVs mensais oficiais no intervalo pedido.

    A página agrupa os arquivos por mês e por família de produtos (diesel/GNV,
    gasolina/etanol e GLP). A descoberta usa o texto do link e os títulos da
    página, não um nome de arquivo fixo; mês selecionado sem os três grupos
    falha alto, em vez de publicar um histórico parcial em silêncio.
    """
    desde = _validar_ano_mes(desde, "historico_desde")
    ate = _validar_ano_mes(ate, "historico_ate")
    if meses is not None and not 1 <= int(meses) <= 120:
        raise IngestaoError("historico_meses fora da faixa: use de 1 a 120 meses.")
    if desde and ate and desde > ate:
        raise IngestaoError("historico_desde é posterior a historico_ate.")
    if desde and desde < PRIMEIRO_MES_HISTORICO:
        raise IngestaoError(
            "O histórico mensal começa em "
            f"{PRIMEIRO_MES_HISTORICO}; para meses anteriores use os "
            "arquivos semestrais (--historico-semestre-desde 2004-S1) ou "
            "peça o intervalo mensal a partir de 2023-01."
        )

    por_mes: dict[str, dict[str, ArquivoFonte]] = defaultdict(dict)
    for link in _links_pagina(html):
        if "mensalmente" not in _normalizar_texto(link["secao"]):
            continue
        casamento = re.fullmatch(
            r"([a-z]+) de (\d{4})", _normalizar_texto(link["texto"])
        )
        if not casamento or casamento.group(1) not in _MESES_PT:
            continue
        periodo = f"{casamento.group(2)}-{_MESES_PT[casamento.group(1)]:02d}"
        url = urljoin(url_pagina, link["href"])
        nome = Path(urlparse(url).path).name
        if not nome.lower().endswith(".csv"):
            continue
        grupo = link["grupo"].strip()
        if not grupo:
            continue
        por_mes[periodo][grupo] = ArquivoFonte(
            nome=nome,
            url=url,
            tipo="mensal",
            periodo=periodo,
            grupo=grupo,
        )
    if not por_mes:
        raise IngestaoError(
            "Nenhum arquivo mensal encontrado na página oficial "
            f"({url_pagina}). O layout pode ter mudado; nada foi publicado."
        )

    disponiveis = sorted(por_mes)
    if meses is not None:
        selecionados = disponiveis[-int(meses):]
    else:
        selecionados = [
            periodo
            for periodo in disponiveis
            if (desde is None or periodo >= desde) and (ate is None or periodo <= ate)
        ]
    if not selecionados:
        raise IngestaoError(
            "Nenhum mês do histórico pedido está na página oficial. "
            f"Meses disponíveis: {disponiveis[0]} a {disponiveis[-1]}."
        )
    grupos_esperados = set()
    for periodo in disponiveis:
        grupos_esperados.update(por_mes[periodo])
    arquivos: list[ArquivoFonte] = []
    for periodo in selecionados:
        faltantes = grupos_esperados - set(por_mes[periodo])
        if faltantes:
            raise IngestaoError(
                f"Histórico incompleto para {periodo}: faltam os grupos "
                f"{', '.join(sorted(faltantes))} na página oficial. "
                "Nada foi publicado."
            )
        arquivos.extend(por_mes[periodo][grupo] for grupo in sorted(por_mes[periodo]))
    return arquivos

# A página oficial lista os semestrais desde 2004, em dois grupos
# (combustíveis automotivos e GLP P13). Só os anteriores a 2023 entram por
# aqui: de 2023 em diante os mensais já cobrem, com os três grupos.
PRIMEIRO_SEMESTRE_HISTORICO = "2004-S1"
ULTIMO_SEMESTRE_HISTORICO = "2022-S2"


def _validar_semestre(valor: str | None, campo: str) -> str | None:
    if valor is None:
        return None
    texto = str(valor).strip().upper()
    if not re.fullmatch(r"\d{4}-S[12]", texto):
        raise IngestaoError(
            f"{campo} inválido: {valor!r}. Use AAAA-S1 ou AAAA-S2, como 2022-S2."
        )
    if texto > ULTIMO_SEMESTRE_HISTORICO:
        raise IngestaoError(
            "Arquivos semestrais só são ingeridos até "
            f"{ULTIMO_SEMESTRE_HISTORICO}; de 2023 em diante use os mensais "
            "(--historico-desde 2023-01)."
        )
    if texto < PRIMEIRO_SEMESTRE_HISTORICO:
        raise IngestaoError(
            "A página oficial lista arquivos semestrais desde "
            f"{PRIMEIRO_SEMESTRE_HISTORICO}; nada anterior é prometido."
        )
    return texto


def _semestre_de_mes(ano_mes: str) -> str:
    ano, mes = ano_mes.split("-")
    return f"{ano}-S{1 if int(mes) <= 6 else 2}"


def descobrir_arquivos_semestrais(
    html: str,
    url_pagina: str = URL_FONTE_OFICIAL,
    *,
    desde: str | None = None,
    ate: str | None = None,
    semestres: int | None = None,
) -> list[ArquivoFonte]:
    """Localiza os CSVs/ZIPs semestrais anteriores a 2023 na página oficial.

    A seção é "Dados semanais agrupados por semestre", com os grupos
    "Combustíveis automotivos" e "GLP P13" e links como "2º semestre de
    2022" (a página mistura º e °). Semestre selecionado sem os dois
    grupos falha alto, como no mensal. Sem intervalo, entram todos os
    semestrais anteriores a 2023 listados.
    """
    desde = _validar_semestre(desde, "historico_semestre_desde")
    ate = _validar_semestre(ate, "historico_semestre_ate")
    if semestres is not None and not 1 <= int(semestres) <= 80:
        raise IngestaoError("historico_semestres fora da faixa: use de 1 a 80.")
    if desde and ate and desde > ate:
        raise IngestaoError(
            "historico_semestre_desde é posterior a historico_semestre_ate."
        )
    por_semestre: dict[str, dict[str, ArquivoFonte]] = defaultdict(dict)
    for link in _links_pagina(html):
        if "semestre" not in _normalizar_texto(link["secao"]):
            continue
        casamento = re.fullmatch(
            r"([12])[ºo°]? semestre de (\d{4})",
            _normalizar_texto(link["texto"]),
        )
        if not casamento:
            continue
        periodo = f"{casamento.group(2)}-S{casamento.group(1)}"
        if periodo > ULTIMO_SEMESTRE_HISTORICO:
            continue
        url = urljoin(url_pagina, link["href"])
        nome = Path(urlparse(url).path).name
        if not nome.lower().endswith((".csv", ".zip")):
            continue
        grupo = link["grupo"].strip()
        if not grupo:
            continue
        por_semestre[periodo][grupo] = ArquivoFonte(
            nome=nome, url=url, tipo="semestral", periodo=periodo, grupo=grupo
        )
    if not por_semestre:
        raise IngestaoError(
            "Nenhum arquivo semestral anterior a 2023 encontrado na página "
            f"oficial ({url_pagina}). O layout pode ter mudado; nada foi "
            "publicado."
        )
    disponiveis = sorted(por_semestre)
    if semestres is not None:
        selecionados = disponiveis[-int(semestres):]
    else:
        selecionados = [
            periodo
            for periodo in disponiveis
            if (desde is None or periodo >= desde)
            and (ate is None or periodo <= ate)
        ]
    if not selecionados:
        raise IngestaoError(
            "Nenhum semestre do histórico pedido está na página oficial. "
            f"Semestres disponíveis: {disponiveis[0]} a {disponiveis[-1]}."
        )
    grupos_esperados: set[str] = set()
    for periodo in disponiveis:
        grupos_esperados.update(por_semestre[periodo])
    arquivos: list[ArquivoFonte] = []
    for periodo in selecionados:
        faltantes = grupos_esperados - set(por_semestre[periodo])
        if faltantes:
            raise IngestaoError(
                f"Histórico semestral incompleto para {periodo}: faltam os "
                f"grupos {', '.join(sorted(faltantes))} na página oficial. "
                "Nada foi publicado."
            )
        arquivos.extend(
            por_semestre[periodo][grupo] for grupo in sorted(por_semestre[periodo])
        )
    return arquivos


def _baixar(url: str, tentativas: int = 3) -> bytes:
    erro: Exception | None = None
    for _ in range(tentativas):
        try:
            pedido = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(pedido, timeout=120) as resposta:
                return resposta.read()
        except Exception as exc:  # rede instável não derruba a base vigente
            erro = exc
    raise IngestaoError(f"Falha ao baixar {url}: {erro}")


# ---------------------------------------------------------------- validação


def cnpj_valido(cnpj: str) -> bool:
    """Dígitos verificadores do CNPJ (14 dígitos, nem todos iguais)."""
    digitos = re.sub(r"\D", "", cnpj or "")
    if len(digitos) != 14 or len(set(digitos)) == 1:
        return False
    for tamanho in (12, 13):
        pesos = list(range(tamanho - 7, 1, -1)) + list(range(9, 1, -1))
        soma = sum(int(d) * p for d, p in zip(digitos[:tamanho], pesos))
        resto = soma % 11
        esperado = 0 if resto < 2 else 11 - resto
        if int(digitos[tamanho]) != esperado:
            return False
    return True


def _preco(texto: str) -> float | None:
    texto = (texto or "").strip().replace(".", "").replace(",", ".")
    try:
        return float(texto)
    except ValueError:
        return None


def _data_coleta(texto: str) -> date | None:
    try:
        return datetime.strptime((texto or "").strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def semana_de_referencia(dia: date) -> date:
    """Segunda-feira da semana da coleta: a semana de referência do preço."""
    return date.fromordinal(dia.toordinal() - dia.weekday())


@dataclass
class RelatorioArquivo:
    nome: str
    url: str | None
    sha256: str
    linhas_lidas: int = 0
    tipo: str = "semanal"
    periodo: str | None = None
    grupo: str | None = None


@dataclass
class ResultadoLeitura:
    registros: dict[tuple[str, str, str], dict[str, Any]] = field(default_factory=dict)
    arquivos: list[RelatorioArquivo] = field(default_factory=list)
    linhas_lidas: int = 0
    duplicadas: int = 0
    descartes: Counter = field(default_factory=Counter)
    # No modo histórico, os registros vão para um SQLite temporário em vez de
    # um dicionário em memória: anos de arquivos mensais não cabem numa lista
    # de dicionários, mas cabem numa tabela de passagem com a mesma chave.
    acumulador: Any | None = None
    origem_historico: str = "arquivo_mensal"
    historico_completo: bool = False

    def total_aceitos(self) -> int:
        total = len(self.registros)
        if self.acumulador is not None:
            total += self.acumulador.contagem()
        return total

    def total_duplicadas(self) -> int:
        total = self.duplicadas
        if self.acumulador is not None:
            total += self.acumulador.duplicadas()
        return total

    def fechar(self) -> None:
        if self.acumulador is not None:
            self.acumulador.fechar()
            self.acumulador = None


def _normalizar_linha(linha: dict[str, str], descartes: Counter) -> dict[str, Any] | None:
    uf = (linha["Estado - Sigla"] or "").strip().upper()
    municipio_bruto = (linha["Municipio"] or "").strip()
    revenda = (linha["Revenda"] or "").strip()
    if uf not in UFS or not municipio_bruto or not revenda:
        descartes["linha_incompleta"] += 1
        return None

    produto = POR_NOME_ANP.get(
        _normalizar_texto(linha["Produto"] or "").upper()
    )
    if produto is None:
        descartes["produto_desconhecido"] += 1
        return None

    cnpj = re.sub(r"\D", "", linha["CNPJ da Revenda"] or "")
    if not cnpj_valido(cnpj):
        descartes["cnpj_invalido"] += 1
        return None

    coleta = _data_coleta(linha["Data da Coleta"])
    if coleta is None:
        descartes["data_invalida"] += 1
        return None

    preco = _preco(linha["Valor de Venda"])
    if preco is None or preco <= 0:
        descartes["preco_invalido"] += 1
        return None
    faixa = (
        FAIXA_PLAUSIVEL_ANTES_2023 if coleta.year < 2023 else FAIXA_PLAUSIVEL
    )
    minimo, maximo = faixa[produto]
    if not minimo <= preco <= maximo:
        descartes["preco_fora_da_faixa"] += 1
        return None

    municipio = resolver_municipio(municipio_bruto, uf)
    if municipio is None:
        descartes["municipio_nao_resolvido"] += 1
        return None

    bandeira = re.sub(r"\s+", " ", linha["Bandeira"] or "").strip()
    return {
        "cnpj": cnpj,
        "produto": produto,
        "data_coleta": coleta.isoformat(),
        "semana": semana_de_referencia(coleta).isoformat(),
        "preco": preco,
        "unidade": PRODUTOS[produto][1],
        "revenda": revenda,
        "bandeira": bandeira,
        "bandeira_branca": 1 if bandeira.upper() == "BRANCA" else 0,
        "regiao": (linha["Regiao - Sigla"] or "").strip().upper(),
        "uf": uf,
        "codigo_ibge": municipio.codigo_ibge,
        "municipio": municipio.nome,
        "rua": (linha["Nome da Rua"] or "").strip(),
        "numero": (linha["Numero Rua"] or "").strip(),
        "complemento": (linha["Complemento"] or "").strip(),
        "bairro": (linha["Bairro"] or "").strip(),
        "cep": (linha["Cep"] or "").strip(),
    }


def _decodificar(conteudo: bytes) -> str:
    """UTF-8 com BOM nos arquivos atuais; arquivos antigos podem vir em
    codificação legada (cp1252/latin-1). Tenta UTF-8 e só então o legado,
    para acento antigo não virar erro de leitura nem texto quebrado."""
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252")


def _mapear_colunas(cabecalho: list[str] | None) -> dict[str, str] | None:
    """Casa o cabeçalho do arquivo com as 16 colunas esperadas.

    A comparação ignora acento, caixa e espaços das pontas — os metadados
    oficiais listam as mesmas 16 colunas para toda a série, mas a grafia
    antiga pode acentuar ("Município", "CEP"). Coluna a mais, a menos ou
    renomeada de verdade não casa e aborta a carga.
    """
    if not cabecalho or len(cabecalho) != len(COLUNAS_ESPERADAS):
        return None
    esperado = {
        _normalizar_texto(coluna): coluna for coluna in COLUNAS_ESPERADAS
    }
    mapa: dict[str, str] = {}
    for nome in cabecalho:
        alvo = esperado.get(_normalizar_texto(nome or ""))
        if alvo is None or alvo in mapa.values():
            return None
        mapa[nome] = alvo
    return mapa


def _ler_csv(
    nome: str, conteudo: bytes, resultado: ResultadoLeitura,
    relatorio: RelatorioArquivo,
) -> None:
    texto = _decodificar(conteudo)
    primeira = texto.splitlines()[0] if texto.splitlines() else ""
    delimitador = "\t" if "\t" in primeira and ";" not in primeira else ";"
    leitor = csv.DictReader(io.StringIO(texto), delimiter=delimitador)
    mapa = _mapear_colunas(leitor.fieldnames)
    if mapa is None:
        raise IngestaoError(
            f"Schema inesperado em {nome}: {leitor.fieldnames!r}. "
            "Nada foi publicado; a base vigente foi mantida."
        )
    for bruta in leitor:
        relatorio.linhas_lidas += 1
        resultado.linhas_lidas += 1
        linha = {mapa[chave]: (valor or "") for chave, valor in bruta.items()
                 if chave in mapa}
        registro = _normalizar_linha(linha, resultado.descartes)
        if registro is None:
            continue
        if resultado.acumulador is not None:
            # Sobreposição entre semestral, mensal e janela semanal, ou
            # repetição dentro do conjunto: a leitura mais recente vence,
            # pela chave primária da tabela de passagem.
            resultado.acumulador.adicionar(registro)
            continue
        chave = (registro["cnpj"], registro["produto"], registro["data_coleta"])
        if chave in resultado.registros:
            resultado.duplicadas += 1
        resultado.registros[chave] = registro


def ler_arquivo(nome: str, conteudo: bytes, resultado: ResultadoLeitura) -> None:
    """Valida o schema e normaliza as linhas de um arquivo da ANP.

    Aceita CSV direto e ZIP com CSV(s) dentro — parte dos arquivos
    semestrais antigos é publicada compactada. Schema diferente do
    esperado aborta a ingestão inteira: publicar base de arquivo que
    mudou de layout é pior que manter a anterior. Linha inválida é
    descartada e contada por motivo, com as mesmas regras em qualquer era.
    """
    relatorio = RelatorioArquivo(
        nome=nome, url=None, sha256=hashlib.sha256(conteudo).hexdigest()
    )
    if conteudo[:2] == b"PK" or nome.lower().endswith(".zip"):
        try:
            pacote = zipfile.ZipFile(io.BytesIO(conteudo))
        except zipfile.BadZipFile as erro:
            raise IngestaoError(
                f"Arquivo ZIP ilegível em {nome}: {erro}. Nada foi publicado."
            ) from erro
        membros = [
            item for item in pacote.infolist()
            if not item.is_dir() and item.filename.lower().endswith(".csv")
        ]
        if not membros:
            raise IngestaoError(
                f"Nenhum CSV dentro do ZIP {nome}. Nada foi publicado."
            )
        for membro in sorted(membros, key=lambda item: item.filename):
            _ler_csv(
                f"{nome}!{membro.filename}",
                pacote.read(membro),
                resultado,
                relatorio,
            )
    else:
        _ler_csv(nome, conteudo, resultado, relatorio)
    resultado.arquivos.append(relatorio)


# ---------------------------------------------------------------- base SQLite

_SCHEMA = """
CREATE TABLE precos (
    cnpj TEXT NOT NULL,
    produto TEXT NOT NULL,
    data_coleta TEXT NOT NULL,
    semana TEXT NOT NULL,
    preco REAL NOT NULL,
    unidade TEXT NOT NULL,
    revenda TEXT NOT NULL,
    bandeira TEXT NOT NULL,
    bandeira_branca INTEGER NOT NULL,
    regiao TEXT NOT NULL,
    uf TEXT NOT NULL,
    codigo_ibge TEXT NOT NULL,
    municipio TEXT NOT NULL,
    rua TEXT NOT NULL,
    numero TEXT NOT NULL,
    complemento TEXT NOT NULL,
    bairro TEXT NOT NULL,
    cep TEXT NOT NULL,
    PRIMARY KEY (cnpj, produto, data_coleta)
);
CREATE INDEX idx_precos_municipio ON precos (codigo_ibge, produto, semana);
CREATE INDEX idx_precos_produto_semana ON precos (produto, semana);
CREATE INDEX idx_precos_cnpj ON precos (cnpj, data_coleta);
CREATE TABLE agregados_mensais (
    produto TEXT NOT NULL,
    ano_mes TEXT NOT NULL,
    recorte_tipo TEXT NOT NULL,
    recorte_chave TEXT NOT NULL,
    municipio TEXT,
    uf TEXT,
    codigo_ibge TEXT,
    media REAL NOT NULL,
    mediana REAL NOT NULL,
    minimo REAL NOT NULL,
    maximo REAL NOT NULL,
    amostra_precos INTEGER NOT NULL,
    revendas INTEGER NOT NULL,
    semanas INTEGER NOT NULL,
    data_coleta_min TEXT NOT NULL,
    data_coleta_max TEXT NOT NULL,
    origem TEXT NOT NULL,
    completo INTEGER NOT NULL,
    PRIMARY KEY (produto, ano_mes, recorte_tipo, recorte_chave)
);
CREATE INDEX idx_agregados_produto_mes
    ON agregados_mensais (produto, ano_mes, recorte_tipo);
CREATE TABLE metadados (
    chave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
"""

_COLUNAS = [
    "cnpj", "produto", "data_coleta", "semana", "preco", "unidade", "revenda",
    "bandeira", "bandeira_branca", "regiao", "uf", "codigo_ibge", "municipio",
    "rua", "numero", "complemento", "bairro", "cep",
]

_COLUNAS_AGREGADO = [
    "produto", "ano_mes", "recorte_tipo", "recorte_chave", "municipio", "uf",
    "codigo_ibge", "media", "mediana", "minimo", "maximo", "amostra_precos",
    "revendas", "semanas", "data_coleta_min", "data_coleta_max", "origem",
    "completo",
]

# Detalhe por revenda retido por padrão: um ano de semanas. Antes disso, só
# o agregado mensal (decisão do desenho: série longa agregada por mês).
SEMANAS_DETALHE_PADRAO = 52



_SCHEMA_PASSAGEM = """
CREATE TABLE precos (
    cnpj TEXT NOT NULL,
    produto TEXT NOT NULL,
    data_coleta TEXT NOT NULL,
    semana TEXT NOT NULL,
    preco REAL NOT NULL,
    unidade TEXT NOT NULL,
    revenda TEXT NOT NULL,
    bandeira TEXT NOT NULL,
    bandeira_branca INTEGER NOT NULL,
    regiao TEXT NOT NULL,
    uf TEXT NOT NULL,
    codigo_ibge TEXT NOT NULL,
    municipio TEXT NOT NULL,
    rua TEXT NOT NULL,
    numero TEXT NOT NULL,
    complemento TEXT NOT NULL,
    bairro TEXT NOT NULL,
    cep TEXT NOT NULL,
    PRIMARY KEY (cnpj, produto, data_coleta)
);
"""


class AcumuladorHistorico:
    """Tabela de passagem do modo histórico, em SQLite temporário.

    Recebe os registros normalizados de todos os arquivos (mensais e
    semanais), deduplica pela chave CNPJ + produto + data da coleta e, na
    publicação, entrega o detalhe recente e os agregados dos meses antigos
    sem carregar anos de linhas na memória. O arquivo temporário é apagado
    ao fechar; nada dele entra no repositório.
    """

    def __init__(self) -> None:
        fd, caminho = tempfile.mkstemp(
            prefix="preco-na-bomba-historico-", suffix=".db"
        )
        os.close(fd)
        self.caminho = Path(caminho)
        self.conexao = sqlite3.connect(self.caminho)
        self.conexao.row_factory = sqlite3.Row
        self.conexao.executescript(_SCHEMA_PASSAGEM)
        self.tentativas = 0
        self._buffer: list[tuple[Any, ...]] = []

    def adicionar(self, registro: dict[str, Any]) -> None:
        self.tentativas += 1
        self._buffer.append(tuple(registro[coluna] for coluna in _COLUNAS))
        if len(self._buffer) >= 5000:
            self._descarregar()

    def adicionar_linhas(
        self, linhas: Iterable[tuple[Any, ...]], *, substituir: bool
    ) -> None:
        verbo = "INSERT OR REPLACE" if substituir else "INSERT OR IGNORE"
        self.conexao.executemany(
            f"{verbo} INTO precos ({', '.join(_COLUNAS)}) "
            f"VALUES ({', '.join('?' * len(_COLUNAS))})",
            list(linhas),
        )
        self.conexao.commit()

    def _descarregar(self) -> None:
        if not self._buffer:
            return
        self.conexao.executemany(
            f"INSERT OR REPLACE INTO precos ({', '.join(_COLUNAS)}) "
            f"VALUES ({', '.join('?' * len(_COLUNAS))})",
            self._buffer,
        )
        self.conexao.commit()
        self._buffer = []

    def contagem(self, *, desde: str | None = None, antes_de: str | None = None) -> int:
        self._descarregar()
        condicoes, parametros = [], []
        if desde:
            condicoes.append("semana >= ?")
            parametros.append(desde)
        if antes_de:
            condicoes.append("semana < ?")
            parametros.append(antes_de)
        where = f" WHERE {' AND '.join(condicoes)}" if condicoes else ""
        return self.conexao.execute(
            f"SELECT COUNT(*) FROM precos{where}", parametros
        ).fetchone()[0]

    def duplicadas(self) -> int:
        return max(0, self.tentativas - self.contagem())

    def semana_mais_recente(self) -> str | None:
        self._descarregar()
        linha = self.conexao.execute("SELECT MAX(semana) FROM precos").fetchone()
        return linha[0] if linha else None

    def linhas_detalhe(self, desde: str) -> list[tuple[Any, ...]]:
        self._descarregar()
        return self.conexao.execute(
            f"SELECT {', '.join(_COLUNAS)} FROM precos WHERE semana >= ?",
            (desde,),
        ).fetchall()

    def preparar_indices(self) -> None:
        self._descarregar()
        self.conexao.executescript(
            "CREATE INDEX IF NOT EXISTS idx_passagem_produto_semana "
            "ON precos (produto, semana);"
            "CREATE INDEX IF NOT EXISTS idx_passagem_cnpj "
            "ON precos (cnpj, produto, semana);"
        )
        self.conexao.commit()

    def fechar(self) -> None:
        try:
            self.conexao.close()
        finally:
            self.caminho.unlink(missing_ok=True)


def _agregados_da_tabela(
    conexao: sqlite3.Connection,
    *,
    condicao: str = "",
    parametros: Iterable[Any] = (),
    origem: str,
    completo: bool,
) -> list[dict[str, Any]]:
    """Agregados mensais de uma tabela de preços, por produto e recorte.

    Método: um preço por revenda e semana (o da coleta mais recente), como
    nas consultas semanais; o mês é o da semana de referência. Média e
    mediana simples sobre esses preços, sem peso por volume. O cálculo anda
    produto a produto e mês a mês para não carregar a série inteira.
    """
    parametros = list(parametros)
    where = f" WHERE {condicao}" if condicao else ""
    chaves = conexao.execute(
        "SELECT DISTINCT produto, substr(semana, 1, 7) AS ano_mes "
        f"FROM precos{where} ORDER BY produto, ano_mes",
        parametros,
    ).fetchall()
    agregados: list[dict[str, Any]] = []
    for produto, ano_mes in chaves:
        filtro = "produto = ? AND substr(semana, 1, 7) = ?"
        valores: list[Any] = [produto, ano_mes]
        if condicao:
            filtro = f"{filtro} AND ({condicao})"
            valores.extend(parametros)
        # Um preço por revenda/semana: a coleta mais recente da semana.
        linhas = conexao.execute(
            "SELECT * FROM ("
            "  SELECT *, ROW_NUMBER() OVER ("
            "    PARTITION BY cnpj, produto, semana"
            "    ORDER BY data_coleta DESC"
            "  ) AS ordem FROM precos"
            f"  WHERE {filtro}"
            ") WHERE ordem = 1",
            valores,
        ).fetchall()
        grupos: dict[tuple[str, str], dict[str, Any]] = {}

        def grupo(tipo: str, chave: str, linha: sqlite3.Row) -> dict[str, Any]:
            atual = grupos.get((tipo, chave))
            if atual is None:
                atual = {
                    "produto": produto,
                    "ano_mes": ano_mes,
                    "recorte_tipo": tipo,
                    "recorte_chave": chave,
                    "municipio": linha["municipio"] if tipo == "municipio" else None,
                    "uf": linha["uf"] if tipo in {"municipio", "uf"} else None,
                    "codigo_ibge": (
                        linha["codigo_ibge"] if tipo == "municipio" else None
                    ),
                    "precos": [],
                    "revendas": set(),
                    "semanas": set(),
                    "data_coleta_min": linha["data_coleta"],
                    "data_coleta_max": linha["data_coleta"],
                    "origem": origem,
                    "completo": 1 if completo else 0,
                }
                grupos[(tipo, chave)] = atual
            return atual

        for linha in linhas:
            for tipo, chave in (
                ("municipio", linha["codigo_ibge"]),
                ("uf", linha["uf"]),
                ("brasil", "BR"),
            ):
                atual = grupo(tipo, chave, linha)
                atual["precos"].append(linha["preco"])
                atual["revendas"].add(linha["cnpj"])
                atual["semanas"].add(linha["semana"])
                atual["data_coleta_min"] = min(
                    atual["data_coleta_min"], linha["data_coleta"]
                )
                atual["data_coleta_max"] = max(
                    atual["data_coleta_max"], linha["data_coleta"]
                )
        for atual in grupos.values():
            precos = atual.pop("precos")
            atual["media"] = round(statistics.fmean(precos), 3)
            atual["mediana"] = round(statistics.median(precos), 3)
            atual["minimo"] = round(min(precos), 3)
            atual["maximo"] = round(max(precos), 3)
            atual["amostra_precos"] = len(precos)
            atual["revendas"] = len(atual["revendas"])
            atual["semanas"] = len(atual["semanas"])
            agregados.append(atual)
    return agregados



def _agregados_meses_antigos(
    conexao: sqlite3.Connection,
    *,
    antes_de: str,
    origem: str,
    completo: bool,
) -> list[dict[str, Any]]:
    """Agregados dos meses que têm semana antes do corte, mês inteiro.

    O corte de retenção pode cair no meio de um mês: agregar só as semanas
    anteriores ao corte marcaria um mês parcial como completo e perderia as
    semanas retidas no detalhe. Por isso o agregado cobre todas as semanas
    guardadas daqueles meses, deduplicadas na tabela de origem.
    """
    return _agregados_da_tabela(
        conexao,
        condicao=(
            "substr(semana, 1, 7) IN ("
            "SELECT DISTINCT substr(semana, 1, 7) FROM precos WHERE semana < ?"
            ")"
        ),
        parametros=[antes_de],
        origem=origem,
        completo=completo,
    )

def _mesclar_agregados(
    conexao: sqlite3.Connection, agregados: Iterable[dict[str, Any]]
) -> int:
    """Grava agregados sem rebaixar um mês completo já guardado.

    Um agregado parcial (calculado do detalhe retido) nunca substitui um
    completo (vindo do arquivo mensal oficial), nem um parcial com amostra
    maior. Um completo novo sempre substitui: é a leitura mais recente da
    fonte para aquele mês.
    """
    existentes = {
        (linha[0], linha[1], linha[2], linha[3]): (linha[4], linha[5])
        for linha in conexao.execute(
            "SELECT produto, ano_mes, recorte_tipo, recorte_chave, completo, "
            "amostra_precos FROM agregados_mensais"
        )
    }
    gravados = 0
    for agregado in agregados:
        chave = (
            agregado["produto"],
            agregado["ano_mes"],
            agregado["recorte_tipo"],
            agregado["recorte_chave"],
        )
        anterior = existentes.get(chave)
        if anterior is not None and not agregado["completo"]:
            completo_anterior, amostra_anterior = anterior
            if completo_anterior or amostra_anterior > agregado["amostra_precos"]:
                continue
        conexao.execute(
            f"INSERT OR REPLACE INTO agregados_mensais "
            f"({', '.join(_COLUNAS_AGREGADO)}) "
            f"VALUES ({', '.join('?' * len(_COLUNAS_AGREGADO))})",
            tuple(agregado[coluna] for coluna in _COLUNAS_AGREGADO),
        )
        existentes[chave] = (agregado["completo"], agregado["amostra_precos"])
        gravados += 1
    return gravados

def _copiar_base_anterior(conexao: sqlite3.Connection, destino: Path) -> int:
    """Preserva o histórico já acumulado: a janela de 4 semanas não apaga o passado."""
    if not destino.exists():
        return 0
    anterior = sqlite3.connect(f"file:{destino}?mode=ro", uri=True)
    try:
        linhas = anterior.execute(
            f"SELECT {', '.join(_COLUNAS)} FROM precos"
        ).fetchall()
    except sqlite3.Error:
        return 0  # base anterior ilegível: a nova entra só com a janela atual
    finally:
        anterior.close()
    conexao.executemany(
        f"INSERT OR REPLACE INTO precos ({', '.join(_COLUNAS)}) "
        f"VALUES ({', '.join('?' * len(_COLUNAS))})",
        linhas,
    )
    return len(linhas)



def _copiar_agregados_anteriores(
    conexao: sqlite3.Connection, destino: Path
) -> int:
    """Preserva os agregados mensais já guardados entre cargas."""
    if not destino.exists():
        return 0
    anterior = sqlite3.connect(f"file:{destino}?mode=ro", uri=True)
    try:
        tabelas = {
            linha[0]
            for linha in anterior.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        if "agregados_mensais" not in tabelas:
            return 0  # base de versão anterior ao histórico agregado
        linhas = anterior.execute(
            f"SELECT {', '.join(_COLUNAS_AGREGADO)} FROM agregados_mensais"
        ).fetchall()
    except sqlite3.Error:
        return 0
    finally:
        anterior.close()
    conexao.executemany(
        f"INSERT OR REPLACE INTO agregados_mensais "
        f"({', '.join(_COLUNAS_AGREGADO)}) "
        f"VALUES ({', '.join('?' * len(_COLUNAS_AGREGADO))})",
        linhas,
    )
    return len(linhas)

def _metadados(
    conexao: sqlite3.Connection,
    resultado: ResultadoLeitura,
    preservados: int,
    *,
    semanas_detalhe: int,
    detalhe_desde: str | None,
) -> dict[str, Any]:
    total, semana_recente, municipios, revendas = conexao.execute(
        "SELECT COUNT(*), MAX(semana), COUNT(DISTINCT codigo_ibge), "
        "COUNT(DISTINCT cnpj) FROM precos"
    ).fetchone()
    semanas = [
        linha[0]
        for linha in conexao.execute(
            "SELECT DISTINCT semana FROM precos ORDER BY semana"
        )
    ]
    agregados, mes_minimo, mes_maximo, meses = conexao.execute(
        "SELECT COUNT(*), MIN(ano_mes), MAX(ano_mes), "
        "COUNT(DISTINCT ano_mes) FROM agregados_mensais"
    ).fetchone()
    return {
        "fonte_oficial": "ANP — Levantamento de Preços de Combustíveis (LPC)",
        "url_fonte": URL_FONTE_OFICIAL,
        "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "arquivos": [
            {
                "nome": arquivo.nome,
                "url": arquivo.url,
                "sha256": arquivo.sha256,
                "linhas_lidas": arquivo.linhas_lidas,
                "tipo": arquivo.tipo,
                "periodo": arquivo.periodo,
                "grupo": arquivo.grupo,
            }
            for arquivo in resultado.arquivos
        ],
        "linhas_lidas": resultado.linhas_lidas,
        "registros_aceitos": resultado.total_aceitos(),
        "duplicadas": resultado.total_duplicadas(),
        "descartes_por_motivo": dict(sorted(resultado.descartes.items())),
        "registros_preservados_da_base_anterior": preservados,
        "total_registros": total,
        "semana_mais_recente": semana_recente,
        "semanas_na_base": semanas,
        "municipios_na_base": municipios,
        "revendas_na_base": revendas,
        "retencao_detalhe_semanas": semanas_detalhe,
        "detalhe_desde": detalhe_desde,
        "detalhe_ate": semana_recente,
        "total_agregados_mensais": agregados,
        "meses_agregados": meses,
        "periodo_agregado": (
            {"desde": mes_minimo, "ate": mes_maximo} if meses else None
        ),
        "cobertura_historico": {
            "arquivos_por_tipo": dict(sorted(Counter(
                arquivo.tipo for arquivo in resultado.arquivos
            ).items())),
            "periodos_semestrais_lidos": sorted({
                arquivo.periodo for arquivo in resultado.arquivos
                if arquivo.tipo == "semestral" and arquivo.periodo
            }),
            "periodos_mensais_lidos": sorted({
                arquivo.periodo for arquivo in resultado.arquivos
                if arquivo.tipo == "mensal" and arquivo.periodo
            }),
            "meses_agregados_desde": mes_minimo,
            "meses_agregados_ate": mes_maximo,
            "origem_historico": resultado.origem_historico,
            "historico_completo": resultado.historico_completo,
        },
    }

def publicar_base(
    resultado: ResultadoLeitura,
    destino: Path,
    *,
    preservar_anterior: bool = True,
    semanas_detalhe: int = SEMANAS_DETALHE_PADRAO,
) -> dict[str, Any]:
    """Monta a base nova ao lado da vigente e troca o arquivo atomicamente.

    Retenção: o detalhe por revenda guarda as `semanas_detalhe` semanas mais
    recentes da base combinada (anterior + leitura nova); o que fica antes
    do corte vira agregado mensal, sem apagar agregado completo já guardado.
    Os meses do detalhe também ganham agregado, para a série mensal ser
    uniforme do mês mais antigo ao mais recente.
    """
    if semanas_detalhe < 1:
        raise IngestaoError("semanas_detalhe fora da faixa: use pelo menos 1.")
    if not resultado.total_aceitos():
        resultado.fechar()
        raise IngestaoError(
            "Nenhum registro válido nos arquivos lidos; nada foi publicado."
        )
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = Path(
        tempfile.mkstemp(
            prefix=destino.name + ".", suffix=".tmp", dir=destino.parent
        )[1]
    )
    try:
        conexao = sqlite3.connect(temporario)
        conexao.row_factory = sqlite3.Row
        try:
            conexao.executescript(_SCHEMA)
            preservados = 0
            if preservar_anterior:
                preservados = _copiar_base_anterior(conexao, destino)
                _copiar_agregados_anteriores(conexao, destino)
            conexao.executemany(
                f"INSERT OR REPLACE INTO precos ({', '.join(_COLUNAS)}) "
                f"VALUES ({', '.join('?' * len(_COLUNAS))})",
                [
                    tuple(registro[coluna] for coluna in _COLUNAS)
                    for registro in resultado.registros.values()
                ],
            )
            # Corte de retenção a partir da semana mais recente combinada.
            candidatas = [
                linha[0]
                for linha in conexao.execute("SELECT MAX(semana) FROM precos")
                if linha[0]
            ]
            if resultado.acumulador is not None:
                recente_acumulador = resultado.acumulador.semana_mais_recente()
                if recente_acumulador:
                    candidatas.append(recente_acumulador)
            semana_recente = max(candidatas) if candidatas else None
            detalhe_desde = (
                (
                    date.fromisoformat(semana_recente)
                    - timedelta(weeks=semanas_detalhe - 1)
                ).isoformat()
                if semana_recente
                else None
            )
            if resultado.acumulador is not None and detalhe_desde:
                # Detalhe recente do histórico entra linha a linha; o antigo
                # só como agregado. O detalhe anterior antigo entra na
                # passagem sem substituir a leitura nova, para o agregado
                # cobrir a união deduplicada dos dois.
                conexao.executemany(
                    f"INSERT OR REPLACE INTO precos ({', '.join(_COLUNAS)}) "
                    f"VALUES ({', '.join('?' * len(_COLUNAS))})",
                    resultado.acumulador.linhas_detalhe(detalhe_desde),
                )
                if preservar_anterior:
                    antigos = conexao.execute(
                        f"SELECT {', '.join(_COLUNAS)} FROM precos "
                        "WHERE semana < ?",
                        (detalhe_desde,),
                    ).fetchall()
                    resultado.acumulador.adicionar_linhas(
                        [tuple(linha) for linha in antigos], substituir=False
                    )
                resultado.acumulador.preparar_indices()
                agregados_historico = _agregados_meses_antigos(
                    resultado.acumulador.conexao,
                    antes_de=detalhe_desde,
                    origem=resultado.origem_historico,
                    completo=resultado.historico_completo,
                )
                if resultado.origem_historico in {
                    "arquivo_mensal",
                    "arquivo_semestral",
                    "arquivo_mensal_e_semestral",
                }:
                    # Origem declarada por era: mês anterior a 2023 veio do
                    # arquivo semestral; de 2023 em diante, do mensal.
                    for agregado in agregados_historico:
                        agregado["origem"] = (
                            "arquivo_semestral"
                            if agregado["ano_mes"] < PRIMEIRO_MES_HISTORICO
                            else "arquivo_mensal"
                        )
                _mesclar_agregados(conexao, agregados_historico)
            if detalhe_desde:
                # Agrega e poda o detalhe anterior ao corte; depois agrega os
                # meses retidos. Agregado completo já guardado não é rebaixado
                # por esses parciais (ver _mesclar_agregados).
                _mesclar_agregados(
                    conexao,
                    _agregados_meses_antigos(
                        conexao,
                        antes_de=detalhe_desde,
                        origem="detalhe_semanal",
                        completo=False,
                    ),
                )
                conexao.execute(
                    "DELETE FROM precos WHERE semana < ?", (detalhe_desde,)
                )
                _mesclar_agregados(
                    conexao,
                    _agregados_da_tabela(
                        conexao, origem="detalhe_semanal", completo=False
                    ),
                )
            metadados = _metadados(
                conexao,
                resultado,
                preservados,
                semanas_detalhe=semanas_detalhe,
                detalhe_desde=detalhe_desde,
            )
            conexao.executemany(
                "INSERT INTO metadados (chave, valor) VALUES (?, ?)",
                [
                    (chave, json.dumps(valor, ensure_ascii=False))
                    for chave, valor in metadados.items()
                ],
            )
            conexao.commit()
            integridade = conexao.execute("PRAGMA integrity_check").fetchone()[0]
            if integridade != "ok":
                raise IngestaoError(f"Base nova reprovada no integrity_check: {integridade}")
        finally:
            conexao.close()
        with open(temporario, "rb") as arquivo:
            os.fsync(arquivo.fileno())
        os.replace(temporario, destino)  # troca atômica no mesmo diretório
    except BaseException:
        temporario.unlink(missing_ok=True)
        raise
    finally:
        resultado.fechar()
    return metadados

def ler_metadados(destino: Path) -> dict[str, Any]:
    """Metadados da carga vigente (semana, contagens, descartes)."""
    conexao = sqlite3.connect(f"file:{destino}?mode=ro", uri=True)
    try:
        return {
            chave: json.loads(valor)
            for chave, valor in conexao.execute("SELECT chave, valor FROM metadados")
        }
    finally:
        conexao.close()


# ---------------------------------------------------------------- comando


def executar_ingestao(
    *,
    destino: Path = DESTINO_PADRAO,
    arquivos_locais: Iterable[Path] = (),
    url_pagina: str = URL_FONTE_OFICIAL,
    preservar_anterior: bool = True,
    historico: bool = False,
    historico_desde: str | None = None,
    historico_ate: str | None = None,
    historico_meses: int | None = None,
    historico_semestres: int | None = None,
    historico_semestre_desde: str | None = None,
    historico_semestre_ate: str | None = None,
    semanas_detalhe: int = SEMANAS_DETALHE_PADRAO,
) -> dict[str, Any]:
    """Descobre (ou recebe) os arquivos, lê, valida e publica a base nova.

    Sem histórico, baixa só as quatro últimas semanas e preserva o que a
    base já guarda. Com histórico (`historico_meses` ou intervalo
    `historico_desde`/`historico_ate`), baixa também os arquivos mensais
    oficiais e agrega os meses antigos. Com arquivos locais e
    `historico=True`, os CSVs dados são tratados do mesmo jeito.
    """
    pede_semestral = (
        historico_semestres is not None
        or historico_semestre_desde is not None
        or historico_semestre_ate is not None
    )
    # Intervalo mensal que começa antes de 2023 puxa os semestrais do
    # trecho anterior e os mensais de 2023 em diante, numa carga só.
    desde_antigo = (
        historico_desde is not None
        and _validar_ano_mes(historico_desde, "historico_desde")
        < PRIMEIRO_MES_HISTORICO
    )
    pede_historico = (
        historico
        or historico_desde is not None
        or historico_ate is not None
        or historico_meses is not None
        or pede_semestral
    )
    if historico_meses is not None and (
        historico_desde is not None or historico_ate is not None
    ):
        raise IngestaoError(
            "Use historico_meses ou o intervalo historico_desde/historico_ate, "
            "não os dois."
        )
    resultado = ResultadoLeitura()
    if pede_historico:
        resultado.acumulador = AcumuladorHistorico()
    try:
        locais = list(arquivos_locais)
        if locais:
            fontes = [
                ArquivoFonte(
                    nome=caminho.name,
                    caminho=caminho,
                    tipo="mensal" if pede_historico else "local",
                )
                for caminho in locais
            ]
            resultado.origem_historico = "arquivo_local"
            resultado.historico_completo = False
        else:
            pagina = _baixar(url_pagina).decode("utf-8", errors="replace")
            fontes = descobrir_arquivos(pagina, url_pagina)
            if pede_historico:
                historicos: list[ArquivoFonte] = []
                if pede_semestral or desde_antigo:
                    if pede_semestral:
                        sem_desde, sem_ate = (
                            historico_semestre_desde,
                            historico_semestre_ate,
                        )
                        sem_qtd = historico_semestres
                    else:
                        sem_desde = _semestre_de_mes(historico_desde or "")
                        sem_ate = (
                            _semestre_de_mes(historico_ate)
                            if historico_ate
                            and historico_ate < PRIMEIRO_MES_HISTORICO
                            else ULTIMO_SEMESTRE_HISTORICO
                        )
                        sem_qtd = None
                    historicos += descobrir_arquivos_semestrais(
                        pagina,
                        url_pagina,
                        desde=sem_desde,
                        ate=sem_ate,
                        semestres=sem_qtd,
                    )
                pede_mensal = (
                    historico_meses is not None
                    or historico_desde is not None
                    or historico_ate is not None
                ) and not (
                    historico_ate is not None
                    and historico_ate < PRIMEIRO_MES_HISTORICO
                )
                if pede_mensal:
                    historicos += descobrir_arquivos_historicos(
                        pagina,
                        url_pagina,
                        desde=(
                            max(historico_desde, PRIMEIRO_MES_HISTORICO)
                            if historico_desde
                            else None
                        ),
                        ate=historico_ate,
                        meses=historico_meses,
                    )
                fontes = historicos + fontes
                tipos = {fonte.tipo for fonte in historicos}
                resultado.origem_historico = (
                    "arquivo_mensal_e_semestral"
                    if tipos == {"mensal", "semestral"}
                    else "arquivo_semestral"
                    if tipos == {"semestral"}
                    else "arquivo_mensal"
                )
                resultado.historico_completo = True
        for fonte in fontes:
            conteudo = (
                fonte.caminho.read_bytes() if fonte.caminho else _baixar(fonte.url or "")
            )
            antes = len(resultado.arquivos)
            ler_arquivo(fonte.nome, conteudo, resultado)
            relatorio = resultado.arquivos[antes]
            relatorio.url = fonte.url
            relatorio.tipo = fonte.tipo
            relatorio.periodo = fonte.periodo
            relatorio.grupo = fonte.grupo
        return publicar_base(
            resultado,
            destino,
            preservar_anterior=preservar_anterior,
            semanas_detalhe=semanas_detalhe,
        )
    except BaseException:
        resultado.fechar()
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="preco-na-bomba-atualizar",
        description=(
            "Baixa os arquivos da ANP, valida, normaliza e publica a base "
            "tratada em SQLite (troca atômica; falha mantém a vigente). "
            "Sem opções de histórico, baixa as quatro últimas semanas; com "
            "--historico-meses, baixa também os arquivos mensais oficiais e "
            "agrega os meses antigos."
        ),
    )
    parser.add_argument(
        "--destino",
        type=Path,
        default=Path(os.environ.get(ENV_BASE) or DESTINO_PADRAO),
        help=f"arquivo SQLite da base (padrão: ${ENV_BASE} ou {DESTINO_PADRAO})",
    )
    parser.add_argument(
        "--arquivo",
        type=Path,
        action="append",
        default=[],
        help="CSV local da ANP (repetível); sem ele, descobre na página oficial",
    )
    parser.add_argument(
        "--pagina",
        default=URL_FONTE_OFICIAL,
        help="página oficial onde descobrir os arquivos",
    )
    parser.add_argument(
        "--historico-meses",
        type=int,
        help="baixa os N meses mensais oficiais mais recentes (1 a 120)",
    )
    parser.add_argument(
        "--historico-desde",
        help=(
            "primeiro mês do histórico oficial, AAAA-MM; antes de 2023-01, "
            "os semestrais cobrem o trecho anterior e os mensais o restante"
        ),
    )
    parser.add_argument(
        "--historico-ate",
        help="último mês do histórico mensal oficial, AAAA-MM",
    )
    parser.add_argument(
        "--historico-semestres",
        type=int,
        help=(
            "baixa os N semestres oficiais mais recentes anteriores a 2023 "
            "(1 a 80; a página lista desde 2004-S1)"
        ),
    )
    parser.add_argument(
        "--historico-semestre-desde",
        help="primeiro semestre anterior a 2023, AAAA-S1/S2 (desde 2004-S1)",
    )
    parser.add_argument(
        "--historico-semestre-ate",
        help="último semestre anterior a 2023, AAAA-S1/S2 (até 2022-S2)",
    )
    parser.add_argument(
        "--historico-local",
        action="store_true",
        help="trata os --arquivo dados como histórico (agrega os meses antigos)",
    )
    parser.add_argument(
        "--semanas-detalhe",
        type=int,
        default=SEMANAS_DETALHE_PADRAO,
        help=(
            "semanas recentes guardadas no detalhe por revenda; antes disso, "
            f"só agregado mensal (padrão: {SEMANAS_DETALHE_PADRAO})"
        ),
    )
    parser.add_argument(
        "--recriar",
        action="store_true",
        help="não preserva o histórico acumulado da base anterior",
    )
    parser.add_argument(
        "--relatorio",
        type=Path,
        help="também grava o relatório da carga (JSON) neste caminho",
    )
    parser.add_argument(
        "--conferir-vigias",
        action="store_true",
        help=(
            "depois de publicar a base, confere as vigias locais de preço "
            "e imprime a conferência em JSON (sem a opção, nada é "
            "conferido; não há notificação em segundo plano)"
        ),
    )
    args = parser.parse_args(argv)
    try:
        metadados = executar_ingestao(
            destino=args.destino,
            arquivos_locais=args.arquivo,
            url_pagina=args.pagina,
            preservar_anterior=not args.recriar,
            historico=args.historico_local,
            historico_desde=args.historico_desde,
            historico_ate=args.historico_ate,
            historico_meses=args.historico_meses,
            historico_semestres=args.historico_semestres,
            historico_semestre_desde=args.historico_semestre_desde,
            historico_semestre_ate=args.historico_semestre_ate,
            semanas_detalhe=args.semanas_detalhe,
        )
    except IngestaoError as erro:
        print(f"Ingestão falhou, base vigente mantida: {erro}", file=sys.stderr)
        return 1
    relatorio = json.dumps(metadados, ensure_ascii=False, indent=2)
    if args.relatorio:
        args.relatorio.parent.mkdir(parents=True, exist_ok=True)
        args.relatorio.write_text(relatorio + "\n", encoding="utf-8")
    print(relatorio)
    if args.conferir_vigias:
        # Import tardio: vigias lê a base por consultas, que importa
        # constantes daqui; no topo, seria ciclo.
        from . import vigias

        conferencia = vigias.conferir_vigias(caminho_base=args.destino)
        print(json.dumps(
            {"conferencia_vigias": conferencia},
            ensure_ascii=False, indent=2,
        ))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
