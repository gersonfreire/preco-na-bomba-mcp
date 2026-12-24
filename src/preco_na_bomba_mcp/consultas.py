"""Consultas de preço sobre a base SQLite gerada pelo pipeline de ingestão.

As seis ferramentas do MVP (ROADMAP, item 3) vivem aqui como funções puras
sobre o caminho da base; `server.py` só as expõe como ferramentas MCP.
Convenções do projeto irmão: bloco `fonte` em toda resposta, honestidade
sobre amostra e data de coleta, `cruzamento_sugerido` por CNPJ citando o
mcp-portal-transparencia, e erro em português claro — cidade fora da
amostra recebe explicação, não erro seco. Sem base, nenhuma consulta inventa
preço: a resposta diz o que falta e como gerar a base.
"""

from __future__ import annotations

import json
import re
import sqlite3
import statistics
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .fonte import cruzamento_sugerido, montar_fonte
from .ingestao import DESTINO_PADRAO, UFS, cnpj_valido, semana_de_referencia
from .municipios import (
    Municipio,
    candidatos_por_nome,
    municipio_por_codigo,
    normalizar_nome,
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
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Média, mediana, mínimo e máximo do produto na cidade, UF ou Brasil."""

    def consultar(base: _Base) -> dict[str, Any]:
        codigo = _resolver_produto(produto)
        recorte, codigo_ibge, uf_recorte = _recorte(cidade, uf)
        semana_pedida = _resolver_semana(base, semana)
        semana_usada, linhas = _linhas(
            base, produto=codigo, semana=semana_pedida,
            codigo_ibge=codigo_ibge, uf=uf_recorte,
        )
        resposta: dict[str, Any] = {
            "produto": _produto_dict(codigo),
            "recorte": recorte,
            "semana_referencia": semana_usada,
            **_estatisticas(linhas),
            "fonte": _fonte(semana_usada, linhas),
        }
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
    *,
    caminho_base: Path | None = None,
) -> dict[str, Any]:
    """Ranking dos postos pesquisados na cidade, do mais barato ao mais caro."""

    def consultar(base: _Base) -> dict[str, Any]:
        codigo = _resolver_produto(produto)
        limite_ok = _validar_limite(limite)
        recorte, codigo_ibge, _ = _recorte(cidade, uf, cidade_obrigatoria=True)
        semana_pedida = _resolver_semana(base, semana)
        semana_usada, linhas = _linhas(
            base, produto=codigo, semana=semana_pedida, codigo_ibge=codigo_ibge
        )
        ordenadas = sorted(linhas, key=lambda linha: (linha["preco"], linha["revenda"]))
        estatisticas = _estatisticas(linhas)
        resposta: dict[str, Any] = {
            "produto": _produto_dict(codigo),
            "recorte": recorte,
            "semana_referencia": semana_usada,
            "amostra_postos": len(linhas),
            "retornados": min(limite_ok, len(ordenadas)),
            "mediana_cidade": estatisticas["mediana"],
            "mais_caro_da_amostra": estatisticas["maximo"],
            "observacao": (
                "Ranking entre os postos pesquisados pela ANP na semana, não "
                "entre todos os postos da cidade."
            ),
            "postos": [
                _posto_dict(linha, posicao)
                for posicao, linha in enumerate(ordenadas[:limite_ok], start=1)
            ],
            "fonte": _fonte(semana_usada, linhas),
        }
        alertas = _alertas_amostra(len(linhas))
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
        if semana_ano is None:
            resposta["variacao_ano_anterior"] = {
                "disponivel": False,
                "motivo": (
                    "A base ainda não guarda a semana de um ano atrás "
                    f"({ano_atras}); o histórico cresce a cada ingestão semanal."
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
            "carga": {
                chave: metadados.get(chave)
                for chave in (
                    "gerado_em",
                    "linhas_lidas",
                    "registros_aceitos",
                    "duplicadas",
                    "descartes_por_motivo",
                    "total_registros",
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
