"""Modo demonstração hospedado: somente leitura, sem chave, com limites.

Pensado para um endpoint público de primeira experiência (issue #21):
quem experimenta cola a URL e pergunta, sem instalar nada e sem chave —
a fonte (ANP) não pede credencial. Em troca, a demonstração é menor que
a instalação local, de propósito:

- **Somente leitura.** As ferramentas locais (vigias, resumo da família e
  diário de abastecimento) não aparecem em `tools/list` e são recusadas
  em `tools/call` antes de chegar ao servidor: nenhum arquivo de vigias
  ou diário é lido ou escrito, e nenhum dado pessoal é guardado. O
  roteiro do resumo da família também sai de `prompts/list` e de
  `prompts/get`. Restam as consultas sobre a base ANP de quem hospeda,
  que já abre em modo somente leitura (`consultas.py`).
- **Limite de taxa por origem** e limite global por minuto, janela
  deslizante em memória. A origem é o endereço de quem chamou; atrás de
  proxy, `MCP_DEMO_CONFIAR_PROXY=1` passa a usar o primeiro endereço de
  `X-Forwarded-For` — só ligue se o proxy sobrescreve esse cabeçalho,
  senão qualquer pessoa forja a origem e fura o limite por origem (o
  global e o teto mensal continuam valendo).
- **Teto de uso mensal** (requisições ao endpoint MCP por mês civil,
  UTC) e teto de requisições simultâneas. Ao bater o teto mensal, o
  endpoint responde 503 até o mês virar ou o processo reiniciar. É um
  freio de uso dentro do processo, **não uma garantia de fatura**: quem
  hospeda precisa também de teto rígido de gasto na plataforma, porque
  reiniciar o processo zera a contagem e o custo de manter o serviço no
  ar existe mesmo sem requisição nenhuma. Ver
  `docs/demonstracao-hospedada.md`.
- **Sem autenticação e sem contas.** Demonstração não combina com token,
  caminho secreto nem OAuth: ou o endpoint é a vitrine pública limitada,
  ou é o HTTP protegido de quem opera. A combinação é recusada na
  inicialização para não criar uma vitrine que pede chave nem um
  endpoint protegido sem os limites da demonstração.
- **Desligamento simples:** tirar `MCP_DEMO` (ou parar o serviço) volta
  ao comportamento anterior; fora da máquina local, sem demonstração e
  sem proteção, o servidor volta a se recusar a iniciar.

O modo só existe no transporte HTTP (`MCP_DEMO=1` com
`MCP_TRANSPORT=http`); no stdio ele é recusado, porque a instalação
local já é completa e sem limites. Nada aqui contrata hospedagem nem
gera custo: é o código pronto para hospedar quando houver decisão e
teto de custo aprovados por quem mantém o projeto.
"""

from __future__ import annotations

import ipaddress
import json
import os
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

ENV_DEMO = "MCP_DEMO"
ENV_LIMITE_ORIGEM = "MCP_DEMO_LIMITE_POR_MINUTO"
ENV_LIMITE_GLOBAL = "MCP_DEMO_LIMITE_GLOBAL_POR_MINUTO"
ENV_TETO_MENSAL = "MCP_DEMO_TETO_REQUISICOES_MES"
ENV_SIMULTANEAS = "MCP_DEMO_MAX_SIMULTANEAS"
ENV_CONFIAR_PROXY = "MCP_DEMO_CONFIAR_PROXY"

# Padrões conservadores para uma vitrine: uma conversa normal faz poucas
# chamadas por minuto; o global segura uma origem distribuída e o teto
# mensal segura o custo de uso mesmo com o limite por minuto respeitado.
LIMITE_ORIGEM_PADRAO = 30
LIMITE_GLOBAL_PADRAO = 300
TETO_MENSAL_PADRAO = 100_000
SIMULTANEAS_PADRAO = 8

# Tetos de configuração: valor fora da faixa é erro de configuração, não
# "sem limite" — desligar o freio por engano de digitação não pode ser
# silencioso. Para desligar a demonstração, tire MCP_DEMO.
_MAX_LIMITE_MINUTO = 10_000
_MAX_TETO_MENSAL = 10_000_000
_MAX_SIMULTANEAS = 1_000
# Origens lembradas na janela; além disso, origens novas dividem um
# balde comum (o limite global continua sendo o freio principal).
_MAX_ORIGENS = 10_000
_BALDE_COMUM = "__muitas_origens__"

