"""OAuth 2.1 (resource server): validação JWT, descoberta e metadados.

Sem internet: as chaves são geradas no teste, os tokens são assinados de
verdade (RS256/ES256) e o provedor é um buscador falso que serve o
documento de descoberta e o JWKS em memória.
"""

import asyncio
import base64
import hashlib
import hmac
import json
import time

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa, utils

try:
    import httpx2 as httpx
except ImportError:  # pragma: no cover
    import httpx

from preco_na_bomba_mcp import oauth, server, servidor_http
from preco_na_bomba_mcp.oauth import ConfigOAuth, ValidadorOAuth
from preco_na_bomba_mcp.servidor_http import ConfiguracaoInvalida, Protecao

ISSUER = "https://provedor.exemplo.com.br"
RECURSO = "https://mcp.exemplo.com.br/mcp"
TOKEN_ESTATICO = "t" * 32
INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "teste", "version": "1"},
    },
}
CAB = {"accept": "application/json, text/event-stream", "content-type": "application/json"}


def _b64(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode()


def _b64_int(valor: int) -> str:
    return _b64(valor.to_bytes((valor.bit_length() + 7) // 8, "big"))


CHAVE_RSA = rsa.generate_private_key(public_exponent=65537, key_size=2048)
CHAVE_EC = ec.generate_private_key(ec.SECP256R1())


def _jwks() -> dict:
    numeros_rsa = CHAVE_RSA.public_key().public_numbers()
    numeros_ec = CHAVE_EC.public_key().public_numbers()
    return {
        "keys": [
            {
                "kty": "RSA",
                "use": "sig",
                "kid": "rsa-1",
                "n": _b64_int(numeros_rsa.n),
                "e": _b64_int(numeros_rsa.e),
            },
            {
                "kty": "EC",
                "use": "sig",
                "kid": "ec-1",
                "crv": "P-256",
                "x": _b64(numeros_ec.x.to_bytes(32, "big")),
                "y": _b64(numeros_ec.y.to_bytes(32, "big")),
            },
        ]
    }


class ProvedorFalso:
    """Serve descoberta + JWKS em memória e conta as buscas."""

    def __init__(self, issuer=ISSUER, jwks=None):
        self.issuer = issuer
        self.jwks = jwks if jwks is not None else _jwks()
        self.buscas = []

    def __call__(self, url):
        self.buscas.append(url)
        if url == f"{ISSUER}/.well-known/openid-configuration":
            return {"issuer": self.issuer, "jwks_uri": f"{ISSUER}/jwks.json"}
        if url == f"{ISSUER}/jwks.json":
            return self.jwks
        raise AssertionError(f"URL inesperada: {url}")


def _config(**mudancas) -> ConfigOAuth:
    base = {"issuer": ISSUER, "audiencia": RECURSO, "recurso": RECURSO}
    base.update(mudancas)
    return ConfigOAuth(**base)


def _token(chave=CHAVE_RSA, kid="rsa-1", algoritmo="RS256", **reivindicacoes) -> str:
    agora = int(time.time())
    corpo = {
        "iss": ISSUER,
        "aud": RECURSO,
        "sub": "ana",
        "iat": agora - 10,
        "exp": agora + 600,
    }
    corpo.update(reivindicacoes)
    cabecalho = {"alg": algoritmo, "typ": "JWT", "kid": kid}
    assinado = (
        f"{_b64(json.dumps(cabecalho).encode())}."
        f"{_b64(json.dumps(corpo).encode())}"
    )
    if algoritmo == "RS256":
        assinatura = chave.sign(
            assinado.encode(), padding.PKCS1v15(), hashes.SHA256()
        )
    elif algoritmo == "ES256":
        der = chave.sign(assinado.encode(), ec.ECDSA(hashes.SHA256()))
        r, s = utils.decode_dss_signature(der)
        assinatura = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    elif algoritmo == "none":
        assinatura = b""
    elif algoritmo == "HS256":
        publica = CHAVE_RSA.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        assinatura = hmac.new(
            publica, assinado.encode(), hashlib.sha256
        ).digest()
    else:  # pragma: no cover
        raise AssertionError(algoritmo)
    return f"{assinado}.{_b64(assinatura)}"


def _protecao(provedor=None, config=None, **extras) -> Protecao:
    config = config or _config()
    validador = ValidadorOAuth(config, buscar_json=provedor or ProvedorFalso())
    return Protecao(oauth=config, validador_oauth=validador, **extras)


async def _requisitar(protecao, metodo, caminho, cabecalhos=None, corpo=None):
    app, _ = servidor_http.criar_app(server.mcp, host="127.0.0.1", protecao=protecao)
    starlette_app = app.app if isinstance(app, servidor_http.ExigirToken) else app
    async with starlette_app.router.lifespan_context(starlette_app):
        transporte = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transporte, base_url="http://127.0.0.1:8000"
        ) as cliente:
            if metodo == "GET":
                return await cliente.get(caminho, headers=cabecalhos or {})
            return await cliente.post(
                caminho,
                json=corpo if corpo is not None else INIT,
                headers={**CAB, **(cabecalhos or {})},
            )


def _post(protecao, cabecalhos=None, corpo=None):
    return asyncio.run(_requisitar(protecao, "POST", "/mcp", cabecalhos, corpo))


def test_token_oauth_valido_entra_e_sem_token_recusa():
    protecao = _protecao()
    assert _post(protecao).status_code == 401
    resposta = _post(protecao, {"authorization": f"Bearer {_token()}"})
    assert resposta.status_code == 200


def test_token_es256_valido_entra():
    protecao = _protecao()
    token = _token(chave=CHAVE_EC, kid="ec-1", algoritmo="ES256")
    assert _post(protecao, {"authorization": f"Bearer {token}"}).status_code == 200


@pytest.mark.parametrize(
    "mudancas",
    [
        {"exp": int(time.time()) - 3600},  # expirado
        {"nbf": int(time.time()) + 3600},  # ainda não vale
        {"iss": "https://outro-provedor.exemplo.com.br"},
        {"aud": "https://outro-servico.exemplo.com.br"},
        {"sub": ""},
    ],
)
def test_token_com_reivindicacao_errada_recusa(mudancas):
    protecao = _protecao()
    token = _token(**mudancas)
    assert _post(protecao, {"authorization": f"Bearer {token}"}).status_code == 401


def test_audiencia_em_lista_e_aceita():
    protecao = _protecao()
    token = _token(aud=["outro", RECURSO])
    assert _post(protecao, {"authorization": f"Bearer {token}"}).status_code == 200


def test_assinatura_adulterada_recusa():
    protecao = _protecao()
    token = _token()
    cabecalho, _, assinatura = token.split(".")
    corpo_falso = _b64(
        json.dumps(
            {
                "iss": ISSUER,
                "aud": RECURSO,
                "sub": "invasor",
                "exp": int(time.time()) + 600,
            }
        ).encode()
    )
    adulterado = f"{cabecalho}.{corpo_falso}.{assinatura}"
    resposta = _post(protecao, {"authorization": f"Bearer {adulterado}"})
    assert resposta.status_code == 401


@pytest.mark.parametrize("algoritmo", ["none", "HS256"])
def test_algoritmo_inseguro_recusa(algoritmo):
    protecao = _protecao()
    token = _token(algoritmo=algoritmo)
    assert _post(protecao, {"authorization": f"Bearer {token}"}).status_code == 401


def test_kid_desconhecido_recusa_e_busca_de_novo_uma_vez():
    provedor = ProvedorFalso()
    protecao = _protecao(provedor)
    assert _post(protecao, {"authorization": f"Bearer {_token()}"}).status_code == 200
    buscas_antes = len(provedor.buscas)
    token = _token(kid="chave-que-nao-existe")
    assert _post(protecao, {"authorization": f"Bearer {token}"}).status_code == 401
    # A primeira busca (descoberta + JWKS) ficou em cache; o kid novo
    # dispara no máximo uma busca nova de JWKS dentro do intervalo.
    assert len(provedor.buscas) <= buscas_antes + 1


def test_jwks_fica_em_cache_entre_requisicoes():
    provedor = ProvedorFalso()
    protecao = _protecao(provedor)
    for _ in range(3):
        resposta = _post(protecao, {"authorization": f"Bearer {_token()}"})
        assert resposta.status_code == 200
    assert provedor.buscas == [
        f"{ISSUER}/.well-known/openid-configuration",
        f"{ISSUER}/jwks.json",
    ]


def test_descoberta_com_issuer_diferente_recusa():
    provedor = ProvedorFalso(issuer="https://outro.exemplo.com.br")
    protecao = _protecao(provedor)
    resposta = _post(protecao, {"authorization": f"Bearer {_token()}"})
    assert resposta.status_code == 401


def test_escopo_exigido_403_sem_escopo_e_200_com_escopo():
    config = _config(escopos=("precos:ler",))
    protecao = _protecao(config=config)
    sem = _post(protecao, {"authorization": f"Bearer {_token()}"})
    assert sem.status_code == 403
    desafio = sem.headers["www-authenticate"]
    assert 'error="insufficient_scope"' in desafio
    assert 'scope="precos:ler"' in desafio
    com = _post(
        protecao, {"authorization": f"Bearer {_token(scope='precos:ler outro')}"}
    )
    assert com.status_code == 200


def test_metadados_do_recurso_protegido_abertos():
    protecao = _protecao()
    for caminho in (
        "/.well-known/oauth-protected-resource",
        "/.well-known/oauth-protected-resource/mcp",
    ):
        resposta = asyncio.run(_requisitar(protecao, "GET", caminho))
        assert resposta.status_code == 200
        documento = resposta.json()
        assert documento["resource"] == RECURSO
        assert documento["authorization_servers"] == [ISSUER]
        assert documento["bearer_methods_supported"] == ["header"]


def test_401_aponta_os_metadados_para_descoberta():
    protecao = _protecao()
    resposta = _post(protecao)
    assert resposta.status_code == 401
    desafio = resposta.headers["www-authenticate"]
    assert (
        'resource_metadata="https://mcp.exemplo.com.br'
        '/.well-known/oauth-protected-resource/mcp"' in desafio
    )


def test_token_estatico_continua_valendo_junto_com_oauth():
    protecao = _protecao(token=TOKEN_ESTATICO)
    assert (
        _post(protecao, {"authorization": f"Bearer {TOKEN_ESTATICO}"}).status_code
        == 200
    )
    assert _post(protecao, {"authorization": f"Bearer {_token()}"}).status_code == 200
    assert _post(protecao, {"authorization": "Bearer errado"}).status_code == 401


def test_vigias_separadas_por_sub_do_oauth(tmp_path, monkeypatch):
    monkeypatch.setenv("PRECO_NA_BOMBA_VIGIAS", str(tmp_path / "vigias.json"))
    monkeypatch.setenv("PRECO_NA_BOMBA_PEDIDO_ESTRELA", "0")
    protecao = _protecao()
    criar = {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {
            "name": "criar_vigia",
            "arguments": {
                "produto": "gasolina",
                "limite_preco": 6.20,
                "direcao": "abaixo",
                "cidade": "Vitória",
                "uf": "ES",
            },
        },
    }
    resposta = _post(
        protecao, {"authorization": f"Bearer {_token(sub='ana')}"}, criar
    )
    assert resposta.status_code == 200
    assert (tmp_path / "vigias-ana.json").is_file()
    assert not (tmp_path / "vigias.json").exists()


def test_sub_fora_do_formato_vira_identificador_por_hash():
    config = _config()
    validador = ValidadorOAuth(config, buscar_json=ProvedorFalso())
    token = _token(sub="auth0|1234567890")
    identidade = asyncio.run(validador.validar(token))
    assert identidade.usuario.startswith("oauth-")
    assert "1234567890" not in identidade.usuario
    # Estável: o mesmo sub cai sempre no mesmo arquivo de vigias.
    de_novo = asyncio.run(validador.validar(token))
    assert de_novo.usuario == identidade.usuario


def test_oauth_conta_como_protecao_para_expor(monkeypatch):
    monkeypatch.delenv(servidor_http.ENV_SEM_AUTENTICACAO, raising=False)
    servidor_http.verificar_exposicao("0.0.0.0", _protecao())


def test_configuracao_do_ambiente(monkeypatch):
    for nome in (
        oauth.ENV_ISSUER,
        oauth.ENV_AUDIENCIA,
        oauth.ENV_RECURSO,
        oauth.ENV_JWKS_URL,
        oauth.ENV_ESCOPOS,
        oauth.ENV_ALGORITMOS,
    ):
        monkeypatch.delenv(nome, raising=False)
    assert ConfigOAuth.do_ambiente() is None
    monkeypatch.setenv(oauth.ENV_ISSUER, ISSUER + "/")
    monkeypatch.setenv(oauth.ENV_RECURSO, RECURSO)
    monkeypatch.setenv(oauth.ENV_ESCOPOS, "precos:ler, precos:exportar")
    config = ConfigOAuth.do_ambiente()
    assert config.issuer == ISSUER
    assert config.audiencia == RECURSO  # recurso vira a audiência
    assert config.escopos == ("precos:ler", "precos:exportar")
    assert config.algoritmos == oauth.ALGORITMOS_PADRAO


@pytest.mark.parametrize(
    "ambiente",
    [
        {oauth.ENV_AUDIENCIA: RECURSO},  # sem issuer
        {oauth.ENV_ISSUER: ISSUER},  # sem audiência nem recurso
        {oauth.ENV_ISSUER: "http://provedor.exemplo.com.br", oauth.ENV_AUDIENCIA: "x"},
        {
            oauth.ENV_ISSUER: ISSUER,
            oauth.ENV_AUDIENCIA: "x",
            oauth.ENV_ALGORITMOS: "HS256",
        },
        {
            oauth.ENV_ISSUER: ISSUER,
            oauth.ENV_AUDIENCIA: "x",
            oauth.ENV_ALGORITMOS: "none",
        },
    ],
)
def test_configuracao_invalida_recusa(monkeypatch, ambiente):
    for nome in (
        oauth.ENV_ISSUER,
        oauth.ENV_AUDIENCIA,
        oauth.ENV_RECURSO,
        oauth.ENV_JWKS_URL,
        oauth.ENV_ESCOPOS,
        oauth.ENV_ALGORITMOS,
    ):
        monkeypatch.delenv(nome, raising=False)
    for nome, valor in ambiente.items():
        monkeypatch.setenv(nome, valor)
    with pytest.raises(oauth.ConfiguracaoOAuthInvalida):
        ConfigOAuth.do_ambiente()


def test_oauth_com_caminho_secreto_recusa(monkeypatch):
    monkeypatch.setenv(oauth.ENV_ISSUER, ISSUER)
    monkeypatch.setenv(oauth.ENV_AUDIENCIA, RECURSO)
    monkeypatch.setenv(servidor_http.ENV_SEGREDO, "s" * 24)
    with pytest.raises(ConfiguracaoInvalida):
        Protecao.do_ambiente()
    with pytest.raises(ConfiguracaoInvalida):
        servidor_http.criar_app(
            server.mcp, host="127.0.0.1", protecao=Protecao(oauth=_config(), segredo="s" * 24)
        )


def test_provedor_indisponivel_responde_503_nao_401():
    def provedor_fora(url):
        raise OSError("sem rede")

    protecao = _protecao(provedor_fora)
    resposta = _post(protecao, {"authorization": f"Bearer {_token()}"})
    assert resposta.status_code == 503
    assert resposta.headers["retry-after"] == "60"
