"""Modo HTTP protegido: app streamable-http com token e/ou caminho secreto.

O transporte padrão continua stdio. Este módulo só entra quando quem opera
pede HTTP (`MCP_TRANSPORT=http` ou `--transporte http`), no mesmo padrão do
projeto irmão mcp-portal-transparencia:

- `MCP_TOKEN`: um token compartilhado, exigido como
  `Authorization: Bearer <token>` no endpoint MCP.
- `MCP_TOKENS_POR_USUARIO`: um token por pessoa, no formato
  `nome=token,outra=token`. Cada nome identifica quem chamou dentro do
  processo — o arquivo de vigias e o pedido de estrela são separados por
  nome — e revogar uma pessoa é tirar a entrada dela e reiniciar, sem
  trocar o token das outras.
- `MCP_SEGREDO_URL`: caminho secreto; o endpoint vira `/mcp/<segredo>`,
  para clientes que não enviam cabeçalho de autenticação próprio.

Token e caminho secreto podem ser usados juntos; nesse caso, os dois são
exigidos. Fora da máquina local, o servidor se recusa a iniciar sem alguma
proteção, salvo dispensa explícita de quem opera
(`MCP_PERMITIR_SEM_AUTENTICACAO=1`, por já ter outra proteção na frente).

Limites declarados do modo HTTP: no máximo `MAX_SESSOES_HTTP` sessões,
`TIMEOUT_SESSAO_HTTP` segundos de ociosidade por sessão, corpo de
requisição MCP de até `MAX_CORPO_HTTP` bytes e no máximo
`MAX_TOKENS_POR_USUARIO` tokens nomeados. Não há limite de taxa nem cota
por pessoa: quem expõe o servidor publicamente aplica isso no proxy.
"""

from __future__ import annotations

import contextvars
import hmac
import ipaddress
import logging
import os
import re
import sys
import traceback
from dataclasses import dataclass
from typing import Any

ENV_TOKEN = "MCP_TOKEN"
ENV_TOKENS_POR_USUARIO = "MCP_TOKENS_POR_USUARIO"
ENV_SEGREDO = "MCP_SEGREDO_URL"
ENV_SEM_AUTENTICACAO = "MCP_PERMITIR_SEM_AUTENTICACAO"
ENV_HOSTS_PERMITIDOS = "MCP_ALLOWED_HOSTS"

TAMANHO_MINIMO = 16
TAMANHO_RECOMENDADO = 32
MAX_SESSOES_HTTP = 1000
TIMEOUT_SESSAO_HTTP = 30 * 60.0
MAX_CORPO_HTTP = 4 * 1024 * 1024
MAX_TOKENS_POR_USUARIO = 100

# Nome do usuário do token nomeado que fez a requisição HTTP em curso.
# None fora do modo HTTP, com token compartilhado, só com caminho secreto
# ou sem autenticação: nesses casos não há identidade por pessoa e as
# ferramentas usam o arquivo de vigias padrão de quem opera.
_usuario_http: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "preco_na_bomba_usuario_http", default=None
)

_NOME_USUARIO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def usuario_http_atual() -> str | None:
    """Nome do usuário do token nomeado da requisição em curso, se houver."""
    return _usuario_http.get()


class ConfiguracaoInvalida(Exception):
    pass


def _validar_valor(nome: str, valor: str) -> None:
    if len(valor) < TAMANHO_MINIMO:
        raise ConfiguracaoInvalida(
            f"{nome} precisa ter pelo menos {TAMANHO_MINIMO} caracteres. "
            "Gere um valor com: python -c \"import secrets; "
            "print(secrets.token_urlsafe(32))\""
        )


