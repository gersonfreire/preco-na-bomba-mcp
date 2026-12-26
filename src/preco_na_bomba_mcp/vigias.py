"""Vigia local de preço: limites guardados num arquivo da própria pessoa.

O servidor é local e não envia notificação por conta própria. As vigias
ficam num arquivo JSON fora da base de preços (padrão `dados/vigias.json`,
configurável por `PRECO_NA_BOMBA_VIGIAS`): apagar o arquivo apaga tudo, e
nenhum dado de vigia entra na base nem sai da máquina. A conferência é
explícita, por ferramenta — ou no comando de atualização, com a opção
`--conferir-vigias` — e o aviso de cruzamento aparece uma única vez, na
transição; enquanto o preço seguir do mesmo lado do limite, a conferência
diz que continua cruzado, sem repetir o aviso.
"""

from __future__ import annotations

import json
import math
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import consultas
from .config import ENV_VIGIAS
from .fonte import montar_fonte
from .ingestao import UFS
from .municipios import normalizar_nome

DESTINO_PADRAO_VIGIAS = Path("dados/vigias.json")

METRICAS = ("mediana", "media", "minimo")
DIRECOES = ("abaixo", "acima")

OBSERVACAO = (
    "Vigia local: os limites ficam num arquivo desta máquina, fora da base "
    "de preços, e nada sai daqui. Não há notificação em segundo plano nem "
    "conta: a conferência acontece quando a pessoa pergunta "
    "(conferir_vigias) ou, se ligar a opção, ao atualizar a base "
    "(preco-na-bomba-atualizar --conferir-vigias). Apagar o arquivo de "
    "vigias apaga todas."
)

METODO = (
    "Preço de referência é a métrica escolhida na vigia (mediana, média ou "
    "mínimo) sobre os preços coletados na semana de referência, um preço "
    "por revenda, sem peso por volume vendido. Cruzou quando o preço de "
    "referência fica no limite ou além dele, na direção escolhida."
)


class _ErroVigia(Exception):
    def __init__(self, mensagem: str, **extras: Any) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.extras = extras


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _resolver_caminho_vigias(caminho_vigias: Path | None) -> Path:
    if caminho_vigias is not None:
        return Path(caminho_vigias)
    do_ambiente = os.environ.get(ENV_VIGIAS, "").strip()
    return Path(do_ambiente) if do_ambiente else DESTINO_PADRAO_VIGIAS


def _erro_corrompido(caminho: Path, detalhe: str) -> _ErroVigia:
    return _ErroVigia(
        f"O arquivo de vigias em {caminho} está corrompido ou num formato "
        f"inesperado ({detalhe}). Nada foi alterado: corrija o arquivo ou "
        "apague-o para começar do zero (apagar o arquivo apaga todas as "
        "vigias).",
        arquivo_vigias=str(caminho),
    )


def _validar_vigia_guardada(item: Any, caminho: Path) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise _erro_corrompido(caminho, "vigia que não é um objeto")
    obrigatorios = (
        "id", "produto", "recorte", "limite_preco", "direcao", "metrica",
        "criada_em",
    )
    faltando = [campo for campo in obrigatorios if campo not in item]
    if faltando:
        raise _erro_corrompido(
            caminho, f"vigia sem os campos {', '.join(faltando)}"
        )
    if item["direcao"] not in DIRECOES or item["metrica"] not in METRICAS:
        raise _erro_corrompido(caminho, "direção ou métrica desconhecida")
    if not isinstance(item["recorte"], dict) or "tipo" not in item["recorte"]:
        raise _erro_corrompido(caminho, "recorte sem tipo")
    try:
        limite = float(item["limite_preco"])
    except (TypeError, ValueError):
        raise _erro_corrompido(caminho, "limite de preço que não é número")
    if not math.isfinite(limite) or limite <= 0:
        raise _erro_corrompido(caminho, "limite de preço fora da faixa")
    return item


def _ler_vigias(caminho: Path) -> list[dict[str, Any]]:
    """Vigias guardadas; arquivo ausente é lista vazia, corrompido é erro."""
    if not caminho.is_file():
        return []
    try:
        conteudo = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _erro_corrompido(caminho, str(exc)) from exc
    if not isinstance(conteudo, dict) or not isinstance(
        conteudo.get("vigias"), list
    ):
        raise _erro_corrompido(caminho, "esperado um objeto com a lista 'vigias'")
    return [_validar_vigia_guardada(item, caminho) for item in conteudo["vigias"]]


