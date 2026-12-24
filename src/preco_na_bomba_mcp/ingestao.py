"""Pipeline de ingestão semanal dos arquivos da ANP para a base tratada.

Descoberta dos arquivos oficiais na página da série histórica, download,
validação de schema (16 colunas) com descarte contado, normalização
(município para código IBGE, preço com vírgula decimal, CNPJ só dígitos,
produto para o vocabulário fechado), deduplicação por CNPJ + produto + data
da coleta e carga em SQLite com publicação atômica: a base nova só substitui
a vigente depois de validar; falha mantém a anterior intacta.

Os arquivos baixados e a base gerada não fazem parte do repositório: a
licença de redistribuição da base derivada ainda está por confirmar
(ver docs/validacao-fonte-anp.md). O pipeline roda onde o servidor roda.

Uso:
    preco-na-bomba-atualizar [--destino dados/precos.db]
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
import sys
import tempfile
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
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


def descobrir_arquivos(html: str, url_pagina: str = URL_FONTE_OFICIAL) -> list[ArquivoFonte]:
    """Localiza os CSVs das quatro últimas semanas nos links da página oficial.

    Não depende de nome fixo além do padrão publicado ("ultimas-4-semanas-*");
    se a ANP mudar o padrão, a descoberta falha alto em vez de baixar o
    arquivo errado.
    """
    hrefs = re.findall(r"""href\s*=\s*["']([^"']+)["']""", html, flags=re.IGNORECASE)
    encontrados: dict[str, ArquivoFonte] = {}
    for href in hrefs:
        url = urljoin(url_pagina, href)
        nome = Path(urlparse(url).path).name
        if not nome.lower().endswith(".csv"):
            continue
        if "ultimas-4-semanas" not in nome.lower() and "ultimas_4_semanas" not in nome.lower():
            continue
        encontrados[nome] = ArquivoFonte(nome=nome, url=url)
    if not encontrados:
        raise IngestaoError(
            "Nenhum arquivo 'ultimas-4-semanas-*.csv' encontrado na página "
            f"oficial ({url_pagina}). O layout pode ter mudado; nada foi publicado."
        )
    return [encontrados[nome] for nome in sorted(encontrados)]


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


@dataclass
class ResultadoLeitura:
    registros: dict[tuple[str, str, str], dict[str, Any]] = field(default_factory=dict)
    arquivos: list[RelatorioArquivo] = field(default_factory=list)
    linhas_lidas: int = 0
    duplicadas: int = 0
    descartes: Counter = field(default_factory=Counter)


def _normalizar_linha(linha: dict[str, str], descartes: Counter) -> dict[str, Any] | None:
    uf = (linha["Estado - Sigla"] or "").strip().upper()
    municipio_bruto = (linha["Municipio"] or "").strip()
    revenda = (linha["Revenda"] or "").strip()
    if uf not in UFS or not municipio_bruto or not revenda:
        descartes["linha_incompleta"] += 1
        return None

    produto = POR_NOME_ANP.get((linha["Produto"] or "").strip().upper())
    if produto is None:
        descartes["produto_desconhecido"] += 1
        return None

    cnpj = re.sub(r"\D", "", linha["CNPJ da Revenda"] or "")
    if not cnpj_valido(cnpj):
        descartes["cnpj_invalido"] += 1
        return None

    preco = _preco(linha["Valor de Venda"])
    if preco is None or preco <= 0:
        descartes["preco_invalido"] += 1
        return None
    minimo, maximo = FAIXA_PLAUSIVEL[produto]
    if not minimo <= preco <= maximo:
        descartes["preco_fora_da_faixa"] += 1
        return None

    coleta = _data_coleta(linha["Data da Coleta"])
    if coleta is None:
        descartes["data_invalida"] += 1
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


def ler_arquivo(nome: str, conteudo: bytes, resultado: ResultadoLeitura) -> None:
    """Valida o schema e normaliza as linhas de um CSV da ANP.

    Schema diferente do esperado aborta a ingestão inteira: publicar base
    de arquivo que mudou de layout é pior que manter a semana anterior.
    Linha inválida é descartada e contada por motivo.
    """
    texto = conteudo.decode("utf-8-sig")  # a fonte publica UTF-8 com BOM
    leitor = csv.DictReader(io.StringIO(texto), delimiter=";")
    if leitor.fieldnames != COLUNAS_ESPERADAS:
        raise IngestaoError(
            f"Schema inesperado em {nome}: {leitor.fieldnames!r}. "
            "Nada foi publicado; a base vigente foi mantida."
        )
    relatorio = RelatorioArquivo(
        nome=nome, url=None, sha256=hashlib.sha256(conteudo).hexdigest()
    )
    for linha in leitor:
        relatorio.linhas_lidas += 1
        resultado.linhas_lidas += 1
        registro = _normalizar_linha(linha, resultado.descartes)
        if registro is None:
            continue
        chave = (registro["cnpj"], registro["produto"], registro["data_coleta"])
        if chave in resultado.registros:
            # Sobreposição entre arquivo mensal e de quatro semanas, ou
            # repetição dentro do conjunto: a leitura mais recente vence.
            resultado.duplicadas += 1
        resultado.registros[chave] = registro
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


def _metadados(
    conexao: sqlite3.Connection, resultado: ResultadoLeitura, preservados: int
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
            }
            for arquivo in resultado.arquivos
        ],
        "linhas_lidas": resultado.linhas_lidas,
        "registros_aceitos": len(resultado.registros),
        "duplicadas": resultado.duplicadas,
        "descartes_por_motivo": dict(sorted(resultado.descartes.items())),
        "registros_preservados_da_base_anterior": preservados,
        "total_registros": total,
        "semana_mais_recente": semana_recente,
        "semanas_na_base": semanas,
        "municipios_na_base": municipios,
        "revendas_na_base": revendas,
    }


def publicar_base(
    resultado: ResultadoLeitura, destino: Path, *, preservar_anterior: bool = True
) -> dict[str, Any]:
    """Monta a base nova ao lado da vigente e troca o arquivo atomicamente."""
    if not resultado.registros:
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
        try:
            conexao.executescript(_SCHEMA)
            preservados = (
                _copiar_base_anterior(conexao, destino) if preservar_anterior else 0
            )
            conexao.executemany(
                f"INSERT OR REPLACE INTO precos ({', '.join(_COLUNAS)}) "
                f"VALUES ({', '.join('?' * len(_COLUNAS))})",
                [
                    tuple(registro[coluna] for coluna in _COLUNAS)
                    for registro in resultado.registros.values()
                ],
            )
            metadados = _metadados(conexao, resultado, preservados)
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
) -> dict[str, Any]:
    """Descobre (ou recebe) os arquivos, lê, valida e publica a base nova."""
    resultado = ResultadoLeitura()
    locais = list(arquivos_locais)
    if locais:
        fontes = [ArquivoFonte(nome=caminho.name, caminho=caminho) for caminho in locais]
    else:
        pagina = _baixar(url_pagina).decode("utf-8", errors="replace")
        fontes = descobrir_arquivos(pagina, url_pagina)
    for fonte in fontes:
        conteudo = (
            fonte.caminho.read_bytes() if fonte.caminho else _baixar(fonte.url or "")
        )
        antes = len(resultado.arquivos)
        ler_arquivo(fonte.nome, conteudo, resultado)
        resultado.arquivos[antes].url = fonte.url
    return publicar_base(resultado, destino, preservar_anterior=preservar_anterior)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="preco-na-bomba-atualizar",
        description=(
            "Baixa os arquivos semanais da ANP, valida, normaliza e publica "
            "a base tratada em SQLite (troca atômica; falha mantém a vigente)."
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
        "--recriar",
        action="store_true",
        help="não preserva o histórico acumulado da base anterior",
    )
    parser.add_argument(
        "--relatorio",
        type=Path,
        help="também grava o relatório da carga (JSON) neste caminho",
    )
    args = parser.parse_args(argv)
    try:
        metadados = executar_ingestao(
            destino=args.destino,
            arquivos_locais=args.arquivo,
            url_pagina=args.pagina,
            preservar_anterior=not args.recriar,
        )
    except IngestaoError as erro:
        print(f"Ingestão falhou, base vigente mantida: {erro}", file=sys.stderr)
        return 1
    relatorio = json.dumps(metadados, ensure_ascii=False, indent=2)
    if args.relatorio:
        args.relatorio.parent.mkdir(parents=True, exist_ok=True)
        args.relatorio.write_text(relatorio + "\n", encoding="utf-8")
    print(relatorio)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
