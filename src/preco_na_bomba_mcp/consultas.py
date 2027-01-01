"""Consultas de preço sobre a base SQLite gerada pelo pipeline de ingestão.

As ferramentas do MVP, do histórico, das comparações e das combinadas vivem aqui como funções puras
sobre o caminho da base; `server.py` só as expõe como ferramentas MCP.
Convenções do projeto irmão: bloco `fonte` em toda resposta, honestidade
sobre amostra e data de coleta, `cruzamento_sugerido` por CNPJ citando o
mcp-portal-transparencia, e erro em português claro — cidade fora da
amostra recebe explicação, não erro seco. Sem base, nenhuma consulta inventa
preço: a resposta diz o que falta e como gerar a base.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
import statistics
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .fonte import cruzamento_sugerido, montar_fonte
from .ingestao import (
    DESTINO_PADRAO,
    FAIXA_PLAUSIVEL,
    UFS,
    cnpj_valido,
    semana_de_referencia,
)
from .municipios import (
    Municipio,
    candidatos_por_nome,
    municipio_por_codigo,
    normalizar_nome,
    vizinhos_outra_uf,
)
from .produtos import PRODUTOS

METODO = (
    "Média e mediana simples sobre os preços coletados na semana de referência "
    "(um preço por revenda, o da coleta mais recente da semana), sem peso por "
    "volume vendido."
)

# Apelidos aceitos além do nome interno e do nome da ANP.
_APELIDOS = {
    "gasolina": "gasolina_c",
    "gasolina_comum": "gasolina_c",
    "gasolina_aditivada": "gasolina_aditivada",
    "aditivada": "gasolina_aditivada",
    "etanol": "etanol",
    "alcool": "etanol",
    "diesel": "diesel_s500",
    "diesel_s500": "diesel_s500",
    "diesel_comum": "diesel_s500",
    "diesel_s10": "diesel_s10",
    "gnv": "gnv",
    "gas_natural": "gnv",
    "glp": "glp_p13",
    "glp_p13": "glp_p13",
    "botijao": "glp_p13",
    "gas_de_cozinha": "glp_p13",
}

LIMITE_MAXIMO = 50
AMOSTRA_PEQUENA = 5


class _ErroConsulta(Exception):
    """Erro de consulta que vira resposta {"erro": ...} com o bloco fonte."""

    def __init__(self, mensagem: str, **extras: Any) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.extras = extras


# ---------------------------------------------------------------- base


def _resolver_caminho(caminho_base: Path | None) -> Path:
    if caminho_base is not None:
        caminho = Path(caminho_base)
        if caminho.is_file():
            return caminho
        raise _ErroConsulta(
            f"A base de preços configurada não existe: {caminho}.",
            instrucao=_instrucao_atualizar(),
        )
    if DESTINO_PADRAO.is_file():
        return DESTINO_PADRAO
    raise _ErroConsulta(
        "A base de preços ainda não foi gerada neste servidor, então não há "
        "preço para consultar.",
        instrucao=_instrucao_atualizar(),
    )


def _instrucao_atualizar() -> str:
    return (
        "Rode `preco-na-bomba-atualizar` para baixar os arquivos semanais da "
        f"ANP e gerar a base em {DESTINO_PADRAO}, ou aponte a variável de "
        "ambiente PRECO_NA_BOMBA_BASE para uma base já gerada."
    )


class _Base:
    """Conexão somente leitura com a base tratada e seus metadados de carga."""

    def __init__(self, caminho_base: Path | None) -> None:
        self.caminho = _resolver_caminho(caminho_base)
        try:
            self.conexao = sqlite3.connect(f"file:{self.caminho}?mode=ro", uri=True)
            self.conexao.row_factory = sqlite3.Row
            total = self.conexao.execute("SELECT COUNT(*) FROM precos").fetchone()[0]
        except sqlite3.Error as exc:
            raise _ErroConsulta(
                f"A base de preços em {self.caminho} não pôde ser lida ({exc}).",
                instrucao=_instrucao_atualizar(),
            ) from exc
        if not total:
            self.conexao.close()
            raise _ErroConsulta(
                f"A base de preços em {self.caminho} está vazia.",
                instrucao=_instrucao_atualizar(),
            )
        try:
            self.metadados: dict[str, Any] = {
                chave: json.loads(valor)
                for chave, valor in self.conexao.execute(
                    "SELECT chave, valor FROM metadados"
                )
            }
        except sqlite3.Error:
            self.metadados = {}

    def fechar(self) -> None:
        self.conexao.close()

    def semanas(self) -> list[str]:
        return [
            linha[0]
            for linha in self.conexao.execute(
                "SELECT DISTINCT semana FROM precos ORDER BY semana"
            )
        ]


def _com_base(caminho_base: Path | None, funcao: Any) -> dict[str, Any]:
    try:
        base = _Base(caminho_base)
    except _ErroConsulta as erro:
        return {"erro": erro.mensagem, **erro.extras, "fonte": montar_fonte()}
    try:
        return funcao(base)
    except _ErroConsulta as erro:
        return {"erro": erro.mensagem, **erro.extras, "fonte": montar_fonte()}
    finally:
        base.fechar()


# ---------------------------------------------------------------- parâmetros


def _resolver_produto(produto: str) -> str:
    chave = normalizar_nome(produto or "").lower().replace(" ", "_")
    if chave in PRODUTOS:
        return chave
    if chave in _APELIDOS:
        return _APELIDOS[chave]
    validos = ", ".join(sorted(PRODUTOS))
    raise _ErroConsulta(
        f"Produto desconhecido: {produto!r}. Produtos válidos: {validos} "
        "(também aceito: gasolina, etanol, diesel, diesel s10, gnv, glp)."
    )


def _produto_dict(produto: str) -> dict[str, str]:
    nome_anp, unidade, rotulo = PRODUTOS[produto]
    return {"codigo": produto, "rotulo": rotulo, "nome_anp": nome_anp, "unidade": unidade}


def _resolver_cidade(cidade: str, uf: str | None) -> Municipio:
    """Nome (com ou sem acento), 'Cidade, UF', 'Cidade/UF' ou código IBGE."""
    texto = (cidade or "").strip()
    uf_norm = (uf or "").strip().upper() or None
    if uf_norm and uf_norm not in UFS:
        raise _ErroConsulta(f"UF inválida: {uf!r}. Use a sigla de um estado, como 'ES'.")
    if re.fullmatch(r"\d{7}", texto):
        municipio = municipio_por_codigo(texto)
        if municipio is None:
            raise _ErroConsulta(f"Código IBGE {texto} não corresponde a um município.")
        if uf_norm and municipio.uf != uf_norm:
            raise _ErroConsulta(
                f"{municipio.nome} ({municipio.codigo_ibge}) fica em {municipio.uf}, "
                f"não em {uf_norm}."
            )
        return municipio
    separador = re.search(r"[,/\-–]\s*([A-Za-z]{2})\s*$", texto)
    if separador and separador.group(1).upper() in UFS:
        uf_texto = separador.group(1).upper()
        if uf_norm and uf_norm != uf_texto:
            raise _ErroConsulta(
                f"A cidade veio com UF {uf_texto} e o parâmetro uf diz {uf_norm}; "
                "informe uma só."
            )
        uf_norm = uf_texto
        texto = texto[: separador.start()].strip()
    candidatos = candidatos_por_nome(texto, uf_norm)
    if not candidatos:
        onde = f" em {uf_norm}" if uf_norm else ""
        raise _ErroConsulta(
            f"Município não encontrado{onde}: {cidade!r}. Confira a grafia ou "
            "informe o código IBGE de 7 dígitos."
        )
    if len(candidatos) > 1:
        raise _ErroConsulta(
            f"Há mais de um município chamado {candidatos[0].nome}; informe a UF "
            "para escolher (ex.: 'Vitória, ES').",
            candidatos=[
                {"municipio": m.nome, "uf": m.uf, "codigo_ibge": m.codigo_ibge}
                for m in candidatos
            ],
        )
    return candidatos[0]


def _resolver_semana(base: _Base, semana: str | None) -> str | None:
    """Semana pedida normalizada para a segunda-feira, ou None (a mais recente).

    Aceita '2026-12-14' (qualquer dia da semana) ou '14/12/2026'.
    """
    if semana is None or not str(semana).strip():
        return None
    texto = str(semana).strip()
    dia: date | None = None
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            dia = datetime.strptime(texto, formato).date()
            break
        except ValueError:
            continue
    if dia is None:
        raise _ErroConsulta(
            f"Semana inválida: {semana!r}. Use a data da semana de referência, "
            "como '2026-12-14'."
        )
    normalizada = semana_de_referencia(dia).isoformat()
    disponiveis = base.semanas()
    if normalizada not in disponiveis:
        raise _ErroConsulta(
            f"A base não tem a semana de {normalizada}. "
            f"Semanas disponíveis: {', '.join(disponiveis[-8:])}.",
            semanas_disponiveis=disponiveis,
        )
    return normalizada


def _validar_limite(limite: int) -> int:
    try:
        limite = int(limite)
    except (TypeError, ValueError):
        raise _ErroConsulta(f"Limite inválido: {limite!r}. Use um número de 1 a {LIMITE_MAXIMO}.")
    if not 1 <= limite <= LIMITE_MAXIMO:
        raise _ErroConsulta(f"Limite fora da faixa: {limite}. Use de 1 a {LIMITE_MAXIMO}.")
    return limite


# Abreviações comuns de logradouro, expandidas dos dois lados da comparação
# para "Av. Paulista" casar com "AVENIDA PAULISTA" (e vice-versa).
_ABREVIACOES_ENDERECO = {
    "AL": "ALAMEDA",
    "AV": "AVENIDA",
    "EST": "ESTRADA",
    "PC": "PRACA",
    "PCA": "PRACA",
    "ROD": "RODOVIA",
    "R": "RUA",
    "TRAV": "TRAVESSA",
    "TV": "TRAVESSA",
}

_CAMPOS_ENDERECO = ("rua", "numero", "complemento", "bairro")


def _normalizar_endereco(texto: str) -> str:
    """Sem acento/caixa/pontuação e com abreviações de logradouro expandidas."""
    return " ".join(
        _ABREVIACOES_ENDERECO.get(palavra, palavra)
        for palavra in normalizar_nome(texto or "").split()
    )


def _validar_trecho_endereco(trecho_endereco: str | None) -> str | None:
    """Trecho limpo, ou None quando ausente/vazio (sem filtro).

    Trecho só com pontuação não filtra nada de forma previsível, então é
    erro claro em vez de casar com a cidade inteira ou com posto nenhum.
    """
    if trecho_endereco is None:
        return None
    if not isinstance(trecho_endereco, str):
        raise _ErroConsulta(
            f"Trecho de endereço inválido: {trecho_endereco!r}. Informe um "
            "bairro, rua ou trecho do endereço, como 'Jardim Camburi'."
        )
    trecho = re.sub(r"\s+", " ", trecho_endereco).strip()
    if not trecho:
        return None
    if not _normalizar_endereco(trecho):
        raise _ErroConsulta(
            f"Trecho de endereço inválido: {trecho_endereco!r}. Informe um "
            "bairro, rua ou trecho do endereço, como 'Jardim Camburi'."
        )
    return trecho


def _endereco_normalizado(linha: dict[str, Any]) -> str:
    return _normalizar_endereco(
        " ".join(str(linha.get(campo) or "") for campo in _CAMPOS_ENDERECO)
    )


def _filtrar_por_trecho(
    linhas: list[dict[str, Any]], trecho: str
) -> list[dict[str, Any]]:
    """Postos cujo endereço coletado contém o trecho (busca textual)."""
    buscado = _normalizar_endereco(trecho)
    return [linha for linha in linhas if buscado in _endereco_normalizado(linha)]


def _sugestoes_endereco(
    linhas: list[dict[str, Any]], limite: int = 8
) -> list[dict[str, Any]]:
    """Bairros e ruas mais frequentes entre os postos pesquisados da cidade."""
    contagens: Counter[tuple[str, str]] = Counter()
    grafias: dict[tuple[str, str], Counter[str]] = {}
    for linha in linhas:
        for campo, tipo in (("bairro", "bairro"), ("rua", "rua")):
            valor = re.sub(r"\s+", " ", str(linha.get(campo) or "")).strip()
            if not valor:
                continue
            chave = (tipo, _normalizar_endereco(valor))
            contagens[chave] += 1
            grafias.setdefault(chave, Counter())[valor] += 1
    ordenadas = sorted(
        contagens.items(),
        key=lambda item: (-item[1], item[0][0], item[0][1]),
    )
    return [
        {
            "trecho": grafias[chave].most_common(1)[0][0],
            "tipo": chave[0],
            "postos_pesquisados": quantidade,
        }
        for chave, quantidade in ordenadas[:limite]
    ]


def _filtro_endereco_dict(
    trecho: str, linhas_cidade: list[dict[str, Any]],
    linhas_filtradas: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "trecho": trecho,
        "tipo": "textual",
        "campos": list(_CAMPOS_ENDERECO),
        "postos_cidade_pesquisados": len(linhas_cidade),
        "postos_que_casaram": len(linhas_filtradas),
        "observacao": (
            "Recorte textual sobre o endereço coletado (rua, número, "
            "complemento e bairro), sem acento nem diferença de maiúsculas; "
            "não é recorte geográfico, pois a fonte não traz coordenadas."
        ),
    }


def _fonte_recorte(
    semana: str, linhas_cidade: list[dict[str, Any]],
    linhas_recorte: list[dict[str, Any]],
) -> dict[str, Any]:
    """Fonte do recorte: amostra é a que casou; datas, as da cidade lida."""
    return montar_fonte(
        semana_referencia=semana,
        datas_coleta=[linha["data_coleta"] for linha in linhas_cidade],
        amostra=len(linhas_recorte),
        metodo=METODO,
    )


# ---------------------------------------------------------------- leitura


def _linhas(
    base: _Base,
    *,
    produto: str,
    semana: str | None,
    codigo_ibge: str | None = None,
    uf: str | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Preços do produto/recorte numa semana, um por revenda (coleta mais recente).

    Sem semana pedida, usa a semana mais recente com dado para este recorte.
    Recorte sem dado levanta erro explicativo (cidade fora da amostra etc.).
    """
    condicoes = ["produto = ?"]
    parametros: list[Any] = [produto]
    if codigo_ibge:
        condicoes.append("codigo_ibge = ?")
        parametros.append(codigo_ibge)
    if uf:
        condicoes.append("uf = ?")
        parametros.append(uf)
    where = " AND ".join(condicoes)
    if semana is None:
        linha = base.conexao.execute(
            f"SELECT MAX(semana) FROM precos WHERE {where}", parametros
        ).fetchone()
        semana = linha[0] if linha else None
        if semana is None:
            raise _sem_dado(base, produto, codigo_ibge, uf, None)
    registros = [
        dict(linha)
        for linha in base.conexao.execute(
            f"SELECT * FROM precos WHERE {where} AND semana = ? "
            "ORDER BY data_coleta",
            [*parametros, semana],
        )
    ]
    if not registros:
        raise _sem_dado(base, produto, codigo_ibge, uf, semana)
    por_revenda: dict[str, dict[str, Any]] = {}
    for registro in registros:  # ordenado por data: a coleta mais recente vence
        por_revenda[registro["cnpj"]] = registro
    return semana, list(por_revenda.values())


def _sem_dado(
    base: _Base,
    produto: str,
    codigo_ibge: str | None,
    uf: str | None,
    semana: str | None,
) -> _ErroConsulta:
    rotulo = PRODUTOS[produto][2]
    quando = f" na semana de {semana}" if semana else ""
    if codigo_ibge:
        municipio = municipio_por_codigo(codigo_ibge)
        nome = f"{municipio.nome}/{municipio.uf}" if municipio else codigo_ibge
        extras: dict[str, Any] = {}
        if municipio:
            extras["cidades_da_uf_na_amostra"] = _cidades_da_uf(base, produto, municipio.uf)
        return _ErroConsulta(
            f"Sem preço de {rotulo} para {nome}{quando}: a cidade não está na "
            "amostra semanal da ANP para este produto (cerca de 459 localidades "
            "pesquisadas; fora delas não há dado, e nada é estimado). "
            "Veja cidades_da_uf_na_amostra para as da mesma UF com dado.",
            **extras,
        )
    onde = f"em {uf}" if uf else "no Brasil"
    return _ErroConsulta(
        f"Sem preço de {rotulo} {onde}{quando} na base atual. "
        "Confira a semana pedida ou atualize a base."
    )


def _cidades_da_uf(base: _Base, produto: str, uf: str) -> list[str]:
    linha = base.conexao.execute(
        "SELECT MAX(semana) FROM precos WHERE produto = ? AND uf = ?",
        (produto, uf),
    ).fetchone()
    if not linha or not linha[0]:
        return []
    return [
        registro[0]
        for registro in base.conexao.execute(
            "SELECT DISTINCT municipio FROM precos "
            "WHERE produto = ? AND uf = ? AND semana = ? ORDER BY municipio LIMIT 15",
            (produto, uf, linha[0]),
        )
    ]


def _estatisticas(linhas: list[dict[str, Any]]) -> dict[str, Any]:
    precos = [linha["preco"] for linha in linhas]
    return {
        "media": round(statistics.fmean(precos), 3),
        "mediana": round(statistics.median(precos), 3),
        "minimo": round(min(precos), 3),
        "maximo": round(max(precos), 3),
        "amostra_postos": len(precos),
    }


def _alertas_amostra(amostra: int) -> list[str]:
    if amostra < AMOSTRA_PEQUENA:
        return [
            f"Amostra pequena: apenas {amostra} revenda(s) pesquisada(s) neste "
            "recorte e semana; trate o número como indicativo, não como retrato "
            "da cidade inteira."
        ]
    return []


def _fonte(semana: str, linhas: list[dict[str, Any]]) -> dict[str, Any]:
    return montar_fonte(
        semana_referencia=semana,
        datas_coleta=[linha["data_coleta"] for linha in linhas],
        amostra=len(linhas),
        metodo=METODO,
    )


def _posto_dict(linha: dict[str, Any], posicao: int | None = None) -> dict[str, Any]:
    posto: dict[str, Any] = {}
    if posicao is not None:
        posto["posicao"] = posicao
    posto.update(
        {
            "revenda": linha["revenda"],
            "bandeira": linha["bandeira"],
            "bandeira_branca": bool(linha["bandeira_branca"]),
            "cnpj": linha["cnpj"],
            "preco": round(linha["preco"], 3),
            "data_coleta": linha["data_coleta"],
            "endereco": {
                "rua": linha["rua"],
                "numero": linha["numero"],
                "complemento": linha["complemento"],
                "bairro": linha["bairro"],
                "cep": linha["cep"],
                "municipio": linha["municipio"],
                "uf": linha["uf"],
                "codigo_ibge": linha["codigo_ibge"],
            },
            "cruzamento_sugerido": cruzamento_sugerido(linha["cnpj"]),
        }
    )
    return posto


def _recorte(
    cidade: str | None, uf: str | None, *, cidade_obrigatoria: bool = False
) -> tuple[dict[str, Any], str | None, str | None]:
    """(descrição do recorte, codigo_ibge, uf) a partir de cidade/uf."""
    if cidade:
        municipio = _resolver_cidade(cidade, uf)
        return (
            {
                "tipo": "municipio",
                "municipio": municipio.nome,
                "uf": municipio.uf,
                "codigo_ibge": municipio.codigo_ibge,
            },
            municipio.codigo_ibge,
            None,
        )
    if cidade_obrigatoria:
        raise _ErroConsulta(
            "Informe a cidade (nome com UF, como 'Vitória, ES', ou o código IBGE)."
        )
    uf_norm = (uf or "").strip().upper() or None
    if uf_norm:
        if uf_norm not in UFS:
            raise _ErroConsulta(f"UF inválida: {uf!r}. Use a sigla de um estado, como 'ES'.")
        return {"tipo": "uf", "uf": uf_norm}, None, uf_norm
    return {"tipo": "brasil"}, None, None


# ---------------------------------------------------------------- ferramentas