def _gravar_vigias(caminho: Path, vigias: list[dict[str, Any]]) -> None:
    """Grava por troca atômica: falha no meio mantém o arquivo anterior."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(caminho.name + ".tmp")
    temporario.write_text(
        json.dumps({"versao": 1, "vigias": vigias}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )
    os.replace(temporario, caminho)


def _resposta_erro(erro: _ErroVigia) -> dict[str, Any]:
    return {
        "erro": erro.mensagem,
        **erro.extras,
        "observacao": OBSERVACAO,
        "fonte": montar_fonte(metodo=METODO),
    }


def _vigia_dict(vigia: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": vigia["id"],
        "produto": consultas._produto_dict(vigia["produto"]),
        "recorte": vigia["recorte"],
        "limite_preco": vigia["limite_preco"],
        "direcao": vigia["direcao"],
        "metrica": vigia["metrica"],
        "criada_em": vigia["criada_em"],
        "ultima_conferencia": vigia.get("ultima_conferencia"),
    }


def _validar_direcao(direcao: str) -> str:
    chave = normalizar_nome(direcao or "").lower().replace(" ", "_")
    aliases = {
        "abaixo": "abaixo",
        "abaixo_de": "abaixo",
        "menor": "abaixo",
        "menor_que": "abaixo",
        "acima": "acima",
        "acima_de": "acima",
        "maior": "acima",
        "maior_que": "acima",
    }
    if chave not in aliases:
        raise _ErroVigia(
            f"Direção desconhecida: {direcao!r}. Use 'abaixo' (avisar "
            "quando o preço cair até o limite ou abaixo dele) ou 'acima' "
            "(avisar quando subir até o limite ou acima dele)."
        )
    return aliases[chave]


def _validar_metrica(metrica: str) -> str:
    chave = normalizar_nome(metrica or "").lower().replace(" ", "_")
    if chave not in METRICAS:
        raise _ErroVigia(
            f"Métrica desconhecida: {metrica!r}. Use 'mediana' (padrão), "
            "'media' ou 'minimo' — é o preço de referência comparado ao "
            "limite."
        )
    return chave


def _validar_limite_preco(limite_preco: float) -> float:
    try:
        limite = float(limite_preco)
    except (TypeError, ValueError):
        raise _ErroVigia(
            f"Limite de preço inválido: {limite_preco!r}. Informe um "
            "número positivo, como 6.20."
        )
    if not math.isfinite(limite) or limite <= 0:
        raise _ErroVigia(
            f"Limite de preço fora da faixa: {limite_preco!r}. Informe um "
            "número positivo, como 6.20."
        )
    return round(limite, 3)


def _recorte_vigia(
    cidade: str | None, uf: str | None
) -> dict[str, Any]:
    """Cidade (com UF de desambiguação) ou UF inteira; um dos dois."""
    if cidade:
        municipio = consultas._resolver_cidade(cidade, uf)
        return {
            "tipo": "municipio",
            "municipio": municipio.nome,
            "uf": municipio.uf,
            "codigo_ibge": municipio.codigo_ibge,
        }
    uf_norm = (uf or "").strip().upper() or None
    if uf_norm:
        if uf_norm not in UFS:
            raise _ErroVigia(
                f"UF inválida: {uf!r}. Use a sigla de um estado, como 'ES'."
            )
        return {"tipo": "uf", "uf": uf_norm}
    raise _ErroVigia(
        "Informe a cidade (nome com UF, como 'Vitória, ES', ou o código "
        "IBGE) ou a UF inteira da vigia."
    )


# ---------------------------------------------------------------- ferramentas


def criar_vigia(
    produto: str,
    limite_preco: float,
    direcao: str = "abaixo",
    cidade: str | None = None,
    uf: str | None = None,
    metrica: str = "mediana",
    caminho_vigias: Path | None = None,
) -> dict[str, Any]:
    caminho = _resolver_caminho_vigias(caminho_vigias)
    try:
        codigo = consultas._resolver_produto(produto)
        recorte = _recorte_vigia(cidade, uf)
        limite = _validar_limite_preco(limite_preco)
        direcao_ok = _validar_direcao(direcao)
        metrica_ok = _validar_metrica(metrica)
        vigias = _ler_vigias(caminho)
    except consultas._ErroConsulta as erro:
        return _resposta_erro(_ErroVigia(erro.mensagem, **erro.extras))
    except _ErroVigia as erro:
        return _resposta_erro(erro)
    existentes = {vigia["id"] for vigia in vigias}
    identificador = uuid.uuid4().hex[:12]
    while identificador in existentes:
        identificador = uuid.uuid4().hex[:12]
    vigia = {
        "id": identificador,
        "produto": codigo,
        "recorte": recorte,
        "limite_preco": limite,
        "direcao": direcao_ok,
        "metrica": metrica_ok,
        "criada_em": _agora(),
        "ultima_conferencia": None,
    }
    vigias.append(vigia)
    try:
        _gravar_vigias(caminho, vigias)
    except OSError as exc:
        return _resposta_erro(
            _ErroVigia(
                f"Não foi possível gravar o arquivo de vigias em "
                f"{caminho} ({exc}).",
                arquivo_vigias=str(caminho),
            )
        )
    return {
        "vigia_criada": _vigia_dict(vigia),
        "total_vigias": len(vigias),
        "arquivo_vigias": str(caminho),
        "observacao": OBSERVACAO,
        "fonte": montar_fonte(metodo=METODO),
    }


def listar_vigias(caminho_vigias: Path | None = None) -> dict[str, Any]:
    caminho = _resolver_caminho_vigias(caminho_vigias)
    try:
        vigias = _ler_vigias(caminho)
    except _ErroVigia as erro:
        return _resposta_erro(erro)
    return {
        "vigias": [_vigia_dict(vigia) for vigia in vigias],
        "total_vigias": len(vigias),
        "arquivo_vigias": str(caminho),
        "observacao": OBSERVACAO,
        "fonte": montar_fonte(metodo=METODO),
    }


def apagar_vigia(
    vigia_id: str, caminho_vigias: Path | None = None
) -> dict[str, Any]:
    caminho = _resolver_caminho_vigias(caminho_vigias)
    try:
        vigias = _ler_vigias(caminho)
    except _ErroVigia as erro:
        return _resposta_erro(erro)
    restantes = [v for v in vigias if v["id"] != (vigia_id or "").strip()]
    if len(restantes) == len(vigias):
        return _resposta_erro(
            _ErroVigia(
                f"Vigia não encontrada: {vigia_id!r}. Use listar_vigias "
                "para ver os ids guardados.",
                arquivo_vigias=str(caminho),
            )
        )
    apagada = next(v for v in vigias if v["id"] == (vigia_id or "").strip())
    try:
        _gravar_vigias(caminho, restantes)
    except OSError as exc:
        return _resposta_erro(
            _ErroVigia(
                f"Não foi possível gravar o arquivo de vigias em "
                f"{caminho} ({exc}).",
                arquivo_vigias=str(caminho),
            )
        )
    return {
        "vigia_apagada": _vigia_dict(apagada),
        "total_vigias": len(restantes),
        "arquivo_vigias": str(caminho),
        "observacao": OBSERVACAO,
        "fonte": montar_fonte(metodo=METODO),
    }


def _linhas_recorte_semana(
    base: consultas._Base, vigia: dict[str, Any], semana: str
) -> list[dict[str, Any]]:
    """Preços do recorte na semana, um por revenda; vazio é sem amostra."""
    recorte = vigia["recorte"]
    condicoes = ["produto = ?", "semana = ?"]
    parametros: list[Any] = [vigia["produto"], semana]
    if recorte["tipo"] == "municipio":
        condicoes.append("codigo_ibge = ?")
        parametros.append(recorte["codigo_ibge"])
    else:
        condicoes.append("uf = ?")
        parametros.append(recorte["uf"])
    registros = [
        dict(linha)
        for linha in base.conexao.execute(
            f"SELECT * FROM precos WHERE {' AND '.join(condicoes)} "
            "ORDER BY data_coleta",
            parametros,
        )
    ]
    por_revenda: dict[str, dict[str, Any]] = {}
    for registro in registros:  # coleta mais recente da semana vence
        por_revenda[registro["cnpj"]] = registro
    return list(por_revenda.values())


def conferir_vigias(
    semana: str | None = None,
    marcar_como_visto: bool = True,
    caminho_base: Path | None = None,
    caminho_vigias: Path | None = None,
) -> dict[str, Any]:
    caminho = _resolver_caminho_vigias(caminho_vigias)
    try:
        vigias = _ler_vigias(caminho)
    except _ErroVigia as erro:
        return _resposta_erro(erro)
    if not vigias:
        return {
            "semana_referencia": None,
            "conferencias": [],
            "avisos_novos": 0,
            "vigias_sem_amostra": [],
            "marcado_como_visto": False,
            "total_vigias": 0,
            "arquivo_vigias": str(caminho),
            "alertas": [
                "Nenhuma vigia guardada: crie uma com criar_vigia para "
                "conferir cruzamentos."
            ],
            "observacao": OBSERVACAO,
            "fonte": montar_fonte(metodo=METODO),
        }

    def conferir(base: consultas._Base) -> dict[str, Any]:
        pedida = consultas._resolver_semana(base, semana)
        vigente = pedida or base.semanas()[-1]
        conferencias: list[dict[str, Any]] = []
        sem_amostra: list[dict[str, Any]] = []
        alertas: list[str] = []
        datas_coleta: list[str] = []
        alterou = False
        for vigia in vigias:
            linhas = _linhas_recorte_semana(base, vigia, vigente)
            anterior = vigia.get("ultima_conferencia")
            base_dict = _vigia_dict(vigia)
            if not linhas:
                rotulo = consultas.PRODUTOS[vigia["produto"]][2]
                recorte = vigia["recorte"]
                onde = (
                    f"{recorte['municipio']}/{recorte['uf']}"
                    if recorte["tipo"] == "municipio"
                    else recorte["uf"]
                )
                motivo = (
                    f"Sem amostra de {rotulo} em {onde} na semana de "
                    f"{vigente}: a vigia não cruzou nem deixou de cruzar — "
                    "não há preço coletado para comparar, e nada é "
                    "estimado."
                )
                sem_amostra.append(
                    {"vigia_id": vigia["id"], "motivo": motivo}
                )
                alertas.append(motivo)
                conferencias.append(
                    {
                        **base_dict,
                        "semana_referencia": vigente,
                        "estado": "sem_amostra",
                        "cruzou": None,
                        "aviso_novo": False,
                        "preco_referencia": None,
                        "amostra_postos": 0,
                        "motivo": motivo,
                    }
                )
                continue
            estatisticas = consultas._estatisticas(linhas)
            preco = estatisticas[vigia["metrica"]]
            if vigia["direcao"] == "abaixo":
                cruzou = preco <= vigia["limite_preco"]
            else:
                cruzou = preco >= vigia["limite_preco"]
            cruzou_antes = bool(anterior and anterior.get("cruzou"))
            aviso_novo = cruzou and not cruzou_antes
            if aviso_novo:
                estado = "cruzou"
            elif cruzou:
                estado = "continua_cruzado"
            elif cruzou_antes:
                estado = "voltou_para_dentro"
            else:
                estado = "nao_cruzou"
            datas_coleta.extend(linha["data_coleta"] for linha in linhas)
            alertas.extend(
                f"Vigia {vigia['id']}: {alerta}"
                for alerta in consultas._alertas_amostra(len(linhas))
            )
            conferencia = {
                **base_dict,
                "semana_referencia": vigente,
                "estado": estado,
                "cruzou": cruzou,
                "aviso_novo": aviso_novo,
                "preco_referencia": preco,
                "media": estatisticas["media"],
                "mediana": estatisticas["mediana"],
                "minimo": estatisticas["minimo"],
                "maximo": estatisticas["maximo"],
                "amostra_postos": len(linhas),
                "conferencia_anterior": anterior,
            }
            conferencias.append(conferencia)
            # Marca como visto só avançando: conferir semana antiga não
            # regride o estado guardado nem consome aviso futuro.
            if marcar_como_visto and (
                not anterior
                or vigente >= str(anterior.get("semana_referencia") or "")
            ):
                vigia["ultima_conferencia"] = {
                    "semana_referencia": vigente,
                    "preco_referencia": preco,
                    "amostra_postos": len(linhas),
                    "cruzou": cruzou,
                    "conferida_em": _agora(),
                }
                conferencia["ultima_conferencia"] = vigia[
                    "ultima_conferencia"
                ]
                alterou = True
        if alterou:
            try:
                _gravar_vigias(caminho, vigias)
            except OSError as exc:
                raise _ErroVigia(
                    f"A conferência foi feita, mas não foi possível "
                    f"registrar a última conferência em {caminho} "
                    f"({exc}); o aviso pode se repetir na próxima "
                    "consulta.",
                    arquivo_vigias=str(caminho),
                ) from exc
        return {
            "semana_referencia": vigente,
            "conferencias": conferencias,
            "avisos_novos": sum(
                1 for item in conferencias if item["aviso_novo"]
            ),
            "vigias_sem_amostra": sem_amostra,
            "marcado_como_visto": bool(marcar_como_visto and alterou),
            "total_vigias": len(vigias),
            "arquivo_vigias": str(caminho),
            "alertas": alertas,
            "observacao": OBSERVACAO,
            "fonte": montar_fonte(
                semana_referencia=vigente,
                datas_coleta=datas_coleta,
                metodo=METODO,
            ),
        }

    try:
        return consultas._com_base(caminho_base, conferir)
    except _ErroVigia as erro:
        return _resposta_erro(erro)
