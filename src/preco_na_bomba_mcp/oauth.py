"""OAuth 2.1 no modo HTTP: este servidor como *resource server*.

Quem opera pode delegar a autenticação de quem chama a um provedor de
identidade externo (o *authorization server*: Keycloak, Auth0, Google,
Microsoft Entra, um provedor próprio etc.). Este projeto **não** é um
authorization server: não tem contas, senhas, tela de login, registro de
clientes nem cobrança. O modo local/stdio continua gratuito e completo,
sem OAuth nenhum; no HTTP, todas as ferramentas respondem igual para
quem se autentica, sem recurso pago nem plano.

Como funciona, no padrão da especificação de autorização do MCP:

- O cliente descobre onde se autenticar pelo documento de metadados do
  recurso protegido (RFC 9728), servido em
  `/.well-known/oauth-protected-resource` (e na variante com o caminho
  do endpoint), apontado pelo cabeçalho `WWW-Authenticate` das
  respostas 401.
- O cliente obtém um access token JWT do provedor (fluxo do cliente com
  o provedor, fora daqui) e o envia como `Authorization: Bearer <jwt>`.
- Aqui o token é validado de verdade: assinatura conferida contra as
  chaves públicas do provedor (JWKS, obtido por descoberta OpenID
  Connect ou de URL configurada, com cache), emissor, audiência,
  validade e escopos exigidos. Só algoritmos assimétricos entram
  (RS256/384/512, ES256/384/512, EdDSA); `none` e HMAC são recusados
  sempre, para não haver confusão de chave pública com segredo.
- A identidade de quem chamou vem do `sub` do token e separa o arquivo
  de vigias por pessoa, como o token nomeado. `sub` fora do formato de
  nome de arquivo vira um identificador derivado por hash, estável por
  pessoa e sem dado pessoal no nome do arquivo.

Limites declarados: só access token em formato JWT (token opaco, que
exigiria introspecção RFC 7662 no provedor, não é aceito); revogação
antes do vencimento é responsabilidade do provedor (vida curta do token
é a mitigação usual); não há papéis nem permissão por ferramenta — quem
se autentica usa tudo, como nos demais modos de proteção.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import re
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import urlsplit

ENV_ISSUER = "MCP_OAUTH_ISSUER"
ENV_AUDIENCIA = "MCP_OAUTH_AUDIENCE"
ENV_RECURSO = "MCP_OAUTH_RESOURCE"
ENV_JWKS_URL = "MCP_OAUTH_JWKS_URL"
ENV_ESCOPOS = "MCP_OAUTH_SCOPES"
ENV_ALGORITMOS = "MCP_OAUTH_ALGORITHMS"

ALGORITMOS_PADRAO = ("RS256", "ES256")
ALGORITMOS_SUPORTADOS = ("RS256", "RS384", "RS512", "ES256", "ES384", "ES512", "EdDSA")

# Cache das chaves do provedor e intervalo mínimo entre buscas forçadas
# por kid desconhecido (rotação de chave sem virar vetor de abuso).
TTL_JWKS_SEGUNDOS = 3600.0
INTERVALO_MINIMO_BUSCA_SEGUNDOS = 60.0
TIMEOUT_BUSCA_SEGUNDOS = 5.0
MAX_RESPOSTA_PROVEDOR = 1024 * 1024
# Tolerância de relógio para exp/nbf/iat.
TOLERANCIA_RELOGIO_SEGUNDOS = 60.0

_NOME_USUARIO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_ESCOPO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$")


class ConfiguracaoOAuthInvalida(Exception):
    pass


class TokenOAuthInvalido(Exception):
    """Token recusado. O motivo é interno; a resposta 401 não o detalha."""


class TokenSemEscopo(TokenOAuthInvalido):
    """Token válido, mas sem os escopos exigidos (resposta 403)."""


class ProvedorOAuthIndisponivel(TokenOAuthInvalido):
    """Não foi possível obter as chaves do provedor (resposta 503,
    não 401: o problema não é a credencial de quem chamou)."""


def _validar_url(nome: str, valor: str, *, caminho_obrigatorio: bool = False) -> str:
    partes = urlsplit(valor)
    host = partes.hostname or ""
    local = host in ("localhost", "127.0.0.1", "::1")
    if partes.scheme != "https" and not (partes.scheme == "http" and local):
        raise ConfiguracaoOAuthInvalida(
            f"{nome} precisa ser uma URL https:// (http:// só é aceito "
            "para provedor local de desenvolvimento, em localhost)."
        )
    if not host or partes.username or partes.password or partes.fragment:
        raise ConfiguracaoOAuthInvalida(f"{nome} não é uma URL válida: {valor!r}.")
    if caminho_obrigatorio and partes.path in ("", "/"):
        raise ConfiguracaoOAuthInvalida(
            f"{nome} precisa incluir o caminho do endpoint MCP, por "
            "exemplo https://mcp.exemplo.com.br/mcp."
        )
    return valor.rstrip("/") if nome == ENV_ISSUER else valor


@dataclass(frozen=True)
class ConfigOAuth:
    # Emissor (issuer) do provedor, exatamente como aparece no `iss`.
    issuer: str
    # Audiência esperada no `aud`: o identificador deste recurso no
    # provedor. Sem audiência conferida, token emitido para outro
    # serviço do mesmo provedor entraria aqui; por isso é obrigatória.
    audiencia: str
    # URL pública do endpoint MCP (identificador do recurso nos
    # metadados RFC 9728). Sem ela, o recurso é derivado do Host da
    # requisição, o que atrás de proxy pode sair errado.
    recurso: str | None = None
    # URL do JWKS; sem ela, é descoberta pelo documento OpenID Connect
    # do emissor (`<issuer>/.well-known/openid-configuration`).
    jwks_url: str | None = None
    # Escopos exigidos no token (todos). Vazio = qualquer token válido.
    escopos: tuple[str, ...] = ()
    algoritmos: tuple[str, ...] = ALGORITMOS_PADRAO

    @classmethod
    def do_ambiente(cls) -> "ConfigOAuth | None":
        valores = {
            nome: (os.environ.get(nome) or "").strip()
            for nome in (
                ENV_ISSUER,
                ENV_AUDIENCIA,
                ENV_RECURSO,
                ENV_JWKS_URL,
                ENV_ESCOPOS,
                ENV_ALGORITMOS,
            )
        }
        if not any(valores.values()):
            return None
        if not valores[ENV_ISSUER]:
            raise ConfiguracaoOAuthInvalida(
                f"OAuth configurado pela metade: defina {ENV_ISSUER} com a "
                "URL do provedor de identidade (o issuer), ou remova as "
                "demais variáveis MCP_OAUTH_*."
            )
        issuer = _validar_url(ENV_ISSUER, valores[ENV_ISSUER])
        recurso = (
            _validar_url(ENV_RECURSO, valores[ENV_RECURSO], caminho_obrigatorio=True)
            if valores[ENV_RECURSO]
            else None
        )
        audiencia = valores[ENV_AUDIENCIA] or recurso
        if not audiencia:
            raise ConfiguracaoOAuthInvalida(
                f"Defina {ENV_AUDIENCIA} (a audiência esperada no token, "
                f"o identificador deste serviço no provedor) ou "
                f"{ENV_RECURSO} (a URL pública do endpoint MCP, usada "
                "também como audiência). Sem conferir a audiência, um "
                "token emitido para outro serviço do mesmo provedor "
                "seria aceito aqui."
            )
        jwks_url = (
            _validar_url(ENV_JWKS_URL, valores[ENV_JWKS_URL])
            if valores[ENV_JWKS_URL]
            else None
        )
        escopos = tuple(
            parte
            for parte in re.split(r"[,\s]+", valores[ENV_ESCOPOS])
            if parte
        )
        for escopo in escopos:
            if not _ESCOPO.match(escopo):
                raise ConfiguracaoOAuthInvalida(
                    f"Escopo inválido em {ENV_ESCOPOS}: {escopo!r}."
                )
        algoritmos = ALGORITMOS_PADRAO
        if valores[ENV_ALGORITMOS]:
            algoritmos = tuple(
                parte.strip()
                for parte in valores[ENV_ALGORITMOS].split(",")
                if parte.strip()
            )
            invalidos = [a for a in algoritmos if a not in ALGORITMOS_SUPORTADOS]
            if invalidos or not algoritmos:
                raise ConfiguracaoOAuthInvalida(
                    f"{ENV_ALGORITMOS} só aceita algoritmos assimétricos "
                    f"suportados ({', '.join(ALGORITMOS_SUPORTADOS)}); "
                    f"recebido: {valores[ENV_ALGORITMOS]!r}. HMAC e "
                    "'none' nunca são aceitos."
                )
        return cls(
            issuer=issuer,
            audiencia=audiencia,
            recurso=recurso,
            jwks_url=jwks_url,
            escopos=escopos,
            algoritmos=algoritmos,
        )


@dataclass(frozen=True)
class IdentidadeOAuth:
    # Nome interno de quem chamou (separa o arquivo de vigias).
    usuario: str
    escopos: tuple[str, ...]
    expira_em: float


def _b64url(dados: str) -> bytes:
    if not re.fullmatch(r"[A-Za-z0-9_-]*", dados):
        raise TokenOAuthInvalido("base64url inválido")
    return base64.urlsafe_b64decode(dados + "=" * (-len(dados) % 4))


def _inteiro_jwk(valor: Any) -> int:
    if not isinstance(valor, str) or not valor:
        raise TokenOAuthInvalido("JWK sem inteiro esperado")
    return int.from_bytes(_b64url(valor), "big")


def _chave_do_jwk(jwk: dict[str, Any]) -> Any:
    """Converte um JWK público em chave do `cryptography`."""
    from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa

    tipo = jwk.get("kty")
    if tipo == "RSA":
        return rsa.RSAPublicNumbers(
            _inteiro_jwk(jwk.get("e")), _inteiro_jwk(jwk.get("n"))
        ).public_key()
    if tipo == "EC":
        curvas = {"P-256": ec.SECP256R1, "P-384": ec.SECP384R1, "P-521": ec.SECP521R1}
        curva = curvas.get(jwk.get("crv"))
        if curva is None:
            raise TokenOAuthInvalido("curva EC não suportada no JWKS")
        return ec.EllipticCurvePublicNumbers(
            _inteiro_jwk(jwk.get("x")), _inteiro_jwk(jwk.get("y")), curva()
        ).public_key()
    if tipo == "OKP" and jwk.get("crv") == "Ed25519":
        bruto = jwk.get("x")
        if not isinstance(bruto, str):
            raise TokenOAuthInvalido("JWK OKP sem x")
        return ed25519.Ed25519PublicKey.from_public_bytes(_b64url(bruto))
    raise TokenOAuthInvalido(f"tipo de chave não suportado no JWKS: {tipo!r}")


def _buscar_json_padrao(url: str) -> dict[str, Any]:
    requisicao = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": "preco-na-bomba-mcp"}
    )
    with urllib.request.urlopen(  # noqa: S310 - URL validada na configuração
        requisicao, timeout=TIMEOUT_BUSCA_SEGUNDOS
    ) as resposta:
        corpo = resposta.read(MAX_RESPOSTA_PROVEDOR + 1)
    if len(corpo) > MAX_RESPOSTA_PROVEDOR:
        raise TokenOAuthInvalido("resposta do provedor grande demais")
    dados = json.loads(corpo.decode("utf-8"))
    if not isinstance(dados, dict):
        raise TokenOAuthInvalido("resposta do provedor não é um objeto JSON")
    return dados


@dataclass
class ValidadorOAuth:
    """Valida access tokens JWT contra o JWKS do provedor, com cache."""

    config: ConfigOAuth
    # Injetável para testes sem internet: recebe a URL, devolve o JSON.
    buscar_json: Callable[[str], dict[str, Any]] = field(
        default=_buscar_json_padrao, repr=False
    )
    relogio: Callable[[], float] = field(default=time.time, repr=False)

    _chaves: dict[str, Any] = field(default_factory=dict, repr=False)
    _buscado_em: float = field(default=0.0, repr=False)
    _trava: threading.Lock = field(default_factory=threading.Lock, repr=False)

    async def validar(self, token: str) -> IdentidadeOAuth:
        return await asyncio.to_thread(self._validar, token)

    def _validar(self, token: str) -> IdentidadeOAuth:
        partes = token.split(".")
        if len(partes) != 3:
            raise TokenOAuthInvalido("não é um JWT de três partes")
        cabecalho = self._json_da_parte(partes[0])
        reivindicacoes = self._json_da_parte(partes[1])
        algoritmo = cabecalho.get("alg")
        if algoritmo not in self.config.algoritmos:
            raise TokenOAuthInvalido(f"algoritmo não aceito: {algoritmo!r}")
        tipo = cabecalho.get("typ")
        if tipo is not None and str(tipo).lower() not in ("jwt", "at+jwt"):
            raise TokenOAuthInvalido(f"typ não aceito: {tipo!r}")
        chave = self._chave_para(cabecalho.get("kid"))
        self._conferir_assinatura(
            algoritmo, chave, f"{partes[0]}.{partes[1]}".encode(), _b64url(partes[2])
        )
        return self._conferir_reivindicacoes(reivindicacoes)

    @staticmethod
    def _json_da_parte(parte: str) -> dict[str, Any]:
        try:
            dados = json.loads(_b64url(parte).decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise TokenOAuthInvalido("parte do JWT não é JSON válido") from exc
        if not isinstance(dados, dict):
            raise TokenOAuthInvalido("parte do JWT não é um objeto JSON")
        return dados

    def _conferir_assinatura(
        self, algoritmo: str, chave: Any, assinado: bytes, assinatura: bytes
    ) -> None:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec, padding, utils

        hashes_por_algoritmo = {
            "256": hashes.SHA256,
            "384": hashes.SHA384,
            "512": hashes.SHA512,
        }
        try:
            if algoritmo.startswith("RS"):
                chave.verify(
                    assinatura,
                    assinado,
                    padding.PKCS1v15(),
                    hashes_por_algoritmo[algoritmo[2:]](),
                )
            elif algoritmo.startswith("ES"):
                tamanho = {"ES256": 32, "ES384": 48, "ES512": 66}[algoritmo]
                if len(assinatura) != 2 * tamanho:
                    raise TokenOAuthInvalido("assinatura ES com tamanho errado")
                r = int.from_bytes(assinatura[:tamanho], "big")
                s = int.from_bytes(assinatura[tamanho:], "big")
                chave.verify(
                    utils.encode_dss_signature(r, s),
                    assinado,
                    ec.ECDSA(hashes_por_algoritmo[algoritmo[2:]]()),
                )
            elif algoritmo == "EdDSA":
                chave.verify(assinatura, assinado)
            else:  # pragma: no cover - barrado pela lista de algoritmos
                raise TokenOAuthInvalido(f"algoritmo não suportado: {algoritmo!r}")
        except InvalidSignature as exc:
            raise TokenOAuthInvalido("assinatura não confere") from exc
        except TokenOAuthInvalido:
            raise
        except Exception as exc:
            raise TokenOAuthInvalido("falha ao conferir a assinatura") from exc

    def _conferir_reivindicacoes(
        self, reivindicacoes: dict[str, Any]
    ) -> IdentidadeOAuth:
        agora = self.relogio()
        emissor = reivindicacoes.get("iss")
        if not isinstance(emissor, str) or emissor.rstrip("/") != self.config.issuer:
            raise TokenOAuthInvalido("emissor (iss) não é o provedor configurado")
        expira = reivindicacoes.get("exp")
        if not isinstance(expira, (int, float)) or isinstance(expira, bool):
            raise TokenOAuthInvalido("token sem exp numérico")
        if agora > expira + TOLERANCIA_RELOGIO_SEGUNDOS:
            raise TokenOAuthInvalido("token expirado")
        for nome in ("nbf", "iat"):
            valor = reivindicacoes.get(nome)
            if valor is not None:
                if not isinstance(valor, (int, float)) or isinstance(valor, bool):
                    raise TokenOAuthInvalido(f"{nome} não numérico")
                if agora + TOLERANCIA_RELOGIO_SEGUNDOS < valor:
                    raise TokenOAuthInvalido(f"token ainda não vale ({nome})")
        audiencia = reivindicacoes.get("aud")
        audiencias = (
            [audiencia]
            if isinstance(audiencia, str)
            else audiencia
            if isinstance(audiencia, list)
            else []
        )
        if self.config.audiencia not in audiencias:
            raise TokenOAuthInvalido("audiência (aud) não é este serviço")
        sujeito = reivindicacoes.get("sub")
        if not isinstance(sujeito, str) or not sujeito.strip():
            raise TokenOAuthInvalido("token sem sub")
        escopos = self._escopos_do_token(reivindicacoes)
        faltantes = [e for e in self.config.escopos if e not in escopos]
        if faltantes:
            raise TokenSemEscopo(f"faltam escopos: {', '.join(faltantes)}")
        return IdentidadeOAuth(
            usuario=self._usuario_do_sujeito(sujeito.strip()),
            escopos=escopos,
            expira_em=float(expira),
        )

    @staticmethod
    def _escopos_do_token(reivindicacoes: dict[str, Any]) -> tuple[str, ...]:
        bruto = reivindicacoes.get("scope", reivindicacoes.get("scp"))
        if isinstance(bruto, str):
            return tuple(bruto.split())
        if isinstance(bruto, list):
            return tuple(item for item in bruto if isinstance(item, str))
        return ()

    def _usuario_do_sujeito(self, sujeito: str) -> str:
        if _NOME_USUARIO.match(sujeito):
            return sujeito
        resumo = hashlib.sha256(
            f"{self.config.issuer}\0{sujeito}".encode()
        ).hexdigest()
        return f"oauth-{resumo[:16]}"

    def _chave_para(self, kid: Any) -> Any:
        with self._trava:
            agora = self.relogio()
            vencido = agora - self._buscado_em > TTL_JWKS_SEGUNDOS
            if not self._chaves or vencido:
                self._buscar_chaves()
            if isinstance(kid, str) and kid in self._chaves:
                return self._chaves[kid]
            if kid is None and len(self._chaves) == 1:
                return next(iter(self._chaves.values()))
            # kid desconhecido pode ser rotação de chave no provedor:
            # busca de novo, no máximo uma vez por intervalo mínimo.
            if agora - self._buscado_em >= INTERVALO_MINIMO_BUSCA_SEGUNDOS:
                self._buscar_chaves()
                if isinstance(kid, str) and kid in self._chaves:
                    return self._chaves[kid]
            raise TokenOAuthInvalido("kid não encontrado no JWKS do provedor")

    def _buscar_chaves(self) -> None:
        url = self.config.jwks_url
        if url is None:
            descoberta = self._buscar(
                f"{self.config.issuer}/.well-known/openid-configuration"
            )
            emissor = descoberta.get("issuer")
            if not isinstance(emissor, str) or emissor.rstrip("/") != self.config.issuer:
                raise TokenOAuthInvalido(
                    "documento de descoberta com issuer diferente do configurado"
                )
            url = descoberta.get("jwks_uri")
            if not isinstance(url, str) or not url:
                raise TokenOAuthInvalido("descoberta sem jwks_uri")
            try:
                _validar_url(ENV_JWKS_URL, url)
            except ConfiguracaoOAuthInvalida as exc:
                raise TokenOAuthInvalido(str(exc)) from exc
        documento = self._buscar(url)
        chaves_brutas = documento.get("keys")
        if not isinstance(chaves_brutas, list) or not chaves_brutas:
            raise TokenOAuthInvalido("JWKS sem chaves")
        chaves: dict[str, Any] = {}
        for jwk in chaves_brutas:
            if not isinstance(jwk, dict):
                continue
            if jwk.get("use") not in (None, "sig"):
                continue
            kid = jwk.get("kid")
            if not isinstance(kid, str) or not kid:
                continue
            try:
                chaves[kid] = _chave_do_jwk(jwk)
            except TokenOAuthInvalido:
                continue
        if not chaves:
            raise TokenOAuthInvalido("JWKS sem chave pública utilizável")
        self._chaves = chaves
        self._buscado_em = self.relogio()

    def _buscar(self, url: str) -> dict[str, Any]:
        try:
            return self.buscar_json(url)
        except TokenOAuthInvalido:
            raise
        except Exception as exc:
            raise ProvedorOAuthIndisponivel(
                "não foi possível obter as chaves do provedor"
            ) from exc


def metadados_recurso_protegido(
    config: ConfigOAuth, recurso_url: str
) -> dict[str, Any]:
    """Documento RFC 9728 que o cliente usa para descobrir o provedor."""
    documento: dict[str, Any] = {
        "resource": recurso_url,
        "authorization_servers": [config.issuer],
        "bearer_methods_supported": ["header"],
        "resource_name": "Preço na Bomba (preco-na-bomba-mcp)",
    }
    if config.escopos:
        documento["scopes_supported"] = list(config.escopos)
    return documento


def url_metadados(recurso_url: str) -> str:
    """URL dos metadados a partir da URL do recurso (RFC 9728 §3.1):
    o caminho conhecido entra entre o host e o caminho do recurso."""
    partes = urlsplit(recurso_url)
    caminho = partes.path.rstrip("/")
    return f"{partes.scheme}://{partes.netloc}/.well-known/oauth-protected-resource{caminho}"