# Ferramentas que não vão para a demonstração: vigias e diário são dados
# locais da pessoa, e o resumo da família lê e marca vigias. Listar
# também é recusado — a demonstração não tem arquivo de ninguém para
# mostrar.
FERRAMENTAS_FORA_DA_DEMONSTRACAO = frozenset(
    {
        "criar_vigia",
        "listar_vigias",
        "apagar_vigia",
        "conferir_vigias",
        "resumo_semanal_da_familia",
        "registrar_abastecimento",
        "listar_abastecimentos",
        "remover_abastecimento",
        "diario_do_meu_carro",
    }
)
ROTEIROS_FORA_DA_DEMONSTRACAO = frozenset({"acompanhe_preco_da_minha_familia"})

AVISO_DEMONSTRACAO = (
    "Demonstração pública somente leitura do Preço na Bomba: consultas "
    "sobre a base ANP de quem hospeda, com limite de taxa por origem e "
    "teto de uso mensal, sem chave e sem conta. Vigias locais, resumo "
    "da família e diário de abastecimento não existem nesta "
    "demonstração — são recursos da instalação local, gratuita e "
    "completa (https://github.com/gersonfreire/preco-na-bomba-mcp). "
    "Sem promessa de disponibilidade: a demonstração pode sair do ar "
    "ao bater o teto de uso ou por decisão de quem hospeda."
)


class ConfiguracaoDemonstracaoInvalida(Exception):
    pass


def _ligado(nome: str) -> bool:
    return (os.environ.get(nome) or "").strip().lower() in (
        "1",
        "true",
        "sim",
        "yes",
    )


def demonstracao_ativada_no_ambiente() -> bool:
    return _ligado(ENV_DEMO)


def _inteiro(nome: str, padrao: int, maximo: int) -> int:
    bruto = (os.environ.get(nome) or "").strip()
    if not bruto:
        return padrao
    try:
        valor = int(bruto)
    except ValueError:
        raise ConfiguracaoDemonstracaoInvalida(
            f"{nome} precisa ser um número inteiro positivo; "
            f"recebido: {bruto!r}."
        ) from None
    if valor < 1 or valor > maximo:
        raise ConfiguracaoDemonstracaoInvalida(
            f"{nome} precisa ficar entre 1 e {maximo}; recebido: {valor}. "
            "Não há valor para 'sem limite' na demonstração: para "
            f"desligá-la, tire {ENV_DEMO}."
        )
    return valor


@dataclass(frozen=True)
class ConfigDemonstracao:
    limite_por_minuto: int = LIMITE_ORIGEM_PADRAO
    limite_global_por_minuto: int = LIMITE_GLOBAL_PADRAO
    teto_requisicoes_mes: int = TETO_MENSAL_PADRAO
    max_simultaneas: int = SIMULTANEAS_PADRAO
    confiar_proxy: bool = False

    def resumo(self) -> dict[str, Any]:
        """Limites declarados, sem nenhum dado de quem chamou."""
        return {
            "somente_leitura": True,
            "limite_por_minuto_por_origem": self.limite_por_minuto,
            "limite_global_por_minuto": self.limite_global_por_minuto,
            "teto_requisicoes_mes": self.teto_requisicoes_mes,
            "max_requisicoes_simultaneas": self.max_simultaneas,
            "ferramentas_fora_da_demonstracao": sorted(
                FERRAMENTAS_FORA_DA_DEMONSTRACAO
            ),
        }

    @classmethod
    def do_ambiente(cls) -> "ConfigDemonstracao | None":
        if not demonstracao_ativada_no_ambiente():
            return None
        return cls(
            limite_por_minuto=_inteiro(
                ENV_LIMITE_ORIGEM, LIMITE_ORIGEM_PADRAO, _MAX_LIMITE_MINUTO
            ),
            limite_global_por_minuto=_inteiro(
                ENV_LIMITE_GLOBAL, LIMITE_GLOBAL_PADRAO, _MAX_LIMITE_MINUTO
            ),
            teto_requisicoes_mes=_inteiro(
                ENV_TETO_MENSAL, TETO_MENSAL_PADRAO, _MAX_TETO_MENSAL
            ),
            max_simultaneas=_inteiro(
                ENV_SIMULTANEAS, SIMULTANEAS_PADRAO, _MAX_SIMULTANEAS
            ),
            confiar_proxy=_ligado(ENV_CONFIAR_PROXY),
        )