@dataclass(frozen=True)
class Protecao:
    # Token compartilhado (MCP_TOKEN): quem o conhece entra, sem identidade.
    token: str | None = None
    # Tokens nomeados: pares (nome, token), um por pessoa.
    tokens_por_usuario: tuple[tuple[str, str], ...] = ()
    segredo: str | None = None

    @property
    def exige_token(self) -> bool:
        return bool(self.token or self.tokens_por_usuario)

    @property
    def ativa(self) -> bool:
        return bool(self.exige_token or self.segredo)

    def avisos_de_forca(self) -> list[str]:
        """Avisa valores aceitos, mas mais curtos que o recomendado."""
        avisos = []
        valores = [(ENV_TOKEN, self.token), (ENV_SEGREDO, self.segredo)]
        valores += [
            (f"{ENV_TOKENS_POR_USUARIO} ({nome})", token)
            for nome, token in self.tokens_por_usuario
        ]
        for nome, valor in valores:
            if valor is not None and len(valor) < TAMANHO_RECOMENDADO:
                avisos.append(
                    f"{nome} tem menos de {TAMANHO_RECOMENDADO} caracteres; "
                    "para uso público, gere um valor aleatório mais longo."
                )
        return avisos

    def identificar(self, credencial: bytes) -> tuple[bool, str | None]:
        """Confere a credencial Bearer; devolve (aceita, nome do usuário).

        Compara contra todos os tokens configurados, sem parar no primeiro
        acerto, para o tempo de resposta não revelar qual entrada casou.
        Nome None = token compartilhado (sem identidade por pessoa).
        """
        aceita = False
        usuario: str | None = None
        if self.token is not None and hmac.compare_digest(
            credencial, self.token.encode()
        ):
            aceita = True
        for nome, token in self.tokens_por_usuario:
            if hmac.compare_digest(credencial, token.encode()):
                aceita = True
                usuario = nome
        return aceita, usuario

    @classmethod
    def do_ambiente(cls) -> "Protecao":
        token = (os.environ.get(ENV_TOKEN) or "").strip() or None
        if token is not None:
            _validar_valor(ENV_TOKEN, token)
        segredo = (os.environ.get(ENV_SEGREDO) or "").strip().strip("/") or None
        if segredo is not None:
            _validar_valor(ENV_SEGREDO, segredo)
            if not all(c.isalnum() or c in "-_" for c in segredo):
                raise ConfiguracaoInvalida(
                    f"{ENV_SEGREDO} só pode ter letras, números, '-' e '_'."
                )
        return cls(
            token=token,
            tokens_por_usuario=_tokens_por_usuario_do_ambiente(),
            segredo=segredo,
        )


def _tokens_por_usuario_do_ambiente() -> tuple[tuple[str, str], ...]:
    bruto = (os.environ.get(ENV_TOKENS_POR_USUARIO) or "").strip()
    if not bruto:
        return ()
    entradas: list[tuple[str, str]] = []
    nomes: set[str] = set()
    tokens: set[str] = set()
    for parte in bruto.split(","):
        parte = parte.strip()
        if not parte:
            continue
        nome, separador, token = parte.partition("=")
        nome, token = nome.strip(), token.strip()
        if not separador or not nome or not token:
            raise ConfiguracaoInvalida(
                f"{ENV_TOKENS_POR_USUARIO} usa o formato "
                "'nome=token,outra=token', um token por pessoa."
            )
        if not _NOME_USUARIO.match(nome):
            raise ConfiguracaoInvalida(
                f"Nome de usuário inválido em {ENV_TOKENS_POR_USUARIO}: "
                f"{nome!r}. Use letras, números, '.', '-' e '_', "
                "começando por letra ou número, até 64 caracteres."
            )
        _validar_valor(f"{ENV_TOKENS_POR_USUARIO} ({nome})", token)
        if nome in nomes:
            raise ConfiguracaoInvalida(
                f"Nome repetido em {ENV_TOKENS_POR_USUARIO}: {nome!r}."
            )
        if token in tokens:
            raise ConfiguracaoInvalida(
                f"Token repetido em {ENV_TOKENS_POR_USUARIO}: cada pessoa "
                "precisa do seu, senão não há revogação individual."
            )
        nomes.add(nome)
        tokens.add(token)
        entradas.append((nome, token))
    if len(entradas) > MAX_TOKENS_POR_USUARIO:
        raise ConfiguracaoInvalida(
            f"{ENV_TOKENS_POR_USUARIO} aceita no máximo "
            f"{MAX_TOKENS_POR_USUARIO} tokens nomeados."
        )
    return tuple(entradas)


_PADROES_SEGREDO_LOG = (
    re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s\"']+"),
    re.compile(r"(?i)(mcp-session-id\s*[:=]\s*)[^\s\"']+"),
    re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
               r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"),
)


def _mascarar_log(texto: str) -> str:
    for padrao in _PADROES_SEGREDO_LOG:
        if padrao.groups:
            texto = padrao.sub(r"\1***", texto)
        else:
            texto = padrao.sub("***", texto)
    return texto