def preco_atual(
    produto: str,
    cidade: str | None = None,
    uf: str | None = None,
    semana: str | None = None,
    trecho_endereco: str | None = None,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Média, mediana, mínimo e máximo do produto na cidade, UF ou Brasil.

    Com `trecho_endereco` (bairro, rua ou trecho do endereço coletado), as
    estatísticas são só dos postos pesquisados da cidade cujo endereço
    contém o trecho; a cidade passa a ser obrigatória.
    """

    def consultar(base: _Base) -> dict[str, Any]:
        codigo = _resolver_produto(produto)
        trecho = _validar_trecho_endereco(trecho_endereco)
        if trecho and not cidade:
            raise _ErroConsulta(
                "Para filtrar por trecho de endereço, informe também a "
                "cidade (nome com UF, como 'Vitória, ES', ou o código IBGE): "
                "o mesmo bairro ou rua existe em muitas cidades."
            )
        recorte, codigo_ibge, uf_recorte = _recorte(cidade, uf)
        semana_pedida = _resolver_semana(base, semana)
        semana_usada, linhas_cidade = _linhas(
            base, produto=codigo, semana=semana_pedida,
            codigo_ibge=codigo_ibge, uf=uf_recorte,
        )
        linhas = (
            _filtrar_por_trecho(linhas_cidade, trecho) if trecho else linhas_cidade
        )
        if trecho and not linhas:
            return {
                "erro": (
                    f"Nenhum posto pesquisado em {recorte['municipio']}/"
                    f"{recorte['uf']} na semana de {semana_usada} tem "
                    f"{trecho!r} no endereço coletado, então não há preço "
                    "para este trecho. Veja sugestoes_endereco para os "
                    "bairros e ruas que a amostra da cidade traz."
                ),
                "produto": _produto_dict(codigo),
                "recorte": recorte,
                "semana_referencia": semana_usada,
                "amostra_cidade": len(linhas_cidade),
                "filtro_endereco": _filtro_endereco_dict(
                    trecho, linhas_cidade, linhas
                ),
                "sugestoes_endereco": _sugestoes_endereco(linhas_cidade),
                "fonte": _fonte_recorte(semana_usada, linhas_cidade, linhas),
            }
        estatisticas = _estatisticas(linhas)
        if trecho:
            variacoes: dict[str, Any] = {
                periodo: {
                    "disponivel": False,
                    "motivo": (
                        "Variação não calculada para recorte por trecho de "
                        "endereço: os agregados guardados são por cidade, UF "
                        "e Brasil, e a composição da amostra do trecho pode "
                        "mudar entre semanas."
                    ),
                }
                for periodo in ("semana_anterior", "mes_anterior", "ano_anterior")
            }
        else:
            variacoes = _variacoes_recorte(
                base,
                produto=codigo,
                codigo_ibge=codigo_ibge,
                uf=uf_recorte,
                semana_atual=semana_usada,
                media_atual=estatisticas["media"],
            )
        resposta: dict[str, Any] = {
            "produto": _produto_dict(codigo),
            "recorte": recorte,
            "semana_referencia": semana_usada,
            **estatisticas,
            "variacoes": variacoes,
            "fonte": (
                _fonte_recorte(semana_usada, linhas_cidade, linhas)
                if trecho
                else _fonte(semana_usada, linhas)
            ),
        }
        if trecho:
            resposta["amostra_cidade"] = len(linhas_cidade)
            resposta["filtro_endereco"] = _filtro_endereco_dict(
                trecho, linhas_cidade, linhas
            )
        alertas = _alertas_amostra(len(linhas))
        if alertas:
            resposta["alertas"] = alertas
        return resposta

    return _com_base(caminho_base, consultar)


def postos_mais_baratos(
    produto: str,
    cidade: str,
    uf: str | None = None,
    limite: int = 10,
    semana: str | None = None,
    trecho_endereco: str | None = None,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Ranking dos postos pesquisados na cidade, do mais barato ao mais caro.

    Com `trecho_endereco` (bairro, rua ou trecho do endereço coletado), o
    ranking é só dos postos pesquisados cujo endereço contém o trecho.
    """

    def consultar(base: _Base) -> dict[str, Any]:
        codigo = _resolver_produto(produto)
        limite_ok = _validar_limite(limite)
        trecho = _validar_trecho_endereco(trecho_endereco)
        recorte, codigo_ibge, _ = _recorte(cidade, uf, cidade_obrigatoria=True)
        semana_pedida = _resolver_semana(base, semana)
        semana_usada, linhas_cidade = _linhas(
            base, produto=codigo, semana=semana_pedida, codigo_ibge=codigo_ibge
        )
        linhas = (
            _filtrar_por_trecho(linhas_cidade, trecho) if trecho else linhas_cidade
        )
        ordenadas = sorted(linhas, key=lambda linha: (linha["preco"], linha["revenda"]))
        estatisticas_cidade = _estatisticas(linhas_cidade)
        observacao = (
            "Ranking entre os postos pesquisados pela ANP na semana, não "
            "entre todos os postos da cidade."
        )
        if trecho:
            observacao += (
                " Com trecho de endereço, entram só os pesquisados cujo "
                "endereço coletado contém o trecho."
            )
        resposta: dict[str, Any] = {
            "produto": _produto_dict(codigo),
            "recorte": recorte,
            "semana_referencia": semana_usada,
            "amostra_postos": len(linhas),
            "amostra_cidade": len(linhas_cidade),
            "retornados": min(limite_ok, len(ordenadas)),
            "mediana_cidade": estatisticas_cidade["mediana"],
            "mais_caro_cidade": estatisticas_cidade["maximo"],
            "mais_caro_da_amostra": (
                _estatisticas(linhas)["maximo"] if linhas else None
            ),
            "observacao": observacao,
            "postos": [
                _posto_dict(linha, posicao)
                for posicao, linha in enumerate(ordenadas[:limite_ok], start=1)
            ],
            "fonte": (
                _fonte_recorte(semana_usada, linhas_cidade, linhas)
                if trecho
                else _fonte(semana_usada, linhas)
            ),
        }
        if trecho:
            resposta["filtro_endereco"] = _filtro_endereco_dict(
                trecho, linhas_cidade, linhas
            )
            if linhas:
                estatisticas = _estatisticas(linhas)
                resposta["mediana_trecho"] = estatisticas["mediana"]
                resposta["mais_caro_do_trecho"] = estatisticas["maximo"]
            else:
                resposta["sugestoes_endereco"] = _sugestoes_endereco(linhas_cidade)
        alertas: list[str] = []
        if trecho and not linhas:
            alertas.append(
                f"Nenhum dos {len(linhas_cidade)} postos pesquisados na "
                f"cidade nesta semana tem {trecho!r} no endereço coletado. "
                "Veja sugestoes_endereco para os bairros e ruas que a "
                "amostra traz."
            )
        else:
            alertas.extend(_alertas_amostra(len(linhas)))
        if alertas:
            resposta["alertas"] = alertas
        return resposta

    return _com_base(caminho_base, consultar)


# ------------------------------------------------------- cartão compartilhável

LIMITE_CARACTERES_CARTAO = 600
URL_PROJETO = "https://github.com/gersonfreire/preco-na-bomba-mcp"
URL_VITRINE = "https://gersonfreire.github.io/"

_ROTULO_CURTO_CARTAO = {
    "gasolina_c": "Gasolina",
    "gasolina_aditivada": "Gasolina aditivada",
    "etanol": "Etanol",
    "diesel_s500": "Diesel S500",
    "diesel_s10": "Diesel S10",
    "gnv": "GNV",
    "glp_p13": "Botijão GLP P13",
}

_SUFIXO_UNIDADE_CARTAO = {
    "gasolina_c": "/litro",
    "gasolina_aditivada": "/litro",
    "etanol": "/litro",
    "diesel_s500": "/litro",
    "diesel_s10": "/litro",
    "gnv": "/m³",
    "glp_p13": " (botijão de 13 kg)",
}


def _fmt_preco_cartao(valor: float) -> str:
    """Preço em reais no formato brasileiro: R$ 6,44 (R$ 4,841 se preciso)."""
    casas = 2 if abs(round(valor, 2) - valor) < 1e-9 else 3
    texto = f"{valor:,.{casas}f}"
    texto = texto.replace(",", "§").replace(".", ",").replace("§", ".")
    return f"R$ {texto}"


def _fmt_cnpj_cartao(cnpj: str) -> str:
    digitos = re.sub(r"\D", "", cnpj or "")
    if len(digitos) != 14:
        return cnpj
    return (
        f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/"
        f"{digitos[8:12]}-{digitos[12:]}"
    )


def _montar_cartao(
    *,
    produto: str,
    municipio: str,
    uf: str,
    semana: str,
    mediana: float,
    minimo: float,
    revenda: str,
    cnpj: str,
    amostra: int,
    variacao: dict[str, Any] | None = None,
) -> str:
    """Texto curto pronto para WhatsApp/redes, sempre dentro do limite.

    O nome da revenda é o único campo cortado para caber; mediana, mínimo,
    variação pareada, CNPJ, semana, amostra e fonte nunca saem do cartão.
    Sem linguagem de recomendação: é o retrato da semana entre os
    pesquisados.
    """
    dia = date.fromisoformat(semana).strftime("%d/%m/%Y")
    sufixo = _SUFIXO_UNIDADE_CARTAO[produto]
    rotulo = _ROTULO_CURTO_CARTAO[produto]
    posto_rotulo = "revenda" if produto == "glp_p13" else "posto"
    linhas_fixas = [
        f"⛽ {rotulo} em {municipio}/{uf} — semana de {dia}",
        f"Mediana: {_fmt_preco_cartao(mediana)}{sufixo}",
    ]
    if variacao and variacao.get("disponivel"):
        dia_anterior = date.fromisoformat(
            variacao["semana_comparada"]
        ).strftime("%d/%m/%Y")
        linhas_fixas.append(
            "Variação pareada: "
            f"{_fmt_pct_cartao(variacao['diferenca_pct'])} contra a semana "
            f"de {dia_anterior} ({variacao['amostra_pareada']} revenda(s) "
            "nas duas semanas)."
        )
    elif variacao is not None:
        linhas_fixas.append(
            "Variação pareada: sem semana anterior comparável na base."
        )
    amostra_texto = (
        f"Amostra: {amostra} {posto_rotulo}(s) pesquisado(s) pela ANP."
    )
    if amostra < AMOSTRA_PEQUENA:
        amostra_texto += (
            " ⚠️ Amostra pequena: indicativo, não retrato da cidade inteira."
        )
    rodape = [
        amostra_texto,
        "Fonte: ANP (Levantamento de Preços de Combustíveis).",
        "Retrato da semana entre os pesquisados, sem recomendação de "
        f"{posto_rotulo} nem de combustível.",
        f"{URL_VITRINE} · {URL_PROJETO}",
    ]

    def montar(nome: str) -> str:
        return "\n".join(
            [
                *linhas_fixas,
                f"Menor preço pesquisado: {_fmt_preco_cartao(minimo)}{sufixo}"
                f" — {nome} (CNPJ {_fmt_cnpj_cartao(cnpj)})",
                *rodape,
            ]
        )

    nome = re.sub(r"\s+", " ", revenda or "").strip() or "revenda sem nome na fonte"
    cartao = montar(nome)
    if len(cartao) > LIMITE_CARACTERES_CARTAO:
        sobra = len(cartao) - LIMITE_CARACTERES_CARTAO
        corte = max(10, len(nome) - sobra - 1)
        cartao = montar(nome[:corte].rstrip() + "…")
    return cartao


def _variacao_pareada_cartao(
    base: _Base,
    *,
    codigo: str,
    codigo_ibge: str,
    semana_usada: str,
    linhas: list[dict[str, Any]],
) -> dict[str, Any]:
    """Variação pareada da mediana da cidade contra a semana anterior guardada.

    Só revendas presentes nas duas semanas (pareado por CNPJ), mediana de
    cada semana sobre esse mesmo conjunto — a mudança de composição da
    amostra não vira variação de preço. Sem semana anterior ou sem revenda
    em comum, devolve ``disponivel: False`` com o motivo, sem estimar nada.
    É o mesmo número que o painel visual mostra: uma conta só, na resposta
    textual da ferramenta.
    """
    metodo = (
        "Mediana pareada: só revendas presentes nas duas semanas (por "
        "CNPJ), mediana de cada semana sobre esse mesmo conjunto, sem peso "
        "por volume vendido."
    )
    anteriores = [
        registro[0]
        for registro in base.conexao.execute(
            "SELECT DISTINCT semana FROM precos WHERE produto = ? AND "
            "codigo_ibge = ? AND semana < ? ORDER BY semana",
            (codigo, codigo_ibge, semana_usada),
        )
    ]
    if not anteriores:
        return {
            "disponivel": False,
            "motivo": (
                "A base ainda não guarda uma semana anterior deste produto "
                "nesta cidade para comparar."
            ),
            "metodo": metodo,
        }
    semana_anterior = anteriores[-1]
    _, linhas_anteriores = _linhas(
        base, produto=codigo, semana=semana_anterior, codigo_ibge=codigo_ibge
    )
    atual = {linha["cnpj"]: linha["preco"] for linha in linhas}
    anterior = {linha["cnpj"]: linha["preco"] for linha in linhas_anteriores}
    comuns = sorted(set(atual) & set(anterior))
    if not comuns:
        return {
            "disponivel": False,
            "semana_comparada": semana_anterior,
            "motivo": (
                "Nenhuma revenda pesquisada aparece nas duas semanas "
                f"({semana_anterior} e {semana_usada}); sem revenda em comum "
                "não há variação pareada, e nada é estimado."
            ),
            "metodo": metodo,
        }
    mediana_atual = round(statistics.median([atual[c] for c in comuns]), 3)
    mediana_anterior = round(
        statistics.median([anterior[c] for c in comuns]), 3
    )
    diferenca = mediana_atual - mediana_anterior
    return {
        "disponivel": True,
        "semana_comparada": semana_anterior,
        "intervalo_dias": (
            date.fromisoformat(semana_usada)
            - date.fromisoformat(semana_anterior)
        ).days,
        "amostra_pareada": len(comuns),
        "amostra_pequena_pareada": len(comuns) < AMOSTRA_PEQUENA,
        "mediana_anterior_pareada": mediana_anterior,
        "mediana_atual_pareada": mediana_atual,
        "diferenca_rs": round(diferenca, 3),
        "diferenca_pct": round(100 * diferenca / mediana_anterior, 2),
        "direcao": (
            "queda" if diferenca < 0 else "alta" if diferenca > 0
            else "sem_variacao"
        ),
        "metodo": metodo,
    }


def cartao_semanal_cidade(
    produto: str,
    cidade: str,
    uf: str | None = None,
    semana: str | None = None,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Cartão curto compartilhável da semana: mediana e menor preço da cidade.

    Texto pronto para colar no WhatsApp ou numa rede social, com produto,
    cidade/UF, mediana, menor preço pesquisado e revenda com CNPJ, semana
    de coleta, tamanho da amostra e fonte ANP — e o link do projeto no
    rodapé. A resposta traz também ``variacao_pareada`` (mediana pareada por
    CNPJ contra a semana anterior guardada, ou o motivo da indisponibilidade),
    que entra no cartão e no painel visual com o mesmo número. Amostra
    pequena vem declarada dentro do próprio cartão; cidade fora da amostra
    não gera cartão, devolve o erro explicativo de sempre.
    """

    def consultar(base: _Base) -> dict[str, Any]:
        codigo = _resolver_produto(produto)
        recorte, codigo_ibge, _ = _recorte(cidade, uf, cidade_obrigatoria=True)
        semana_pedida = _resolver_semana(base, semana)
        semana_usada, linhas = _linhas(
            base, produto=codigo, semana=semana_pedida, codigo_ibge=codigo_ibge
        )
        estatisticas = _estatisticas(linhas)
        mais_barata = min(linhas, key=lambda linha: (linha["preco"], linha["revenda"]))
        variacao = _variacao_pareada_cartao(
            base,
            codigo=codigo,
            codigo_ibge=codigo_ibge,
            semana_usada=semana_usada,
            linhas=linhas,
        )
        cartao = _montar_cartao(
            produto=codigo,
            municipio=recorte["municipio"],
            uf=recorte["uf"],
            semana=semana_usada,
            mediana=estatisticas["mediana"],
            minimo=estatisticas["minimo"],
            revenda=mais_barata["revenda"],
            cnpj=mais_barata["cnpj"],
            amostra=len(linhas),
            variacao=variacao,
        )
        resposta: dict[str, Any] = {
            "produto": _produto_dict(codigo),
            "recorte": recorte,
            "semana_referencia": semana_usada,
            "media": estatisticas["media"],
            "mediana": estatisticas["mediana"],
            "minimo": estatisticas["minimo"],
            "maximo": estatisticas["maximo"],
            "amostra_postos": len(linhas),
            "amostra_pequena": len(linhas) < AMOSTRA_PEQUENA,
            "variacao_pareada": variacao,
            "posto_mais_barato": _posto_dict(mais_barata, 1),
            "cartao_compartilhavel": cartao,
            "caracteres_cartao": len(cartao),
            "limite_caracteres_cartao": LIMITE_CARACTERES_CARTAO,
            "observacao": (
                "Cartão com o retrato da semana entre os postos pesquisados "
                "pela ANP na cidade, pronto para compartilhar; não é "
                "recomendação de posto nem de combustível."
            ),
            "fonte": _fonte(semana_usada, linhas),
        }
        alertas = _alertas_amostra(len(linhas))
        if variacao.get("disponivel") and variacao["intervalo_dias"] != 7:
            alertas.append(
                "A semana anterior guardada está a "
                f"{variacao['intervalo_dias']} dias, não a 7; a variação "
                "pareada cobre esse intervalo."
            )
        if alertas:
            resposta["alertas"] = alertas
        return resposta

    return _com_base(caminho_base, consultar)


def etanol_ou_gasolina(
    cidade: str,
    uf: str | None = None,
    litros_tanque: float = 40,
    semana: str | None = None,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Paridade etanol/gasolina na cidade, com a regra dos 70% como referência."""

    def consultar(base: _Base) -> dict[str, Any]:
        try:
            litros = float(litros_tanque)
        except (TypeError, ValueError):
            raise _ErroConsulta(f"Litros do tanque inválidos: {litros_tanque!r}.")
        if not 0 < litros <= 200:
            raise _ErroConsulta(
                f"Litros do tanque fora da faixa: {litros}. Use de 1 a 200."
            )
        recorte, codigo_ibge, _ = _recorte(cidade, uf, cidade_obrigatoria=True)
        semana_pedida = _resolver_semana(base, semana)
        # Mesma semana para os dois produtos: a pedida, ou a mais recente
        # em que ambos têm dado na cidade.
        if semana_pedida is None:
            semanas_ambos = [
                registro[0]
                for registro in base.conexao.execute(
                    "SELECT semana FROM precos WHERE codigo_ibge = ? AND produto "
                    "IN ('etanol', 'gasolina_c') GROUP BY semana "
                    "HAVING COUNT(DISTINCT produto) = 2 ORDER BY semana",
                    (codigo_ibge,),
                )
            ]
            # Sem semana com os dois, _linhas produz o erro do que falta.
            semana_pedida = semanas_ambos[-1] if semanas_ambos else None
        try:
            semana_etanol, linhas_etanol = _linhas(
                base, produto="etanol", semana=semana_pedida, codigo_ibge=codigo_ibge
            )
            semana_gasolina, linhas_gasolina = _linhas(
                base, produto="gasolina_c", semana=semana_pedida,
                codigo_ibge=codigo_ibge,
            )
        except _ErroConsulta as erro:
            # Falha parcial declarada: o que existe vai junto do erro.
            disponivel: dict[str, Any] = {}
            for codigo in ("etanol", "gasolina_c"):
                try:
                    _, linhas = _linhas(
                        base, produto=codigo, semana=semana_pedida,
                        codigo_ibge=codigo_ibge,
                    )
                    disponivel[codigo] = _estatisticas(linhas)
                except _ErroConsulta:
                    pass
            raise _ErroConsulta(
                "Não dá para comparar etanol e gasolina aqui: " + erro.mensagem,
                disponivel=disponivel,
            ) from erro
        semana_usada = semana_etanol
        etanol = _estatisticas(linhas_etanol)
        gasolina = _estatisticas(linhas_gasolina)
        paridade_media = etanol["media"] / gasolina["media"]
        paridade_minimos = etanol["minimo"] / gasolina["minimo"]
        if paridade_media < 0.70:
            recomendacao = "etanol"
        elif paridade_media > 0.70:
            recomendacao = "gasolina"
        else:
            recomendacao = "tanto_faz"
        # Mesma autonomia de um tanque de gasolina: com rendimento de 70%,
        # o etanol precisa de litros/0,70 para rodar o mesmo.
        custo_gasolina = litros * gasolina["media"]
        custo_etanol = (litros / 0.70) * etanol["media"]
        resposta: dict[str, Any] = {
            "recorte": recorte,
            "semana_referencia": semana_usada,
            "etanol": {"produto": _produto_dict("etanol"), **etanol},
            "gasolina": {"produto": _produto_dict("gasolina_c"), **gasolina},
            "paridade_media": round(paridade_media, 4),
            "paridade_minimos": round(paridade_minimos, 4),
            "regra_dos_70": (
                "Referência comum: etanol compensa quando custa até 70% do "
                "preço da gasolina, porque rende cerca de 30% menos por litro. "
                "O rendimento real varia por carro e uso; a paridade acima é "
                "sobre as médias da cidade, não sobre um posto específico."
            ),
            "recomendacao_pelas_medias": recomendacao,
            "tanque": {
                "litros_gasolina": litros,
                "premissa": "rendimento do etanol = 70% do da gasolina",
                "custo_gasolina_media": round(custo_gasolina, 2),
                "custo_etanol_mesma_autonomia_media": round(custo_etanol, 2),
                "economia_etanol": round(custo_gasolina - custo_etanol, 2),
            },
            "fonte": _fonte(semana_usada, linhas_etanol + linhas_gasolina),
        }
        alertas = _alertas_amostra(min(len(linhas_etanol), len(linhas_gasolina)))
        if alertas:
            resposta["alertas"] = alertas
        return resposta

    return _com_base(caminho_base, consultar)


def _variacao(
    base: _Base,
    *,
    codigo_ibge: str | None,
    uf: str | None,
    semana_atual: str,
    media_atual: float,
    semana_alvo: str | None,
) -> dict[str, Any]:
    """Variação da média do GLP contra outra semana da base, ou indisponível."""
    if semana_alvo is None:
        return {
            "disponivel": False,
            "motivo": "A base ainda não guarda uma semana anterior para comparar.",
        }
    try:
        _, linhas = _linhas(
            base, produto="glp_p13", semana=semana_alvo,
            codigo_ibge=codigo_ibge, uf=uf,
        )
    except _ErroConsulta:
        return {
            "disponivel": False,
            "motivo": f"Sem dado de GLP neste recorte na semana de {semana_alvo}.",
        }
    media_anterior = _estatisticas(linhas)["media"]
    diferenca = media_atual - media_anterior
    return {
        "disponivel": True,
        "semana_comparada": semana_alvo,
        "media_comparada": media_anterior,
        "amostra_postos_comparada": len(linhas),
        "diferenca_rs": round(diferenca, 2),
        "diferenca_pct": round(100 * diferenca / media_anterior, 2),
    }


def botijao_glp(
    cidade: str | None = None,
    uf: str | None = None,
    limite: int = 10,
    semana: str | None = None,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Preço do GLP P13 na cidade ou UF, revendas mais baratas e variação."""

    def consultar(base: _Base) -> dict[str, Any]:
        limite_ok = _validar_limite(limite)
        recorte, codigo_ibge, uf_recorte = _recorte(cidade, uf)
        semana_pedida = _resolver_semana(base, semana)
        semana_usada, linhas = _linhas(
            base, produto="glp_p13", semana=semana_pedida,
            codigo_ibge=codigo_ibge, uf=uf_recorte,
        )
        estatisticas = _estatisticas(linhas)
        ordenadas = sorted(linhas, key=lambda linha: (linha["preco"], linha["revenda"]))
        semanas = base.semanas()
        anteriores = [s for s in semanas if s < semana_usada]
        semana_anterior = anteriores[-1] if anteriores else None
        ano_atras = (
            date.fromisoformat(semana_usada) - timedelta(weeks=52)
        ).isoformat()
        semana_ano = ano_atras if ano_atras in semanas else None
        resposta: dict[str, Any] = {
            "produto": _produto_dict("glp_p13"),
            "recorte": recorte,
            "semana_referencia": semana_usada,
            **estatisticas,
            "revendas_mais_baratas": [
                _posto_dict(linha, posicao)
                for posicao, linha in enumerate(ordenadas[:limite_ok], start=1)
            ],
            "variacao_semana_anterior": _variacao(
                base, codigo_ibge=codigo_ibge, uf=uf_recorte,
                semana_atual=semana_usada, media_atual=estatisticas["media"],
                semana_alvo=semana_anterior,
            ),
            "variacao_ano_anterior": _variacao(
                base, codigo_ibge=codigo_ibge, uf=uf_recorte,
                semana_atual=semana_usada, media_atual=estatisticas["media"],
                semana_alvo=semana_ano,
            ),
            "fonte": _fonte(semana_usada, linhas),
        }
        variacoes = _variacoes_recorte(
            base,
            produto="glp_p13",
            codigo_ibge=codigo_ibge,
            uf=uf_recorte,
            semana_atual=semana_usada,
            media_atual=estatisticas["media"],
        )
        resposta["variacao_mes_anterior"] = variacoes["mes_anterior"]
        if semana_ano is None:
            # Sem a semana exata de um ano atrás, o agregado do mesmo mês
            # do ano anterior responde — declarado como agregado mensal.
            if variacoes["ano_anterior"]["disponivel"]:
                resposta["variacao_ano_anterior"] = {
                    **variacoes["ano_anterior"],
                    "base_comparacao": "agregado_mensal",
                }
            else:
                resposta["variacao_ano_anterior"] = {
                    "disponivel": False,
                    "motivo": (
                        "A base ainda não guarda a semana nem o mês de um ano "
                        f"atrás ({ano_atras}); rode a ingestão com "
                        "--historico-meses para alongar a série."
                    ),
                }
        alertas = _alertas_amostra(len(linhas))
        if alertas:
            resposta["alertas"] = alertas
        return resposta

    return _com_base(caminho_base, consultar)


def consultar_posto_cnpj(
    cnpj: str,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Ficha da revenda pelo CNPJ: preços atuais, posição na cidade, histórico."""

    def consultar(base: _Base) -> dict[str, Any]:
        digitos = re.sub(r"\D", "", cnpj or "")
        if not cnpj_valido(digitos):
            raise _ErroConsulta(
                f"CNPJ inválido: {cnpj!r}. Informe os 14 dígitos, com ou sem "
                "pontuação (ex.: 08.220.930/0001-62)."
            )
        registros = [
            dict(linha)
            for linha in base.conexao.execute(
                "SELECT * FROM precos WHERE cnpj = ? "
                "ORDER BY data_coleta DESC, produto",
                (digitos,),
            )
        ]
        if not registros:
            raise _ErroConsulta(
                f"O CNPJ {digitos} não consta na amostra da ANP guardada nesta "
                "base. A revenda pode estar fora das localidades pesquisadas "
                "ou não ter sido coletada nas semanas da base "
                f"({', '.join(base.semanas()[-8:])}).",
                cruzamento_sugerido=cruzamento_sugerido(digitos),
            )
        ficha = registros[0]
        # Preço atual por produto: a coleta mais recente de cada um, com a
        # posição dela entre os postos da cidade naquela semana.
        atuais: list[dict[str, Any]] = []
        vistos: set[str] = set()
        for registro in registros:
            produto = registro["produto"]
            if produto in vistos:
                continue
            vistos.add(produto)
            _, linhas_cidade = _linhas(
                base, produto=produto, semana=registro["semana"],
                codigo_ibge=registro["codigo_ibge"],
            )
            ordenadas = sorted(
                linhas_cidade, key=lambda linha: (linha["preco"], linha["revenda"])
            )
            posicao = next(
                indice
                for indice, linha in enumerate(ordenadas, start=1)
                if linha["cnpj"] == digitos
            )
            mediana = _estatisticas(linhas_cidade)["mediana"]
            atuais.append(
                {
                    "produto": _produto_dict(produto),
                    "preco": round(registro["preco"], 3),
                    "data_coleta": registro["data_coleta"],
                    "semana_referencia": registro["semana"],
                    "posicao_na_cidade": posicao,
                    "amostra_postos_cidade": len(ordenadas),
                    "mediana_cidade": mediana,
                    "diferenca_para_mediana_pct": round(
                        100 * (registro["preco"] - mediana) / mediana, 2
                    ),
                }
            )
        historico = [
            {
                "semana_referencia": registro["semana"],
                "data_coleta": registro["data_coleta"],
                "produto": registro["produto"],
                "preco": round(registro["preco"], 3),
            }
            for registro in registros[:24]
        ]
        semana_recente = max(registro["semana"] for registro in registros)
        return {
            "revenda": ficha["revenda"],
            "bandeira": ficha["bandeira"],
            "bandeira_branca": bool(ficha["bandeira_branca"]),
            "cnpj": digitos,
            "endereco": {
                "rua": ficha["rua"],
                "numero": ficha["numero"],
                "complemento": ficha["complemento"],
                "bairro": ficha["bairro"],
                "cep": ficha["cep"],
                "municipio": ficha["municipio"],
                "uf": ficha["uf"],
                "codigo_ibge": ficha["codigo_ibge"],
            },
            "precos_atuais": atuais,
            "historico_recente": historico,
            "observacao": (
                "Posição entre os postos pesquisados na cidade naquela semana, "
                "não entre todos os postos da cidade."
            ),
            "cruzamento_sugerido": cruzamento_sugerido(digitos),
            "fonte": montar_fonte(
                semana_referencia=semana_recente,
                datas_coleta=[registro["data_coleta"] for registro in registros],
                amostra=len(registros),
                metodo=METODO,
            ),
        }

    return _com_base(caminho_base, consultar)



# ---------------------------------------------------------------- histórico

METODO_HISTORICO = (
    "Série semanal: média e mediana simples de um preço por revenda e semana "
    "(coleta mais recente da semana). Série mensal: agregados mensais do "
    "pipeline sobre os mesmos preços semanais, com o mês da semana de "
    "referência; sem peso por volume vendido e com a composição da amostra "
    "podendo mudar entre períodos."
)

CAPITAIS = {
    "AC": "Rio Branco", "AL": "Maceió", "AP": "Macapá", "AM": "Manaus",
    "BA": "Salvador", "CE": "Fortaleza", "DF": "Brasília", "ES": "Vitória",
    "GO": "Goiânia", "MA": "São Luís", "MT": "Cuiabá", "MS": "Campo Grande",
    "MG": "Belo Horizonte", "PA": "Belém", "PB": "João Pessoa",
    "PR": "Curitiba", "PE": "Recife", "PI": "Teresina", "RJ": "Rio de Janeiro",
    "RN": "Natal", "RS": "Porto Alegre", "RO": "Porto Velho", "RR": "Boa Vista",
    "SC": "Florianópolis", "SP": "São Paulo", "SE": "Aracaju", "TO": "Palmas",
}


def _stats_precos(precos: list[float]) -> dict[str, Any]:
    return {
        "media": round(statistics.fmean(precos), 3),
        "mediana": round(statistics.median(precos), 3),
        "minimo": round(min(precos), 3),
        "maximo": round(max(precos), 3),
        "amostra_precos": len(precos),
    }


def _reduzir_semana(linhas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Um preço por revenda/produto/semana: o da coleta mais recente."""
    por_chave: dict[tuple[str, str, str], dict[str, Any]] = {}
    for linha in sorted(linhas, key=lambda item: item["data_coleta"]):
        por_chave[(linha["cnpj"], linha["produto"], linha["semana"])] = linha
    return list(por_chave.values())


def _linhas_produto(
    base: _Base,
    *,
    produto: str,
    codigo_ibge: str | None = None,
    uf: str | None = None,
    semanas: list[str] | None = None,
    ate_semana: str | None = None,
) -> list[dict[str, Any]]:
    condicoes = ["produto = ?"]
    parametros: list[Any] = [produto]
    if codigo_ibge:
        condicoes.append("codigo_ibge = ?")
        parametros.append(codigo_ibge)
    if uf:
        condicoes.append("uf = ?")
        parametros.append(uf)
    if semanas is not None:
        if not semanas:
            return []
        condicoes.append(f"semana IN ({', '.join('?' * len(semanas))})")
        parametros.extend(semanas)
    if ate_semana:
        condicoes.append("semana <= ?")
        parametros.append(ate_semana)
    return [
        dict(linha)
        for linha in base.conexao.execute(
            f"SELECT * FROM precos WHERE {' AND '.join(condicoes)} "
            "ORDER BY semana, data_coleta",
            parametros,
        )
    ]


def _pontos_com_variacao(pontos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    anterior: dict[str, Any] | None = None
    for ponto in pontos:
        if anterior is None:
            ponto["variacao_periodo_anterior"] = None
        else:
            diferenca = ponto["media"] - anterior["media"]
            ponto["variacao_periodo_anterior"] = {
                "diferenca_rs": round(diferenca, 3),
                "diferenca_pct": round(100 * diferenca / anterior["media"], 2),
            }
        anterior = ponto
    return pontos


def _serie_semanal(
    base: _Base,
    *,
    produto: str,
    codigo_ibge: str | None,
    uf: str | None,
    ate_semana: str | None = None,
    limite: int | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    linhas = _reduzir_semana(
        _linhas_produto(
            base, produto=produto, codigo_ibge=codigo_ibge, uf=uf,
            ate_semana=ate_semana,
        )
    )
    por_semana: dict[str, list[dict[str, Any]]] = {}
    for linha in linhas:
        por_semana.setdefault(linha["semana"], []).append(linha)
    pontos = []
    for semana in sorted(por_semana):
        grupo = por_semana[semana]
        pontos.append(
            {
                "semana_referencia": semana,
                **_stats_precos([linha["preco"] for linha in grupo]),
                "amostra_postos": len(grupo),
                "revendas": len({linha["cnpj"] for linha in grupo}),
                "datas_coleta": sorted({linha["data_coleta"] for linha in grupo}),
            }
        )
    if limite is not None:
        pontos = pontos[-limite:]
        semanas = {ponto["semana_referencia"] for ponto in pontos}
        linhas = [linha for linha in linhas if linha["semana"] in semanas]
    return _pontos_com_variacao(pontos), linhas


def _tem_agregados(base: _Base) -> bool:
    linha = base.conexao.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' "
        "AND name = 'agregados_mensais'"
    ).fetchone()
    return linha is not None


def _serie_mensal(
    base: _Base,
    *,
    produto: str,
    codigo_ibge: str | None,
    uf: str | None,
    limite: int | None = None,
) -> list[dict[str, Any]]:
    """Pontos mensais dos agregados, completados pelo detalhe quando falta mês."""
    if codigo_ibge:
        tipo, chave = "municipio", codigo_ibge
    elif uf:
        tipo, chave = "uf", uf
    else:
        tipo, chave = "brasil", "BR"
    pontos: dict[str, dict[str, Any]] = {}
    if _tem_agregados(base):
        for linha in base.conexao.execute(
            "SELECT * FROM agregados_mensais WHERE produto = ? "
            "AND recorte_tipo = ? AND recorte_chave = ? ORDER BY ano_mes",
            (produto, tipo, chave),
        ):
            registro = dict(linha)
            pontos[registro["ano_mes"]] = {
                "ano_mes": registro["ano_mes"],
                "media": registro["media"],
                "mediana": registro["mediana"],
                "minimo": registro["minimo"],
                "maximo": registro["maximo"],
                "amostra_precos": registro["amostra_precos"],
                "revendas": registro["revendas"],
                "semanas": registro["semanas"],
                "data_coleta_min": registro["data_coleta_min"],
                "data_coleta_max": registro["data_coleta_max"],
                "origem": registro["origem"],
                "completo": bool(registro["completo"]),
            }
    # Base antiga ou mês ainda só no detalhe: agrega o detalhe na leitura,
    # sem sobrescrever agregado já guardado para o mesmo mês.
    linhas = _reduzir_semana(
        _linhas_produto(base, produto=produto, codigo_ibge=codigo_ibge, uf=uf)
    )
    por_mes: dict[str, list[dict[str, Any]]] = {}
    for linha in linhas:
        por_mes.setdefault(linha["semana"][:7], []).append(linha)
    for ano_mes, grupo in por_mes.items():
        if ano_mes in pontos:
            continue
        pontos[ano_mes] = {
            "ano_mes": ano_mes,
            **_stats_precos([linha["preco"] for linha in grupo]),
            "revendas": len({linha["cnpj"] for linha in grupo}),
            "semanas": len({linha["semana"] for linha in grupo}),
            "data_coleta_min": min(linha["data_coleta"] for linha in grupo),
            "data_coleta_max": max(linha["data_coleta"] for linha in grupo),
            "origem": "detalhe_semanal",
            "completo": False,
        }
    ordenados = [pontos[ano_mes] for ano_mes in sorted(pontos)]
    if limite is not None:
        ordenados = ordenados[-limite:]
    return _pontos_com_variacao(ordenados)


def _resumo_serie(pontos: list[dict[str, Any]]) -> dict[str, Any]:
    primeiro, ultimo = pontos[0], pontos[-1]
    diferenca = ultimo["media"] - primeiro["media"]
    return {
        "periodos": len(pontos),
        "media_inicial": primeiro["media"],
        "media_final": ultimo["media"],
        "diferenca_rs": round(diferenca, 3),
        "diferenca_pct": round(100 * diferenca / primeiro["media"], 2)
        if primeiro["media"]
        else None,
        "menor_media": min(ponto["media"] for ponto in pontos),
        "maior_media": max(ponto["media"] for ponto in pontos),
    }


def _interpretar_periodo(
    periodo: str | int | None, agregacao: str | None
) -> tuple[str, int | None]:
    """(agregação, quantidade de períodos ou None para todos)."""
    agregacao_norm = normalizar_nome(agregacao or "").lower().replace(" ", "_")
    if agregacao_norm in {"semana", "semanal", "semanas"}:
        agregacao_norm = "semanal"
    elif agregacao_norm in {"mes", "mensal", "meses"}:
        agregacao_norm = "mensal"
    elif agregacao_norm:
        raise _ErroConsulta(
            f"Agregação desconhecida: {agregacao!r}. Use 'semanal' ou 'mensal'."
        )
    if periodo is None:
        return agregacao_norm or "semanal", 12 if agregacao_norm != "mensal" else 12
    if isinstance(periodo, int) or str(periodo).strip().isdigit():
        quantidade = int(periodo)
        if not 1 <= quantidade <= 520:
            raise _ErroConsulta("Período fora da faixa: use de 1 a 520 períodos.")
        return agregacao_norm or "semanal", quantidade
    texto = (
        normalizar_nome(str(periodo)).lower().replace(" ", "_").replace("-", "_")
    )
    if texto in {"todos", "tudo", "serie_completa", "completo"}:
        return agregacao_norm or "mensal", None
    casamento = re.fullmatch(r"(\d+)_(semana|semanas|mes|meses|ano|anos)", texto)
    if not casamento:
        raise _ErroConsulta(
            f"Período desconhecido: {periodo!r}. Use por exemplo '12_semanas', "
            "'52_semanas', '12_meses', '5_anos' ou 'todos'."
        )
    quantidade, unidade = int(casamento.group(1)), casamento.group(2)
    if unidade.startswith("semana"):
        if agregacao_norm == "mensal":
            raise _ErroConsulta("Período em semanas pede agregação semanal.")
        return "semanal", quantidade
    meses = quantidade * 12 if unidade.startswith("ano") else quantidade
    if agregacao_norm == "semanal":
        raise _ErroConsulta("Período em meses/anos pede agregação mensal.")
    return "mensal", meses



def _variacao_contra_media(
    media_atual: float, ponto: dict[str, Any] | None, rotulo_periodo: str
) -> dict[str, Any]:
    if ponto is None:
        return {
            "disponivel": False,
            "motivo": f"A base ainda não guarda {rotulo_periodo} para comparar.",
        }
    diferenca = media_atual - ponto["media"]
    return {
        "disponivel": True,
        "periodo_comparado": ponto.get("semana_referencia") or ponto.get("ano_mes"),
        "media_comparada": ponto["media"],
        "amostra_precos_comparada": ponto.get("amostra_precos"),
        "diferenca_rs": round(diferenca, 3),
        "diferenca_pct": round(100 * diferenca / ponto["media"], 2),
    }


def _variacoes_recorte(
    base: _Base,
    *,
    produto: str,
    codigo_ibge: str | None,
    uf: str | None,
    semana_atual: str,
    media_atual: float,
) -> dict[str, Any]:
    """Variação da média atual contra semana, mês e ano anteriores."""
    pontos_semana, _ = _serie_semanal(
        base, produto=produto, codigo_ibge=codigo_ibge, uf=uf,
        ate_semana=semana_atual,
    )
    anteriores = [
        ponto for ponto in pontos_semana
        if ponto["semana_referencia"] < semana_atual
    ]
    pontos_mes = _serie_mensal(
        base, produto=produto, codigo_ibge=codigo_ibge, uf=uf
    )
    mes_atual = semana_atual[:7]
    ano_atual, mes_numero = int(mes_atual[:4]), int(mes_atual[5:7])
    mes_anterior = (
        f"{ano_atual - 1}-12" if mes_numero == 1
        else f"{ano_atual}-{mes_numero - 1:02d}"
    )
    mesmo_mes_ano_anterior = f"{ano_atual - 1}-{mes_numero:02d}"
    por_mes = {ponto["ano_mes"]: ponto for ponto in pontos_mes}
    return {
        "semana_anterior": _variacao_contra_media(
            media_atual,
            anteriores[-1] if anteriores else None,
            "uma semana anterior",
        ),
        "mes_anterior": _variacao_contra_media(
            media_atual, por_mes.get(mes_anterior), "o mês anterior agregado"
        ),
        "ano_anterior": _variacao_contra_media(
            media_atual,
            por_mes.get(mesmo_mes_ano_anterior),
            "o mesmo mês do ano anterior agregado",
        ),
    }

def historico_preco(
    produto: str,
    cidade: str | None = None,
    uf: str | None = None,
    periodo: str | int | None = None,
    agregacao: str | None = None,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Série semanal recente ou mensal longa do preço médio/mediano."""

    def consultar(base: _Base) -> dict[str, Any]:
        codigo = _resolver_produto(produto)
        recorte, codigo_ibge, uf_recorte = _recorte(cidade, uf)
        agregacao_usada, quantidade = _interpretar_periodo(periodo, agregacao)
        if agregacao_usada == "semanal":
            pontos, linhas = _serie_semanal(
                base, produto=codigo, codigo_ibge=codigo_ibge, uf=uf_recorte,
                limite=quantidade,
            )
            if not pontos:
                raise _sem_dado(base, codigo, codigo_ibge, uf_recorte, None)
            fonte = montar_fonte(
                semana_referencia=pontos[-1]["semana_referencia"],
                datas_coleta=[linha["data_coleta"] for linha in linhas],
                amostra=sum(ponto["amostra_precos"] for ponto in pontos),
                metodo=METODO_HISTORICO,
            )
        else:
            pontos = _serie_mensal(
                base, produto=codigo, codigo_ibge=codigo_ibge, uf=uf_recorte,
                limite=quantidade,
            )
            if not pontos:
                raise _sem_dado(base, codigo, codigo_ibge, uf_recorte, None)
            fonte = montar_fonte(
                semana_referencia=base.semanas()[-1],
                datas_coleta=[
                    data
                    for ponto in pontos
                    for data in (ponto["data_coleta_min"], ponto["data_coleta_max"])
                ],
                amostra=sum(ponto["amostra_precos"] for ponto in pontos),
                metodo=METODO_HISTORICO,
            )
        resposta: dict[str, Any] = {
            "produto": _produto_dict(codigo),
            "recorte": recorte,
            "agregacao": agregacao_usada,
            "periodo_pedido": periodo,
            "serie": pontos,
            "resumo": _resumo_serie(pontos),
            "fonte": fonte,
        }
        alertas: list[str] = []
        if quantidade is not None and len(pontos) < quantidade:
            alertas.append(
                f"A base guarda {len(pontos)} período(s) neste recorte, menos "
                f"que os {quantidade} pedidos; a série devolvida é a disponível, "
                "sem estimar os períodos que faltam. Para alongar, rode "
                "`preco-na-bomba-atualizar --historico-meses 24` (mensais "
                "desde 2023-01) ou `--historico-semestre-desde 2004-S1` "
                "(semestrais anteriores a 2023)."
            )
        if any(ponto.get("amostra_precos", 0) < AMOSTRA_PEQUENA for ponto in pontos):
            alertas.append(
                "Há período(s) com amostra pequena (menos de "
                f"{AMOSTRA_PEQUENA} preços); trate esses pontos como indicativos."
            )
        if agregacao_usada == "mensal" and any(
            not ponto.get("completo", True) for ponto in pontos
        ):
            alertas.append(
                "Há mês(es) agregados só do detalhe retido (completo=false): "
                "podem cobrir parte do mês, e as semanas guardadas vêm em "
                "cada ponto."
            )
        if alertas:
            resposta["alertas"] = alertas
        return resposta

    return _com_base(caminho_base, consultar)


def variacao_semana(
    produto: str,
    recorte: str = "cidades",
    limite: int = 10,
    semana: str | None = None,
    amostra_minima: int = AMOSTRA_PEQUENA,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Maiores altas e quedas da semana por cidade, UF ou capital."""

    def consultar(base: _Base) -> dict[str, Any]:
        codigo = _resolver_produto(produto)
        limite_ok = _validar_limite(limite)
        try:
            amostra_minima_ok = int(amostra_minima)
        except (TypeError, ValueError):
            raise _ErroConsulta(f"Amostra mínima inválida: {amostra_minima!r}.")
        if not 1 <= amostra_minima_ok <= 100:
            raise _ErroConsulta("Amostra mínima fora da faixa: use de 1 a 100.")
        recorte_norm = normalizar_nome(recorte or "").lower()
        if recorte_norm in {"cidade", "cidades", "municipio", "municipios"}:
            tipo = "cidades"
        elif recorte_norm in {"uf", "ufs", "estado", "estados"}:
            tipo = "ufs"
        elif recorte_norm in {"capital", "capitais"}:
            tipo = "capitais"
        else:
            raise _ErroConsulta(
                f"Recorte desconhecido: {recorte!r}. Use 'cidades', 'ufs' ou "
                "'capitais'."
            )
        semanas_produto = [
            linha[0]
            for linha in base.conexao.execute(
                "SELECT DISTINCT semana FROM precos WHERE produto = ? "
                "ORDER BY semana",
                (codigo,),
            )
        ]
        if not semanas_produto:
            raise _sem_dado(base, codigo, None, None, None)
        semana_atual = _resolver_semana(base, semana) or semanas_produto[-1]
        if semana_atual not in semanas_produto:
            raise _sem_dado(base, codigo, None, None, semana_atual)
        anteriores = [item for item in semanas_produto if item < semana_atual]
        if not anteriores:
            raise _ErroConsulta(
                "A base só guarda uma semana deste produto "
                f"({semana_atual}); ainda não há semana anterior para comparar."
            )
        semana_anterior = anteriores[-1]
        linhas = _reduzir_semana(
            _linhas_produto(
                base, produto=codigo, semanas=[semana_anterior, semana_atual]
            )
        )
        capitais = set()
        if tipo == "capitais":
            for uf_capital, nome in CAPITAIS.items():
                municipio = _resolver_cidade(nome, uf_capital)
                capitais.add(municipio.codigo_ibge)

        def chave_grupo(linha: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
            if tipo == "ufs":
                return linha["uf"], {"uf": linha["uf"]}
            if tipo == "capitais" and linha["codigo_ibge"] not in capitais:
                return None
            return linha["codigo_ibge"], {
                "municipio": linha["municipio"],
                "uf": linha["uf"],
                "codigo_ibge": linha["codigo_ibge"],
                "capital": linha["codigo_ibge"] in capitais,
            }

        grupos: dict[str, dict[str, Any]] = {}
        for linha in linhas:
            identificado = chave_grupo(linha)
            if identificado is None:
                continue
            chave, descricao = identificado
            grupo = grupos.setdefault(
                chave,
                {"descricao": descricao, "atual": [], "anterior": []},
            )
            grupo["atual" if linha["semana"] == semana_atual else "anterior"].append(
                linha
            )
        comparacoes: list[dict[str, Any]] = []
        excluidos = 0
        for grupo in grupos.values():
            atual, anterior = grupo["atual"], grupo["anterior"]
            if len(atual) < amostra_minima_ok or len(anterior) < amostra_minima_ok:
                excluidos += 1
                continue
            stats_atual = _stats_precos([linha["preco"] for linha in atual])
            stats_anterior = _stats_precos([linha["preco"] for linha in anterior])
            diferenca = stats_atual["media"] - stats_anterior["media"]
            precos_atual = {linha["cnpj"]: linha["preco"] for linha in atual}
            precos_anterior = {linha["cnpj"]: linha["preco"] for linha in anterior}
            comuns = sorted(set(precos_atual) & set(precos_anterior))
            pareada = None
            if comuns:
                media_atual = statistics.fmean(precos_atual[c] for c in comuns)
                media_anterior = statistics.fmean(
                    precos_anterior[c] for c in comuns
                )
                pareada = {
                    "revendas_nas_duas_semanas": len(comuns),
                    "diferenca_media_rs": round(media_atual - media_anterior, 3),
                    "diferenca_media_pct": round(
                        100 * (media_atual - media_anterior) / media_anterior, 2
                    ),
                }
            comparacoes.append(
                {
                    **grupo["descricao"],
                    "media_atual": stats_atual["media"],
                    "mediana_atual": stats_atual["mediana"],
                    "amostra_atual": len(atual),
                    "media_anterior": stats_anterior["media"],
                    "mediana_anterior": stats_anterior["mediana"],
                    "amostra_anterior": len(anterior),
                    "diferenca_rs": round(diferenca, 3),
                    "diferenca_pct": round(
                        100 * diferenca / stats_anterior["media"], 2
                    ),
                    "comparacao_pareada": pareada,
                }
            )
        if not comparacoes:
            raise _ErroConsulta(
                "Nenhum recorte tem amostra suficiente nas duas semanas "
                f"(mínimo de {amostra_minima_ok} preços em cada uma) para "
                "ranquear a variação sem transformar amostra pequena em manchete.",
                recortes_excluidos=excluidos,
            )
        altas = sorted(
            comparacoes, key=lambda item: item["diferenca_pct"], reverse=True
        )[:limite_ok]
        quedas = sorted(comparacoes, key=lambda item: item["diferenca_pct"])[
            :limite_ok
        ]
        intervalo = (
            date.fromisoformat(semana_atual) - date.fromisoformat(semana_anterior)
        ).days
        resposta: dict[str, Any] = {
            "produto": _produto_dict(codigo),
            "recorte": tipo,
            "semana_referencia": semana_atual,
            "semana_comparada": semana_anterior,
            "intervalo_dias": intervalo,
            "amostra_minima": amostra_minima_ok,
            "recortes_comparados": len(comparacoes),
            "recortes_excluidos_amostra_pequena": excluidos,
            "maiores_altas": altas,
            "maiores_quedas": quedas,
            "observacao": (
                "Variação entre médias de amostras semanais; a composição de "
                "postos pesquisados pode mudar. A comparação pareada mostra a "
                "variação só nas revendas presentes nas duas semanas."
            ),
            "fonte": montar_fonte(
                semana_referencia=semana_atual,
                datas_coleta=[linha["data_coleta"] for linha in linhas],
                amostra=len(linhas),
                metodo=METODO_HISTORICO,
            ),
        }
        if intervalo != 7:
            resposta["alertas"] = [
                f"A semana anterior guardada está a {intervalo} dias, não a 7; "
                "a variação cobre esse intervalo."
            ]
        return resposta

    return _com_base(caminho_base, consultar)


# ------------------------------------------------- onde caiu o preço

METODO_ONDE_CAIU = (
    "Comparação pareada entre duas semanas de referência: só entram revendas "
    "presentes nas duas semanas (um preço por revenda e semana, o da coleta "
    "mais recente), para a mudança de composição da amostra não virar "
    "variação de preço. Cidades só ranqueiam com amostra pareada maior ou "
    "igual à mínima declarada. Média e mediana simples, sem peso por volume "
    "vendido."
)


def _fmt_pct_cartao(valor: float) -> str:
    sinal = "+" if valor > 0 else ""
    return f"{sinal}{valor:.1f}".replace(".", ",") + "%"


def _montar_cartao_onde_caiu(
    *,
    produto: str,
    uf: str | None,
    semana: str,
    semana_anterior: str,
    cidades_quedas: list[dict[str, Any]],
    cidades_altas: list[dict[str, Any]],
    postos_quedas: list[dict[str, Any]],
    postos_comparados: int,
    cidades_comparadas: int,
) -> str:
    """Cartão semanal de quedas e altas, sempre dentro do limite.

    Entram as maiores quedas de cidade e a maior alta; se não couber, o
    cartão encurta a lista — semana, amostra e fonte nunca saem. Sem
    linguagem de recomendação: é o retrato da variação entre pesquisados.
    """
    dia = date.fromisoformat(semana).strftime("%d/%m/%Y")
    dia_anterior = date.fromisoformat(semana_anterior).strftime("%d/%m/%Y")
    rotulo = _ROTULO_CURTO_CARTAO[produto]
    onde = f" em {uf}" if uf else ""
    cabecalho = [
        f"⛽ Onde caiu o preço: {rotulo}{onde} — semana de {dia} "
        f"(contra {dia_anterior})"
    ]
    rodape = [
        f"Amostra: {postos_comparados} revenda(s) presente(s) nas duas "
        f"semanas, em {cidades_comparadas} cidade(s) comparada(s).",
        "Fonte: ANP (Levantamento de Preços de Combustíveis).",
        "Variação entre os pesquisados, sem recomendação de posto nem de "
        "combustível.",
        f"{URL_VITRINE} · {URL_PROJETO}",
    ]

    def linha_cidade(item: dict[str, Any]) -> str:
        return (
            f"• {item['municipio']}/{item['uf']}: "
            f"{_fmt_pct_cartao(item['diferenca_pct'])} "
            f"(média {_fmt_preco_cartao(item['media_anterior'])} → "
            f"{_fmt_preco_cartao(item['media_atual'])}, "
            f"{item['amostra_pareada']} revendas)"
        )

    def montar(n_quedas: int, n_altas: int) -> str:
        linhas = list(cabecalho)
        quedas = [c for c in cidades_quedas if c["diferenca_pct"] < 0][:n_quedas]
        altas = [c for c in cidades_altas if c["diferenca_pct"] > 0][:n_altas]
        if quedas:
            linhas.append("Maiores quedas por cidade:")
            linhas.extend(linha_cidade(c) for c in quedas)
        if altas:
            linhas.append("Maior alta por cidade:")
            linhas.extend(linha_cidade(c) for c in altas)
        if not quedas and not altas and postos_quedas:
            posto = postos_quedas[0]
            linhas.append(
                f"Maior queda por revenda: {posto['municipio']}/{posto['uf']} "
                f"{_fmt_pct_cartao(posto['diferenca_pct'])} "
                f"({_fmt_preco_cartao(posto['preco_anterior'])} → "
                f"{_fmt_preco_cartao(posto['preco_atual'])})"
            )
        linhas.extend(rodape)
        return "\n".join(linhas)

    for n_quedas, n_altas in ((3, 1), (2, 1), (1, 1), (1, 0), (0, 0)):
        cartao = montar(n_quedas, n_altas)
        if len(cartao) <= LIMITE_CARACTERES_CARTAO:
            return cartao
    return cartao


def onde_caiu_o_preco(
    produto: str = "gasolina",
    uf: str | None = None,
    limite: int = 5,
    semana: str | None = None,
    amostra_minima: int = AMOSTRA_PEQUENA,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Onde o preço mais caiu (e subiu) na semana: cidades, postos e cartão.

    Conteúdo semanal compartilhável: maiores quedas e altas por cidade e
    por revenda, só com revendas presentes nas duas semanas comparadas
    (pareado por CNPJ), amostra e semanas declaradas e um cartão curto
    pronto para WhatsApp/redes com a fonte ANP. Sem recomendação de posto
    nem de combustível: variação passada entre pesquisados não promete a
    semana seguinte.
    """

    def consultar(base: _Base) -> dict[str, Any]:
        codigo = _resolver_produto(produto)
        limite_ok = _validar_limite(limite)
        amostra_minima_ok = _validar_amostra_minima(amostra_minima)
        uf_norm = (uf or "").strip().upper() or None
        if uf_norm and uf_norm not in UFS:
            raise _ErroConsulta(
                f"UF inválida: {uf!r}. Use a sigla de um estado, como 'ES'."
            )
        semanas_produto = [
            linha[0]
            for linha in base.conexao.execute(
                "SELECT DISTINCT semana FROM precos WHERE produto = ?"
                + (" AND uf = ?" if uf_norm else "")
                + " ORDER BY semana",
                (codigo, uf_norm) if uf_norm else (codigo,),
            )
        ]
        if not semanas_produto:
            raise _sem_dado(base, codigo, None, uf_norm, None)
        semana_atual = _resolver_semana(base, semana) or semanas_produto[-1]
        if semana_atual not in semanas_produto:
            raise _sem_dado(base, codigo, None, uf_norm, semana_atual)
        anteriores = [item for item in semanas_produto if item < semana_atual]
        if not anteriores:
            raise _ErroConsulta(
                "A base só guarda uma semana deste produto"
                + (f" em {uf_norm}" if uf_norm else "")
                + f" ({semana_atual}); ainda não há semana anterior para "
                "comparar onde o preço caiu."
            )
        semana_anterior = anteriores[-1]
        linhas = _reduzir_semana(
            _linhas_produto(
                base,
                produto=codigo,
                uf=uf_norm,
                semanas=[semana_anterior, semana_atual],
            )
        )
        atual = {l["cnpj"]: l for l in linhas if l["semana"] == semana_atual}
        anterior = {
            l["cnpj"]: l for l in linhas if l["semana"] == semana_anterior
        }
        pareados = sorted(set(atual) & set(anterior))
        if not pareados:
            raise _ErroConsulta(
                "Nenhuma revenda pesquisada aparece nas duas semanas "
                f"({semana_anterior} e {semana_atual})"
                + (f" em {uf_norm}" if uf_norm else "")
                + " para este produto; sem revenda em comum não há variação "
                "pareada para mostrar, e nada é estimado."
            )

        postos: list[dict[str, Any]] = []
        por_cidade: dict[str, dict[str, Any]] = {}
        for cnpj in pareados:
            agora, antes = atual[cnpj], anterior[cnpj]
            diferenca = agora["preco"] - antes["preco"]
            postos.append(
                {
                    "revenda": agora["revenda"],
                    "bandeira": agora["bandeira"],
                    "bandeira_branca": bool(agora["bandeira_branca"]),
                    "cnpj": cnpj,
                    "municipio": agora["municipio"],
                    "uf": agora["uf"],
                    "codigo_ibge": agora["codigo_ibge"],
                    "preco_anterior": round(antes["preco"], 3),
                    "preco_atual": round(agora["preco"], 3),
                    "diferenca_rs": round(diferenca, 3),
                    "diferenca_pct": round(100 * diferenca / antes["preco"], 2),
                    "data_coleta_anterior": antes["data_coleta"],
                    "data_coleta_atual": agora["data_coleta"],
                    "cruzamento_sugerido": cruzamento_sugerido(cnpj),
                }
            )
            cidade = por_cidade.setdefault(
                agora["codigo_ibge"],
                {
                    "municipio": agora["municipio"],
                    "uf": agora["uf"],
                    "codigo_ibge": agora["codigo_ibge"],
                    "precos_atual": [],
                    "precos_anterior": [],
                },
            )
            cidade["precos_atual"].append(agora["preco"])
            cidade["precos_anterior"].append(antes["preco"])

        # Amostra total de cada cidade em cada semana, para declarar o
        # quanto da amostra entrou na comparação pareada.
        totais: dict[tuple[str, str], int] = {}
        for linha in linhas:
            chave = (linha["codigo_ibge"], linha["semana"])
            totais[chave] = totais.get(chave, 0) + 1

        cidades: list[dict[str, Any]] = []
        excluidas = 0
        for cidade in por_cidade.values():
            amostra_pareada = len(cidade["precos_atual"])
            if amostra_pareada < amostra_minima_ok:
                excluidas += 1
                continue
            stats_atual = _stats_precos(cidade["precos_atual"])
            stats_anterior = _stats_precos(cidade["precos_anterior"])
            diferenca = stats_atual["media"] - stats_anterior["media"]
            cidades.append(
                {
                    "municipio": cidade["municipio"],
                    "uf": cidade["uf"],
                    "codigo_ibge": cidade["codigo_ibge"],
                    "media_anterior": stats_anterior["media"],
                    "media_atual": stats_atual["media"],
                    "mediana_anterior": stats_anterior["mediana"],
                    "mediana_atual": stats_atual["mediana"],
                    "diferenca_rs": round(diferenca, 3),
                    "diferenca_pct": round(
                        100 * diferenca / stats_anterior["media"], 2
                    ),
                    "amostra_pareada": amostra_pareada,
                    "amostra_anterior": totais.get(
                        (cidade["codigo_ibge"], semana_anterior), 0
                    ),
                    "amostra_atual": totais.get(
                        (cidade["codigo_ibge"], semana_atual), 0
                    ),
                }
            )

        def ranquear(
            itens: list[dict[str, Any]], reverso: bool
        ) -> list[dict[str, Any]]:
            ordenados = sorted(
                itens,
                key=lambda item: (
                    item["diferenca_pct"],
                    item["diferenca_rs"],
                    item.get("municipio", ""),
                    item.get("revenda", ""),
                ),
                reverse=reverso,
            )[:limite_ok]
            return [
                {"posicao": posicao, **item}
                for posicao, item in enumerate(ordenados, start=1)
            ]

        cidades_quedas = ranquear(cidades, reverso=False)
        cidades_altas = ranquear(cidades, reverso=True)
        postos_quedas = ranquear(postos, reverso=False)
        postos_altas = ranquear(postos, reverso=True)
        intervalo = (
            date.fromisoformat(semana_atual)
            - date.fromisoformat(semana_anterior)
        ).days
        cartao = _montar_cartao_onde_caiu(
            produto=codigo,
            uf=uf_norm,
            semana=semana_atual,
            semana_anterior=semana_anterior,
            cidades_quedas=cidades_quedas,
            cidades_altas=cidades_altas,
            postos_quedas=postos_quedas,
            postos_comparados=len(pareados),
            cidades_comparadas=len(cidades),
        )
        resposta: dict[str, Any] = {
            "produto": _produto_dict(codigo),
            "recorte": {"tipo": "uf", "uf": uf_norm} if uf_norm else {"tipo": "brasil"},
            "semana_referencia": semana_atual,
            "semana_comparada": semana_anterior,
            "intervalo_dias": intervalo,
            "amostra_minima_cidade": amostra_minima_ok,
            "postos_comparados": len(pareados),
            "postos_sem_par": len(atual) + len(anterior) - 2 * len(pareados),
            "cidades_comparadas": len(cidades),
            "cidades_excluidas_amostra_pequena": excluidas,
            "cidades_maiores_quedas": cidades_quedas,
            "cidades_maiores_altas": cidades_altas,
            "postos_maiores_quedas": postos_quedas,
            "postos_maiores_altas": postos_altas,
            "cartao_compartilhavel": cartao,
            "caracteres_cartao": len(cartao),
            "limite_caracteres_cartao": LIMITE_CARACTERES_CARTAO,
            "observacao": (
                "Variação pareada entre as duas semanas, só nas revendas "
                "presentes nas duas; cidade fora do ranking por amostra "
                "pareada pequena vem contada, nunca estimada. É o retrato "
                "do que já aconteceu entre os pesquisados, sem recomendação "
                "de posto nem de combustível."
            ),
            "fonte": montar_fonte(
                semana_referencia=semana_atual,
                datas_coleta=[linha["data_coleta"] for linha in linhas],
                amostra=len(pareados),
                metodo=METODO_ONDE_CAIU,
            ),
        }
        alertas: list[str] = []
        if intervalo != 7:
            alertas.append(
                f"A semana anterior guardada está a {intervalo} dias, não a "
                "7; a variação cobre esse intervalo."
            )
        if not cidades:
            alertas.append(
                "Nenhuma cidade alcançou a amostra pareada mínima de "
                f"{amostra_minima_ok} revendas; o ranking de cidades vem "
                "vazio e só o de revendas é mostrado."
            )
        if alertas:
            resposta["alertas"] = alertas
        return resposta

    return _com_base(caminho_base, consultar)


# ---------------------------------------------------------------- comparações e rankings

METODO_COMPARACAO = (
    "Comparação na mesma semana de referência, com um preço por revenda "
    "(coleta mais recente da semana) e média/mediana simples, sem peso por "
    "volume vendido. Ranking só inclui recortes com amostra maior ou igual "
    "à amostra mínima declarada; recortes menores aparecem sinalizados e "
    "fora do ranking, nunca como se fossem censo."
)


def _validar_amostra_minima(amostra_minima: int) -> int:
    try:
        valor = int(amostra_minima)
    except (TypeError, ValueError):
        raise _ErroConsulta(f"Amostra mínima inválida: {amostra_minima!r}.")
    if not 1 <= valor <= 100:
        raise _ErroConsulta("Amostra mínima fora da faixa: use de 1 a 100.")
    return valor


def _capitais_por_codigo() -> dict[str, Municipio]:
    return {
        municipio.codigo_ibge: municipio
        for uf, nome in CAPITAIS.items()
        for municipio in [_resolver_cidade(nome, uf)]
    }


def _semana_produto(base: _Base, produto: str, semana: str | None) -> str:
    semanas = [
        linha[0]
        for linha in base.conexao.execute(
            "SELECT DISTINCT semana FROM precos WHERE produto = ? ORDER BY semana",
            (produto,),
        )
    ]
    if not semanas:
        raise _sem_dado(base, produto, None, None, None)
    pedida = _resolver_semana(base, semana)
    if pedida is not None and pedida not in semanas:
        raise _sem_dado(base, produto, None, None, pedida)
    return pedida or semanas[-1]


def _linhas_semana(
    base: _Base,
    *,
    produto: str,
    semana: str,
    codigo_ibge: str | None = None,
    uf: str | None = None,
) -> list[dict[str, Any]]:
    return _reduzir_semana(
        _linhas_produto(
            base, produto=produto, codigo_ibge=codigo_ibge, uf=uf,
            semanas=[semana],
        )
    )


def _diferenca(valor: float, referencia: float) -> dict[str, Any]:
    diferenca = valor - referencia
    return {
        "diferenca_rs": round(diferenca, 3),
        "diferenca_pct": round(100 * diferenca / referencia, 2)
        if referencia
        else None,
    }


def _resumo_grupo(
    linhas: list[dict[str, Any]], amostra_minima: int
) -> dict[str, Any]:
    return {
        **_estatisticas(linhas),
        "amostra_pequena": len(linhas) < AMOSTRA_PEQUENA,
        "elegivel_ranking": len(linhas) >= amostra_minima,
    }


def _posto_mais_barato(linhas: list[dict[str, Any]]) -> dict[str, Any]:
    return _posto_dict(min(linhas, key=lambda linha: linha["preco"]))


def comparar_cidades(
    produto: str,
    cidades: list[str],
    semana: str | None = None,
    amostra_minima: int = AMOSTRA_PEQUENA,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Duas ou mais cidades lado a lado, na mesma semana e produto."""

    def consultar(base: _Base) -> dict[str, Any]:
        codigo = _resolver_produto(produto)
        amostra_minima_ok = _validar_amostra_minima(amostra_minima)
        entradas = cidades
        if isinstance(entradas, str):
            entradas = [parte.strip() for parte in entradas.split(";") if parte.strip()]
        if not isinstance(entradas, (list, tuple)) or not 2 <= len(entradas) <= 10:
            raise _ErroConsulta(
                "Informe de 2 a 10 cidades para comparar, cada uma com UF "
                "(ex.: ['São Paulo, SP', 'Rio de Janeiro, RJ'])."
            )
        resolvidas: list[Municipio] = []
        falhas: list[dict[str, Any]] = []
        alertas: list[str] = []
        vistos: set[str] = set()
        for entrada in entradas:
            if not isinstance(entrada, str) or not entrada.strip():
                falhas.append({"entrada": entrada, "motivo": "Cidade vazia ou inválida."})
                continue
            try:
                municipio = _resolver_cidade(entrada, None)
            except _ErroConsulta as erro:
                falha: dict[str, Any] = {"entrada": entrada, "motivo": erro.mensagem}
                falha.update(erro.extras)
                falhas.append(falha)
                continue
            if municipio.codigo_ibge in vistos:
                alertas.append(
                    f"{municipio.nome}/{municipio.uf} foi informada mais de uma "
                    "vez e entrou uma só na comparação."
                )
                continue
            vistos.add(municipio.codigo_ibge)
            resolvidas.append(municipio)
        if len(resolvidas) < 2:
            raise _ErroConsulta(
                "Não deu para comparar: menos de duas cidades foram resolvidas. "
                "Confira os nomes e informe a UF de cada uma.",
                cidades_nao_resolvidas=falhas,
            )
        semana_usada = _semana_produto(base, codigo, semana)
        capitais = _capitais_por_codigo()
        comparadas: list[dict[str, Any]] = []
        sem_dado: list[dict[str, Any]] = []
        todas_linhas: list[dict[str, Any]] = []
        for municipio in resolvidas:
            linhas = _linhas_semana(
                base, produto=codigo, semana=semana_usada,
                codigo_ibge=municipio.codigo_ibge,
            )
            if not linhas:
                sem_dado.append(
                    {
                        "municipio": municipio.nome,
                        "uf": municipio.uf,
                        "codigo_ibge": municipio.codigo_ibge,
                        "motivo": (
                            "Sem preço deste produto na semana comparada: a "
                            "cidade não está na amostra da ANP para ele."
                        ),
                    }
                )
                continue
            todas_linhas.extend(linhas)
            comparadas.append(
                {
                    "municipio": municipio.nome,
                    "uf": municipio.uf,
                    "codigo_ibge": municipio.codigo_ibge,
                    "capital": municipio.codigo_ibge in capitais,
                    **_resumo_grupo(linhas, amostra_minima_ok),
                    "posto_mais_barato": _posto_mais_barato(linhas),
                }
            )
        if len(comparadas) < 2:
            raise _ErroConsulta(
                "Não deu para comparar na mesma semana: menos de duas cidades "
                "têm preço deste produto nela. Nada foi estimado para as demais.",
                semana_referencia=semana_usada,
                cidades_com_dado=[
                    f"{item['municipio']}/{item['uf']}" for item in comparadas
                ],
                cidades_sem_dado=sem_dado,
                cidades_nao_resolvidas=falhas,
            )
        comparadas.sort(key=lambda item: item["media"])
        elegiveis = [item for item in comparadas if item["elegivel_ranking"]]
        for posicao, item in enumerate(elegiveis, start=1):
            item["posicao_ranking"] = posicao
        menor_media = comparadas[0]["media"]
        for item in comparadas:
            item.setdefault("posicao_ranking", None)
            item["diferenca_vs_menor_media"] = _diferenca(item["media"], menor_media)
        pequenas = [
            f"{item['municipio']}/{item['uf']} ({item['amostra_postos']})"
            for item in comparadas
            if item["amostra_pequena"]
        ]
        if pequenas:
            alertas.append(
                "Amostra pequena em " + ", ".join(pequenas) + " revenda(s); "
                "essas médias são indicativas."
            )
        fora_ranking = [
            f"{item['municipio']}/{item['uf']}"
            for item in comparadas
            if not item["elegivel_ranking"]
        ]
        if fora_ranking:
            alertas.append(
                "Fora do ranking por amostra menor que "
                f"{amostra_minima_ok}: " + ", ".join(fora_ranking) + "."
            )
        if not elegiveis:
            alertas.append(
                "Nenhuma cidade atinge a amostra mínima; não há ranking, só "
                "as médias observadas lado a lado."
            )
        falhas_parciais = [
            f"{item['municipio']}/{item['uf']}: sem dado na semana comparada."
            for item in sem_dado
        ] + [
            f"{item['entrada']}: {item['motivo']}" for item in falhas
        ]
        cruzamentos = {
            item["posto_mais_barato"]["cnpj"]: item["posto_mais_barato"][
                "cruzamento_sugerido"
            ]
            for item in comparadas
        }
        resposta: dict[str, Any] = {
            "produto": _produto_dict(codigo),
            "semana_referencia": semana_usada,
            "amostra_minima_ranking": amostra_minima_ok,
            "cidades": comparadas,
            "mais_barata_elegivel": (
                {
                    "municipio": elegiveis[0]["municipio"],
                    "uf": elegiveis[0]["uf"],
                    "media": elegiveis[0]["media"],
                    "amostra_postos": elegiveis[0]["amostra_postos"],
                }
                if elegiveis
                else None
            ),
            "mais_cara_elegivel": (
                {
                    "municipio": elegiveis[-1]["municipio"],
                    "uf": elegiveis[-1]["uf"],
                    "media": elegiveis[-1]["media"],
                    "amostra_postos": elegiveis[-1]["amostra_postos"],
                }
                if elegiveis
                else None
            ),
            "amplitude_entre_elegiveis": (
                _diferenca(elegiveis[-1]["media"], elegiveis[0]["media"])
                if len(elegiveis) >= 2
                else None
            ),
            "cidades_sem_dado": sem_dado,
            "cidades_nao_resolvidas": falhas,
            "falhas_parciais": falhas_parciais,
            "cruzamentos_sugeridos": list(cruzamentos.values()),
            "observacao": (
                "Comparação das médias da amostra semanal da ANP na mesma "
                "semana; a composição de postos pesquisados muda entre "
                "cidades e semanas."
            ),
            "fonte": montar_fonte(
                semana_referencia=semana_usada,
                datas_coleta=[linha["data_coleta"] for linha in todas_linhas],
                amostra=len(todas_linhas),
                metodo=METODO_COMPARACAO,
            ),
        }
        if alertas:
            resposta["alertas"] = alertas
        return resposta

    return _com_base(caminho_base, consultar)


def ranking_ufs_capitais(
    produto: str,
    recorte: str = "capitais",
    cidade: str | None = None,
    uf: str | None = None,
    limite: int = 5,
    semana: str | None = None,
    amostra_minima: int = AMOSTRA_PEQUENA,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Ranking do produto por capitais e/ou UFs, com a posição da cidade."""

    def consultar(base: _Base) -> dict[str, Any]:
        codigo = _resolver_produto(produto)
        limite_ok = _validar_limite(limite)
        amostra_minima_ok = _validar_amostra_minima(amostra_minima)
        recorte_norm = normalizar_nome(recorte or "").lower()
        if recorte_norm in {"capital", "capitais"}:
            tipos = ["capitais"]
        elif recorte_norm in {"uf", "ufs", "estado", "estados"}:
            tipos = ["ufs"]
        elif recorte_norm in {"ambos", "todos", "ufs_e_capitais"}:
            tipos = ["capitais", "ufs"]
        else:
            raise _ErroConsulta(
                f"Recorte desconhecido: {recorte!r}. Use 'capitais', 'ufs' "
                "ou 'ambos'."
            )
        semana_usada = _semana_produto(base, codigo, semana)
        linhas_todas = _linhas_semana(base, produto=codigo, semana=semana_usada)
        capitais = _capitais_por_codigo()

        def montar_ranking(tipo: str) -> dict[str, Any]:
            grupos: dict[str, dict[str, Any]] = {}
            for linha in linhas_todas:
                if tipo == "capitais":
                    if linha["codigo_ibge"] not in capitais:
                        continue
                    chave = linha["codigo_ibge"]
                    descricao = {
                        "municipio": linha["municipio"],
                        "uf": linha["uf"],
                        "codigo_ibge": linha["codigo_ibge"],
                        "capital": True,
                    }
                else:
                    chave = linha["uf"]
                    descricao = {
                        "uf": linha["uf"],
                        "capital": CAPITAIS.get(linha["uf"]),
                    }
                grupo = grupos.setdefault(
                    chave, {"descricao": descricao, "linhas": []}
                )
                grupo["linhas"].append(linha)
            entradas: list[dict[str, Any]] = []
            for grupo in grupos.values():
                linhas = grupo["linhas"]
                entradas.append(
                    {
                        **grupo["descricao"],
                        **_resumo_grupo(linhas, amostra_minima_ok),
                        "municipios_amostrados": len(
                            {linha["codigo_ibge"] for linha in linhas}
                        ),
                    }
                )
            elegiveis = sorted(
                (item for item in entradas if item["elegivel_ranking"]),
                key=lambda item: item["media"],
            )
            for posicao, item in enumerate(elegiveis, start=1):
                item["posicao"] = posicao
            excluidos = sorted(
                (item for item in entradas if not item["elegivel_ranking"]),
                key=lambda item: item["media"],
            )
            for item in excluidos:
                item["posicao"] = None
            return {
                "criterio": (
                    "média simples do recorte, da menor para a maior; só "
                    f"recortes com pelo menos {amostra_minima_ok} preços"
                ),
                "ranking": elegiveis,
                "excluidos_amostra_pequena": excluidos,
                "recortes_avaliados": len(entradas),
                "recortes_no_ranking": len(elegiveis),
                "extremos": {
                    "mais_baratos": elegiveis[:limite_ok],
                    "mais_caros": list(reversed(elegiveis[-limite_ok:])),
                },
            }

        rankings = {tipo: montar_ranking(tipo) for tipo in tipos}
        alertas: list[str] = []
        for tipo, ranking in rankings.items():
            excluidos = ranking["excluidos_amostra_pequena"]
            if excluidos:
                alertas.append(
                    f"{len(excluidos)} recorte(s) de {tipo} ficaram fora do "
                    f"ranking por amostra menor que {amostra_minima_ok}; "
                    "eles vêm listados, sinalizados e sem posição."
                )
            if not ranking["ranking"]:
                alertas.append(
                    f"Nenhum recorte de {tipo} atinge a amostra mínima nesta "
                    "semana; não há ranking para afirmar."
                )
        falhas_parciais: list[str] = []
        cidade_resposta: dict[str, Any] | None = None
        linhas_fonte: dict[str, dict[str, Any]] = {}
        if "ufs" in tipos or "ambos" in tipos:
            linhas_fonte = {linha["cnpj"]: linha for linha in linhas_todas}
        else:
            linhas_fonte = {
                linha["cnpj"]: linha
                for linha in linhas_todas
                if linha["codigo_ibge"] in capitais
            }
        if cidade:
            municipio = _resolver_cidade(cidade, uf)
            linhas_cidade = _linhas_semana(
                base, produto=codigo, semana=semana_usada,
                codigo_ibge=municipio.codigo_ibge,
            )
            for linha in linhas_cidade:
                linhas_fonte[linha["cnpj"]] = linha
            posicoes: dict[str, Any] = {}
            if "capitais" in rankings:
                entrada = next(
                    (
                        item
                        for item in rankings["capitais"]["ranking"]
                        if item["codigo_ibge"] == municipio.codigo_ibge
                    ),
                    None,
                )
                if municipio.codigo_ibge not in capitais:
                    posicoes["capitais"] = None
                    falhas_parciais.append(
                        f"{municipio.nome}/{municipio.uf} não é capital; "
                        "não entra no ranking de capitais."
                    )
                elif entrada is None:
                    posicoes["capitais"] = None
                    falhas_parciais.append(
                        f"{municipio.nome}/{municipio.uf} ficou fora do "
                        "ranking de capitais por amostra pequena ou sem dado."
                    )
                else:
                    posicoes["capitais"] = {
                        "posicao": entrada["posicao"],
                        "de": rankings["capitais"]["recortes_no_ranking"],
                    }
            if "ufs" in rankings:
                entrada_uf = next(
                    (
                        item
                        for item in rankings["ufs"]["ranking"]
                        if item["uf"] == municipio.uf
                    ),
                    None,
                )
                posicoes["ufs"] = (
                    {
                        "posicao": entrada_uf["posicao"],
                        "de": rankings["ufs"]["recortes_no_ranking"],
                    }
                    if entrada_uf
                    else None
                )
                if entrada_uf is None:
                    falhas_parciais.append(
                        f"A UF {municipio.uf} ficou fora do ranking de UFs "
                        "por amostra pequena ou sem dado."
                    )
            media_nacional = statistics.fmean(
                linha["preco"] for linha in linhas_todas
            )
            if linhas_cidade:
                stats_cidade = _resumo_grupo(linhas_cidade, amostra_minima_ok)
                cidade_resposta = {
                    "municipio": municipio.nome,
                    "uf": municipio.uf,
                    "codigo_ibge": municipio.codigo_ibge,
                    "capital": municipio.codigo_ibge in capitais,
                    "disponivel": True,
                    **stats_cidade,
                    "posicoes": posicoes,
                    "diferenca_vs_media_nacional": _diferenca(
                        stats_cidade["media"], media_nacional
                    ),
                }
                if stats_cidade["amostra_pequena"]:
                    alertas.append(
                        f"Amostra pequena em {municipio.nome}/{municipio.uf} "
                        f"({len(linhas_cidade)} revenda(s)); a posição e a "
                        "média da cidade são indicativas."
                    )
            else:
                cidade_resposta = {
                    "municipio": municipio.nome,
                    "uf": municipio.uf,
                    "codigo_ibge": municipio.codigo_ibge,
                    "capital": municipio.codigo_ibge in capitais,
                    "disponivel": False,
                    "motivo": (
                        "Sem preço deste produto na semana do ranking: a "
                        "cidade não está na amostra da ANP para ele."
                    ),
                    "posicoes": posicoes,
                }
                falhas_parciais.append(
                    f"{municipio.nome}/{municipio.uf}: sem dado na semana "
                    "do ranking."
                )
        resposta: dict[str, Any] = {
            "produto": _produto_dict(codigo),
            "recorte": tipos[0] if len(tipos) == 1 else "ambos",
            "semana_referencia": semana_usada,
            "amostra_minima_ranking": amostra_minima_ok,
            "media_nacional_amostra": round(
                statistics.fmean(linha["preco"] for linha in linhas_todas), 3
            ),
            "rankings": rankings,
            "cidade": cidade_resposta,
            "falhas_parciais": falhas_parciais,
            "observacao": (
                "Ranking das médias da amostra semanal da ANP. Média de UF "
                "resume só os municípios pesquisados nela, não o estado "
                "inteiro; recorte com amostra pequena fica fora do ranking."
            ),
            "fonte": montar_fonte(
                semana_referencia=semana_usada,
                datas_coleta=[
                    linha["data_coleta"] for linha in linhas_fonte.values()
                ],
                amostra=len(linhas_fonte),
                metodo=METODO_COMPARACAO,
            ),
        }
        if alertas:
            resposta["alertas"] = alertas
        return resposta

    return _com_base(caminho_base, consultar)



def _numero_positivo(nome: str, valor: Any, maximo: float) -> float:
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        raise _ErroConsulta(f"{nome} inválido: {valor!r}. Use um número positivo.")
    if not 0 < numero <= maximo:
        raise _ErroConsulta(
            f"{nome} fora da faixa: {valor!r}. Use um número maior que zero "
            f"e de até {maximo:g}."
        )
    return numero


def dispersao_local(
    produto: str,
    cidade: str,
    uf: str | None = None,
    litros_tanque: float = 40,
    litros_mes: float | None = None,
    quantidade_mes: float | None = None,
    semana: str | None = None,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Diferença entre o posto mais caro e o mais barato da cidade."""

    def consultar(base: _Base) -> dict[str, Any]:
        codigo = _resolver_produto(produto)
        recorte, codigo_ibge, _ = _recorte(cidade, uf, cidade_obrigatoria=True)
        tanque = _numero_positivo("litros_tanque", litros_tanque, 1000)
        if (
            litros_mes is not None
            and quantidade_mes is not None
            and float(litros_mes) != float(quantidade_mes)
        ):
            raise _ErroConsulta(
                "Informe só um de litros_mes e quantidade_mes, ou os dois "
                "com o mesmo valor."
            )
        quantidade_informada = (
            quantidade_mes if quantidade_mes is not None else litros_mes
        )
        semana_pedida = _resolver_semana(base, semana)
        semana_usada, linhas = _linhas(
            base, produto=codigo, semana=semana_pedida,
            codigo_ibge=codigo_ibge,
        )
        estatisticas = _estatisticas(linhas)
        precos = sorted(linha["preco"] for linha in linhas)
        ordenadas = sorted(linhas, key=lambda linha: linha["preco"])
        mais_barato = _posto_dict(ordenadas[0], 1)
        mais_caro = _posto_dict(ordenadas[-1], len(ordenadas))
        if len(precos) >= 2:
            p25, _mediana_q, p75 = statistics.quantiles(
                precos, n=4, method="inclusive"
            )
            desvio = statistics.stdev(precos)
        else:
            p25 = p75 = precos[0]
            desvio = None
        diferenca = estatisticas["maximo"] - estatisticas["minimo"]
        dispersao = {
            "diferenca_max_min_rs": round(diferenca, 3),
            "diferenca_sobre_minimo_pct": round(
                100 * diferenca / estatisticas["minimo"], 2
            )
            if estatisticas["minimo"]
            else None,
            "diferenca_sobre_mediana_pct": round(
                100 * diferenca / estatisticas["mediana"], 2
            )
            if estatisticas["mediana"]
            else None,
            "percentil_25": round(p25, 3),
            "percentil_75": round(p75, 3),
            "amplitude_interquartil_rs": round(p75 - p25, 3),
            "desvio_padrao_rs": round(desvio, 3) if desvio is not None else None,
            "coeficiente_variacao_pct": round(
                100 * desvio / estatisticas["media"], 2
            )
            if desvio is not None and estatisticas["media"]
            else None,
        }
        unidade = _produto_dict(codigo)["unidade"]
        if quantidade_informada is not None:
            quantidade_mes_ok = _numero_positivo(
                "quantidade_mes", quantidade_informada, 100000
            )
            origem_premissa = "quantidade mensal informada na consulta"
        elif codigo == "glp_p13":
            quantidade_mes_ok = 1.0
            origem_premissa = "premissa declarada: 1 botijão por mês"
        else:
            quantidade_mes_ok = 4 * tanque
            origem_premissa = (
                "premissa declarada: 4 tanques por mês, no tamanho de "
                "litros_tanque"
            )
        if len(linhas) < 2:
            economia: dict[str, Any] | None = None
            motivo_economia = (
                "Só uma revenda pesquisada na cidade e semana; não há "
                "dispersão nem economia potencial para estimar."
            )
        else:
            da_mediana = estatisticas["mediana"] - estatisticas["minimo"]
            economia = {
                "do_mais_caro_para_o_mais_barato": {
                    "diferenca_por_unidade_rs": round(diferenca, 3),
                    "por_tanque_rs": (
                        None if codigo == "glp_p13"
                        else round(diferenca * tanque, 2)
                    ),
                    "por_mes_rs": round(diferenca * quantidade_mes_ok, 2),
                },
                "da_mediana_para_o_mais_barato": {
                    "diferenca_por_unidade_rs": round(da_mediana, 3),
                    "por_tanque_rs": (
                        None if codigo == "glp_p13"
                        else round(da_mediana * tanque, 2)
                    ),
                    "por_mes_rs": round(da_mediana * quantidade_mes_ok, 2),
                },
                "premissas": {
                    "litros_tanque": tanque if codigo != "glp_p13" else None,
                    "quantidade_mes": quantidade_mes_ok,
                    "unidade": unidade,
                    "origem": origem_premissa,
                },
                "aviso": (
                    "Economia potencial bruta entre preços coletados, sem "
                    "custo de deslocamento, tempo ou diferença de serviço; "
                    "o posto mais barato é o mais barato entre os "
                    "pesquisados na semana."
                ),
            }
            motivo_economia = None
        cruzamentos = {
            posto["cnpj"]: posto["cruzamento_sugerido"]
            for posto in (mais_barato, mais_caro)
        }
        resposta: dict[str, Any] = {
            "produto": _produto_dict(codigo),
            "recorte": recorte,
            "semana_referencia": semana_usada,
            **estatisticas,
            "amostra_pequena": len(linhas) < AMOSTRA_PEQUENA,
            "dispersao": dispersao,
            "posto_mais_barato": mais_barato,
            "posto_mais_caro": mais_caro,
            "economia_potencial": economia,
            "cruzamentos_sugeridos": list(cruzamentos.values()),
            "observacao": (
                "A diferença entre extremos é sensível a um posto fora da "
                "curva; a amplitude interquartil mostra a dispersão da "
                "metade central dos preços pesquisados."
            ),
            "fonte": _fonte(semana_usada, linhas),
        }
        if motivo_economia:
            resposta["motivo_sem_economia"] = motivo_economia
        alertas = _alertas_amostra(len(linhas))
        if alertas:
            resposta["alertas"] = alertas
        return resposta

    return _com_base(caminho_base, consultar)


def bandeira_vs_branca(
    produto: str,
    cidade: str | None = None,
    uf: str | None = None,
    semana: str | None = None,
    amostra_minima: int = AMOSTRA_PEQUENA,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Bandeira branca contra bandeiradas, e preço por bandeira, no recorte."""

    def consultar(base: _Base) -> dict[str, Any]:
        codigo = _resolver_produto(produto)
        amostra_minima_ok = _validar_amostra_minima(amostra_minima)
        recorte, codigo_ibge, uf_recorte = _recorte(cidade, uf)
        semana_pedida = _resolver_semana(base, semana)
        semana_usada, linhas = _linhas(
            base, produto=codigo, semana=semana_pedida,
            codigo_ibge=codigo_ibge, uf=uf_recorte,
        )
        total = len(linhas)

        def resumo_grupo(grupo: list[dict[str, Any]]) -> dict[str, Any] | None:
            if not grupo:
                return None
            return {
                **_resumo_grupo(grupo, amostra_minima_ok),
                "participacao_amostra_pct": round(100 * len(grupo) / total, 2),
                "posto_mais_barato": _posto_mais_barato(grupo),
            }

        branca = [linha for linha in linhas if linha["bandeira_branca"]]
        bandeiradas = [linha for linha in linhas if not linha["bandeira_branca"]]
        resumo_branca = resumo_grupo(branca)
        resumo_bandeiradas = resumo_grupo(bandeiradas)
        falhas_parciais: list[str] = []
        alertas: list[str] = []
        if resumo_branca and resumo_bandeiradas:
            diferenca_media = resumo_branca["media"] - resumo_bandeiradas["media"]
            comparacao: dict[str, Any] | None = {
                "diferenca_media_branca_menos_bandeiradas": _diferenca(
                    resumo_branca["media"], resumo_bandeiradas["media"]
                ),
                "diferenca_mediana_branca_menos_bandeiradas": _diferenca(
                    resumo_branca["mediana"], resumo_bandeiradas["mediana"]
                ),
                "diferenca_minimo_branca_menos_bandeiradas": _diferenca(
                    resumo_branca["minimo"], resumo_bandeiradas["minimo"]
                ),
                "leitura": (
                    "branca_mais_barata_na_media"
                    if diferenca_media < 0
                    else "bandeiradas_mais_baratas_na_media"
                    if diferenca_media > 0
                    else "medias_iguais"
                ),
                "confianca_amostra": (
                    "adequada"
                    if len(branca) >= amostra_minima_ok
                    and len(bandeiradas) >= amostra_minima_ok
                    else "baixa_amostra_pequena"
                ),
            }
            if comparacao["confianca_amostra"] != "adequada":
                alertas.append(
                    "Um dos grupos tem amostra menor que "
                    f"{amostra_minima_ok} (branca: {len(branca)}, "
                    f"bandeiradas: {len(bandeiradas)}); a diferença é "
                    "indicativa, não conclusão sobre bandeira."
                )
        else:
            comparacao = None
            faltante = "bandeira branca" if not branca else "bandeiradas"
            falhas_parciais.append(
                f"Sem revenda de {faltante} na amostra deste recorte e "
                "semana; não há comparação para fazer."
            )
        por_chave: dict[str, list[dict[str, Any]]] = {}
        for linha in linhas:
            chave = normalizar_nome(linha["bandeira"]).upper()
            por_chave.setdefault(chave, []).append(linha)
        por_bandeira: list[dict[str, Any]] = []
        for grupo in por_chave.values():
            nomes: dict[str, int] = {}
            for linha in grupo:
                nomes[linha["bandeira"]] = nomes.get(linha["bandeira"], 0) + 1
            nome = max(nomes, key=lambda item: nomes[item])
            por_bandeira.append(
                {
                    "bandeira": nome,
                    "bandeira_branca": all(
                        bool(linha["bandeira_branca"]) for linha in grupo
                    ),
                    **_resumo_grupo(grupo, amostra_minima_ok),
                    "participacao_amostra_pct": round(
                        100 * len(grupo) / total, 2
                    ),
                    "posto_mais_barato": _posto_mais_barato(grupo),
                }
            )
        por_bandeira.sort(key=lambda item: item["media"])
        posicao = 0
        for item in por_bandeira:
            if item["elegivel_ranking"]:
                posicao += 1
                item["posicao_ranking"] = posicao
            else:
                item["posicao_ranking"] = None
        fora_ranking = [
            item["bandeira"]
            for item in por_bandeira
            if not item["elegivel_ranking"]
        ]
        if fora_ranking:
            alertas.append(
                "Bandeiras fora do ranking por amostra menor que "
                f"{amostra_minima_ok}: " + ", ".join(fora_ranking) + "."
            )
        alertas.extend(_alertas_amostra(total))
        cruzamentos: dict[str, dict[str, Any]] = {}
        for resumo in (resumo_branca, resumo_bandeiradas):
            if resumo:
                posto = resumo["posto_mais_barato"]
                cruzamentos[posto["cnpj"]] = posto["cruzamento_sugerido"]
        resposta: dict[str, Any] = {
            "produto": _produto_dict(codigo),
            "recorte": recorte,
            "semana_referencia": semana_usada,
            "amostra_minima_ranking": amostra_minima_ok,
            "amostra_postos": total,
            "bandeira_branca": resumo_branca,
            "bandeiradas": resumo_bandeiradas,
            "comparacao": comparacao,
            "por_bandeira": por_bandeira,
            "falhas_parciais": falhas_parciais,
            "cruzamentos_sugeridos": list(cruzamentos.values()),
            "observacao": (
                "Bandeira é a marca declarada na fonte e não mede qualidade "
                "de combustível ou atendimento. Em recorte amplo, a "
                "composição de cidades e postos de cada grupo pode explicar "
                "parte da diferença."
            ),
            "fonte": montar_fonte(
                semana_referencia=semana_usada,
                datas_coleta=[linha["data_coleta"] for linha in linhas],
                amostra=total,
                metodo=METODO_COMPARACAO,
            ),
        }
        if alertas:
            resposta["alertas"] = alertas
        return resposta

    return _com_base(caminho_base, consultar)


# ---------------------------------------------------------------- cesta mensal

# Padrões declarados da cesta: entram na resposta com a origem, para a conta
# conferir à mão e para quem consulta poder trocar cada premissa.
_CESTA_KM_POR_MES_PADRAO = 1000.0
_CESTA_CONSUMO_GASOLINA_PADRAO = 12.0
_CESTA_BOTIJOES_POR_MES_PADRAO = 1.0


def _numero_cesta(
    nome: str, valor: Any, maximo: float, *, permitir_zero: bool = False
) -> float:
    if isinstance(valor, bool):
        raise _ErroConsulta(f"{nome} inválido: {valor!r}. Use um número.")
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        raise _ErroConsulta(f"{nome} inválido: {valor!r}. Use um número.")
    minimo_ok = numero >= 0 if permitir_zero else numero > 0
    if not math.isfinite(numero) or not minimo_ok or numero > maximo:
        faixa = (
            f"de 0 a {maximo:g}" if permitir_zero
            else f"maior que zero e de até {maximo:g}"
        )
        raise _ErroConsulta(f"{nome} fora da faixa: {valor!r}. Use um número {faixa}.")
    return numero


def _premissas_cesta(
    *,
    km_por_mes: float | None,
    consumo_gasolina_km_l: float | None,
    consumo_etanol_km_l: float | None,
    consumo_gnv_km_m3: float | None,
    consumo_diesel_km_l: float | None,
    tipo_diesel: str,
    botijoes_por_mes: float | None,
    base_preco: str,
) -> dict[str, Any]:
    """Premissas validadas, com valor usado e origem de cada uma."""
    base_norm = (
        normalizar_nome(base_preco or "").lower().replace(" ", "_").replace("-", "_")
    )
    if base_norm in {"mediana", "preco_mediano"}:
        base_usada = "mediana"
    elif base_norm in {
        "mais_barato", "mais_barato_pesquisado", "posto_mais_barato",
        "menor_preco", "minimo",
    }:
        base_usada = "mais_barato_pesquisado"
    else:
        raise _ErroConsulta(
            f"Base de preço desconhecida: {base_preco!r}. Use 'mediana' ou "
            "'mais_barato_pesquisado'."
        )
    diesel = _resolver_produto(tipo_diesel or "diesel_s10")
    if diesel not in {"diesel_s10", "diesel_s500"}:
        raise _ErroConsulta(
            f"Tipo de diesel inválido: {tipo_diesel!r}. Use 'diesel_s10' ou "
            "'diesel_s500'."
        )

    def valor_ou_padrao(
        nome: str, informado: float | None, padrao: float, maximo: float,
        *, permitir_zero: bool = False,
    ) -> tuple[float, str]:
        if informado is None:
            return padrao, "padrão declarado da ferramenta"
        return (
            _numero_cesta(nome, informado, maximo, permitir_zero=permitir_zero),
            "informado na consulta",
        )

    km, origem_km = valor_ou_padrao(
        "km_por_mes", km_por_mes, _CESTA_KM_POR_MES_PADRAO, 20000
    )
    gasolina, origem_gasolina = valor_ou_padrao(
        "consumo_gasolina_km_l", consumo_gasolina_km_l,
        _CESTA_CONSUMO_GASOLINA_PADRAO, 100,
    )
    if consumo_etanol_km_l is None:
        etanol = round(0.70 * gasolina, 6)
        origem_etanol = (
            "premissa declarada: 70% do consumo de gasolina usado nesta "
            "consulta (referência comum, não rendimento garantido do carro)"
        )
    else:
        etanol = _numero_cesta(
            "consumo_etanol_km_l", consumo_etanol_km_l, 100
        )
        origem_etanol = "informado na consulta"
    gnv = (
        _numero_cesta("consumo_gnv_km_m3", consumo_gnv_km_m3, 100)
        if consumo_gnv_km_m3 is not None else None
    )
    diesel_consumo = (
        _numero_cesta("consumo_diesel_km_l", consumo_diesel_km_l, 100)
        if consumo_diesel_km_l is not None else None
    )
    botijoes, origem_botijoes = valor_ou_padrao(
        "botijoes_por_mes", botijoes_por_mes,
        _CESTA_BOTIJOES_POR_MES_PADRAO, 100, permitir_zero=True,
    )
    publicas = {
        "km_por_mes": km,
        "origem_km_por_mes": origem_km,
        "consumo_gasolina_km_l": gasolina,
        "origem_consumo_gasolina_km_l": origem_gasolina,
        "consumo_etanol_km_l": etanol,
        "origem_consumo_etanol_km_l": origem_etanol,
        "consumo_gnv_km_m3": gnv,
        "origem_consumo_gnv_km_m3": (
            "informado na consulta" if gnv is not None
            else "não informado; cenário de GNV fora da cesta"
        ),
        "consumo_diesel_km_l": diesel_consumo,
        "origem_consumo_diesel_km_l": (
            "informado na consulta" if diesel_consumo is not None
            else "não informado; cenário de diesel fora da cesta"
        ),
        "tipo_diesel": diesel,
        "botijoes_por_mes": botijoes,
        "origem_botijoes_por_mes": origem_botijoes,
        "base_preco": base_usada,
        "escolha_preco": (
            "O total usa a mediana da cidade; o custo pelo posto ou revenda "
            "mais barato pesquisado também é mostrado em cada cenário."
            if base_usada == "mediana" else
            "O total usa o posto ou revenda mais barato pesquisado; o custo "
            "pela mediana da cidade também é mostrado em cada cenário."
        ),
        "formula": (
            "quantidade do mês = km_por_mes ÷ consumo; custo do veículo = "
            "quantidade × preço da semana; total da casa = custo do veículo "
            "+ botijoes_por_mes × preço do GLP P13 da mesma semana."
        ),
    }
    return {
        "km_por_mes": km,
        "consumo_gasolina_km_l": gasolina,
        "consumo_etanol_km_l": etanol,
        "consumo_gnv_km_m3": gnv,
        "consumo_diesel_km_l": diesel_consumo,
        "tipo_diesel": diesel,
        "botijoes_por_mes": botijoes,
        "base_preco": base_usada,
        "publicas": publicas,
    }


def _produtos_cesta(premissas: dict[str, Any]) -> list[str]:
    produtos = ["gasolina_c", "etanol"]
    if premissas["consumo_gnv_km_m3"] is not None:
        produtos.append("gnv")
    if premissas["consumo_diesel_km_l"] is not None:
        produtos.append(premissas["tipo_diesel"])
    if premissas["botijoes_por_mes"] > 0:
        produtos.append("glp_p13")
    return produtos


def _observacao_cesta_semana(
    base: _Base, *, produto: str, semana: str, codigo_ibge: str
) -> dict[str, Any] | None:
    linhas = _linhas_semana(
        base, produto=produto, semana=semana, codigo_ibge=codigo_ibge
    )
    if not linhas:
        return None
    estatisticas = _estatisticas(linhas)
    mais_barata = min(linhas, key=lambda linha: (linha["preco"], linha["revenda"]))
    return {
        "produto": produto,
        "origem_precos": "detalhe_semanal",
        "media": estatisticas["media"],
        "mediana": estatisticas["mediana"],
        "minimo": estatisticas["minimo"],
        "maximo": estatisticas["maximo"],
        "amostra_precos": len(linhas),
        "revendas_pesquisadas": len(linhas),
        "posto_mais_barato_pesquisado": _posto_dict(mais_barata),
        "agregado_completo": None,
        "linhas": linhas,
    }


def _observacao_cesta_mes(
    base: _Base, *, produto: str, ano_mes: str, codigo_ibge: str
) -> dict[str, Any] | None:
    pontos = _serie_mensal(
        base, produto=produto, codigo_ibge=codigo_ibge, uf=None
    )
    ponto = next(
        (item for item in pontos if item["ano_mes"] == ano_mes), None
    )
    if ponto is None:
        return None
    return {
        "produto": produto,
        "origem_precos": "agregado_mensal",
        "media": ponto["media"],
        "mediana": ponto["mediana"],
        "minimo": ponto["minimo"],
        "maximo": ponto["maximo"],
        "amostra_precos": ponto["amostra_precos"],
        "revendas_pesquisadas": ponto["revendas"],
        "posto_mais_barato_pesquisado": None,
        "agregado_completo": ponto["completo"],
        "semanas_agregadas": ponto["semanas"],
        "linhas": [],
    }


def _fmt_cesta(numero: float) -> str:
    return f"{numero:g}".replace(".", ",")


def _montar_cesta(
    observacoes: dict[str, dict[str, Any] | None],
    premissas: dict[str, Any],
    *,
    rotulo_local: str,
    rotulo_periodo: str,
) -> dict[str, Any]:
    """Cenários da cesta a partir de observações de preço já lidas.

    Produto sem observação sai do cenário com aviso e sem preço estimado;
    o botijão entra à parte e no total só quando há amostra dele (ou
    quantidade zero informada).
    """
    base_preco = premissas["base_preco"]
    botijoes = premissas["botijoes_por_mes"]
    falhas: list[str] = []
    alertas: list[str] = []
    sem_amostra: list[dict[str, Any]] = []

    def registrar_sem_amostra(cenario: str, produto: str) -> str:
        rotulo = PRODUTOS[produto][2]
        motivo = (
            f"Sem amostra de {rotulo} em {rotulo_local} {rotulo_periodo}; "
            "o cenário ficou fora, sem preço estimado de outra cidade ou "
            "período."
        )
        sem_amostra.append(
            {"cenario": cenario, "produto": _produto_dict(produto),
             "motivo": motivo}
        )
        falhas.append(motivo)
        return motivo

    def alerta_amostra(produto: str, observacao: dict[str, Any]) -> None:
        revendas = observacao["revendas_pesquisadas"]
        if revendas < AMOSTRA_PEQUENA:
            alertas.append(
                f"Amostra pequena de {PRODUTOS[produto][2]} em "
                f"{rotulo_local} {rotulo_periodo}: {revendas} revenda(s) "
                "pesquisada(s); o custo do cenário é indicativo."
            )

    # Botijão primeiro: o custo dele entra em cada cenário de veículo.
    obs_glp = observacoes.get("glp_p13")
    if botijoes == 0:
        botijao: dict[str, Any] = {
            "produto": _produto_dict("glp_p13"),
            "disponivel": True,
            "incluido": False,
            "quantidade_mes": 0,
            "unidade_quantidade": "botijões de 13 kg",
            "custo_mediana_rs": 0.0,
            "custo_mais_barato_rs": 0.0,
            "custo_rs": 0.0,
            "motivo": "Quantidade zero informada; botijão fora da cesta.",
        }
    elif obs_glp is None:
        motivo = registrar_sem_amostra("botijao", "glp_p13")
        botijao = {
            "produto": _produto_dict("glp_p13"),
            "disponivel": False,
            "incluido": True,
            "quantidade_mes": botijoes,
            "unidade_quantidade": "botijões de 13 kg",
            "custo_mediana_rs": None,
            "custo_mais_barato_rs": None,
            "custo_rs": None,
            "motivo": motivo,
        }
    else:
        alerta_amostra("glp_p13", obs_glp)
        custo_mediana = round(botijoes * obs_glp["mediana"], 2)
        custo_mais_barato = round(botijoes * obs_glp["minimo"], 2)
        botijao = {
            "produto": _produto_dict("glp_p13"),
            "disponivel": True,
            "incluido": True,
            "quantidade_mes": botijoes,
            "unidade_quantidade": "botijões de 13 kg",
            "origem_precos": obs_glp["origem_precos"],
            "media": obs_glp["media"],
            "preco_mediana": obs_glp["mediana"],
            "preco_mais_barato_pesquisado": obs_glp["minimo"],
            "preco_usado": (
                obs_glp["mediana"] if base_preco == "mediana"
                else obs_glp["minimo"]
            ),
            "base_preco_usado": base_preco,
            "amostra_precos": obs_glp["amostra_precos"],
            "revendas_pesquisadas": obs_glp["revendas_pesquisadas"],
            "amostra_pequena": (
                obs_glp["revendas_pesquisadas"] < AMOSTRA_PEQUENA
            ),
            "revenda_mais_barata_pesquisada": (
                obs_glp["posto_mais_barato_pesquisado"]
            ),
            "custo_mediana_rs": custo_mediana,
            "custo_mais_barato_rs": custo_mais_barato,
            "diferenca_mediana_menos_mais_barato_rs": round(
                custo_mediana - custo_mais_barato, 2
            ),
            "custo_rs": (
                custo_mediana if base_preco == "mediana" else custo_mais_barato
            ),
        }
        if obs_glp["origem_precos"] == "agregado_mensal":
            botijao["agregado_completo"] = obs_glp["agregado_completo"]
            botijao["semanas_agregadas"] = obs_glp["semanas_agregadas"]

    especificacoes = [
        ("gasolina", "gasolina_c", premissas["consumo_gasolina_km_l"],
         "km/l", "litros", "litro"),
        ("etanol", "etanol", premissas["consumo_etanol_km_l"],
         "km/l", "litros", "litro"),
    ]
    if premissas["consumo_gnv_km_m3"] is not None:
        especificacoes.append(
            ("gnv", "gnv", premissas["consumo_gnv_km_m3"],
             "km/m³", "m³", "m³")
        )
    if premissas["consumo_diesel_km_l"] is not None:
        especificacoes.append(
            ("diesel", premissas["tipo_diesel"],
             premissas["consumo_diesel_km_l"], "km/l", "litros", "litro")
        )

    cenarios: list[dict[str, Any]] = []
    for nome, produto, consumo, unidade_consumo, unidade_qtd, unidade_preco in (
        especificacoes
    ):
        quantidade = premissas["km_por_mes"] / consumo
        comum: dict[str, Any] = {
            "cenario": nome,
            "produto": _produto_dict(produto),
            "consumo": consumo,
            "unidade_consumo": unidade_consumo,
            "quantidade_mes": round(quantidade, 6),
            "unidade_quantidade": unidade_qtd,
        }
        observacao = observacoes.get(produto)
        if observacao is None:
            motivo = registrar_sem_amostra(nome, produto)
            cenarios.append(
                {
                    **comum,
                    "disponivel": False,
                    "motivo": motivo,
                    "botijao_rs": botijao["custo_rs"],
                    "total_casa_rs": None,
                }
            )
            continue
        alerta_amostra(produto, observacao)
        custo_mediana = round(quantidade * observacao["mediana"], 2)
        custo_mais_barato = round(quantidade * observacao["minimo"], 2)
        custo_usado = (
            custo_mediana if base_preco == "mediana" else custo_mais_barato
        )
        preco_usado = (
            observacao["mediana"] if base_preco == "mediana"
            else observacao["minimo"]
        )
        total_mediana = (
            round(custo_mediana + botijao["custo_mediana_rs"], 2)
            if botijao["custo_mediana_rs"] is not None else None
        )
        total_mais_barato = (
            round(custo_mais_barato + botijao["custo_mais_barato_rs"], 2)
            if botijao["custo_mais_barato_rs"] is not None else None
        )
        formula = (
            f"{_fmt_cesta(premissas['km_por_mes'])} km ÷ "
            f"{_fmt_cesta(consumo)} {unidade_consumo} × "
            f"R$ {_fmt_cesta(round(preco_usado, 3))}/{unidade_preco}"
        )
        if botijoes == 0:
            formula += " (botijão fora: quantidade zero informada)"
        elif botijao["disponivel"]:
            formula += (
                f" + {_fmt_cesta(botijoes)} botijão(ões) × "
                f"R$ {_fmt_cesta(round(botijao['preco_usado'], 2))}"
            )
        else:
            formula += " + botijão sem amostra neste período (fora do total)"
        cenario: dict[str, Any] = {
            **comum,
            "disponivel": True,
            "origem_precos": observacao["origem_precos"],
            "media": observacao["media"],
            "preco_mediana": observacao["mediana"],
            "preco_mais_barato_pesquisado": observacao["minimo"],
            "diferenca_preco_mediana_menos_mais_barato_rs": round(
                observacao["mediana"] - observacao["minimo"], 3
            ),
            "preco_usado": preco_usado,
            "base_preco_usado": base_preco,
            "amostra_precos": observacao["amostra_precos"],
            "revendas_pesquisadas": observacao["revendas_pesquisadas"],
            "amostra_pequena": (
                observacao["revendas_pesquisadas"] < AMOSTRA_PEQUENA
            ),
            "posto_mais_barato_pesquisado": (
                observacao["posto_mais_barato_pesquisado"]
            ),
            "custo_veiculo_mediana_rs": custo_mediana,
            "custo_veiculo_mais_barato_rs": custo_mais_barato,
            "diferenca_custo_mediana_menos_mais_barato_rs": round(
                custo_mediana - custo_mais_barato, 2
            ),
            "custo_veiculo_rs": custo_usado,
            "botijao_mediana_rs": botijao["custo_mediana_rs"],
            "botijao_mais_barato_rs": botijao["custo_mais_barato_rs"],
            "botijao_rs": botijao["custo_rs"],
            "total_casa_mediana_rs": total_mediana,
            "total_casa_mais_barato_rs": total_mais_barato,
            "total_casa_rs": (
                total_mediana if base_preco == "mediana" else total_mais_barato
            ),
            "formula": formula,
        }
        if observacao["origem_precos"] == "agregado_mensal":
            cenario["agregado_completo"] = observacao["agregado_completo"]
            cenario["semanas_agregadas"] = observacao["semanas_agregadas"]
            cenario["observacao_preco"] = (
                "Preços do agregado mensal: mediana e mínimo do mês, sem "
                "posto identificado para o mínimo."
            )
        cenarios.append(cenario)

    linhas = [
        linha
        for observacao in observacoes.values()
        if observacao
        for linha in observacao.get("linhas") or []
    ]
    cruzamentos: dict[str, dict[str, Any]] = {}
    for cenario in cenarios:
        posto = cenario.get("posto_mais_barato_pesquisado")
        if posto:
            cruzamentos[posto["cnpj"]] = posto["cruzamento_sugerido"]
    revenda_glp = botijao.get("revenda_mais_barata_pesquisada")
    if revenda_glp:
        cruzamentos[revenda_glp["cnpj"]] = revenda_glp["cruzamento_sugerido"]
    return {
        "cenarios": cenarios,
        "botijao": botijao,
        "produtos_sem_amostra": sem_amostra,
        "falhas_parciais": falhas,
        "alertas": alertas,
        "linhas": linhas,
        "cruzamentos_sugeridos": list(cruzamentos.values()),
        "algum_disponivel": bool(
            any(cenario["disponivel"] for cenario in cenarios)
            or (botijao["disponivel"] and botijao["incluido"])
        ),
    }


def _diferencas_cesta(
    atual: dict[str, Any],
    comparado: dict[str, Any],
    *,
    rotulo_atual: str,
    rotulo_comparado: str,
    nome_diferenca: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Diferença do total da casa, cenário a cenário, sem estimar o que falta."""
    comparados = {
        cenario["cenario"]: cenario for cenario in comparado["cenarios"]
    }
    diferencas: list[dict[str, Any]] = []
    for cenario in atual["cenarios"]:
        outro = comparados.get(cenario["cenario"])
        total_atual = cenario.get("total_casa_rs")
        total_comparado = outro.get("total_casa_rs") if outro else None
        if total_atual is None or total_comparado is None:
            diferencas.append(
                {
                    "cenario": cenario["cenario"],
                    "disponivel": False,
                    "motivo": (
                        "Total da casa indisponível em um dos lados "
                        "(produto ou botijão sem amostra); diferença não "
                        "estimada."
                    ),
                }
            )
            continue
        diferenca = round(total_atual - total_comparado, 2)
        diferencas.append(
            {
                "cenario": cenario["cenario"],
                "disponivel": True,
                f"total_casa_{rotulo_atual}_rs": total_atual,
                f"total_casa_{rotulo_comparado}_rs": total_comparado,
                nome_diferenca: diferenca,
                "diferenca_pct": (
                    round(100 * diferenca / total_comparado, 2)
                    if total_comparado else None
                ),
            }
        )
    custo_atual = atual["botijao"].get("custo_rs")
    custo_comparado = comparado["botijao"].get("custo_rs")
    if custo_atual is None or custo_comparado is None:
        diferenca_botijao: dict[str, Any] = {
            "disponivel": False,
            "motivo": "Botijão sem amostra em um dos lados; diferença não estimada.",
        }
    else:
        diferenca = round(custo_atual - custo_comparado, 2)
        diferenca_botijao = {
            "disponivel": True,
            f"custo_botijao_{rotulo_atual}_rs": custo_atual,
            f"custo_botijao_{rotulo_comparado}_rs": custo_comparado,
            nome_diferenca: diferenca,
            "diferenca_pct": (
                round(100 * diferenca / custo_comparado, 2)
                if custo_comparado else None
            ),
        }
    return diferencas, diferenca_botijao


def cesta_mensal(
    cidade: str,
    uf: str | None = None,
    km_por_mes: float | None = None,
    consumo_gasolina_km_l: float | None = None,
    consumo_etanol_km_l: float | None = None,
    consumo_gnv_km_m3: float | None = None,
    consumo_diesel_km_l: float | None = None,
    tipo_diesel: str = "diesel_s10",
    botijoes_por_mes: float | None = None,
    base_preco: str = "mediana",
    cidade_comparacao: str | None = None,
    uf_comparacao: str | None = None,
    semana: str | None = None,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Cesta mensal da casa: veículo + botijão, cenários lado a lado.

    Premissas explícitas e editáveis, preços da mesma semana e amostra de
    cada produto declarada. Produto sem amostra sai do cenário com aviso,
    sem preço estimado; a resposta apresenta cenários e a paridade, sem
    indicar combustível ou posto.
    """

    def consultar(base: _Base) -> dict[str, Any]:
        premissas = _premissas_cesta(
            km_por_mes=km_por_mes,
            consumo_gasolina_km_l=consumo_gasolina_km_l,
            consumo_etanol_km_l=consumo_etanol_km_l,
            consumo_gnv_km_m3=consumo_gnv_km_m3,
            consumo_diesel_km_l=consumo_diesel_km_l,
            tipo_diesel=tipo_diesel,
            botijoes_por_mes=botijoes_por_mes,
            base_preco=base_preco,
        )
        recorte, codigo_ibge, _ = _recorte(cidade, uf, cidade_obrigatoria=True)
        assert codigo_ibge is not None
        produtos = _produtos_cesta(premissas)
        semana_pedida = _resolver_semana(base, semana)
        if semana_pedida is not None:
            semana_usada = semana_pedida
        else:
            # Mesma semana para todos: a mais recente com gasolina, etanol
            # e botijão (quando incluído); sem ela, a mais recente com
            # algum produto da cesta, com a falha parcial declarada.
            por_semana: dict[str, set[str]] = {}
            for registro in base.conexao.execute(
                "SELECT DISTINCT semana, produto FROM precos "
                "WHERE codigo_ibge = ?",
                (codigo_ibge,),
            ):
                if registro[1] in produtos:
                    por_semana.setdefault(registro[0], set()).add(registro[1])
            essenciais = {"gasolina_c", "etanol"}
            if premissas["botijoes_por_mes"] > 0:
                essenciais.add("glp_p13")
            semana_usada = next(
                (
                    candidata
                    for candidata in sorted(por_semana, reverse=True)
                    if essenciais <= por_semana[candidata]
                ),
                None,
            ) or next(
                (candidata for candidata in sorted(por_semana, reverse=True)),
                None,
            )
            if semana_usada is None:
                raise _ErroConsulta(
                    f"Sem preço dos produtos da cesta para "
                    f"{recorte['municipio']}/{recorte['uf']}: a cidade não "
                    "está na amostra semanal da ANP para eles, e nada é "
                    "estimado. Veja cidades_da_uf_na_amostra para as da "
                    "mesma UF com gasolina.",
                    premissas=premissas["publicas"],
                    cidades_da_uf_na_amostra=_cidades_da_uf(
                        base, "gasolina_c", recorte["uf"]
                    ),
                )

        def cesta_na_semana(
            municipio: Municipio, semana_cesta: str
        ) -> dict[str, Any]:
            observacoes = {
                produto: _observacao_cesta_semana(
                    base, produto=produto, semana=semana_cesta,
                    codigo_ibge=municipio.codigo_ibge,
                )
                for produto in produtos
            }
            return _montar_cesta(
                observacoes,
                premissas,
                rotulo_local=f"{municipio.nome}/{municipio.uf}",
                rotulo_periodo=f"na semana de {semana_cesta}",
            )

        municipio = _resolver_cidade(cidade, uf)
        cesta = cesta_na_semana(municipio, semana_usada)
        if not cesta["algum_disponivel"]:
            raise _ErroConsulta(
                f"Sem preço dos produtos da cesta para "
                f"{recorte['municipio']}/{recorte['uf']} na semana de "
                f"{semana_usada}: a cidade não está na amostra da ANP para "
                "eles nesta semana, e nada é estimado.",
                premissas=premissas["publicas"],
                semana_referencia=semana_usada,
                produtos_sem_amostra=cesta["produtos_sem_amostra"],
                cidades_da_uf_na_amostra=_cidades_da_uf(
                    base, "gasolina_c", recorte["uf"]
                ),
            )

        falhas = list(cesta["falhas_parciais"])
        alertas = list(cesta["alertas"])
        linhas_fonte = list(cesta["linhas"])
        cruzamentos = {
            item["identificador"]["valor"]: item
            for item in cesta["cruzamentos_sugeridos"]
        }

        # Paridade com as ressalvas de etanol_ou_gasolina, sem indicação.
        cenarios_por_nome = {
            cenario["cenario"]: cenario for cenario in cesta["cenarios"]
        }
        gasolina_cenario = cenarios_por_nome.get("gasolina") or {}
        etanol_cenario = cenarios_por_nome.get("etanol") or {}
        if gasolina_cenario.get("disponivel") and etanol_cenario.get("disponivel"):
            paridade: dict[str, Any] | None = {
                "paridade_mediana": round(
                    etanol_cenario["preco_mediana"]
                    / gasolina_cenario["preco_mediana"],
                    4,
                ),
                "paridade_mais_baratos_pesquisados": round(
                    etanol_cenario["preco_mais_barato_pesquisado"]
                    / gasolina_cenario["preco_mais_barato_pesquisado"],
                    4,
                ),
                "regra_dos_70": (
                    "Referência comum: etanol compensa quando custa até 70% "
                    "do preço da gasolina, porque rende cerca de 30% menos "
                    "por litro. O rendimento real varia por carro e uso; "
                    "a paridade acima é sobre os preços da cidade na mesma "
                    "semana, não sobre um posto específico, e os cenários "
                    "usam os consumos declarados nas premissas."
                ),
            }
        else:
            paridade = None

        # Comparação opcional com outra cidade, na mesma semana e premissas.
        comparacao: dict[str, Any] | None = None
        if cidade_comparacao:
            try:
                outro = _resolver_cidade(cidade_comparacao, uf_comparacao)
            except _ErroConsulta as erro:
                comparacao = {
                    "disponivel": False,
                    "entrada": cidade_comparacao,
                    "motivo": erro.mensagem,
                    **erro.extras,
                }
                falhas.append(
                    f"Comparação com {cidade_comparacao!r} não resolvida: "
                    f"{erro.mensagem}"
                )
            else:
                if outro.codigo_ibge == municipio.codigo_ibge:
                    comparacao = {
                        "disponivel": False,
                        "recorte": {
                            "tipo": "municipio",
                            "municipio": outro.nome,
                            "uf": outro.uf,
                            "codigo_ibge": outro.codigo_ibge,
                        },
                        "motivo": (
                            "A cidade de comparação é a mesma da cesta; "
                            "informe outra cidade."
                        ),
                    }
                    falhas.append(
                        "Comparação pedida com a mesma cidade da cesta; "
                        "nenhuma diferença foi calculada."
                    )
                else:
                    cesta_outra = cesta_na_semana(outro, semana_usada)
                    if not cesta_outra["algum_disponivel"]:
                        comparacao = {
                            "disponivel": False,
                            "recorte": {
                                "tipo": "municipio",
                                "municipio": outro.nome,
                                "uf": outro.uf,
                                "codigo_ibge": outro.codigo_ibge,
                            },
                            "semana_referencia": semana_usada,
                            "motivo": (
                                f"Sem preço dos produtos da cesta em "
                                f"{outro.nome}/{outro.uf} na semana de "
                                f"{semana_usada}; nada foi estimado."
                            ),
                            "produtos_sem_amostra": (
                                cesta_outra["produtos_sem_amostra"]
                            ),
                        }
                        falhas.append(
                            f"Comparação com {outro.nome}/{outro.uf} sem "
                            f"amostra na semana de {semana_usada}."
                        )
                    else:
                        diferencas, diferenca_botijao = _diferencas_cesta(
                            cesta_outra,
                            cesta,
                            rotulo_atual="comparacao",
                            rotulo_comparado="cidade",
                            nome_diferenca=(
                                "diferenca_comparacao_menos_cidade_rs"
                            ),
                        )
                        comparacao = {
                            "disponivel": True,
                            "recorte": {
                                "tipo": "municipio",
                                "municipio": outro.nome,
                                "uf": outro.uf,
                                "codigo_ibge": outro.codigo_ibge,
                            },
                            "semana_referencia": semana_usada,
                            "cenarios": cesta_outra["cenarios"],
                            "botijao": cesta_outra["botijao"],
                            "produtos_sem_amostra": (
                                cesta_outra["produtos_sem_amostra"]
                            ),
                            "diferencas_por_cenario": diferencas,
                            "diferenca_botijao": diferenca_botijao,
                            "observacao": (
                                "Mesmas premissas e mesma semana nas duas "
                                "cidades; a composição da amostra muda "
                                "entre cidades."
                            ),
                        }
                        falhas.extend(cesta_outra["falhas_parciais"])
                        alertas.extend(cesta_outra["alertas"])
                        linhas_fonte.extend(cesta_outra["linhas"])
                        for item in cesta_outra["cruzamentos_sugeridos"]:
                            cruzamentos[item["identificador"]["valor"]] = item

        # Variação da cesta: semana anterior (detalhe) e mesmo mês do ano
        # anterior (agregado mensal), sempre com as mesmas premissas.
        variacoes: dict[str, Any] = {}
        anteriores = [
            candidata for candidata in base.semanas()
            if candidata < semana_usada
        ]
        if not anteriores:
            variacoes["semana_anterior"] = {
                "disponivel": False,
                "motivo": (
                    "A base ainda não guarda uma semana anterior para "
                    "comparar a cesta."
                ),
            }
        else:
            semana_anterior = anteriores[-1]
            cesta_anterior = cesta_na_semana(municipio, semana_anterior)
            if not cesta_anterior["algum_disponivel"]:
                variacoes["semana_anterior"] = {
                    "disponivel": False,
                    "semana_comparada": semana_anterior,
                    "motivo": (
                        f"Sem amostra dos produtos da cesta em "
                        f"{municipio.nome}/{municipio.uf} na semana "
                        f"anterior guardada ({semana_anterior}); variação "
                        "não estimada."
                    ),
                    "produtos_sem_amostra": (
                        cesta_anterior["produtos_sem_amostra"]
                    ),
                }
            else:
                diferencas, diferenca_botijao = _diferencas_cesta(
                    cesta,
                    cesta_anterior,
                    rotulo_atual="atual",
                    rotulo_comparado="semana_anterior",
                    nome_diferenca="diferenca_atual_menos_semana_anterior_rs",
                )
                variacoes["semana_anterior"] = {
                    "disponivel": True,
                    "base_comparacao": "detalhe_semanal",
                    "semana_comparada": semana_anterior,
                    "intervalo_dias": (
                        date.fromisoformat(semana_usada)
                        - date.fromisoformat(semana_anterior)
                    ).days,
                    "cenarios": cesta_anterior["cenarios"],
                    "botijao": cesta_anterior["botijao"],
                    "produtos_sem_amostra": (
                        cesta_anterior["produtos_sem_amostra"]
                    ),
                    "diferencas_por_cenario": diferencas,
                    "diferenca_botijao": diferenca_botijao,
                }
        ano_mes_atual = semana_usada[:7]
        ano_mes_ano_anterior = (
            f"{int(ano_mes_atual[:4]) - 1}-{ano_mes_atual[5:7]}"
        )
        observacoes_mes = {
            produto: _observacao_cesta_mes(
                base, produto=produto, ano_mes=ano_mes_ano_anterior,
                codigo_ibge=codigo_ibge,
            )
            for produto in produtos
        }
        cesta_ano_anterior = _montar_cesta(
            observacoes_mes,
            premissas,
            rotulo_local=f"{municipio.nome}/{municipio.uf}",
            rotulo_periodo=f"no mês de {ano_mes_ano_anterior}",
        )
        if not cesta_ano_anterior["algum_disponivel"]:
            variacoes["mesmo_mes_ano_anterior"] = {
                "disponivel": False,
                "ano_mes_comparado": ano_mes_ano_anterior,
                "motivo": (
                    "A base ainda não guarda o mesmo mês do ano anterior "
                    f"({ano_mes_ano_anterior}) para esta cidade; rode a "
                    "ingestão com --historico-meses para alongar a série. "
                    "Variação não estimada."
                ),
                "produtos_sem_amostra": (
                    cesta_ano_anterior["produtos_sem_amostra"]
                ),
            }
        else:
            diferencas, diferenca_botijao = _diferencas_cesta(
                cesta,
                cesta_ano_anterior,
                rotulo_atual="atual",
                rotulo_comparado="mesmo_mes_ano_anterior",
                nome_diferenca=(
                    "diferenca_atual_menos_mesmo_mes_ano_anterior_rs"
                ),
            )
            variacoes["mesmo_mes_ano_anterior"] = {
                "disponivel": True,
                "base_comparacao": "agregado_mensal",
                "ano_mes_comparado": ano_mes_ano_anterior,
                "cenarios": cesta_ano_anterior["cenarios"],
                "botijao": cesta_ano_anterior["botijao"],
                "produtos_sem_amostra": (
                    cesta_ano_anterior["produtos_sem_amostra"]
                ),
                "diferencas_por_cenario": diferencas,
                "diferenca_botijao": diferenca_botijao,
                "observacao": (
                    "Comparação com o agregado mensal do mesmo mês do ano "
                    "anterior: mediana e mínimo do mês, com amostra e "
                    "completude declaradas por produto."
                ),
            }

        publicas = premissas["publicas"]
        metodo = (
            "Cesta mensal com premissas declaradas: "
            f"{_fmt_cesta(premissas['km_por_mes'])} km/mês; gasolina "
            f"{_fmt_cesta(premissas['consumo_gasolina_km_l'])} km/l; etanol "
            f"{_fmt_cesta(premissas['consumo_etanol_km_l'])} km/l"
            + (
                f"; GNV {_fmt_cesta(premissas['consumo_gnv_km_m3'])} km/m³"
                if premissas["consumo_gnv_km_m3"] is not None else ""
            )
            + (
                f"; diesel {_fmt_cesta(premissas['consumo_diesel_km_l'])} "
                f"km/l ({premissas['tipo_diesel']})"
                if premissas["consumo_diesel_km_l"] is not None else ""
            )
            + f"; {_fmt_cesta(premissas['botijoes_por_mes'])} botijão(ões) "
            f"por mês; total pela "
            + (
                "mediana da cidade"
                if premissas["base_preco"] == "mediana"
                else "revenda mais barata pesquisada"
            )
            + ", com o outro custo também mostrado. Quantidade do mês = "
            "km ÷ consumo; custo = quantidade × preço da mesma semana; "
            "botijão somado à parte e no total. Mediana e mínimo são "
            "simples sobre a amostra semanal, sem peso por volume vendido."
        )
        resposta: dict[str, Any] = {
            "recorte": recorte,
            "semana_referencia": semana_usada,
            "premissas": publicas,
            "cenarios": cesta["cenarios"],
            "botijao": cesta["botijao"],
            "paridade_etanol_gasolina": paridade,
            "comparacao_outra_cidade": comparacao,
            "variacoes_cesta": variacoes,
            "produtos_sem_amostra": cesta["produtos_sem_amostra"],
            "falhas_parciais": falhas,
            "cruzamentos_sugeridos": list(cruzamentos.values()),
            "observacao": (
                "Cenários lado a lado com as mesmas premissas e preços da "
                "mesma semana; a resposta não indica combustível nem posto. "
                "O mais barato é entre os pesquisados na semana, e a "
                "composição da amostra muda entre semanas e cidades."
            ),
            "fonte": montar_fonte(
                semana_referencia=semana_usada,
                datas_coleta=[
                    linha["data_coleta"] for linha in linhas_fonte
                ],
                amostra=len(linhas_fonte),
                metodo=metodo,
            ),
        }
        if alertas:
            resposta["alertas"] = alertas
        return resposta

    return _com_base(caminho_base, consultar)


# ------------------------------------------------ cesta de combustíveis da casa

# Cenário padrão declarado: quantidade direta do mês, sem converter km nem
# consumo. Quem consulta pode trocar litros, combustível e botijões; a origem
# de cada premissa viaja na resposta para a conta conferir à mão.
_CESTA_CASA_LITROS_PADRAO = 80.0
_CESTA_CASA_BOTIJOES_PADRAO = 1.0


def _premissas_cesta_casa(
    *,
    litros_por_mes: float | None,
    combustivel: str,
    botijoes_por_mes: float | None,
) -> dict[str, Any]:
    produto = _resolver_produto(combustivel or "gasolina_c")
    if produto not in {"gasolina_c", "etanol"}:
        raise _ErroConsulta(
            "A cesta de combustíveis da casa aceita gasolina ou etanol "
            f"para o carro; recebido: {combustivel!r}. Para GNV ou diesel "
            "por km e consumo, use cesta_mensal."
        )
    if litros_por_mes is None:
        litros = _CESTA_CASA_LITROS_PADRAO
        origem_litros = "padrão declarado da ferramenta"
    else:
        litros = _numero_cesta("litros_por_mes", litros_por_mes, 10000)
        origem_litros = "informado na consulta"
    if botijoes_por_mes is None:
        botijoes = _CESTA_CASA_BOTIJOES_PADRAO
        origem_botijoes = "padrão declarado da ferramenta"
    else:
        botijoes = _numero_cesta(
            "botijoes_por_mes", botijoes_por_mes, 100, permitir_zero=True
        )
        origem_botijoes = "informado na consulta"
    publicas = {
        "litros_por_mes": litros,
        "origem_litros_por_mes": origem_litros,
        "combustivel": produto,
        "origem_combustivel": (
            "padrão declarado da ferramenta"
            if not combustivel or combustivel == "gasolina_c"
            else "informado na consulta"
        ),
        "botijoes_por_mes": botijoes,
        "origem_botijoes_por_mes": origem_botijoes,
        "base_preco": "mediana",
        "formula": (
            "total da casa = litros_por_mes × preço mediano do combustível "
            "na cidade + botijoes_por_mes × preço mediano do GLP P13, na "
            "mesma semana ANP; o custo pelo menor preço pesquisado de cada "
            "parte também é mostrado."
        ),
    }
    return {
        "litros_por_mes": litros,
        "combustivel": produto,
        "botijoes_por_mes": botijoes,
        "publicas": publicas,
    }


def _item_cesta_casa(
    observacao: dict[str, Any] | None,
    *,
    nome: str,
    produto: str,
    quantidade: float,
    unidade_quantidade: str,
    rotulo_local: str,
    rotulo_periodo: str,
) -> tuple[dict[str, Any], str | None, str | None]:
    """Uma parte da cesta; sem amostra, custo ausente e nunca estimado."""
    comum: dict[str, Any] = {
        "item": nome,
        "produto": _produto_dict(produto),
        "quantidade_mes": quantidade,
        "unidade_quantidade": unidade_quantidade,
    }
    if nome == "botijao" and quantidade == 0:
        return (
            {
                **comum,
                "disponivel": True,
                "incluido": False,
                "custo_mediana_rs": 0.0,
                "custo_mais_barato_rs": 0.0,
                "custo_rs": 0.0,
                "formula": "0 botijão informado; GLP fora do total.",
                "motivo": "Quantidade zero informada; botijão fora da cesta.",
            },
            None,
            None,
        )
    if observacao is None:
        motivo = (
            f"Sem amostra de {PRODUTOS[produto][2]} em {rotulo_local} "
            f"{rotulo_periodo}; esta parte ficou fora do total, sem preço "
            "estimado de outra cidade ou período."
        )
        return (
            {
                **comum,
                "disponivel": False,
                "incluido": True,
                "custo_mediana_rs": None,
                "custo_mais_barato_rs": None,
                "custo_rs": None,
                "motivo": motivo,
            },
            motivo,
            None,
        )
    custo_mediana = round(quantidade * observacao["mediana"], 2)
    custo_mais_barato = round(quantidade * observacao["minimo"], 2)
    unidade_preco = "litro" if nome == "carro" else "botijão de 13 kg"
    item: dict[str, Any] = {
        **comum,
        "disponivel": True,
        "incluido": True,
        "origem_precos": observacao["origem_precos"],
        "media": observacao["media"],
        "preco_mediana": observacao["mediana"],
        "preco_mais_barato_pesquisado": observacao["minimo"],
        "preco_usado": observacao["mediana"],
        "base_preco_usado": "mediana",
        "amostra_precos": observacao["amostra_precos"],
        "revendas_pesquisadas": observacao["revendas_pesquisadas"],
        "amostra_pequena": observacao["revendas_pesquisadas"] < AMOSTRA_PEQUENA,
        "custo_mediana_rs": custo_mediana,
        "custo_mais_barato_rs": custo_mais_barato,
        "custo_rs": custo_mediana,
        "formula": (
            f"{_fmt_cesta(quantidade)} {unidade_quantidade} × "
            f"R$ {_fmt_cesta(round(observacao['mediana'], 3))}/{unidade_preco}"
            f" = R$ {_fmt_cesta(custo_mediana)}"
        ),
    }
    if nome == "carro":
        item["posto_mais_barato_pesquisado"] = observacao[
            "posto_mais_barato_pesquisado"
        ]
    else:
        item["revenda_mais_barata_pesquisada"] = observacao[
            "posto_mais_barato_pesquisado"
        ]
    if observacao["origem_precos"] == "agregado_mensal":
        item["agregado_completo"] = observacao["agregado_completo"]
        item["semanas_agregadas"] = observacao["semanas_agregadas"]
        item["observacao_preco"] = (
            "Preços do agregado mensal: mediana e mínimo do mês, sem "
            "revenda identificada para o mínimo."
        )
    alerta = None
    if item["amostra_pequena"]:
        alerta = (
            f"Amostra pequena de {PRODUTOS[produto][2]} em {rotulo_local} "
            f"{rotulo_periodo}: {observacao['revendas_pesquisadas']} "
            "revenda(s) pesquisada(s); o custo desta parte é indicativo."
        )
    return item, None, alerta


def _montar_cesta_casa(
    observacoes: dict[str, dict[str, Any] | None],
    premissas: dict[str, Any],
    *,
    rotulo_local: str,
    rotulo_periodo: str,
) -> dict[str, Any]:
    produto = premissas["combustivel"]
    carro, falha_carro, alerta_carro = _item_cesta_casa(
        observacoes.get(produto),
        nome="carro",
        produto=produto,
        quantidade=premissas["litros_por_mes"],
        unidade_quantidade="litros",
        rotulo_local=rotulo_local,
        rotulo_periodo=rotulo_periodo,
    )
    botijao, falha_botijao, alerta_botijao = _item_cesta_casa(
        observacoes.get("glp_p13"),
        nome="botijao",
        produto="glp_p13",
        quantidade=premissas["botijoes_por_mes"],
        unidade_quantidade="botijões de 13 kg",
        rotulo_local=rotulo_local,
        rotulo_periodo=rotulo_periodo,
    )
    falhas = [falha for falha in (falha_carro, falha_botijao) if falha]
    alertas = [alerta for alerta in (alerta_carro, alerta_botijao) if alerta]
    sem_amostra = [
        {
            "item": item["item"],
            "produto": item["produto"],
            "motivo": item["motivo"],
        }
        for item in (carro, botijao)
        if not item["disponivel"]
    ]
    total_disponivel = carro["disponivel"] and botijao["disponivel"]
    total_mediana = (
        round(carro["custo_mediana_rs"] + botijao["custo_mediana_rs"], 2)
        if total_disponivel else None
    )
    total_mais_barato = (
        round(carro["custo_mais_barato_rs"] + botijao["custo_mais_barato_rs"], 2)
        if total_disponivel else None
    )
    linhas = [
        linha
        for observacao in observacoes.values()
        if observacao
        for linha in observacao.get("linhas") or []
    ]
    cruzamentos: dict[str, dict[str, Any]] = {}
    for item in (carro, botijao):
        revenda = (
            item.get("posto_mais_barato_pesquisado")
            or item.get("revenda_mais_barata_pesquisada")
        )
        if revenda:
            cruzamentos[revenda["cnpj"]] = revenda["cruzamento_sugerido"]
    return {
        "carro": carro,
        "botijao": botijao,
        "total_disponivel": total_disponivel,
        "total_casa_mediana_rs": total_mediana,
        "total_casa_mais_barato_rs": total_mais_barato,
        "total_casa_rs": total_mediana,
        "formula_total": (
            f"{carro.get('formula', 'carro sem amostra')} + "
            f"{botijao.get('formula', 'botijão sem amostra')}"
            + (
                f" = R$ {_fmt_cesta(total_mediana)}"
                if total_mediana is not None
                else "; total não calculado por falta de amostra"
            )
        ),
        "produtos_sem_amostra": sem_amostra,
        "falhas_parciais": falhas,
        "alertas": alertas,
        "linhas": linhas,
        "cruzamentos_sugeridos": list(cruzamentos.values()),
        "algum_disponivel": bool(
            carro["disponivel"]
            or (botijao["disponivel"] and botijao["incluido"])
        ),
    }


def _diferenca_cesta_casa(
    atual: dict[str, Any],
    comparado: dict[str, Any],
    *,
    rotulo_comparado: str,
) -> dict[str, Any]:
    total_atual = atual["total_casa_rs"]
    total_comparado = comparado["total_casa_rs"]
    base: dict[str, Any] = {
        "carro": comparado["carro"],
        "botijao": comparado["botijao"],
        "produtos_sem_amostra": comparado["produtos_sem_amostra"],
        "total_casa_atual_rs": total_atual,
        f"total_casa_{rotulo_comparado}_rs": total_comparado,
    }
    if total_atual is None or total_comparado is None:
        return {
            **base,
            "disponivel": False,
            "diferenca_atual_menos_comparado_rs": None,
            "diferenca_pct": None,
            "motivo": (
                "Total da casa indisponível em um dos períodos "
                "(combustível ou botijão sem amostra); diferença não "
                "estimada."
            ),
        }
    diferenca = round(total_atual - total_comparado, 2)
    return {
        **base,
        "disponivel": True,
        "diferenca_atual_menos_comparado_rs": diferenca,
        "diferenca_pct": (
            round(100 * diferenca / total_comparado, 2)
            if total_comparado else None
        ),
    }


def _cartao_cesta_casa(
    *,
    municipio: str,
    uf: str,
    semana: str,
    premissas: dict[str, Any],
    cesta: dict[str, Any],
    variacoes: dict[str, Any],
) -> str:
    dia = date.fromisoformat(semana).strftime("%d/%m/%Y")
    rotulo = _ROTULO_CURTO_CARTAO[premissas["combustivel"]]
    carro = cesta["carro"]
    botijao = cesta["botijao"]
    linhas = [
        f"🧺 Cesta da casa em {municipio}/{uf} — semana de {dia}",
        (
            f"Cenário: {_fmt_cesta(premissas['litros_por_mes'])} litros de "
            f"{rotulo.lower()} + {_fmt_cesta(premissas['botijoes_por_mes'])} "
            "botijão(ões) por mês."
        ),
    ]
    if carro["disponivel"]:
        linhas.append(
            f"Carro: {_fmt_preco_cartao(carro['custo_rs'])} "
            f"(mediana {_fmt_preco_cartao(carro['preco_mediana'])}/litro; "
            f"amostra {carro['revendas_pesquisadas']})."
        )
    else:
        linhas.append("Carro: sem amostra nesta cidade/semana; fora do total.")
    if not botijao["incluido"]:
        linhas.append("Botijão: fora do cenário (quantidade zero).")
    elif botijao["disponivel"]:
        linhas.append(
            f"Botijão: {_fmt_preco_cartao(botijao['custo_rs'])} "
            f"(mediana {_fmt_preco_cartao(botijao['preco_mediana'])}; "
            f"amostra {botijao['revendas_pesquisadas']})."
        )
    else:
        linhas.append("Botijão: sem amostra nesta cidade/semana; fora do total.")
    if cesta["total_disponivel"]:
        linhas.append(
            f"Total estimado: {_fmt_preco_cartao(cesta['total_casa_rs'])}/mês."
        )
    else:
        linhas.append("Total: não calculado por falta de amostra de uma parte.")
    variacoes_linhas: list[str] = []
    for chave, rotulo_periodo in (
        ("semana_anterior", "semana anterior"),
        ("mes_anterior", "mês anterior"),
    ):
        variacao = variacoes.get(chave) or {}
        if variacao.get("disponivel"):
            variacoes_linhas.append(
                f"Contra {rotulo_periodo}: "
                f"{_fmt_pct_cartao(variacao['diferenca_pct'])} "
                f"({_fmt_preco_cartao(variacao['diferenca_atual_menos_comparado_rs'])})."
            )
    if variacoes_linhas:
        linhas.append(" ".join(variacoes_linhas))
    if carro.get("amostra_pequena") or botijao.get("amostra_pequena"):
        linhas.append("⚠️ Amostra pequena em uma parte: valor indicativo.")
    linhas += [
        "Fonte: ANP, coleta semanal (não é tempo real).",
        "Cenário declarado, sem recomendação de posto ou combustível.",
        f"{URL_VITRINE} · {URL_PROJETO}",
    ]
    cartao = "\n".join(linhas)
    if len(cartao) > LIMITE_CARACTERES_CARTAO and variacoes_linhas:
        linhas.remove(" ".join(variacoes_linhas))
        cartao = "\n".join(linhas)
    if len(cartao) > LIMITE_CARACTERES_CARTAO:
        cartao = cartao[: LIMITE_CARACTERES_CARTAO - 1].rstrip() + "…"
    return cartao


def cesta_combustiveis_da_casa(
    cidade: str,
    uf: str | None = None,
    litros_por_mes: float | None = None,
    combustivel: str = "gasolina_c",
    botijoes_por_mes: float | None = None,
    semana: str | None = None,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Custo mensal direto da casa: litros do carro + botijões de GLP.

    Cenário declarado ou padrão rotulado (80 litros de gasolina e
    1 botijão), preços medianos da mesma semana ANP, amostra por produto,
    variação contra a semana anterior e o mês anterior quando comparáveis
    e cartão de até 600 caracteres. Parte sem amostra fica fora do total,
    sem preço estimado; nenhuma recomendação de posto ou combustível.
    """

    def consultar(base: _Base) -> dict[str, Any]:
        premissas = _premissas_cesta_casa(
            litros_por_mes=litros_por_mes,
            combustivel=combustivel,
            botijoes_por_mes=botijoes_por_mes,
        )
        recorte, codigo_ibge, _ = _recorte(cidade, uf, cidade_obrigatoria=True)
        assert codigo_ibge is not None
        municipio = _resolver_cidade(cidade, uf)
        produto = premissas["combustivel"]
        produtos = [produto]
        if premissas["botijoes_por_mes"] > 0:
            produtos.append("glp_p13")
        semana_pedida = _resolver_semana(base, semana)
        if semana_pedida is not None:
            semana_usada = semana_pedida
        else:
            por_semana: dict[str, set[str]] = {}
            for registro in base.conexao.execute(
                "SELECT DISTINCT semana, produto FROM precos "
                "WHERE codigo_ibge = ?",
                (codigo_ibge,),
            ):
                if registro[1] in produtos:
                    por_semana.setdefault(registro[0], set()).add(registro[1])
            semana_usada = next(
                (
                    candidata
                    for candidata in sorted(por_semana, reverse=True)
                    if set(produtos) <= por_semana[candidata]
                ),
                None,
            ) or next(
                (candidata for candidata in sorted(por_semana, reverse=True)),
                None,
            )
            if semana_usada is None:
                raise _ErroConsulta(
                    f"Sem preço dos produtos da cesta para "
                    f"{municipio.nome}/{municipio.uf}: a cidade não está "
                    "na amostra semanal da ANP para eles, e nada é "
                    "estimado. Veja cidades_da_uf_na_amostra para as da "
                    "mesma UF com gasolina.",
                    premissas=premissas["publicas"],
                    cidades_da_uf_na_amostra=_cidades_da_uf(
                        base, "gasolina_c", municipio.uf
                    ),
                )

        def cesta_na_semana(semana_cesta: str) -> dict[str, Any]:
            observacoes = {
                item: _observacao_cesta_semana(
                    base, produto=item, semana=semana_cesta,
                    codigo_ibge=codigo_ibge,
                )
                for item in produtos
            }
            return _montar_cesta_casa(
                observacoes,
                premissas,
                rotulo_local=f"{municipio.nome}/{municipio.uf}",
                rotulo_periodo=f"na semana de {semana_cesta}",
            )

        cesta = cesta_na_semana(semana_usada)
        if not cesta["algum_disponivel"]:
            raise _ErroConsulta(
                f"Sem preço dos produtos da cesta para "
                f"{municipio.nome}/{municipio.uf} na semana de "
                f"{semana_usada}: a cidade não está na amostra da ANP "
                "para eles nesta semana, e nada é estimado.",
                premissas=premissas["publicas"],
                semana_referencia=semana_usada,
                produtos_sem_amostra=cesta["produtos_sem_amostra"],
                cidades_da_uf_na_amostra=_cidades_da_uf(
                    base, "gasolina_c", municipio.uf
                ),
            )

        variacoes: dict[str, Any] = {}
        anteriores = [
            candidata for candidata in base.semanas()
            if candidata < semana_usada
        ]
        if not anteriores:
            variacoes["semana_anterior"] = {
                "disponivel": False,
                "motivo": (
                    "A base ainda não guarda uma semana anterior para "
                    "comparar a cesta."
                ),
            }
        else:
            semana_anterior = anteriores[-1]
            cesta_anterior = cesta_na_semana(semana_anterior)
            variacoes["semana_anterior"] = {
                "base_comparacao": "detalhe_semanal",
                "semana_comparada": semana_anterior,
                "intervalo_dias": (
                    date.fromisoformat(semana_usada)
                    - date.fromisoformat(semana_anterior)
                ).days,
                **_diferenca_cesta_casa(
                    cesta, cesta_anterior, rotulo_comparado="semana_anterior"
                ),
            }

        ano_mes_atual = semana_usada[:7]
        ano_atual, mes_atual = map(int, ano_mes_atual.split("-"))
        if mes_atual == 1:
            ano_mes_anterior = f"{ano_atual - 1}-12"
        else:
            ano_mes_anterior = f"{ano_atual}-{mes_atual - 1:02d}"
        observacoes_mes = {
            item: _observacao_cesta_mes(
                base, produto=item, ano_mes=ano_mes_anterior,
                codigo_ibge=codigo_ibge,
            )
            for item in produtos
        }
        cesta_mes_anterior = _montar_cesta_casa(
            observacoes_mes,
            premissas,
            rotulo_local=f"{municipio.nome}/{municipio.uf}",
            rotulo_periodo=f"no mês de {ano_mes_anterior}",
        )
        if not cesta_mes_anterior["algum_disponivel"]:
            variacoes["mes_anterior"] = {
                "disponivel": False,
                "base_comparacao": "agregado_mensal",
                "ano_mes_comparado": ano_mes_anterior,
                "produtos_sem_amostra": (
                    cesta_mes_anterior["produtos_sem_amostra"]
                ),
                "motivo": (
                    "A base ainda não guarda o mês anterior "
                    f"({ano_mes_anterior}) para esta cidade; rode a "
                    "ingestão com --historico-meses para alongar a série. "
                    "Variação não estimada."
                ),
            }
        else:
            variacoes["mes_anterior"] = {
                "base_comparacao": "agregado_mensal",
                "ano_mes_comparado": ano_mes_anterior,
                **_diferenca_cesta_casa(
                    cesta, cesta_mes_anterior, rotulo_comparado="mes_anterior"
                ),
                "observacao": (
                    "Comparação com o agregado mensal do mês anterior: "
                    "mediana e mínimo do mês, com amostra e completude "
                    "declaradas por produto."
                ),
            }

        cartao = _cartao_cesta_casa(
            municipio=municipio.nome,
            uf=municipio.uf,
            semana=semana_usada,
            premissas=premissas,
            cesta=cesta,
            variacoes=variacoes,
        )
        metodo = (
            "Cesta de combustíveis da casa com cenário declarado: "
            f"{_fmt_cesta(premissas['litros_por_mes'])} litros/mês de "
            f"{PRODUTOS[produto][2]} e "
            f"{_fmt_cesta(premissas['botijoes_por_mes'])} botijão(ões) "
            "de GLP P13 por mês. Total = litros × preço mediano do "
            "combustível + botijões × preço mediano do GLP, na mesma "
            "semana ANP; custo pelo menor preço pesquisado de cada parte "
            "também mostrado. Mediana e mínimo simples sobre a amostra "
            "semanal, sem peso por volume vendido; coleta semanal, não "
            "tempo real."
        )
        resposta: dict[str, Any] = {
            "recorte": recorte,
            "semana_referencia": semana_usada,
            "premissas": premissas["publicas"],
            "carro": cesta["carro"],
            "botijao": cesta["botijao"],
            "total_disponivel": cesta["total_disponivel"],
            "total_casa_mediana_rs": cesta["total_casa_mediana_rs"],
            "total_casa_mais_barato_rs": cesta["total_casa_mais_barato_rs"],
            "total_casa_rs": cesta["total_casa_rs"],
            "formula_total": cesta["formula_total"],
            "variacoes": variacoes,
            "produtos_sem_amostra": cesta["produtos_sem_amostra"],
            "falhas_parciais": cesta["falhas_parciais"],
            "cartao_compartilhavel": cartao,
            "caracteres_cartao": len(cartao),
            "limite_caracteres_cartao": LIMITE_CARACTERES_CARTAO,
            "cruzamentos_sugeridos": cesta["cruzamentos_sugeridos"],
            "observacao": (
                "Estimativa do cenário declarado com preços medianos da "
                "cidade na semana ANP; parte sem amostra fica fora do "
                "total, sem preço estimado. A resposta não indica posto "
                "nem combustível, e a composição da amostra muda entre "
                "semanas."
            ),
            "fonte": montar_fonte(
                semana_referencia=semana_usada,
                datas_coleta=[
                    linha["data_coleta"] for linha in cesta["linhas"]
                ],
                amostra=len(cesta["linhas"]),
                metodo=metodo,
            ),
        }
        if cesta["alertas"]:
            resposta["alertas"] = cesta["alertas"]
        return resposta

    return _com_base(caminho_base, consultar)


# ------------------------------------------------------- custo da viagem

# Cenário padrão declarado da viagem: distância e consumo entram na
# resposta com a origem, para a conta conferir à mão e para quem consulta
# trocar cada premissa. A distância padrão NÃO é a distância entre as duas
# cidades — a fonte não traz coordenadas e o servidor não calcula rota.
_VIAGEM_DISTANCIA_PADRAO_KM = 300.0
_VIAGEM_CONSUMO_PADRAO = {
    "gasolina_c": 12.0,
    "gasolina_aditivada": 12.0,
    "etanol": 8.4,
    "diesel_s500": 10.0,
    "diesel_s10": 10.0,
    "gnv": 12.0,
}


def _lado_viagem(
    base: _Base,
    *,
    rotulo: str,
    municipio: Municipio,
    produto: str,
    semana: str,
    quantidade: float,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Um lado da viagem (origem ou destino) na semana comparada.

    Sem amostra do produto na cidade e semana, o lado volta declarado
    indisponível, sem preço estimado de outra cidade ou semana.
    """
    recorte = {
        "tipo": "municipio",
        "municipio": municipio.nome,
        "uf": municipio.uf,
        "codigo_ibge": municipio.codigo_ibge,
    }
    linhas = _linhas_semana(
        base, produto=produto, semana=semana,
        codigo_ibge=municipio.codigo_ibge,
    )
    if not linhas:
        rotulo_produto = PRODUTOS[produto][2]
        return (
            {
                "lado": rotulo,
                "recorte": recorte,
                "disponivel": False,
                "semana_referencia": semana,
                "motivo": (
                    f"Sem preço de {rotulo_produto} para "
                    f"{municipio.nome}/{municipio.uf} na semana de "
                    f"{semana}: a cidade não está na amostra semanal da "
                    "ANP para este produto nesta semana (cerca de 459 "
                    "localidades pesquisadas; fora delas não há dado, e "
                    "nada é estimado)."
                ),
                "cidades_da_uf_na_amostra": _cidades_da_uf(
                    base, produto, municipio.uf
                ),
            },
            [],
        )
    estatisticas = _estatisticas(linhas)
    mais_barata = min(
        linhas, key=lambda linha: (linha["preco"], linha["revenda"])
    )
    return (
        {
            "lado": rotulo,
            "recorte": recorte,
            "disponivel": True,
            "semana_referencia": semana,
            "datas_coleta": sorted({linha["data_coleta"] for linha in linhas}),
            "media": estatisticas["media"],
            "mediana": estatisticas["mediana"],
            "minimo": estatisticas["minimo"],
            "maximo": estatisticas["maximo"],
            "amostra_postos": len(linhas),
            "amostra_pequena": len(linhas) < AMOSTRA_PEQUENA,
            "posto_mais_barato_pesquisado": _posto_dict(mais_barata),
            "custo_mediana_rs": round(quantidade * estatisticas["mediana"], 2),
            "custo_mais_barato_pesquisado_rs": round(
                quantidade * estatisticas["minimo"], 2
            ),
        },
        linhas,
    )


def _cartao_viagem(
    *,
    produto: str,
    semana: str,
    premissas: dict[str, Any],
    origem: dict[str, Any],
    destino: dict[str, Any],
    diferenca: dict[str, Any] | None,
) -> str:
    """Cartão da viagem de até 600 caracteres, sem recomendação.

    Semana, premissas, amostra de cada lado e fonte nunca saem do
    cartão; para caber, saem primeiro os menores preços pesquisados,
    depois o link do repositório e por último parte dos nomes das
    cidades.
    """
    dia = date.fromisoformat(semana).strftime("%d/%m/%Y")
    rotulo = _ROTULO_CURTO_CARTAO[produto]
    sufixo = _SUFIXO_UNIDADE_CARTAO[produto]
    unidade = premissas["unidade_quantidade"]
    trecho = "ida e volta" if premissas["ida_e_volta"] else "ida"
    cenario_padrao = (
        premissas["origem_distancia_km"] != "informada na consulta"
        or premissas["origem_consumo"] != "informado na consulta"
    )

    def nome(lado: dict[str, Any], corte: int | None) -> str:
        recorte = lado["recorte"]
        municipio = recorte["municipio"]
        if corte and len(municipio) > corte:
            municipio = municipio[: corte - 1].rstrip() + "…"
        return f"{municipio}/{recorte['uf']}"

    def linha_lado(
        rotulo_lado: str, lado: dict[str, Any], com_menor: bool
    ) -> str:
        if not lado["disponivel"]:
            return (
                f"{rotulo_lado} {nome(lado, None)}: sem amostra deste "
                "produto na semana; nada estimado."
            )
        linha = (
            f"{rotulo_lado} {nome(lado, None)}: mediana "
            f"{_fmt_preco_cartao(lado['mediana'])}{sufixo} → "
            f"{_fmt_preco_cartao(lado['custo_mediana_rs'])} "
            f"(amostra: {lado['amostra_postos']} posto(s))"
        )
        if com_menor:
            linha += (
                f"; menor pesquisado {_fmt_preco_cartao(lado['minimo'])}"
                f"{sufixo} → "
                f"{_fmt_preco_cartao(lado['custo_mais_barato_pesquisado_rs'])}"
            )
        return linha + "."

    def montar(com_menor: bool, com_link_projeto: bool, corte: int | None) -> str:
        linhas = [
            f"🚗 Viagem {nome(origem, corte)} → {nome(destino, corte)} "
            f"— semana de {dia}",
            f"{rotulo}: {_fmt_cesta(premissas['distancia_total_km'])} km "
            f"({trecho}) ÷ {_fmt_cesta(premissas['consumo_km_por_unidade'])} "
            f"{premissas['unidade_consumo']} = "
            f"{_fmt_cesta(round(premissas['quantidade_estimada'], 2))} "
            f"{unidade}"
            + (" (cenário padrão declarado)" if cenario_padrao else "")
            + ".",
            linha_lado("Origem", origem, com_menor),
            linha_lado("Destino", destino, com_menor),
        ]
        if diferenca is not None:
            valor = diferenca["mediana_destino_menos_origem_rs"]
            valor_texto = (
                f"+{_fmt_preco_cartao(valor)}" if valor > 0
                else f"-{_fmt_preco_cartao(abs(valor))}" if valor < 0
                else _fmt_preco_cartao(valor)
            )
            linhas.append(
                "Diferença destino − origem (mediana): "
                f"{valor_texto} "
                f"({_fmt_pct_cartao(diferenca['mediana_destino_menos_origem_pct'])})."
            )
        else:
            linhas.append(
                "Sem os dois lados na amostra, a diferença não é calculada."
            )
        pequenas = [
            rotulo_lado
            for rotulo_lado, lado in (("origem", origem), ("destino", destino))
            if lado.get("amostra_pequena")
        ]
        if pequenas:
            linhas.append(
                "⚠️ Amostra pequena na " + " e na ".join(pequenas)
                + ": indicativo, não retrato da cidade inteira."
            )
        linhas.append(
            "Fonte: ANP (Levantamento de Preços de Combustíveis), coleta "
            "semanal, não tempo real. Pedágio, tempo e preço no caminho "
            "fora da conta; sem recomendação de posto nem de rota."
        )
        linhas.append(
            f"{URL_VITRINE} · {URL_PROJETO}" if com_link_projeto else URL_VITRINE
        )
        return "\n".join(linhas)

    for com_menor, com_link, corte in (
        (True, True, None),
        (False, True, None),
        (False, False, None),
        (False, False, 18),
        (False, False, 10),
    ):
        cartao = montar(com_menor, com_link, corte)
        if len(cartao) <= LIMITE_CARACTERES_CARTAO:
            return cartao
    return cartao[: LIMITE_CARACTERES_CARTAO - 1].rstrip() + "…"


def custo_da_viagem_familia(
    origem: str,
    destino: str,
    uf_origem: str | None = None,
    uf_destino: str | None = None,
    distancia_km: float | None = None,
    consumo_km_por_unidade: float | None = None,
    produto: str = "gasolina_c",
    ida_e_volta: bool = False,
    semana: str | None = None,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Custo estimado de combustível de uma viagem entre duas cidades.

    Distância e consumo informados por quem consulta ou cenário padrão
    declarado (a distância padrão não é a distância entre as cidades:
    a fonte não traz coordenadas e nenhuma rota é calculada). Litros
    (m³ no GNV) estimados pela fórmula visível, custeados pela mediana
    e pelo menor preço pesquisado de cada cidade na mesma semana ANP,
    com amostra e coleta de cada lado e a diferença destino − origem
    só quando os dois lados têm amostra comparável. Lado fora da
    amostra vem declarado, sem preço estimado e sem diferença. Pedágio,
    tempo e preço no caminho ficam fora, declarados. Cartão
    compartilhável de até 600 caracteres, sem recomendação de posto,
    combustível ou rota. GLP fica fora, com recusa explicada.
    """
    # A recusa do GLP não depende da base nem da amostra das cidades.
    try:
        codigo_pedido = _resolver_produto(produto)
    except _ErroConsulta as erro:
        return {"erro": erro.mensagem, **erro.extras, "fonte": montar_fonte()}
    if codigo_pedido == "glp_p13":
        return {
            "erro": (
                "custo_da_viagem_familia não se aplica ao GLP P13: o "
                "botijão de 13 kg não abastece o carro da viagem, então "
                "não há litros nem custo de trajeto para estimar. "
                "Nenhum número foi estimado."
            ),
            "produto": _produto_dict(codigo_pedido),
            "alternativa": (
                "Para o preço do botijão use botijao_glp; para o gasto "
                "da casa com veículo e botijão, cesta_mensal."
            ),
            "fonte": montar_fonte(),
        }

    def consultar(base: _Base) -> dict[str, Any]:
        codigo = codigo_pedido
        if not isinstance(ida_e_volta, bool):
            raise _ErroConsulta(
                f"ida_e_volta inválido: {ida_e_volta!r}. Use true para "
                "dobrar a distância do trecho, ou false para só a ida."
            )
        if distancia_km is None:
            distancia = _VIAGEM_DISTANCIA_PADRAO_KM
            origem_distancia = (
                "cenário padrão declarado da ferramenta (não é a "
                "distância entre as duas cidades)"
            )
        else:
            distancia = _numero_cesta("distancia_km", distancia_km, 20000)
            origem_distancia = "informada na consulta"
        if consumo_km_por_unidade is None:
            consumo = _VIAGEM_CONSUMO_PADRAO[codigo]
            origem_consumo = "padrão declarado da ferramenta"
        else:
            consumo = _numero_cesta(
                "consumo_km_por_unidade", consumo_km_por_unidade, 100
            )
            origem_consumo = "informado na consulta"
        distancia_total = distancia * (2 if ida_e_volta else 1)
        quantidade = distancia_total / consumo
        unidade_quantidade = "m³" if codigo == "gnv" else "litros"
        unidade_consumo = "km/m³" if codigo == "gnv" else "km/l"
        premissas = {
            "distancia_km_trecho": distancia,
            "origem_distancia_km": origem_distancia,
            "ida_e_volta": ida_e_volta,
            "distancia_total_km": distancia_total,
            "consumo_km_por_unidade": consumo,
            "unidade_consumo": unidade_consumo,
            "origem_consumo": origem_consumo,
            "quantidade_estimada": round(quantidade, 3),
            "unidade_quantidade": unidade_quantidade,
            "formula": (
                "quantidade estimada = distância total ÷ consumo; "
                "custo de cada lado = quantidade estimada × preço da "
                "cidade na semana (mediana e menor preço pesquisado); "
                "diferença = custo do destino − custo da origem, só com "
                "os dois lados na amostra da mesma semana."
            ),
            "fora_da_conta": [
                "pedágio",
                "tempo de viagem",
                "preço no caminho entre as cidades",
                "autonomia do tanque e paradas para abastecer",
            ],
        }
        municipio_origem = _resolver_cidade(origem, uf_origem)
        municipio_destino = _resolver_cidade(destino, uf_destino)
        if municipio_origem.codigo_ibge == municipio_destino.codigo_ibge:
            raise _ErroConsulta(
                "Origem e destino são a mesma cidade "
                f"({municipio_origem.nome}/{municipio_origem.uf}); "
                "informe outra cidade para comparar o custo da viagem.",
                premissas=premissas,
            )
        semana_pedida = _resolver_semana(base, semana)
        if semana_pedida is not None:
            semana_usada = semana_pedida
        else:
            semanas_por_lado = {}
            for rotulo, municipio in (
                ("origem", municipio_origem),
                ("destino", municipio_destino),
            ):
                semanas_por_lado[rotulo] = [
                    registro[0]
                    for registro in base.conexao.execute(
                        "SELECT DISTINCT semana FROM precos WHERE "
                        "produto = ? AND codigo_ibge = ? ORDER BY semana",
                        (codigo, municipio.codigo_ibge),
                    )
                ]
            comuns = sorted(
                set(semanas_por_lado["origem"])
                & set(semanas_por_lado["destino"])
            )
            if comuns:
                semana_usada = comuns[-1]
            elif semanas_por_lado["origem"] and semanas_por_lado["destino"]:
                raise _ErroConsulta(
                    "Origem e destino têm preço deste produto em semanas "
                    "diferentes, sem nenhuma semana em comum na base; a "
                    "diferença entre semanas distintas não é comparável "
                    "e nada foi estimado.",
                    premissas=premissas,
                    semana_mais_recente_origem=semanas_por_lado["origem"][-1],
                    semana_mais_recente_destino=semanas_por_lado["destino"][-1],
                )
            elif semanas_por_lado["origem"] or semanas_por_lado["destino"]:
                semana_usada = max(
                    semanas_por_lado["origem"] + semanas_por_lado["destino"]
                )
            else:
                rotulo_produto = PRODUTOS[codigo][2]
                raise _ErroConsulta(
                    f"Sem preço de {rotulo_produto} para "
                    f"{municipio_origem.nome}/{municipio_origem.uf} nem "
                    f"para {municipio_destino.nome}/"
                    f"{municipio_destino.uf}: nenhuma das duas está na "
                    "amostra semanal da ANP para este produto, e nada é "
                    "estimado.",
                    premissas=premissas,
                    cidades_da_uf_na_amostra={
                        "origem": _cidades_da_uf(
                            base, codigo, municipio_origem.uf
                        ),
                        "destino": _cidades_da_uf(
                            base, codigo, municipio_destino.uf
                        ),
                    },
                )
        lado_origem, linhas_origem = _lado_viagem(
            base, rotulo="origem", municipio=municipio_origem,
            produto=codigo, semana=semana_usada, quantidade=quantidade,
        )
        lado_destino, linhas_destino = _lado_viagem(
            base, rotulo="destino", municipio=municipio_destino,
            produto=codigo, semana=semana_usada, quantidade=quantidade,
        )
        if not lado_origem["disponivel"] and not lado_destino["disponivel"]:
            raise _ErroConsulta(
                "Sem preço deste produto na semana de "
                f"{semana_usada} para nenhuma das duas cidades; nada "
                "foi estimado.",
                premissas=premissas,
                semana_referencia=semana_usada,
                lados_sem_amostra=[lado_origem, lado_destino],
            )
        falhas = [
            lado["motivo"]
            for lado in (lado_origem, lado_destino)
            if not lado["disponivel"]
        ]
        alertas = []
        for rotulo, lado in (
            ("origem", lado_origem), ("destino", lado_destino)
        ):
            if lado.get("amostra_pequena"):
                alertas.append(
                    f"Amostra pequena na {rotulo}: apenas "
                    f"{lado['amostra_postos']} revenda(s) pesquisada(s) "
                    "nesta semana; trate o custo desse lado como "
                    "indicativo, não como retrato da cidade inteira."
                )
        diferenca: dict[str, Any] | None = None
        if lado_origem["disponivel"] and lado_destino["disponivel"]:
            mediana_rs = round(
                lado_destino["custo_mediana_rs"]
                - lado_origem["custo_mediana_rs"],
                2,
            )
            menor_rs = round(
                lado_destino["custo_mais_barato_pesquisado_rs"]
                - lado_origem["custo_mais_barato_pesquisado_rs"],
                2,
            )
            if mediana_rs > 0:
                leitura = (
                    "Na mediana, abastecer toda a quantidade estimada no "
                    "destino sairia mais caro que na origem, nesta "
                    "conta e nesta semana."
                )
            elif mediana_rs < 0:
                leitura = (
                    "Na mediana, abastecer toda a quantidade estimada no "
                    "destino sairia mais barato que na origem, nesta "
                    "conta e nesta semana."
                )
            else:
                leitura = (
                    "Na mediana, o custo estimado é o mesmo nos dois "
                    "lados, nesta conta e nesta semana."
                )
            diferenca = {
                "mediana_destino_menos_origem_rs": mediana_rs,
                "mediana_destino_menos_origem_pct": round(
                    100 * mediana_rs / lado_origem["custo_mediana_rs"], 2
                )
                if lado_origem["custo_mediana_rs"]
                else None,
                "mais_barato_pesquisado_destino_menos_origem_rs": menor_rs,
                "leitura": leitura,
                "observacao": (
                    "Abastecer toda a quantidade estimada num lado só é "
                    "o cenário de comparação da conta; autonomia do "
                    "tanque, paradas e preço no caminho ficam fora, e "
                    "a composição da amostra muda entre cidades."
                ),
            }
        cartao = _cartao_viagem(
            produto=codigo,
            semana=semana_usada,
            premissas=premissas,
            origem=lado_origem,
            destino=lado_destino,
            diferenca=diferenca,
        )
        cruzamentos = {
            lado["posto_mais_barato_pesquisado"]["cnpj"]: (
                lado["posto_mais_barato_pesquisado"]["cruzamento_sugerido"]
            )
            for lado in (lado_origem, lado_destino)
            if lado["disponivel"]
        }
        metodo = (
            "Custo da viagem com premissas declaradas: "
            f"{_fmt_cesta(distancia_total)} km no total "
            f"({'ida e volta' if ida_e_volta else 'ida'}; distância "
            f"{origem_distancia}) ÷ {_fmt_cesta(consumo)} "
            f"{unidade_consumo} (consumo {origem_consumo}) = "
            f"{_fmt_cesta(round(quantidade, 2))} {unidade_quantidade}; "
            "custo de cada lado = quantidade × mediana e × menor preço "
            "pesquisado da cidade na mesma semana. Mediana e mínimo são "
            "simples sobre a amostra semanal, sem peso por volume "
            "vendido. Pedágio, tempo e preço no caminho fora da conta."
        )
        resposta: dict[str, Any] = {
            "produto": _produto_dict(codigo),
            "semana_referencia": semana_usada,
            "premissas": premissas,
            "origem": lado_origem,
            "destino": lado_destino,
            "diferenca_destino_menos_origem": diferenca,
            "falhas_parciais": falhas,
            "cruzamentos_sugeridos": list(cruzamentos.values()),
            "cartao_compartilhavel": cartao,
            "caracteres_cartao": len(cartao),
            "limite_caracteres_cartao": LIMITE_CARACTERES_CARTAO,
            "observacao": (
                "Estimativa de combustível da viagem a partir da "
                "distância e do consumo declarados e dos preços "
                "pesquisados nas duas cidades na mesma semana; não é "
                "preço no caminho, não calcula rota e não indica posto, "
                "combustível nem onde abastecer. O menor preço é entre "
                "os pesquisados na semana."
            ),
            "fonte": montar_fonte(
                semana_referencia=semana_usada,
                datas_coleta=[
                    linha["data_coleta"]
                    for linha in linhas_origem + linhas_destino
                ],
                amostra=len(linhas_origem) + len(linhas_destino),
                metodo=metodo,
            ),
        }
        if alertas:
            resposta["alertas"] = alertas
        return resposta

    return _com_base(caminho_base, consultar)


# ------------------------------------------------------- vale a pena desviar

# Margem declarada do veredito "empata": economia líquida dentro dela, para
# mais ou para menos, não decide o desvio só pela conta de combustível.
_MARGEM_EMPATE_PADRAO_RS = 0.50


def vale_a_pena_desviar(
    produto: str,
    cidade: str,
    quantidade_abastecimento: float,
    consumo_km_por_unidade: float,
    uf: str | None = None,
    desvio_ida_volta_km: float | None = None,
    referencia: str | None = None,
    cnpj_referencia: str | None = None,
    preco_referencia: float | None = None,
    margem_empate_rs: float | None = _MARGEM_EMPATE_PADRAO_RS,
    limite: int = 10,
    semana: str | None = None,
    trecho_endereco: str | None = None,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Economia líquida de desviar até os postos pesquisados mais baratos.

    Mesmos candidatos e mesma semana de `postos_mais_baratos`. A distância
    do desvio é informada por quem consulta — a fonte não traz coordenadas
    e o servidor não calcula nem estima rota. Sem desvio informado, cada
    posto devolve a distância de equilíbrio para a pessoa comparar com o
    próprio trajeto. A referência é declarada: mediana da cidade (padrão),
    posto habitual pelo CNPJ ou preço informado; referência por CNPJ sem
    preço na semana falha de forma declarada, sem cair para a mediana.
    GLP fica fora, com recusa explicada.
    """
    # A recusa do GLP não depende da base nem da amostra da cidade.
    try:
        codigo_pedido = _resolver_produto(produto)
    except _ErroConsulta as erro:
        return {"erro": erro.mensagem, **erro.extras, "fonte": montar_fonte()}
    if codigo_pedido == "glp_p13":
        return {
            "erro": (
                "vale_a_pena_desviar não se aplica ao GLP P13: o botijão "
                "costuma ser entregue em casa, então não há desvio de ida "
                "e volta comparável ao abastecimento do veículo e a conta "
                "de economia líquida por quilômetro não se aplica do mesmo "
                "jeito. Nenhum número foi estimado."
            ),
            "produto": _produto_dict(codigo_pedido),
            "alternativa": (
                "Para o preço do botijão use botijao_glp; para as revendas "
                "pesquisadas mais baratas, postos_mais_baratos com "
                "produto='glp_p13'."
            ),
            "fonte": montar_fonte(),
        }

    def consultar(base: _Base) -> dict[str, Any]:
        codigo = codigo_pedido
        limite_ok = _validar_limite(limite)
        trecho = _validar_trecho_endereco(trecho_endereco)
        unidade_quantidade = "m³" if codigo == "gnv" else "litro"
        unidade_consumo = "km/m³" if codigo == "gnv" else "km/l"
        quantidade = _numero_cesta(
            "quantidade_abastecimento", quantidade_abastecimento, 1000
        )
        consumo = _numero_cesta(
            "consumo_km_por_unidade", consumo_km_por_unidade, 100
        )
        desvio = (
            _numero_cesta(
                "desvio_ida_volta_km", desvio_ida_volta_km, 1000,
                permitir_zero=True,
            )
            if desvio_ida_volta_km is not None else None
        )
        if margem_empate_rs is None:
            margem = _MARGEM_EMPATE_PADRAO_RS
            origem_margem = "padrão declarado da ferramenta"
        else:
            margem = _numero_cesta(
                "margem_empate_rs", margem_empate_rs, 100,
                permitir_zero=True,
            )
            origem_margem = (
                "padrão declarado da ferramenta"
                if margem == _MARGEM_EMPATE_PADRAO_RS
                else "informado na consulta"
            )
        premissas: dict[str, Any] = {
            "quantidade_abastecimento": quantidade,
            "unidade_quantidade": unidade_quantidade,
            "origem_quantidade_abastecimento": "informado na consulta",
            "consumo_km_por_unidade": consumo,
            "unidade_consumo": unidade_consumo,
            "origem_consumo_km_por_unidade": "informado na consulta",
            "desvio_ida_volta_km": desvio,
            "origem_desvio_ida_volta_km": (
                "informado na consulta; o servidor não calcula nem estima "
                "distância, pois a fonte não traz coordenadas"
                if desvio is not None else
                "não informado; compare o seu desvio de ida e volta com a "
                "distância de equilíbrio de cada posto"
            ),
            "margem_empate_rs": margem,
            "origem_margem_empate_rs": origem_margem,
            "formula": (
                "economia bruta = quantidade × (preço de referência − "
                "preço do posto); custo do desvio = (desvio de ida e "
                "volta em km ÷ consumo) × preço do posto; economia "
                "líquida = economia bruta − custo do desvio; distância "
                "de equilíbrio = economia bruta × consumo ÷ preço do "
                "posto (zero quando não há economia bruta)."
            ),
            "observacao": (
                "Conta só de combustível: tempo, trânsito e desgaste do "
                "carro não entram. O mesmo desvio informado é aplicado a "
                "cada candidato como cenário; o desvio real até cada "
                "posto pode ser outro — por isso cada posto traz também a "
                "própria distância de equilíbrio."
            ),
        }

        # Referência declarada: sem escolha explícita, o parâmetro
        # informado decide (CNPJ ou preço); sem nenhum, a mediana.
        referencia_norm = (
            normalizar_nome(referencia or "").lower()
            .replace(" ", "_").replace("-", "_")
        )
        apelidos_referencia = {
            "": None,
            "mediana": "mediana",
            "mediana_cidade": "mediana",
            "mediana_da_cidade": "mediana",
            "cnpj": "cnpj",
            "posto_habitual": "cnpj",
            "cnpj_referencia": "cnpj",
            "preco_informado": "preco_informado",
            "preco": "preco_informado",
            "informado": "preco_informado",
        }
        if referencia_norm not in apelidos_referencia:
            raise _ErroConsulta(
                f"Referência desconhecida: {referencia!r}. Use 'mediana' "
                "(padrão), 'cnpj' com cnpj_referencia, ou "
                "'preco_informado' com preco_referencia.",
                premissas=premissas,
            )
        tipo_referencia = apelidos_referencia[referencia_norm]
        if tipo_referencia is None:
            if cnpj_referencia and preco_referencia is not None:
                raise _ErroConsulta(
                    "Foram informados cnpj_referencia e preco_referencia; "
                    "escolha uma referência só com referencia='cnpj' ou "
                    "referencia='preco_informado'.",
                    premissas=premissas,
                )
            tipo_referencia = (
                "cnpj" if cnpj_referencia
                else "preco_informado" if preco_referencia is not None
                else "mediana"
            )
        elif tipo_referencia == "mediana" and (
            cnpj_referencia or preco_referencia is not None
        ):
            raise _ErroConsulta(
                "referencia='mediana' não combina com cnpj_referencia nem "
                "preco_referencia; retire o parâmetro extra ou escolha a "
                "referência dele.",
                premissas=premissas,
            )
        elif tipo_referencia == "cnpj" and preco_referencia is not None:
            raise _ErroConsulta(
                "referencia='cnpj' não combina com preco_referencia; "
                "informe uma referência só.",
                premissas=premissas,
            )
        elif tipo_referencia == "preco_informado" and cnpj_referencia:
            raise _ErroConsulta(
                "referencia='preco_informado' não combina com "
                "cnpj_referencia; informe uma referência só.",
                premissas=premissas,
            )

        recorte, codigo_ibge, _ = _recorte(cidade, uf, cidade_obrigatoria=True)
        semana_pedida = _resolver_semana(base, semana)
        try:
            semana_usada, linhas_cidade = _linhas(
                base, produto=codigo, semana=semana_pedida,
                codigo_ibge=codigo_ibge,
            )
        except _ErroConsulta as erro:
            raise _ErroConsulta(
                erro.mensagem,
                premissas=premissas,
                produto=_produto_dict(codigo),
                recorte=recorte,
                **erro.extras,
            ) from erro
        linhas = (
            _filtrar_por_trecho(linhas_cidade, trecho) if trecho
            else linhas_cidade
        )
        estatisticas_cidade = _estatisticas(linhas_cidade)

        posto_referencia: dict[str, Any] | None = None
        if tipo_referencia == "mediana":
            preco_ref = estatisticas_cidade["mediana"]
            referencia_dict: dict[str, Any] = {
                "tipo": "mediana_cidade",
                "preco": preco_ref,
                "unidade": _produto_dict(codigo)["unidade"],
                "semana_referencia": semana_usada,
                "amostra_cidade": len(linhas_cidade),
                "descricao": (
                    "Mediana simples dos preços pesquisados na cidade "
                    "inteira na semana, sem peso por volume vendido."
                ),
            }
        elif tipo_referencia == "preco_informado":
            if preco_referencia is None:
                raise _ErroConsulta(
                    "referencia='preco_informado' pede preco_referencia "
                    f"(preço por {unidade_quantidade} que você pagaria sem "
                    "desviar).",
                    premissas=premissas,
                    produto=_produto_dict(codigo),
                    recorte=recorte,
                    semana_referencia=semana_usada,
                )
            preco_ref = _numero_cesta(
                "preco_referencia", preco_referencia, 1000
            )
            minimo, maximo = FAIXA_PLAUSIVEL[codigo]
            if not minimo <= preco_ref <= maximo:
                raise _ErroConsulta(
                    f"preco_referencia fora da faixa plausível de "
                    f"{_produto_dict(codigo)['rotulo']} "
                    f"(R$ {_fmt_cesta(minimo)} a R$ {_fmt_cesta(maximo)} "
                    f"por {unidade_quantidade}): {preco_referencia!r}. "
                    "Confira se é o preço por unidade, sem erro de casa "
                    "decimal; nenhum número foi estimado.",
                    premissas=premissas,
                    produto=_produto_dict(codigo),
                    recorte=recorte,
                    semana_referencia=semana_usada,
                )
            referencia_dict = {
                "tipo": "preco_informado",
                "preco": round(preco_ref, 3),
                "unidade": _produto_dict(codigo)["unidade"],
                "semana_referencia": None,
                "descricao": (
                    "Preço informado por quem consulta, não conferido na "
                    "amostra da ANP; os preços dos postos são os da semana "
                    "de referência."
                ),
            }
            preco_ref = referencia_dict["preco"]
        else:  # cnpj
            digitos = re.sub(r"\D", "", cnpj_referencia or "")
            if not cnpj_valido(digitos):
                raise _ErroConsulta(
                    f"CNPJ de referência inválido: {cnpj_referencia!r}. "
                    "Informe os 14 dígitos do posto habitual, com ou sem "
                    "pontuação.",
                    premissas=premissas,
                    produto=_produto_dict(codigo),
                    recorte=recorte,
                    semana_referencia=semana_usada,
                )
            registros = [
                dict(linha)
                for linha in base.conexao.execute(
                    "SELECT * FROM precos WHERE cnpj = ? AND produto = ? "
                    "AND semana = ? ORDER BY data_coleta DESC",
                    (digitos, codigo, semana_usada),
                )
            ]
            if not registros:
                raise _ErroConsulta(
                    f"O posto habitual de CNPJ {digitos} não tem preço de "
                    f"{_produto_dict(codigo)['rotulo']} na semana de "
                    f"{semana_usada} na amostra da ANP, então a conta não "
                    "foi feita e a referência não caiu para a mediana. "
                    "Informe outro CNPJ, um preco_referencia, ou peça "
                    "referencia='mediana' explicitamente.",
                    premissas=premissas,
                    produto=_produto_dict(codigo),
                    recorte=recorte,
                    semana_referencia=semana_usada,
                    referencia={
                        "tipo": "cnpj",
                        "cnpj": digitos,
                        "disponivel": False,
                        "semana_referencia": semana_usada,
                    },
                    cruzamento_sugerido=cruzamento_sugerido(digitos),
                )
            linha_ref = registros[0]
            posto_referencia = _posto_dict(linha_ref)
            preco_ref = round(linha_ref["preco"], 3)
            referencia_dict = {
                "tipo": "cnpj",
                "preco": preco_ref,
                "unidade": _produto_dict(codigo)["unidade"],
                "semana_referencia": semana_usada,
                "descricao": (
                    "Preço do posto habitual pelo CNPJ, coletado na mesma "
                    "semana dos candidatos."
                ),
                "posto": posto_referencia,
            }
            if linha_ref["codigo_ibge"] != codigo_ibge:
                referencia_dict["observacao"] = (
                    "O posto habitual fica em "
                    f"{linha_ref['municipio']}/{linha_ref['uf']}, fora da "
                    "cidade dos candidatos; o preço usado é o dele na "
                    "mesma semana, declarado aqui."
                )

        ordenadas = sorted(
            linhas, key=lambda linha: (linha["preco"], linha["revenda"])
        )
        postos: list[dict[str, Any]] = []
        for posicao, linha in enumerate(ordenadas[:limite_ok], start=1):
            preco = round(linha["preco"], 3)
            diferenca = preco_ref - preco
            bruta = quantidade * diferenca
            equilibrio = (
                bruta * consumo / preco if bruta > 0 else 0.0
            )
            if desvio is None:
                combustivel_desvio = None
                custo_desvio = None
                liquida = None
                if bruta < -margem:
                    veredito = "nao_vale"
                    explicacao = (
                        "Mesmo sem desvio já sai mais caro que a "
                        f"referência: economia bruta de R$ "
                        f"{_fmt_cesta(round(bruta, 2))} no abastecimento."
                    )
                elif bruta <= margem:
                    veredito = "depende_do_desvio"
                    explicacao = (
                        "Sem desvio informado não há veredito fechado: a "
                        f"economia bruta é R$ {_fmt_cesta(round(bruta, 2))} "
                        "e a distância de equilíbrio é "
                        f"{_fmt_cesta(round(equilibrio, 2))} km de ida e "
                        "volta; desvio maior que isso consome a economia."
                    )
                else:
                    veredito = "depende_do_desvio"
                    explicacao = (
                        "Sem desvio informado não há veredito fechado: "
                        "compensa, só na conta de combustível, se o seu "
                        "desvio de ida e volta ficar abaixo da distância "
                        f"de equilíbrio de {_fmt_cesta(round(equilibrio, 2))} "
                        "km (com a margem de empate declarada, a faixa do "
                        "empate fica em torno dela)."
                    )
            else:
                combustivel_desvio = desvio / consumo
                custo_desvio = combustivel_desvio * preco
                liquida = bruta - custo_desvio
                if liquida > margem:
                    veredito = "vale"
                elif liquida < -margem:
                    veredito = "nao_vale"
                else:
                    veredito = "empata"
                explicacao = (
                    f"Economia bruta de R$ {_fmt_cesta(round(bruta, 2))} "
                    f"menos R$ {_fmt_cesta(round(custo_desvio, 2))} do "
                    f"combustível do desvio informado de "
                    f"{_fmt_cesta(desvio)} km: economia líquida de R$ "
                    f"{_fmt_cesta(round(liquida, 2))}, "
                    + (
                        "acima da margem de empate declarada."
                        if veredito == "vale" else
                        "abaixo da margem de empate declarada; o desvio "
                        "passa da distância de equilíbrio."
                        if veredito == "nao_vale" else
                        "dentro da margem de empate declarada."
                    )
                )
            postos.append(
                {
                    **_posto_dict(linha, posicao),
                    "diferenca_referencia_menos_posto_rs_por_unidade": (
                        round(diferenca, 3)
                    ),
                    "economia_bruta_rs": round(bruta, 2),
                    "combustivel_desvio_quantidade": (
                        round(combustivel_desvio, 3)
                        if combustivel_desvio is not None else None
                    ),
                    "combustivel_desvio_unidade": unidade_quantidade,
                    "custo_desvio_rs": (
                        round(custo_desvio, 2)
                        if custo_desvio is not None else None
                    ),
                    "economia_liquida_rs": (
                        round(liquida, 2) if liquida is not None else None
                    ),
                    "distancia_equilibrio_km": round(equilibrio, 2),
                    "veredito": veredito,
                    "veredito_explicacao": explicacao,
                }
            )

        cruzamentos: dict[str, dict[str, Any]] = {
            posto["cnpj"]: posto["cruzamento_sugerido"] for posto in postos
        }
        if posto_referencia:
            cruzamentos[posto_referencia["cnpj"]] = (
                posto_referencia["cruzamento_sugerido"]
            )
        datas_coleta = [linha["data_coleta"] for linha in linhas_cidade]
        if posto_referencia:
            datas_coleta.append(posto_referencia["data_coleta"])
        metodo = (
            "Candidatos: postos pesquisados mais baratos da cidade na "
            "semana (mesmos de postos_mais_baratos"
            + (", filtrados pelo trecho de endereço" if trecho else "")
            + f"), referência {referencia_dict['tipo']} de R$ "
            f"{_fmt_cesta(preco_ref)} por {unidade_quantidade}; "
            f"quantidade de {_fmt_cesta(quantidade)} "
            f"{unidade_quantidade} e consumo de {_fmt_cesta(consumo)} "
            f"{unidade_consumo} informados; desvio de ida e volta "
            + (
                f"de {_fmt_cesta(desvio)} km informado por quem consulta "
                "(nunca calculado nem estimado pelo servidor, pois a "
                "fonte não traz coordenadas)"
                if desvio is not None else
                "não informado, então cada posto devolve a distância de "
                "equilíbrio em vez de economia líquida"
            )
            + f"; margem de empate de R$ {_fmt_cesta(margem)} declarada. "
            "Economia líquida = quantidade × (referência − posto) − "
            "(km extras ÷ consumo) × preço do posto; distância de "
            "equilíbrio = economia bruta × consumo ÷ preço do posto. "
            "Conta só de combustível, sem tempo, trânsito ou desgaste; "
            "preço da data de coleta, que pode ter mudado desde então."
        )
        resposta: dict[str, Any] = {
            "produto": _produto_dict(codigo),
            "recorte": recorte,
            "semana_referencia": semana_usada,
            "amostra_postos": len(linhas),
            "amostra_cidade": len(linhas_cidade),
            "retornados": len(postos),
            "mediana_cidade": estatisticas_cidade["mediana"],
            "referencia": referencia_dict,
            "premissas": premissas,
            "postos": postos,
            "cruzamentos_sugeridos": list(cruzamentos.values()),
            "observacao": (
                "Veredito só da conta de combustível, sempre com os "
                "números e as premissas ao lado — não é recomendação de "
                "posto. Os candidatos são os pesquisados pela ANP na "
                "semana, não todos os postos da cidade, e o preço é o da "
                "coleta, que pode ter mudado desde então."
            ),
            "fonte": montar_fonte(
                semana_referencia=semana_usada,
                datas_coleta=datas_coleta,
                amostra=len(linhas),
                metodo=metodo,
            ),
        }
        if trecho:
            resposta["filtro_endereco"] = _filtro_endereco_dict(
                trecho, linhas_cidade, linhas
            )
            if not linhas:
                resposta["sugestoes_endereco"] = _sugestoes_endereco(
                    linhas_cidade
                )
        alertas: list[str] = []
        if trecho and not linhas:
            alertas.append(
                f"Nenhum dos {len(linhas_cidade)} postos pesquisados na "
                f"cidade nesta semana tem {trecho!r} no endereço coletado, "
                "então nenhum candidato foi avaliado. Veja "
                "sugestoes_endereco para os bairros e ruas que a amostra "
                "traz."
            )
        else:
            alertas.extend(_alertas_amostra(len(linhas)))
        if alertas:
            resposta["alertas"] = alertas
        return resposta

    return _com_base(caminho_base, consultar)


# ---------------------------------------------------------------- combinadas


def dossie_posto(
    cnpj: str,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Dossiê da revenda: ficha, preços, bandeira, histórico e cruzamento."""

    def consultar(base: _Base) -> dict[str, Any]:
        ficha = consultar_posto_cnpj(cnpj, caminho_base=base.caminho)
        if "erro" in ficha:
            return ficha
        digitos = ficha["cnpj"]
        registros = _reduzir_semana(
            [
                dict(linha)
                for linha in base.conexao.execute(
                    "SELECT * FROM precos WHERE cnpj = ? ORDER BY semana, data_coleta",
                    (digitos,),
                )
            ]
        )
        falhas: list[str] = []
        comparacao_bandeira: list[dict[str, Any]] = []
        for atual in ficha["precos_atuais"]:
            produto = atual["produto"]["codigo"]
            semana = atual["semana_referencia"]
            try:
                _, linhas_cidade = _linhas(
                    base,
                    produto=produto,
                    semana=semana,
                    codigo_ibge=ficha["endereco"]["codigo_ibge"],
                )
            except _ErroConsulta as erro:
                falhas.append(f"{produto}: {erro.mensagem}")
                continue
            bandeira = normalizar_nome(ficha["bandeira"]).upper()
            mesma = [
                linha
                for linha in linhas_cidade
                if normalizar_nome(linha["bandeira"]).upper() == bandeira
            ]
            branca = [linha for linha in linhas_cidade if linha["bandeira_branca"]]
            bandeiradas = [
                linha for linha in linhas_cidade if not linha["bandeira_branca"]
            ]

            def resumo(grupo: list[dict[str, Any]]) -> dict[str, Any] | None:
                if not grupo:
                    return None
                return _stats_precos([linha["preco"] for linha in grupo])

            ordenadas_mesma = sorted(mesma, key=lambda linha: linha["preco"])
            posicao_mesma = next(
                (
                    indice
                    for indice, linha in enumerate(ordenadas_mesma, start=1)
                    if linha["cnpj"] == digitos
                ),
                None,
            )
            comparacao_bandeira.append(
                {
                    "produto": atual["produto"],
                    "semana_referencia": semana,
                    "preco_posto": atual["preco"],
                    "mesma_bandeira_na_cidade": resumo(mesma),
                    "posicao_na_bandeira": posicao_mesma,
                    "bandeira_branca_na_cidade": resumo(branca),
                    "bandeiradas_na_cidade": resumo(bandeiradas),
                }
            )
            if len(mesma) < AMOSTRA_PEQUENA:
                falhas.append(
                    f"{produto}: só {len(mesma)} posto(s) da mesma bandeira na "
                    "amostra da cidade; comparação de bandeira é indicativa."
                )
        historico_por_produto: dict[str, Any] = {}
        for produto in sorted({linha["produto"] for linha in registros}):
            grupo = [linha for linha in registros if linha["produto"] == produto]
            pontos = [
                {
                    "semana_referencia": linha["semana"],
                    "data_coleta": linha["data_coleta"],
                    "preco": round(linha["preco"], 3),
                }
                for linha in grupo
            ]
            variacao = None
            if len(pontos) >= 2:
                diferenca = pontos[-1]["preco"] - pontos[0]["preco"]
                variacao = {
                    "desde": pontos[0]["semana_referencia"],
                    "diferenca_rs": round(diferenca, 3),
                    "diferenca_pct": round(
                        100 * diferenca / pontos[0]["preco"], 2
                    ),
                }
            else:
                falhas.append(
                    f"{produto}: só uma semana guardada para esta revenda; "
                    "sem variação histórica."
                )
            historico_por_produto[produto] = {
                "produto": _produto_dict(produto),
                "pontos": pontos,
                "variacao_no_periodo": variacao,
            }
        semanas = sorted({linha["semana"] for linha in registros})
        resposta = {
            **ficha,
            "presenca_na_base": {
                "primeira_semana": semanas[0],
                "ultima_semana": semanas[-1],
                "semanas_com_coleta": len(semanas),
                "produtos": sorted(historico_por_produto),
            },
            "comparacao_bandeira": comparacao_bandeira,
            "historico_por_produto": historico_por_produto,
            "falhas_parciais": falhas,
        }
        return resposta

    return _com_base(caminho_base, consultar)


def _ranking_cidade(
    base: _Base,
    *,
    produto: str,
    semana: str,
    codigo_ibge: str,
    uf: str,
) -> dict[str, Any]:
    linhas = _reduzir_semana(
        _linhas_produto(base, produto=produto, semanas=[semana])
    )
    por_cidade: dict[str, list[dict[str, Any]]] = {}
    for linha in linhas:
        por_cidade.setdefault(linha["codigo_ibge"], []).append(linha)
    medias = {
        codigo: statistics.fmean([linha["preco"] for linha in grupo])
        for codigo, grupo in por_cidade.items()
    }
    ordenadas = sorted(medias.items(), key=lambda item: item[1])

    def posicao(codigos: list[str]) -> int | None:
        ordenados = sorted(codigos, key=lambda codigo: medias[codigo])
        return (
            ordenados.index(codigo_ibge) + 1
            if codigo_ibge in ordenados
            else None
        )

    cidades_uf = [
        codigo
        for codigo, grupo in por_cidade.items()
        if grupo[0]["uf"] == uf
    ]
    return {
        "criterio": "média simples da cidade, da menor para a maior",
        "posicao_nacional": posicao([codigo for codigo, _ in ordenadas]),
        "cidades_no_ranking_nacional": len(ordenadas),
        "posicao_estadual": posicao(cidades_uf),
        "cidades_no_ranking_estadual": len(cidades_uf),
    }


def raio_x_cidade(
    cidade: str,
    uf: str | None = None,
    semana: str | None = None,
    limite: int = 3,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Retrato semanal da cidade: produtos, paridade, dispersão e rankings."""

    def consultar(base: _Base) -> dict[str, Any]:
        limite_ok = _validar_limite(limite)
        recorte, codigo_ibge, _ = _recorte(cidade, uf, cidade_obrigatoria=True)
        assert codigo_ibge is not None
        semana_pedida = _resolver_semana(base, semana)
        if semana_pedida is None:
            linha = base.conexao.execute(
                "SELECT MAX(semana) FROM precos WHERE codigo_ibge = ?",
                (codigo_ibge,),
            ).fetchone()
            if not linha or not linha[0]:
                raise _sem_dado(base, "gasolina_c", codigo_ibge, None, None)
            semana_pedida = linha[0]
        produtos = [
            "gasolina_c",
            "etanol",
            "diesel_s10",
            "diesel_s500",
            "gnv",
            "glp_p13",
            "gasolina_aditivada",
        ]
        secoes: dict[str, Any] = {}
        falhas: list[str] = []
        todas_linhas: list[dict[str, Any]] = []
        cruzamentos: dict[str, dict[str, Any]] = {}
        for produto in produtos:
            try:
                _, linhas = _linhas(
                    base, produto=produto, semana=semana_pedida,
                    codigo_ibge=codigo_ibge,
                )
            except _ErroConsulta as erro:
                secoes[produto] = {
                    "produto": _produto_dict(produto),
                    "disponivel": False,
                    "motivo": erro.mensagem,
                }
                falhas.append(f"{produto}: sem dado na semana do raio-X.")
                continue
            todas_linhas.extend(linhas)
            estatisticas = _estatisticas(linhas)
            ordenadas = sorted(linhas, key=lambda linha: linha["preco"])
            mais_baratos = [
                _posto_dict(linha, posicao)
                for posicao, linha in enumerate(ordenadas[:limite_ok], start=1)
            ]
            for posto in mais_baratos:
                cruzamentos[posto["cnpj"]] = posto["cruzamento_sugerido"]
            pontos, _ = _serie_semanal(
                base,
                produto=produto,
                codigo_ibge=codigo_ibge,
                uf=None,
                ate_semana=semana_pedida,
                limite=4,
            )
            tendencia = None
            if len(pontos) >= 2:
                diferenca = pontos[-1]["media"] - pontos[0]["media"]
                tendencia = {
                    "semanas": len(pontos),
                    "desde": pontos[0]["semana_referencia"],
                    "media_inicial": pontos[0]["media"],
                    "media_final": pontos[-1]["media"],
                    "diferenca_rs": round(diferenca, 3),
                    "diferenca_pct": round(
                        100 * diferenca / pontos[0]["media"], 2
                    ),
                    "serie": pontos,
                }
            dispersao = estatisticas["maximo"] - estatisticas["minimo"]
            secoes[produto] = {
                "produto": _produto_dict(produto),
                "disponivel": True,
                **estatisticas,
                "dispersao": {
                    "diferenca_max_min_rs": round(dispersao, 3),
                    "diferenca_sobre_mediana_pct": round(
                        100 * dispersao / estatisticas["mediana"], 2
                    ),
                },
                "mais_baratos": mais_baratos,
                "tendencia_ultimas_semanas": tendencia,
                "ranking": _ranking_cidade(
                    base,
                    produto=produto,
                    semana=semana_pedida,
                    codigo_ibge=codigo_ibge,
                    uf=recorte["uf"],
                ),
            }
            if len(linhas) < AMOSTRA_PEQUENA:
                falhas.append(
                    f"{produto}: amostra pequena na cidade "
                    f"({len(linhas)} revenda(s)); ranking e média são indicativos."
                )
        if not todas_linhas:
            raise _sem_dado(base, "gasolina_c", codigo_ibge, None, semana_pedida)
        paridade = None
        if secoes["etanol"].get("disponivel") and secoes["gasolina_c"].get(
            "disponivel"
        ):
            razao = secoes["etanol"]["media"] / secoes["gasolina_c"]["media"]
            paridade = {
                "paridade_media": round(razao, 4),
                "recomendacao_pelas_medias": (
                    "etanol" if razao < 0.70 else "gasolina" if razao > 0.70
                    else "tanto_faz"
                ),
                "regra_dos_70": (
                    "Referência comum, não verdade para todo carro: etanol "
                    "compensa até 70% do preço da gasolina."
                ),
            }
        else:
            falhas.append("paridade etanol/gasolina: falta um dos produtos.")
        resumo = {
            produto: (
                secoes[produto]["media"]
                if secoes[produto].get("disponivel")
                else None
            )
            for produto in ("gasolina_c", "etanol", "diesel_s10", "glp_p13")
        }
        return {
            "recorte": recorte,
            "semana_referencia": semana_pedida,
            "resumo_medias": resumo,
            "paridade_etanol_gasolina": paridade,
            "produtos": secoes,
            "falhas_parciais": falhas,
            "cruzamentos_sugeridos": list(cruzamentos.values()),
            "observacao": (
                "Retrato da amostra semanal da ANP na cidade, não de todos os "
                "postos; rankings comparam médias das cidades pesquisadas."
            ),
            "fonte": montar_fonte(
                semana_referencia=semana_pedida,
                datas_coleta=[linha["data_coleta"] for linha in todas_linhas],
                amostra=len(todas_linhas),
                metodo=METODO_HISTORICO,
            ),
        }

    return _com_base(caminho_base, consultar)


_UNIDADES_GOVERNO = {
    "gasolina_c": {"litro", "l", "r_litro"},
    "gasolina_aditivada": {"litro", "l", "r_litro"},
    "etanol": {"litro", "l", "r_litro"},
    "diesel_s500": {"litro", "l", "r_litro"},
    "diesel_s10": {"litro", "l", "r_litro"},
    "gnv": {"m3", "metro_cubico", "r_m3"},
    "glp_p13": {"botijao", "botijao_13kg", "13kg", "unidade", "r_13kg"},
}


def _unidade_governo_normalizada(unidade: str | None) -> str:
    texto = normalizar_nome(unidade or "").lower()
    texto = texto.replace("r$", "").replace("/", "_").replace("³", "3")
    return re.sub(r"[^a-z0-9]+", "_", texto).strip("_")


def _data_governo(texto: str | None) -> date | None:
    if not texto:
        return None
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(str(texto).strip(), formato).date()
        except ValueError:
            continue
    return None


def preco_governo_vs_bomba(
    produto: str,
    cidade: str | None = None,
    uf: str | None = None,
    semana: str | None = None,
    cnpj: str | None = None,
    preco_governo: float | None = None,
    unidade_governo: str | None = None,
    data_governo: str | None = None,
    produto_governo: str | None = None,
    quantidade: float | None = None,
    inclui_entrega: bool | None = None,
    impostos_incluidos: bool | None = None,
    fonte_governo: str | None = None,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Compara preço público informado com a bomba, ou recusa sem forçar número.

    Este servidor não chama o irmão: o preço do contrato/item vem de quem
    consulta (por exemplo, obtido no mcp-portal-transparencia) e é declarado
    como informado, não verificado aqui. Sem produto, unidade, data e preço
    unitário comparáveis, a resposta é a recusa explícita com os critérios.
    """

    def consultar(base: _Base) -> dict[str, Any]:
        codigo = _resolver_produto(produto)
        digitos = re.sub(r"\D", "", cnpj or "") or None
        if digitos and not cnpj_valido(digitos):
            raise _ErroConsulta(f"CNPJ inválido: {cnpj!r}.")
        recorte, codigo_ibge, uf_recorte = _recorte(cidade, uf)
        semana_pedida = _resolver_semana(base, semana)
        posto = None
        if digitos:
            registros = [
                dict(linha)
                for linha in base.conexao.execute(
                    "SELECT * FROM precos WHERE cnpj = ? AND produto = ? "
                    "ORDER BY data_coleta DESC",
                    (digitos, codigo),
                )
            ]
            if semana_pedida:
                registros = [
                    linha for linha in registros if linha["semana"] == semana_pedida
                ]
            if registros:
                posto = registros[0]
                if not cidade:
                    recorte = {
                        "tipo": "municipio",
                        "municipio": posto["municipio"],
                        "uf": posto["uf"],
                        "codigo_ibge": posto["codigo_ibge"],
                    }
                    codigo_ibge, uf_recorte = posto["codigo_ibge"], None
                semana_pedida = posto["semana"]
        semana_usada, linhas = _linhas(
            base,
            produto=codigo,
            semana=semana_pedida,
            codigo_ibge=codigo_ibge,
            uf=uf_recorte,
        )
        estatisticas = _estatisticas(linhas)
        referencia = posto["preco"] if posto else estatisticas["mediana"]
        referencia_tipo = (
            "preco_do_posto" if posto else "mediana_do_recorte"
        )
        mercado = {
            "produto": _produto_dict(codigo),
            "recorte": recorte,
            "semana_referencia": semana_usada,
            **estatisticas,
            "referencia_usada": round(referencia, 3),
            "referencia_tipo": referencia_tipo,
            "posto": _posto_dict(posto) if posto else None,
        }
        criterios: list[dict[str, Any]] = []
        recusas: list[str] = []
        alertas_governo: list[str] = []
        if digitos and posto is None:
            alertas_governo.append(
                "O CNPJ informado não consta na amostra da ANP para este "
                "produto e semana; a referência é a mediana do recorte, não "
                "o preço do posto."
            )
        ressalvas = [
            "Preço de contrato pode embutir volume, prazo, entrega e condições "
            "que o preço de bomba não tem; diferença não é prova de irregularidade.",
            "A referência de mercado é a amostra semanal da ANP, não todos os postos.",
        ]

        def criterio(nome: str, ok: bool | None, detalhe: str) -> None:
            criterios.append(
                {
                    "criterio": nome,
                    "status": (
                        "atendido" if ok else "nao_atendido" if ok is False
                        else "desconhecido"
                    ),
                    "detalhe": detalhe,
                }
            )
            if ok is False:
                recusas.append(detalhe)

        if posto is not None and cidade and posto["codigo_ibge"] != codigo_ibge:
            criterio(
                "mesmo_recorte",
                False,
                "O posto do CNPJ fica em outro município que o recorte "
                "pedido; informe a cidade do posto ou retire o CNPJ.",
            )
        elif posto is not None and uf and not cidade and posto["uf"] != uf_recorte:
            criterio(
                "mesmo_recorte",
                False,
                "O posto do CNPJ fica em outra UF que o recorte pedido.",
            )
        if preco_governo is None:
            criterio(
                "preco_unitario_governo",
                False,
                "Preço unitário pago pelo governo não foi informado; obtenha o "
                "preço do item no contrato (por exemplo, no "
                "mcp-portal-transparencia) antes de comparar.",
            )
            preco_valido = None
        else:
            try:
                preco_valido = float(preco_governo)
            except (TypeError, ValueError):
                preco_valido = None
            minimo, maximo = FAIXA_PLAUSIVEL[codigo]
            ok = (
                preco_valido is not None
                and minimo <= preco_valido <= maximo
            )
            criterio(
                "preco_unitario_governo",
                ok,
                (
                    "Preço unitário informado dentro da faixa plausível do produto."
                    if ok
                    else "Preço informado fora da faixa plausível do produto; "
                    "provavelmente é valor total, lote ou unidade diferente."
                ),
            )
            if not ok:
                preco_valido = None
        if produto_governo:
            try:
                codigo_governo = _resolver_produto(produto_governo)
            except _ErroConsulta:
                codigo_governo = None
            criterio(
                "mesmo_produto",
                codigo_governo == codigo,
                (
                    "Produto do contrato é o mesmo da referência ANP."
                    if codigo_governo == codigo
                    else "Produto do contrato difere do produto de mercado ou "
                    "não foi reconhecido; não comparar produtos diferentes."
                ),
            )
        else:
            criterio(
                "mesmo_produto",
                None,
                "Produto do item do contrato não foi declarado; a comparação "
                "pressupõe que é o mesmo produto pedido.",
            )
            ressalvas.append("Produto do contrato não declarado na chamada.")
        unidade_norm = _unidade_governo_normalizada(unidade_governo)
        unidade_ok = unidade_norm in _UNIDADES_GOVERNO[codigo]
        criterio(
            "mesma_unidade",
            unidade_ok if unidade_governo else False,
            (
                "Unidade do contrato é a mesma da referência ANP."
                if unidade_ok
                else "Unidade do contrato ausente ou diferente da referência "
                f"ANP ({PRODUTOS[codigo][1]}); valor total ou por lote não "
                "se compara com preço de bomba."
            ),
        )
        data = _data_governo(data_governo)
        if data is None:
            criterio(
                "mesmo_periodo",
                False,
                "Data do preço do contrato ausente ou inválida; sem período "
                "não há comparação honesta com a semana da ANP.",
            )
        else:
            distancia = abs(
                (data - date.fromisoformat(semana_usada)).days
            )
            criterio(
                "mesmo_periodo",
                distancia <= 31,
                (
                    f"Data do contrato a {distancia} dia(s) da semana de "
                    "referência da ANP."
                    if distancia <= 31
                    else f"Data do contrato a {distancia} dias da semana de "
                    "referência da ANP; períodos distantes demais para comparar."
                ),
            )
        criterio(
            "sem_entrega_embutida",
            False if inclui_entrega else True if inclui_entrega is False else None,
            (
                "Preço do contrato inclui entrega; o preço de bomba é na "
                "revenda, sem entrega ao órgão. Não comparar diretamente."
                if inclui_entrega
                else "Entrega não embutida declarada."
                if inclui_entrega is False
                else "Não declarado se o preço inclui entrega."
            ),
        )
        if inclui_entrega is None:
            ressalvas.append("Entrega embutida ou não: desconhecido.")
        criterio(
            "impostos_comparaveis",
            False if impostos_incluidos is False else True
            if impostos_incluidos
            else None,
            (
                "Preço do contrato sem impostos; o preço de bomba os inclui. "
                "Não comparar diretamente."
                if impostos_incluidos is False
                else "Impostos incluídos declarados."
                if impostos_incluidos
                else "Não declarado se o preço inclui impostos."
            ),
        )
        if impostos_incluidos is None:
            ressalvas.append("Impostos incluídos ou não: desconhecido.")
        if quantidade is not None:
            try:
                quantidade_valida = float(quantidade) > 0
            except (TypeError, ValueError):
                quantidade_valida = False
            criterio(
                "quantidade",
                quantidade_valida,
                (
                    "Quantidade informada; volume grande pode justificar preço "
                    "diferente do varejo."
                    if quantidade_valida
                    else "Quantidade inválida informada."
                ),
            )
            if quantidade_valida:
                ressalvas.append(
                    "Quantidade do contrato informada; escala e prazo podem "
                    "explicar parte da diferença."
                )
        governo = {
            "preco_unitario_informado": preco_governo,
            "unidade_informada": unidade_governo,
            "data_informada": data_governo,
            "produto_informado": produto_governo,
            "quantidade_informada": quantidade,
            "inclui_entrega": inclui_entrega,
            "impostos_incluidos": impostos_incluidos,
            "fonte": fonte_governo
            or "Informado na chamada; não verificado por este servidor.",
        }
        resposta: dict[str, Any] = {
            "comparavel": not recusas and preco_valido is not None,
            "mercado": mercado,
            "governo": governo,
            "criterios_comparabilidade": criterios,
            "ressalvas": ressalvas,
            "fonte": _fonte(semana_usada, linhas),
        }
        if alertas_governo:
            resposta["alertas"] = alertas_governo
        if digitos:
            resposta["cruzamento_sugerido"] = cruzamento_sugerido(digitos)
        if recusas or preco_valido is None:
            resposta["comparavel"] = False
            resposta["motivos_recusa"] = recusas
            resposta["instrucao"] = (
                "Não force um número: obtenha preço unitário, produto, unidade "
                "e data do item do contrato — com o CNPJ, no conector "
                "mcp-portal-transparencia — e chame de novo."
            )
            return resposta
        diferenca = preco_valido - referencia
        resposta["comparacao"] = {
            "referencia_mercado": round(referencia, 3),
            "referencia_tipo": referencia_tipo,
            "preco_governo": round(preco_valido, 3),
            "diferenca_rs": round(diferenca, 3),
            "diferenca_pct": round(100 * diferenca / referencia, 2),
            "leitura": (
                "acima_da_referencia" if diferenca > 0
                else "abaixo_da_referencia" if diferenca < 0
                else "igual_a_referencia"
            ),
            "aviso": (
                "Diferença em relação à referência de mercado da semana; "
                "não é, sozinha, prova de sobrepreço nem de irregularidade."
            ),
        }
        return resposta

    return _com_base(caminho_base, consultar)

# ---------------------------------------------------------------- alinhamento e fronteira

METODO_ALINHAMENTO = (
    "Concentração descritiva sobre os preços coletados na cidade e semana "
    "(um preço por revenda, o da coleta mais recente): percentual de "
    "revendas no preço mais comum, preços distintos e dispersão entre "
    "mínimo, mediana e máximo. Leitura declarada: 90% ou mais no preço "
    "mais comum é concentração muito alta; 70% ou mais, alta; 50% ou "
    "mais, moderada; abaixo disso, preços dispersos. Preço igual, por si "
    "só, não mostra a causa: custos regionais semelhantes, mesma "
    "distribuidora e amostra pequena também produzem preços parecidos."
)

METODO_FRONTEIRA = (
    "Pares de municípios limítrofes em UFs diferentes, derivados da malha "
    "municipal simplificada do IBGE (segmento de borda compartilhado; "
    "arquivo fronteiras.json do pacote, com fonte e método). Diferença de "
    "medianas da amostra semanal da ANP entre os dois lados, um preço por "
    "revenda e semana. A diferença descreve o padrão; não atribui causa "
    "(imposto, logística e concorrência local não são medidos aqui)."
)


def _validar_semanas_pedidas(semanas: int) -> int:
    try:
        valor = int(semanas)
    except (TypeError, ValueError):
        raise _ErroConsulta(f"Semanas inválidas: {semanas!r}. Use de 1 a 52.")
    if not 1 <= valor <= 52:
        raise _ErroConsulta("Semanas fora da faixa: use de 1 a 52.")
    return valor


def _resumo_alinhamento(linhas: list[dict[str, Any]]) -> dict[str, Any]:
    precos = [round(linha["preco"], 3) for linha in linhas]
    contagens = Counter(precos)
    # Empate no preço mais comum: o menor preço, para a leitura ser estável.
    mais_comum, postos_mais_comum = sorted(
        contagens.items(), key=lambda item: (-item[1], item[0])
    )[0]
    percentual = round(100 * postos_mais_comum / len(precos), 2)
    if percentual >= 90:
        leitura = "concentracao_muito_alta"
    elif percentual >= 70:
        leitura = "concentracao_alta"
    elif percentual >= 50:
        leitura = "concentracao_moderada"
    else:
        leitura = "precos_dispersos"
    estatisticas = _estatisticas(linhas)
    amplitude = estatisticas["maximo"] - estatisticas["minimo"]
    distribuicao = [
        {
            "preco": preco,
            "postos": quantidade,
            "percentual_postos": round(100 * quantidade / len(precos), 2),
        }
        for preco, quantidade in sorted(
            contagens.items(), key=lambda item: (-item[1], item[0])
        )[:10]
    ]
    return {
        **estatisticas,
        "preco_mais_comum": mais_comum,
        "postos_no_preco_mais_comum": postos_mais_comum,
        "percentual_no_preco_mais_comum": percentual,
        "precos_distintos": len(contagens),
        "amplitude_rs": round(amplitude, 3),
        "amplitude_sobre_mediana_pct": round(
            100 * amplitude / estatisticas["mediana"], 2
        )
        if estatisticas["mediana"]
        else None,
        "leitura": leitura,
        "amostra_pequena": len(linhas) < AMOSTRA_PEQUENA,
        "distribuicao_precos": distribuicao,
    }


def _serie_alinhamento(
    base: _Base,
    *,
    produto: str,
    codigo_ibge: str,
    semana_usada: str,
    semanas_pedidas: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    linhas = _reduzir_semana(
        _linhas_produto(
            base, produto=produto, codigo_ibge=codigo_ibge,
            ate_semana=semana_usada,
        )
    )
    por_semana: dict[str, list[dict[str, Any]]] = {}
    for linha in linhas:
        por_semana.setdefault(linha["semana"], []).append(linha)
    semanas = sorted(por_semana)[-semanas_pedidas:]
    serie = []
    for semana in semanas:
        grupo = por_semana[semana]
        resumo = _resumo_alinhamento(grupo)
        serie.append(
            {
                "semana_referencia": semana,
                "amostra_postos": resumo["amostra_postos"],
                "preco_mais_comum": resumo["preco_mais_comum"],
                "postos_no_preco_mais_comum": resumo[
                    "postos_no_preco_mais_comum"
                ],
                "percentual_no_preco_mais_comum": resumo[
                    "percentual_no_preco_mais_comum"
                ],
                "precos_distintos": resumo["precos_distintos"],
                "mediana": resumo["mediana"],
                "minimo": resumo["minimo"],
                "maximo": resumo["maximo"],
                "leitura": resumo["leitura"],
                "amostra_pequena": resumo["amostra_pequena"],
            }
        )
    lacunas: list[str] = []
    if semanas:
        cursor = date.fromisoformat(semanas[0])
        fim = date.fromisoformat(semana_usada)
        while cursor <= fim:
            if cursor.isoformat() not in por_semana:
                lacunas.append(cursor.isoformat())
            cursor += timedelta(days=7)
    return serie, lacunas


def _semanas_concentradas_seguidas(serie: list[dict[str, Any]]) -> int:
    """Semanas finais seguidas (calendário) com 90%+ no preço mais comum."""
    seguidas = 0
    esperada: date | None = None
    for ponto in reversed(serie):
        semana = date.fromisoformat(ponto["semana_referencia"])
        if esperada is not None and semana != esperada:
            break
        if (
            ponto["percentual_no_preco_mais_comum"] < 90
            or ponto["amostra_postos"] < AMOSTRA_PEQUENA
        ):
            break
        seguidas += 1
        esperada = semana - timedelta(days=7)
    return seguidas


def alinhamento_de_precos_cidade(
    cidade: str,
    produto: str | None = None,
    uf: str | None = None,
    semanas: int = 8,
    semana: str | None = None,
    cidades_comparacao: list[str] | None = None,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Concentração dos preços da cidade: quantos postos no preço mais comum."""

    def consultar(base: _Base) -> dict[str, Any]:
        recorte, codigo_ibge, _ = _recorte(cidade, uf, cidade_obrigatoria=True)
        assert codigo_ibge is not None
        semanas_ok = _validar_semanas_pedidas(semanas)
        semana_pedida = _resolver_semana(base, semana)
        if produto:
            codigos = [_resolver_produto(produto)]
            semana_usada, _linhas_cidade = _linhas(
                base, produto=codigos[0], semana=semana_pedida,
                codigo_ibge=codigo_ibge,
            )
        else:
            if semana_pedida is not None:
                semana_usada = semana_pedida
            else:
                linha = base.conexao.execute(
                    "SELECT MAX(semana) FROM precos WHERE codigo_ibge = ?",
                    (codigo_ibge,),
                ).fetchone()
                if not linha or not linha[0]:
                    raise _sem_dado(base, "gasolina_c", codigo_ibge, None, None)
                semana_usada = linha[0]
            codigos = [
                registro[0]
                for registro in base.conexao.execute(
                    "SELECT DISTINCT produto FROM precos "
                    "WHERE codigo_ibge = ? AND semana = ? ORDER BY produto",
                    (codigo_ibge, semana_usada),
                )
            ]
            if not codigos:
                raise _sem_dado(
                    base, "gasolina_c", codigo_ibge, None, semana_usada
                )
        comparacao_resolvida: list[Municipio] = []
        falhas: list[dict[str, Any]] = []
        for entrada in cidades_comparacao or []:
            try:
                comparacao_resolvida.append(_resolver_cidade(entrada, None))
            except _ErroConsulta as erro:
                falhas.append({"entrada": entrada, "motivo": erro.mensagem})
        if len(comparacao_resolvida) > 5:
            raise _ErroConsulta(
                "Informe no máximo 5 cidades de comparação."
            )
        alertas: list[str] = []
        falhas_parciais: list[str] = [
            f"{item['entrada']}: {item['motivo']}" for item in falhas
        ]
        produtos_resposta: list[dict[str, Any]] = []
        todas_linhas: list[dict[str, Any]] = []
        municipio = _resolver_cidade(cidade, uf)
        for codigo in codigos:
            linhas = _linhas_semana(
                base, produto=codigo, semana=semana_usada,
                codigo_ibge=codigo_ibge,
            )
            if not linhas:
                falhas_parciais.append(
                    f"{_produto_dict(codigo)['rotulo']}: sem preço na "
                    "semana consultada."
                )
                continue
            todas_linhas.extend(linhas)
            atual = _resumo_alinhamento(linhas)
            serie, lacunas = _serie_alinhamento(
                base, produto=codigo, codigo_ibge=codigo_ibge,
                semana_usada=semana_usada, semanas_pedidas=semanas_ok,
            )
            # Comparação com as outras cidades da mesma UF na amostra da
            # semana (a fonte não traz vizinhança nem porte): mediana da
            # concentração delas, só com amostra de 5 ou mais postos.
            linhas_uf = _linhas_semana(
                base, produto=codigo, semana=semana_usada, uf=municipio.uf
            )
            por_cidade: dict[str, list[dict[str, Any]]] = {}
            for linha_uf in linhas_uf:
                if linha_uf["codigo_ibge"] != codigo_ibge:
                    por_cidade.setdefault(linha_uf["codigo_ibge"], []).append(
                        linha_uf
                    )
            concentracoes = [
                _resumo_alinhamento(grupo)["percentual_no_preco_mais_comum"]
                for grupo in por_cidade.values()
                if len(grupo) >= AMOSTRA_PEQUENA
            ]
            if concentracoes:
                comparacao_uf: dict[str, Any] | None = {
                    "uf": municipio.uf,
                    "cidades_comparadas": len(concentracoes),
                    "amostra_minima_por_cidade": AMOSTRA_PEQUENA,
                    "mediana_percentual_no_preco_mais_comum": round(
                        statistics.median(concentracoes), 2
                    ),
                    "cidade_acima_da_mediana_da_uf": atual[
                        "percentual_no_preco_mais_comum"
                    ]
                    > statistics.median(concentracoes),
                    "observacao": (
                        "Cidades da mesma UF presentes na amostra da "
                        "semana; não são necessariamente vizinhas nem do "
                        "mesmo porte."
                    ),
                }
            else:
                comparacao_uf = None
                falhas_parciais.append(
                    f"{_produto_dict(codigo)['rotulo']}: nenhuma outra "
                    f"cidade de {municipio.uf} com {AMOSTRA_PEQUENA} ou "
                    "mais postos na semana para comparar a concentração."
                )
            comparadas: list[dict[str, Any]] = []
            for outra in comparacao_resolvida:
                linhas_outra = _linhas_semana(
                    base, produto=codigo, semana=semana_usada,
                    codigo_ibge=outra.codigo_ibge,
                )
                if not linhas_outra:
                    comparadas.append(
                        {
                            "municipio": outra.nome,
                            "uf": outra.uf,
                            "codigo_ibge": outra.codigo_ibge,
                            "motivo": (
                                "Sem preço deste produto na semana "
                                "consultada; nada foi estimado."
                            ),
                        }
                    )
                    falhas_parciais.append(
                        f"{outra.nome}/{outra.uf}: sem dado na semana "
                        "consultada."
                    )
                    continue
                comparadas.append(
                    {
                        "municipio": outra.nome,
                        "uf": outra.uf,
                        "codigo_ibge": outra.codigo_ibge,
                        **_resumo_alinhamento(linhas_outra),
                    }
                )
            seguidas = _semanas_concentradas_seguidas(serie)
            item: dict[str, Any] = {
                "produto": _produto_dict(codigo),
                "atual": atual,
                "serie_semanal": serie,
                "semanas_sem_dado_na_serie": lacunas,
                "semanas_concentradas_seguidas": seguidas,
                "comparacao_uf": comparacao_uf,
            }
            if comparadas:
                item["cidades_comparacao"] = comparadas
            produtos_resposta.append(item)
            rotulo = _produto_dict(codigo)["rotulo"]
            if atual["amostra_pequena"]:
                alertas.append(
                    f"{rotulo}: amostra pequena ({atual['amostra_postos']} "
                    "posto(s)); a concentração é indicativa."
                )
            if seguidas >= 3:
                alertas.append(
                    f"{rotulo}: 90% ou mais dos postos no preço mais "
                    f"comum há {seguidas} semanas seguidas na amostra. "
                    "É um padrão descritivo para estudo mais profundo; "
                    "custos regionais semelhantes e mesma distribuidora "
                    "também produzem preços parecidos."
                )
        if not produtos_resposta:
            raise _sem_dado(base, codigos[0], codigo_ibge, None, semana_usada)
        resposta: dict[str, Any] = {
            "recorte": recorte,
            "semana_referencia": semana_usada,
            "semanas_pedidas": semanas_ok,
            "produtos": produtos_resposta,
            "falhas_parciais": falhas_parciais,
            "observacao": (
                "Concentração sobre a amostra semanal da ANP na cidade, "
                "com o denominador (postos pesquisados) em cada número. "
                "Preço igual, por si só, não mostra a causa do padrão."
            ),
            "fonte": montar_fonte(
                semana_referencia=semana_usada,
                datas_coleta=[linha["data_coleta"] for linha in todas_linhas],
                amostra=len(todas_linhas),
                metodo=METODO_ALINHAMENTO,
            ),
        }
        if alertas:
            resposta["alertas"] = alertas
        return resposta

    return _com_base(caminho_base, consultar)


def _resumo_lado_fronteira(
    municipio: Municipio, linhas: list[dict[str, Any]]
) -> dict[str, Any]:
    return {
        "municipio": municipio.nome,
        "uf": municipio.uf,
        "codigo_ibge": municipio.codigo_ibge,
        **_estatisticas(linhas),
        "amostra_pequena": len(linhas) < AMOSTRA_PEQUENA,
        "posto_mais_barato": _posto_mais_barato(linhas),
    }


def fronteira_de_preco(
    produto: str,
    cidade: str,
    uf: str | None = None,
    cidade_vizinha: str | None = None,
    uf_vizinha: str | None = None,
    semanas: int = 8,
    semana: str | None = None,
    litros_tanque: float = 40,
    consumo_km_por_unidade: float = 12,
    deslocamento_ida_volta_km: float | None = None,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Diferença de preço entre a cidade e vizinhas limítrofes de outra UF."""

    def consultar(base: _Base) -> dict[str, Any]:
        codigo = _resolver_produto(produto)
        municipio = _resolver_cidade(cidade, uf)
        semanas_ok = _validar_semanas_pedidas(semanas)
        tanque = _numero_positivo("litros_tanque", litros_tanque, 1000)
        consumo = _numero_positivo(
            "consumo_km_por_unidade", consumo_km_por_unidade, 100
        )
        deslocamento = (
            _numero_positivo(
                "deslocamento_ida_volta_km", deslocamento_ida_volta_km, 2000
            )
            if deslocamento_ida_volta_km is not None
            else None
        )
        vizinhos = vizinhos_outra_uf(municipio.codigo_ibge)
        vizinhos_dict = [
            {
                "municipio": vizinho.nome,
                "uf": vizinho.uf,
                "codigo_ibge": vizinho.codigo_ibge,
            }
            for vizinho in vizinhos
        ]
        if cidade_vizinha:
            escolhida = _resolver_cidade(cidade_vizinha, uf_vizinha)
            if escolhida.codigo_ibge not in {
                vizinho.codigo_ibge for vizinho in vizinhos
            }:
                raise _ErroConsulta(
                    f"{escolhida.nome}/{escolhida.uf} não é município "
                    f"limítrofe de {municipio.nome}/{municipio.uf} em outra "
                    "UF pela malha do IBGE usada aqui. Vizinhos de outra "
                    "UF: "
                    + (
                        ", ".join(
                            f"{item['municipio']}/{item['uf']}"
                            for item in vizinhos_dict
                        )
                        or "nenhum"
                    )
                    + ".",
                    vizinhos_outra_uf=vizinhos_dict,
                )
            vizinhos = [escolhida]
        if not vizinhos:
            raise _ErroConsulta(
                f"{municipio.nome}/{municipio.uf} não tem município "
                "limítrofe em outra UF pela malha do IBGE usada aqui; "
                "não há fronteira de UF para comparar.",
                vizinhos_outra_uf=[],
            )
        semana_pedida = _resolver_semana(base, semana)
        semana_usada, linhas_cidade = _linhas(
            base, produto=codigo, semana=semana_pedida,
            codigo_ibge=municipio.codigo_ibge,
        )
        lado_a = _resumo_lado_fronteira(municipio, linhas_cidade)
        pares: list[dict[str, Any]] = []
        sem_dado: list[dict[str, Any]] = []
        falhas_parciais: list[str] = []
        alertas: list[str] = _alertas_amostra(len(linhas_cidade))
        todas_linhas = list(linhas_cidade)
        for vizinho in vizinhos:
            linhas_vizinho = _linhas_semana(
                base, produto=codigo, semana=semana_usada,
                codigo_ibge=vizinho.codigo_ibge,
            )
            if not linhas_vizinho:
                sem_dado.append(
                    {
                        "municipio": vizinho.nome,
                        "uf": vizinho.uf,
                        "codigo_ibge": vizinho.codigo_ibge,
                        "motivo": (
                            "Sem preço deste produto na semana "
                            "consultada: a cidade não está na amostra da "
                            "ANP para ele; nada foi estimado."
                        ),
                    }
                )
                falhas_parciais.append(
                    f"{vizinho.nome}/{vizinho.uf}: sem dado na semana "
                    "consultada."
                )
                continue
            todas_linhas.extend(linhas_vizinho)
            lado_b = _resumo_lado_fronteira(vizinho, linhas_vizinho)
            if lado_b["amostra_pequena"]:
                alertas.append(
                    f"Amostra pequena em {vizinho.nome}/{vizinho.uf} "
                    f"({lado_b['amostra_postos']} posto(s)); a diferença "
                    "é indicativa."
                )
            diferenca_mediana = _diferenca(lado_b["mediana"], lado_a["mediana"])
            if lado_b["mediana"] < lado_a["mediana"]:
                mais_barato = "vizinha"
            elif lado_b["mediana"] > lado_a["mediana"]:
                mais_barato = "cidade"
            else:
                mais_barato = "empate"
            # Série: semanas armazenadas até a consultada em que os dois
            # lados têm dado, nas últimas semanas pedidas.
            serie: list[dict[str, Any]] = []
            semanas_base = [
                item for item in base.semanas() if item <= semana_usada
            ][-semanas_ok:]
            for semana_serie in semanas_base:
                linhas_a = _linhas_semana(
                    base, produto=codigo, semana=semana_serie,
                    codigo_ibge=municipio.codigo_ibge,
                )
                linhas_b = _linhas_semana(
                    base, produto=codigo, semana=semana_serie,
                    codigo_ibge=vizinho.codigo_ibge,
                )
                if not linhas_a or not linhas_b:
                    continue
                mediana_a = round(
                    statistics.median([linha["preco"] for linha in linhas_a]), 3
                )
                mediana_b = round(
                    statistics.median([linha["preco"] for linha in linhas_b]), 3
                )
                serie.append(
                    {
                        "semana_referencia": semana_serie,
                        "mediana_cidade": mediana_a,
                        "amostra_cidade": len(linhas_a),
                        "mediana_vizinha": mediana_b,
                        "amostra_vizinha": len(linhas_b),
                        "diferenca_mediana_vizinha_menos_cidade": _diferenca(
                            mediana_b, mediana_a
                        ),
                    }
                )
            sinais = [
                (
                    "vizinha"
                    if ponto["mediana_vizinha"] < ponto["mediana_cidade"]
                    else "cidade"
                    if ponto["mediana_vizinha"] > ponto["mediana_cidade"]
                    else "empate"
                )
                for ponto in serie
            ]
            persistencia = {
                "semanas_comparadas": len(serie),
                "semanas_vizinha_mais_barata": sinais.count("vizinha"),
                "semanas_cidade_mais_barata": sinais.count("cidade"),
                "semanas_empate": sinais.count("empate"),
                "mesmo_lado_mais_barato_que_atual": (
                    sinais.count(mais_barato) if mais_barato != "empate" else None
                ),
            }
            diferenca_abs = abs(lado_b["mediana"] - lado_a["mediana"])
            preco_barato = min(lado_a["mediana"], lado_b["mediana"])
            if codigo == "glp_p13":
                economia: dict[str, Any] | None = None
                motivo_economia: str | None = (
                    "GLP é vendido por botijão e costuma ser entregue em "
                    "casa; a diferença por botijão está em "
                    "diferenca_mediana, sem conta de tanque ou "
                    "deslocamento."
                )
            else:
                economia_bruta = round(diferenca_abs * tanque, 2)
                economia = {
                    "diferenca_por_unidade_rs": round(diferenca_abs, 3),
                    "economia_bruta_por_tanque_rs": economia_bruta,
                    "premissas": {
                        "litros_tanque": tanque,
                        "consumo_km_por_unidade": consumo,
                        "deslocamento_ida_volta_km": deslocamento,
                        "origem": (
                            "tanque e consumo informados ou padrões "
                            "declarados (40 litros, 12 km por unidade); "
                            "deslocamento só entra quando informado, "
                            "nunca calculado, pois a fonte não traz "
                            "coordenadas"
                        ),
                    },
                    "aviso": (
                        "Conta descritiva entre medianas da amostra, sem "
                        "tempo, trânsito ou desgaste; não indica onde "
                        "abastecer."
                    ),
                }
                if deslocamento is not None:
                    custo_deslocamento = round(
                        deslocamento / consumo * preco_barato, 2
                    )
                    economia["custo_do_deslocamento_rs"] = custo_deslocamento
                    economia["economia_liquida_por_tanque_rs"] = round(
                        economia_bruta - custo_deslocamento, 2
                    )
                else:
                    economia["distancia_de_equilibrio_km"] = (
                        round(economia_bruta / (preco_barato / consumo), 2)
                        if preco_barato
                        else None
                    )
                motivo_economia = None
            par: dict[str, Any] = {
                "cidade": lado_a,
                "vizinha": lado_b,
                "diferenca_mediana_vizinha_menos_cidade": diferenca_mediana,
                "diferenca_minimo_vizinha_menos_cidade": _diferenca(
                    lado_b["minimo"], lado_a["minimo"]
                ),
                "lado_mais_barato_mediana": mais_barato,
                "serie_semanal": serie,
                "persistencia": persistencia,
                "economia_por_tanque": economia,
            }
            if motivo_economia:
                par["motivo_sem_economia"] = motivo_economia
            pares.append(par)
        if not pares:
            raise _ErroConsulta(
                "Nenhuma cidade vizinha de outra UF tem preço deste "
                "produto na semana consultada; nada foi estimado. Veja "
                "vizinhos_sem_dado.",
                semana_referencia=semana_usada,
                vizinhos_sem_dado=sem_dado,
                vizinhos_outra_uf=vizinhos_dict,
            )
        cruzamentos = {}
        for par in pares:
            for lado in (par["cidade"], par["vizinha"]):
                posto = lado["posto_mais_barato"]
                cruzamentos[posto["cnpj"]] = posto["cruzamento_sugerido"]
        resposta: dict[str, Any] = {
            "produto": _produto_dict(codigo),
            "recorte": {
                "tipo": "municipio",
                "municipio": municipio.nome,
                "uf": municipio.uf,
                "codigo_ibge": municipio.codigo_ibge,
            },
            "semana_referencia": semana_usada,
            "semanas_pedidas": semanas_ok,
            "vizinhos_outra_uf": vizinhos_dict,
            "pares": pares,
            "vizinhos_sem_dado": sem_dado,
            "falhas_parciais": falhas_parciais,
            "cruzamentos_sugeridos": list(cruzamentos.values()),
            "observacao": (
                "Diferença entre medianas da amostra semanal da ANP dos "
                "dois lados da divisa. Diferença de preço, por si só, não "
                "mostra a causa do padrão."
            ),
            "fonte": montar_fonte(
                semana_referencia=semana_usada,
                datas_coleta=[linha["data_coleta"] for linha in todas_linhas],
                amostra=len(todas_linhas),
                metodo=METODO_FRONTEIRA,
            ),
        }
        if alertas:
            resposta["alertas"] = alertas
        return resposta

    return _com_base(caminho_base, consultar)


def cobertura_e_metodologia(
    produto: str | None = None,
    uf: str | None = None,
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Semana vigente, cobertura da amostra, método e limitações."""

    produtos = {
        interno: {"nome_anp": nome_anp, "unidade": unidade, "rotulo": rotulo}
        for interno, (nome_anp, unidade, rotulo) in PRODUTOS.items()
    }
    try:
        base = _Base(caminho_base)
    except _ErroConsulta as erro:
        return {
            "estado": (
                "Sem base de preços gerada neste servidor: as consultas de "
                "preço ainda não respondem, e nada é inventado."
            ),
            "erro": erro.mensagem,
            "instrucao": erro.extras.get("instrucao", _instrucao_atualizar()),
            "produtos": produtos,
            "metodo": METODO,
            "fonte": montar_fonte(),
        }
    try:
        codigo = _resolver_produto(produto) if produto else None
        uf_norm = (uf or "").strip().upper() or None
        if uf_norm and uf_norm not in UFS:
            raise _ErroConsulta(f"UF inválida: {uf!r}. Use a sigla de um estado, como 'ES'.")
        semanas = base.semanas()
        semana_vigente = semanas[-1]
        condicoes = ["semana = ?"]
        parametros: list[Any] = [semana_vigente]
        if codigo:
            condicoes.append("produto = ?")
            parametros.append(codigo)
        if uf_norm:
            condicoes.append("uf = ?")
            parametros.append(uf_norm)
        where = " AND ".join(condicoes)
        precos, municipios, revendas, ufs = base.conexao.execute(
            "SELECT COUNT(*), COUNT(DISTINCT codigo_ibge), COUNT(DISTINCT cnpj), "
            f"COUNT(DISTINCT uf) FROM precos WHERE {where}",
            parametros,
        ).fetchone()
        por_produto = []
        for linha in base.conexao.execute(
            "SELECT produto, COUNT(*), COUNT(DISTINCT codigo_ibge), "
            f"COUNT(DISTINCT cnpj) FROM precos WHERE {where} "
            "GROUP BY produto ORDER BY produto",
            parametros,
        ):
            por_produto.append(
                {
                    "produto": _produto_dict(linha[0]),
                    "precos_coletados": linha[1],
                    "municipios": linha[2],
                    "revendas": linha[3],
                }
            )
        datas = [
            linha[0]
            for linha in base.conexao.execute(
                f"SELECT DISTINCT data_coleta FROM precos WHERE {where} "
                "ORDER BY data_coleta",
                parametros,
            )
        ]
        metadados = base.metadados
        historico: dict[str, Any] = {
            "detalhe_semanas": semanas,
            "meses_agregados": [],
            "total_agregados_mensais": 0,
            "periodo_agregado": None,
        }
        if _tem_agregados(base):
            condicoes_hist = []
            parametros_hist: list[Any] = []
            if codigo:
                condicoes_hist.append("produto = ?")
                parametros_hist.append(codigo)
            if uf_norm:
                condicoes_hist.append(
                    "(recorte_tipo = 'uf' AND recorte_chave = ?)"
                )
                parametros_hist.append(uf_norm)
            where_hist = (
                f" WHERE {' AND '.join(condicoes_hist)}" if condicoes_hist else ""
            )
            total_hist, mes_min, mes_max = base.conexao.execute(
                "SELECT COUNT(*), MIN(ano_mes), MAX(ano_mes) "
                f"FROM agregados_mensais{where_hist}",
                parametros_hist,
            ).fetchone()
            historico["total_agregados_mensais"] = total_hist
            historico["meses_agregados"] = [
                linha[0]
                for linha in base.conexao.execute(
                    "SELECT DISTINCT ano_mes FROM agregados_mensais"
                    f"{where_hist} ORDER BY ano_mes",
                    parametros_hist,
                )
            ]
            if total_hist:
                historico["periodo_agregado"] = {"desde": mes_min, "ate": mes_max}
            # Cobertura declarada por origem: mês vindo do arquivo
            # semestral (anterior a 2023), do mensal ou só do detalhe
            # retido, sem misturar as três coisas num número só.
            historico["agregados_por_origem"] = [
                {
                    "origem": linha[0],
                    "meses": linha[1],
                    "desde": linha[2],
                    "ate": linha[3],
                    "agregados_completos": linha[4],
                }
                for linha in base.conexao.execute(
                    "SELECT origem, COUNT(DISTINCT ano_mes), MIN(ano_mes), "
                    "MAX(ano_mes), SUM(completo) FROM agregados_mensais"
                    f"{where_hist} GROUP BY origem ORDER BY origem",
                    parametros_hist,
                )
            ]
        return {
            "estado": (
                "Base de preços gerada pelo pipeline de ingestão a partir dos "
                "arquivos semanais da ANP; as consultas respondem sobre ela."
            ),
            "semana_vigente": semana_vigente,
            "semanas_na_base": semanas,
            "recorte": {"produto": codigo, "uf": uf_norm},
            "cobertura_semana_vigente": {
                "precos_coletados": precos,
                "municipios": municipios,
                "revendas": revendas,
                "ufs": ufs,
            },
            "por_produto": por_produto,
            "historico": historico,
            "carga": {
                chave: metadados.get(chave)
                for chave in (
                    "gerado_em",
                    "linhas_lidas",
                    "registros_aceitos",
                    "duplicadas",
                    "descartes_por_motivo",
                    "total_registros",
                    "retencao_detalhe_semanas",
                    "detalhe_desde",
                    "total_agregados_mensais",
                    "meses_agregados",
                    "periodo_agregado",
                    "cobertura_historico",
                )
                if chave in metadados
            },
            "produtos": produtos,
            "metodo": METODO,
            "fonte": montar_fonte(
                semana_referencia=semana_vigente,
                datas_coleta=datas,
                amostra=precos,
                metodo=METODO,
            ),
        }
    except _ErroConsulta as erro:
        return {"erro": erro.mensagem, **erro.extras, "fonte": montar_fonte()}
    finally:
        base.fechar()