@dataclass
class _Janela:
    """Janela deslizante de 60 segundos de uma origem (ou do global)."""

    marcas: deque = field(default_factory=deque)

    def tentar(self, agora: float, limite: int) -> float | None:
        """Registra a tentativa; devolve segundos de espera se estourou."""
        while self.marcas and self.marcas[0] <= agora - 60.0:
            self.marcas.popleft()
        if len(self.marcas) >= limite:
            return max(1.0, self.marcas[0] + 60.0 - agora)
        self.marcas.append(agora)
        return None


class LimitadorDemonstracao:
    """Limite por origem, limite global, teto mensal e simultâneas.

    Tudo em memória e neste processo: reiniciar zera as contagens, e
    várias réplicas somam os limites. É freio de vitrine, não medição
    de uso nem garantia de custo — a plataforma de hospedagem precisa
    do teto rígido dela.
    """

    def __init__(
        self,
        config: ConfigDemonstracao,
        *,
        relogio: Callable[[], float] = time.monotonic,
        agora_utc: Callable[[], datetime] | None = None,
    ):
        self.config = config
        self._relogio = relogio
        self._agora_utc = agora_utc or (lambda: datetime.now(timezone.utc))
        self._por_origem: dict[str, _Janela] = {}
        self._global = _Janela()
        self._mes_contado: tuple[int, int] | None = None
        self._requisicoes_no_mes = 0
        self._em_curso = 0

    @property
    def requisicoes_no_mes(self) -> int:
        return self._requisicoes_no_mes

    def tentar(self, origem: str) -> tuple[int, float, str] | None:
        """Tenta admitir uma requisição.

        Devolve None se admitiu; senão (status HTTP, espera em segundos,
        motivo) sem registrar a requisição recusada nos limites de taxa.
        Quem admite precisa chamar `terminou()` ao fim.
        """
        agora = self._agora_utc()
        mes = (agora.year, agora.month)
        if mes != self._mes_contado:
            self._mes_contado = mes
            self._requisicoes_no_mes = 0
        if self._requisicoes_no_mes >= self.config.teto_requisicoes_mes:
            return (
                503,
                _segundos_ate_proximo_mes(agora),
                "teto de uso mensal da demonstração atingido; a "
                "instalação local continua gratuita e completa",
            )
        if self._em_curso >= self.config.max_simultaneas:
            return (
                503,
                5.0,
                "demonstração ocupada no momento (limite de requisições "
                "simultâneas); tente de novo em instantes",
            )
        marca = self._relogio()
        janela_origem = self._janela_da_origem(origem, marca)
        espera = janela_origem.tentar(marca, self.config.limite_por_minuto)
        if espera is not None:
            return (
                429,
                espera,
                "limite de taxa da demonstração por origem atingido",
            )
        espera = self._global.tentar(
            marca, self.config.limite_global_por_minuto
        )
        if espera is not None:
            # A tentativa já entrou na janela da origem; tirar para a
            # recusa global não punir a origem duas vezes.
            janela_origem.marcas.pop()
            return (
                429,
                espera,
                "limite global de taxa da demonstração atingido",
            )
        self._requisicoes_no_mes += 1
        self._em_curso += 1
        return None

    def terminou(self) -> None:
        self._em_curso = max(0, self._em_curso - 1)

    def _janela_da_origem(self, origem: str, marca: float) -> _Janela:
        janela = self._por_origem.get(origem)
        if janela is not None:
            return janela
        if len(self._por_origem) >= _MAX_ORIGENS:
            # Limpa origens cuja janela já esvaziou antes de desistir de
            # separar; o que sobrar divide o balde comum.
            vazias = [
                nome
                for nome, item in self._por_origem.items()
                if not item.marcas or item.marcas[-1] <= marca - 60.0
            ]
            for nome in vazias:
                del self._por_origem[nome]
        if len(self._por_origem) >= _MAX_ORIGENS and origem != _BALDE_COMUM:
            origem = _BALDE_COMUM
            janela = self._por_origem.get(origem)
            if janela is not None:
                return janela
        janela = _Janela()
        self._por_origem[origem] = janela
        return janela