class FiltroSegredosLog(logging.Filter):
    """Mascara credenciais e identificadores de sessão antes do log."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = _mascarar_log(record.getMessage())
        record.args = ()
        if record.exc_info:
            record.exc_text = _mascarar_log(
                "".join(traceback.format_exception(*record.exc_info)).rstrip()
            )
            record.exc_info = None
        elif record.exc_text:
            record.exc_text = _mascarar_log(record.exc_text)
        if record.stack_info:
            record.stack_info = _mascarar_log(record.stack_info)
        return True


def instalar_filtro_segredos_log() -> None:
    """Instala a máscara nos loggers do SDK e do servidor HTTP."""
    filtro = FiltroSegredosLog()
    nomes = [
        nome
        for nome in logging.Logger.manager.loggerDict
        if nome == "mcp" or nome.startswith("mcp.") or nome.startswith("uvicorn")
    ]
    for nome in nomes:
        logger = logging.getLogger(nome)
        if not any(isinstance(item, FiltroSegredosLog) for item in logger.filters):
            logger.addFilter(filtro)


def host_local(host: str) -> bool:
    if host in ("localhost", ""):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def caminho_mcp(base: str, protecao: Protecao) -> str:
    base = "/" + base.strip("/")
    return f"{base.rstrip('/')}/{protecao.segredo}" if protecao.segredo else base


class ExigirToken:
    """Middleware ASGI: exige 'Authorization: Bearer <token>' no endpoint MCP.

    Com token nomeado, o nome do usuário fica disponível para as
    ferramentas durante a requisição (arquivo de vigias próprio). A
    resposta 401 não mostra token nenhum, não guarda cache e não detalha
    se o problema foi ausência, esquema ou valor do cabeçalho.
    """

    def __init__(self, app: Any, protecao: Protecao, caminho: str):
        self.app = app
        self._protecao = protecao
        self._caminho = caminho.rstrip("/")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("path", "").rstrip("/") != self._caminho:
            await self.app(scope, receive, send)
            return
        recebido = b""
        for nome, valor in scope.get("headers", []):
            if nome.lower() == b"authorization":
                recebido = valor
                break
        esquema, _, credencial = recebido.partition(b" ")
        aceita, usuario = (False, None)
        if esquema.lower() == b"bearer":
            aceita, usuario = self._protecao.identificar(credencial.strip())
        if aceita:
            marca = _usuario_http.set(usuario)
            try:
                await self.app(scope, receive, send)
            finally:
                _usuario_http.reset(marca)
            return
        corpo = (
            b'{"erro":"nao autorizado: envie Authorization: Bearer <token>"}'
        )
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"www-authenticate", b'Bearer realm="preco-na-bomba-mcp"'),
                    (b"cache-control", b"no-store"),
                    (b"x-content-type-options", b"nosniff"),
                    (b"content-length", str(len(corpo)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": corpo})


def criar_app(
    mcp: Any,
    *,
    host: str,
    caminho_base: str = "/mcp",
    protecao: Protecao | None = None,
    transport_security: Any = None,
) -> tuple[Any, str]:
    """Devolve (app ASGI, caminho efetivo do endpoint MCP).

    O app é stateless e responde JSON: cada requisição se basta, sem
    sessão guardada no processo — a identidade, quando há token nomeado,
    vem do cabeçalho de cada chamada. Os limites de sessões, ociosidade e
    tamanho de corpo são os declarados no topo deste módulo.
    """
    protecao = protecao or Protecao()
    caminho = caminho_mcp(caminho_base, protecao)
    app = mcp.streamable_http_app(
        streamable_http_path=caminho,
        stateless_http=True,
        json_response=True,
        transport_security=transport_security,
        host=host,
        max_sessions=MAX_SESSOES_HTTP,
        session_idle_timeout=TIMEOUT_SESSAO_HTTP,
        max_request_body_size=MAX_CORPO_HTTP,
    )
    if protecao.exige_token:
        # O lifespan do app continua funcionando: o middleware repassa
        # tudo que não é o endpoint MCP (inclusive /health).
        app = ExigirToken(app, protecao, caminho)
    return app, caminho


def hosts_permitidos_do_ambiente() -> list[str]:
    return [
        h.strip()
        for h in os.environ.get(ENV_HOSTS_PERMITIDOS, "").split(",")
        if h.strip()
    ]


def aviso_hosts_permitidos(host: str, hosts: list[str]) -> str | None:
    """Avisa quando um servidor fora da máquina local fica sem validação
    de Host/Origin."""
    if hosts or host_local(host):
        return None
    return (
        f"Aviso: {ENV_HOSTS_PERMITIDOS} não foi definido; fora da máquina "
        "local, o servidor não valida os cabeçalhos Host e Origin. Defina "
        "o domínio público ou faça essa validação no proxy."
    )


def verificar_exposicao(host: str, protecao: Protecao) -> None:
    """Recusa servir sem proteção fora da máquina local, salvo dispensa
    explícita de quem opera."""
    if protecao.ativa or host_local(host):
        return
    if os.environ.get(ENV_SEM_AUTENTICACAO, "").strip().lower() in (
        "1",
        "true",
        "sim",
        "yes",
    ):
        print(
            f"Aviso: servindo em {host} sem {ENV_TOKEN}, "
            f"{ENV_TOKENS_POR_USUARIO} nem {ENV_SEGREDO}. Quem souber a "
            "URL usa o servidor e o arquivo de vigias de quem opera.",
            file=sys.stderr,
        )
        return
    raise ConfiguracaoInvalida(
        f"O servidor vai escutar em {host} sem proteção: qualquer pessoa "
        "que achar a URL usaria o servidor e o arquivo de vigias de quem "
        f"opera. Defina {ENV_TOKENS_POR_USUARIO} (um token por pessoa) "
        f"e/ou {ENV_TOKEN} (token compartilhado), para clientes que "
        f"mandam cabeçalho Authorization, e/ou {ENV_SEGREDO} (caminho "
        "secreto, para clientes que não mandam cabeçalho). Para servir "
        f"assim mesmo, defina {ENV_SEM_AUTENTICACAO}=1."
    )
