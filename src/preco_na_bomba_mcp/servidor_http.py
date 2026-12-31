"""Modo HTTP protegido: token, caminho secreto e/ou OAuth.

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
- `MCP_OAUTH_ISSUER` (+ audiência/recurso): OAuth 2.1 com provedor de
  identidade externo; este servidor é o *resource server* e valida o
  access token JWT contra o JWKS do provedor. Sem contas próprias e
  sem cobrança: o stdio local segue gratuito e completo. Ver
  `oauth.py`.

Token e caminho secreto podem ser usados juntos; nesse caso, os dois são
exigidos. OAuth pode coexistir com os tokens estáticos (qualquer
credencial válida entra), mas não com o caminho secreto: cliente OAuth
envia cabeçalho, e o segredo não deve vazar nos metadados de descoberta. Fora da máquina local, o servidor se recusa a iniciar sem alguma
proteção, salvo dispensa explícita de quem opera
(`MCP_PERMITIR_SEM_AUTENTICACAO=1`, por já ter outra proteção na frente).

Limites declarados do modo HTTP: no máximo `MAX_SESSOES_HTTP` sessões,
`TIMEOUT_SESSAO_HTTP` segundos de ociosidade por sessão, corpo de
requisição MCP de até `MAX_CORPO_HTTP` bytes e no máximo
`MAX_TOKENS_POR_USUARIO` tokens nomeados. Não há limite de taxa nem cota
por pessoa no HTTP protegido: quem expõe o servidor publicamente aplica
isso no proxy. A exceção é o modo demonstração (`MCP_DEMO=1`, ver
`demonstracao.py`): endpoint público somente leitura, sem chave, com
limite de taxa por origem e global, teto de uso mensal e teto de
requisições simultâneas — e sem as ferramentas locais (vigias, resumo
da família e diário). Demonstração não combina com token, caminho
secreto nem OAuth.
"""

from __future__ import annotations

import contextvars
import hmac
import ipaddress
import logging
import os
import re
import sys
import json
import traceback
from dataclasses import dataclass, field
from typing import Any