def _segundos_ate_proximo_mes(agora: datetime) -> float:
    if agora.month == 12:
        proximo = agora.replace(
            year=agora.year + 1, month=1, day=1, hour=0, minute=0,
            second=0, microsecond=0,
        )
    else:
        proximo = agora.replace(
            month=agora.month + 1, day=1, hour=0, minute=0, second=0,
            microsecond=0,
        )
    return max(60.0, (proximo - agora).total_seconds())


def _origem(scope: dict, confiar_proxy: bool) -> str:
    if confiar_proxy:
        for nome, valor in scope.get("headers", []):
            if nome.lower() == b"x-forwarded-for":
                primeiro = valor.decode("latin-1").split(",")[0].strip()
                try:
                    return str(ipaddress.ip_address(primeiro))
                except ValueError:
                    break
    cliente = scope.get("client")
    if cliente:
        return str(cliente[0])
    return "desconhecida"


def _mensagens(corpo: bytes) -> list[dict] | None:
    try:
        documento = json.loads(corpo)
    except (ValueError, UnicodeDecodeError):
        return None
    if isinstance(documento, dict):
        return [documento]
    if isinstance(documento, list) and all(
        isinstance(item, dict) for item in documento
    ):
        return documento
    return None


def _recusa_somente_leitura(mensagens: list[dict]) -> dict | None:
    """Erro JSON-RPC se alguma mensagem pede o que a vitrine não tem."""
    for mensagem in mensagens:
        metodo = mensagem.get("method")
        parametros = mensagem.get("params") or {}
        nome = parametros.get("name") if isinstance(parametros, dict) else None
        if metodo == "tools/call" and nome in FERRAMENTAS_FORA_DA_DEMONSTRACAO:
            alvo = f"a ferramenta {nome}"
        elif metodo == "prompts/get" and nome in ROTEIROS_FORA_DA_DEMONSTRACAO:
            alvo = f"o roteiro {nome}"
        else:
            continue
        return {
            "jsonrpc": "2.0",
            "id": mensagem.get("id"),
            "error": {
                "code": -32602,
                "message": (
                    f"Demonstração somente leitura: {alvo} não existe "
                    "neste endpoint. Vigias locais, resumo da família e "
                    "diário de abastecimento são recursos da instalação "
                    "local, gratuita e completa: "
                    "https://github.com/gersonfreire/preco-na-bomba-mcp"
                ),
            },
        }
    return None


def _filtrar_resposta(mensagens: list[dict], corpo: bytes) -> bytes:
    """Tira da resposta o que a demonstração não oferece.

    Só mexe em `tools/list`, `prompts/list` (filtra os itens) e
    `initialize` (acrescenta o aviso da demonstração às instruções).
    Qualquer resposta fora do formato esperado passa intacta.
    """
    metodos = {mensagem.get("method") for mensagem in mensagens}
    if not metodos & {"tools/list", "prompts/list", "initialize"}:
        return corpo
    try:
        documento = json.loads(corpo)
    except (ValueError, UnicodeDecodeError):
        return corpo
    respostas = documento if isinstance(documento, list) else [documento]
    for resposta in respostas:
        if not isinstance(resposta, dict):
            continue
        resultado = resposta.get("result")
        if not isinstance(resultado, dict):
            continue
        if isinstance(resultado.get("tools"), list):
            resultado["tools"] = [
                item
                for item in resultado["tools"]
                if not (
                    isinstance(item, dict)
                    and item.get("name") in FERRAMENTAS_FORA_DA_DEMONSTRACAO
                )
            ]
        if isinstance(resultado.get("prompts"), list):
            resultado["prompts"] = [
                item
                for item in resultado["prompts"]
                if not (
                    isinstance(item, dict)
                    and item.get("name") in ROTEIROS_FORA_DA_DEMONSTRACAO
                )
            ]
        if "serverInfo" in resultado:
            instrucoes = resultado.get("instructions") or ""
            if AVISO_DEMONSTRACAO not in instrucoes:
                resultado["instructions"] = (
                    f"{instrucoes}\n\n{AVISO_DEMONSTRACAO}".strip()
                )
    return json.dumps(documento, ensure_ascii=False).encode()


class ModoDemonstracao:
    """Middleware ASGI da vitrine: limites e somente leitura no endpoint.

    Só o caminho do endpoint MCP passa pelos limites; `/health` e o
    lifespan seguem livres para a plataforma verificar o processo.
    """

    def __init__(
        self,
        app: Any,
        config: ConfigDemonstracao,
        caminho: str,
        *,
        max_corpo: int,
        limitador: LimitadorDemonstracao | None = None,
    ):
        self.app = app
        self.config = config
        self._caminho = caminho.rstrip("/")
        self._max_corpo = max_corpo
        self.limitador = limitador or LimitadorDemonstracao(config)

    async def _responder_json(self, send, status, documento, extras=()):
        corpo = json.dumps(documento, ensure_ascii=False).encode()
        cabecalhos = [
            (b"content-type", b"application/json"),
            (b"cache-control", b"no-store"),
            (b"x-content-type-options", b"nosniff"),
            (b"x-preco-na-bomba-demonstracao", b"somente-leitura"),
            (b"content-length", str(len(corpo)).encode()),
        ]
        cabecalhos += list(extras)
        await send(
            {"type": "http.response.start", "status": status, "headers": cabecalhos}
        )
        await send({"type": "http.response.body", "body": corpo})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("path", "").rstrip("/") != self._caminho:
            await self.app(scope, receive, send)
            return
        recusa = self.limitador.tentar(
            _origem(scope, self.config.confiar_proxy)
        )
        if recusa is not None:
            status, espera, motivo = recusa
            await self._responder_json(
                send,
                status,
                {"erro": motivo},
                extras=[(b"retry-after", str(int(espera) + 1).encode())],
            )
            return
        try:
            await self._atender(scope, receive, send)
        finally:
            self.limitador.terminou()

    async def _atender(self, scope, receive, send):
        corpo = b""
        while True:
            mensagem = await receive()
            if mensagem["type"] == "http.disconnect":
                return
            corpo += mensagem.get("body", b"")
            if len(corpo) > self._max_corpo:
                await self._responder_json(
                    send, 413, {"erro": "corpo da requisição grande demais"}
                )
                return
            if not mensagem.get("more_body"):
                break
        mensagens = _mensagens(corpo) if corpo else None
        if mensagens:
            recusa = _recusa_somente_leitura(mensagens)
            if recusa is not None:
                await self._responder_json(send, 200, recusa)
                return
        entregue = False

        async def receive_de_novo():
            nonlocal entregue
            if not entregue:
                entregue = True
                return {"type": "http.request", "body": corpo, "more_body": False}
            return {"type": "http.disconnect"}

        if not mensagens or not {
            mensagem.get("method") for mensagem in mensagens
        } & {"tools/list", "prompts/list", "initialize"}:
            await self.app(scope, receive_de_novo, send)
            return
        # Resposta que precisa de filtro: junta o corpo (JSON, sem
        # streaming neste transporte) e devolve filtrado.
        inicio: dict | None = None
        partes: list[bytes] = []

        async def send_juntando(mensagem):
            nonlocal inicio
            if mensagem["type"] == "http.response.start":
                inicio = mensagem
            elif mensagem["type"] == "http.response.body":
                partes.append(mensagem.get("body", b""))
                if not mensagem.get("more_body"):
                    filtrado = _filtrar_resposta(mensagens, b"".join(partes))
                    cabecalhos = [
                        (nome, valor)
                        for nome, valor in (inicio or {}).get("headers", [])
                        if nome.lower() != b"content-length"
                    ]
                    cabecalhos.append(
                        (b"content-length", str(len(filtrado)).encode())
                    )
                    cabecalhos.append(
                        (b"x-preco-na-bomba-demonstracao", b"somente-leitura")
                    )
                    await send(
                        {
                            "type": "http.response.start",
                            "status": (inicio or {}).get("status", 200),
                            "headers": cabecalhos,
                        }
                    )
                    await send(
                        {"type": "http.response.body", "body": filtrado}
                    )

        await self.app(scope, receive_de_novo, send_juntando)