from . import demonstracao as _demonstracao
from . import oauth as _oauth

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
    # OAuth com provedor externo (resource server; ver oauth.py).
    oauth: _oauth.ConfigOAuth | None = None
    # Validador injetável (testes sem internet); criado sob demanda.
    validador_oauth: Any = field(default=None, repr=False, compare=False)

    @property
    def exige_token(self) -> bool:
        return bool(self.token or self.tokens_por_usuario or self.oauth)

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
        if self.oauth is not None and self.oauth.recurso is None:
            avisos.append(
                f"{_oauth.ENV_RECURSO} não foi definido; a URL do recurso "
                "nos metadados OAuth será derivada do cabeçalho Host de "
                "cada requisição, o que atrás de proxy pode sair errado. "
                "Defina a URL pública do endpoint MCP."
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
        try:
            config_oauth = _oauth.ConfigOAuth.do_ambiente()
        except _oauth.ConfiguracaoOAuthInvalida as exc:
            raise ConfiguracaoInvalida(str(exc)) from None
        if config_oauth is not None and segredo is not None:
            raise ConfiguracaoInvalida(
                f"{_oauth.ENV_ISSUER} e {ENV_SEGREDO} não podem ser usados "
                "juntos: cliente OAuth envia cabeçalho Authorization, e o "
                "caminho secreto vazaria nos metadados de descoberta do "
                "recurso. Escolha um dos dois."
            )
        return cls(
            token=token,
            tokens_por_usuario=_tokens_por_usuario_do_ambiente(),
            segredo=segredo,
            oauth=config_oauth,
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


_HOST_VALIDO = re.compile(r"^[A-Za-z0-9.\-:\[\]]+$")


class ExigirToken:
    """Middleware ASGI: exige credencial Bearer válida no endpoint MCP.

    Aceita token compartilhado, token nomeado e — com OAuth configurado
    — access token JWT do provedor externo; qualquer credencial válida
    entra. Com identidade (token nomeado ou `sub` do OAuth), o nome do
    usuário fica disponível para as ferramentas durante a requisição
    (arquivo de vigias próprio). A resposta 401 não mostra credencial
    nenhuma, não guarda cache e não detalha o motivo da recusa; com
    OAuth, ela aponta os metadados do recurso protegido (RFC 9728)
    para o cliente descobrir o provedor. Token OAuth válido sem os
    escopos exigidos recebe 403 `insufficient_scope` (RFC 6750).
    """

    def __init__(self, app: Any, protecao: Protecao, caminho: str):
        self.app = app
        self._protecao = protecao
        self._caminho = caminho.rstrip("/")
        self._validador = protecao.validador_oauth
        if self._validador is None and protecao.oauth is not None:
            self._validador = _oauth.ValidadorOAuth(protecao.oauth)

    def _recurso_url(self, scope) -> str | None:
        config = self._protecao.oauth
        if config is None:
            return None
        if config.recurso:
            return config.recurso
        host = ""
        for nome, valor in scope.get("headers", []):
            if nome.lower() == b"host":
                host = valor.decode("latin-1").strip()
                break
        if not host or not _HOST_VALIDO.match(host):
            return None
        esquema = scope.get("scheme") or "http"
        return f"{esquema}://{host}{self._caminho}"

    async def _responder_json(self, send, status, documento, extras=()):
        corpo = json.dumps(documento, ensure_ascii=False).encode()
        cabecalhos = [
            (b"content-type", b"application/json"),
            (b"cache-control", b"no-store"),
            (b"x-content-type-options", b"nosniff"),
            (b"content-length", str(len(corpo)).encode()),
        ]
        cabecalhos += list(extras)
        await send(
            {"type": "http.response.start", "status": status, "headers": cabecalhos}
        )
        await send({"type": "http.response.body", "body": corpo})

    def _desafio_bearer(self, scope, erro: str | None = None) -> bytes:
        partes = ['Bearer realm="preco-na-bomba-mcp"']
        if erro:
            partes.append(f'error="{erro}"')
        config = self._protecao.oauth
        recurso = self._recurso_url(scope)
        if config is not None and recurso:
            partes.append(
                f'resource_metadata="{_oauth.url_metadados(recurso)}"'
            )
            if erro == "insufficient_scope" and config.escopos:
                partes.append(f'scope="{" ".join(config.escopos)}"')
        return ", ".join(partes).encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        caminho = scope.get("path", "").rstrip("/")
        config = self._protecao.oauth
        if config is not None and scope.get("method") in ("GET", "HEAD"):
            metadados = (
                "/.well-known/oauth-protected-resource",
                f"/.well-known/oauth-protected-resource{self._caminho}",
            )
            if caminho in metadados:
                recurso = self._recurso_url(scope)
                if recurso is None:
                    await self._responder_json(
                        send, 400, {"erro": "cabecalho Host inválido"}
                    )
                    return
                await self._responder_json(
                    send,
                    200,
                    _oauth.metadados_recurso_protegido(config, recurso),
                )
                return
        if caminho != self._caminho:
            await self.app(scope, receive, send)
            return
        recebido = b""
        for nome, valor in scope.get("headers", []):
            if nome.lower() == b"authorization":
                recebido = valor
                break
        esquema, _, credencial = recebido.partition(b" ")
        credencial = credencial.strip()
        aceita, usuario = (False, None)
        if esquema.lower() == b"bearer" and credencial:
            aceita, usuario = self._protecao.identificar(credencial)
            if not aceita and self._validador is not None:
                try:
                    texto = credencial.decode("ascii")
                except UnicodeDecodeError:
                    texto = ""
                if texto.count(".") == 2:
                    try:
                        identidade = await self._validador.validar(texto)
                        aceita, usuario = True, identidade.usuario
                    except _oauth.ProvedorOAuthIndisponivel:
                        await self._responder_json(
                            send,
                            503,
                            {
                                "erro": "provedor de identidade "
                                "indisponível no momento; tente de novo"
                            },
                            extras=[(b"retry-after", b"60")],
                        )
                        return
                    except _oauth.TokenSemEscopo:
                        await self._responder_json(
                            send,
                            403,
                            {
                                "erro": "escopo insuficiente para este "
                                "recurso"
                            },
                            extras=[
                                (
                                    b"www-authenticate",
                                    self._desafio_bearer(
                                        scope, "insufficient_scope"
                                    ),
                                )
                            ],
                        )
                        return
                    except _oauth.TokenOAuthInvalido:
                        aceita, usuario = False, None
        if aceita:
            marca = _usuario_http.set(usuario)
            try:
                await self.app(scope, receive, send)
            finally:
                _usuario_http.reset(marca)
            return
        await self._responder_json(
            send,
            401,
            {"erro": "nao autorizado: envie Authorization: Bearer <token>"},
            extras=[(b"www-authenticate", self._desafio_bearer(scope))],
        )


def criar_app(
    mcp: Any,
    *,
    host: str,
    caminho_base: str = "/mcp",
    protecao: Protecao | None = None,
    transport_security: Any = None,
    demonstracao: _demonstracao.ConfigDemonstracao | None = None,
) -> tuple[Any, str]:
    """Devolve (app ASGI, caminho efetivo do endpoint MCP).

    O app é stateless e responde JSON: cada requisição se basta, sem
    sessão guardada no processo — a identidade, quando há token nomeado,
    vem do cabeçalho de cada chamada. Os limites de sessões, ociosidade e
    tamanho de corpo são os declarados no topo deste módulo.
    """
    protecao = protecao or Protecao()
    if demonstracao is not None and protecao.ativa:
        raise ConfiguracaoInvalida(
            "Modo demonstração (MCP_DEMO) não combina com token, "
            "caminho secreto nem OAuth: a demonstração é a vitrine "
            "pública somente leitura, sem chave e com limites; o HTTP "
            "protegido é o endpoint de quem opera, com todas as "
            "ferramentas. Escolha um dos dois."
        )
    if protecao.oauth is not None and protecao.segredo:
        raise ConfiguracaoInvalida(
            "OAuth e caminho secreto não podem ser usados juntos: o "
            "segredo vazaria nos metadados de descoberta do recurso."
        )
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
    if demonstracao is not None:
        app = _demonstracao.ModoDemonstracao(
            app, demonstracao, caminho, max_corpo=MAX_CORPO_HTTP
        )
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


def verificar_exposicao(
    host: str,
    protecao: Protecao,
    demonstracao: _demonstracao.ConfigDemonstracao | None = None,
) -> None:
    """Recusa servir sem proteção fora da máquina local, salvo dispensa
    explícita de quem opera — ou o modo demonstração, que é público de
    propósito, somente leitura e com limites (ver demonstracao.py)."""
    if demonstracao is not None and protecao.ativa:
        raise ConfiguracaoInvalida(
            "Modo demonstração (MCP_DEMO) não combina com token, "
            "caminho secreto nem OAuth. Escolha um dos dois."
        )
    if protecao.ativa or demonstracao is not None or host_local(host):
        return
    if os.environ.get(ENV_SEM_AUTENTICACAO, "").strip().lower() in (
        "1",
        "true",
        "sim",
        "yes",
    ):
        print(
            f"Aviso: servindo em {host} sem {ENV_TOKEN}, "
            f"{ENV_TOKENS_POR_USUARIO}, {ENV_SEGREDO} nem OAuth "
            f"({_oauth.ENV_ISSUER}). Quem souber a URL usa o servidor e "
            "o arquivo de vigias de quem opera.",
            file=sys.stderr,
        )
        return
    raise ConfiguracaoInvalida(
        f"O servidor vai escutar em {host} sem proteção: qualquer pessoa "
        "que achar a URL usaria o servidor e o arquivo de vigias de quem "
        f"opera. Defina {ENV_TOKENS_POR_USUARIO} (um token por pessoa) "
        f"e/ou {ENV_TOKEN} (token compartilhado), para clientes que "
        f"mandam cabeçalho Authorization, {_oauth.ENV_ISSUER} (OAuth "
        f"com provedor externo) e/ou {ENV_SEGREDO} (caminho "
        "secreto, para clientes que não mandam cabeçalho). Para servir "
        f"assim mesmo, defina {ENV_SEM_AUTENTICACAO}=1 — ou, para a "
        "vitrine pública somente leitura com limites, "
        f"{_demonstracao.ENV_DEMO}=1."
    )
