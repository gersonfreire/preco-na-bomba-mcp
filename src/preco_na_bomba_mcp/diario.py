"""Diário local de abastecimento do carro da pessoa.

Os abastecimentos ficam num arquivo JSON desta máquina, fora da base de
preços (padrão ``dados/diario-abastecimentos.json``, configurável por
``PRECO_NA_BOMBA_DIARIO``): apagar o arquivo apaga o diário inteiro, e
nenhum registro entra na base nem sai da máquina por este servidor. Sem
conta, sem sincronização, sem GPS e sem leitura automática de nota.

Consumo só sai de pares válidos de tanque cheio com odômetro: entre dois
registros de tanque cheio do mesmo combustível, o denominador é a soma
dos litros colocados depois do primeiro até o segundo (inclusive), e o
numerador é a distância entre os odômetros. Par com combustível
misturado, odômetro que não avança ou consumo fora da faixa plausível é
descartado e declarado, nunca corrigido em silêncio. A paridade etanol ×
gasolina usa o rendimento medido da pessoa quando há pares dos dois
lados; sem medição suficiente, usa a regra de referência dos 70%,
rotulada como referência. Os preços de comparação são as medianas da
ANP na cidade e na semana, com amostra e fonte declaradas; cidade fora
da amostra não recebe preço estimado. Nenhuma resposta indica posto nem
combustível: os cenários aparecem lado a lado, com fórmula e limites.
"""

from __future__ import annotations

import json
import math
import os
import re
import uuid
from calendar import monthrange
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from . import consultas
from .config import ENV_DIARIO
from .fonte import montar_fonte

DESTINO_PADRAO_DIARIO = Path("dados/diario-abastecimentos.json")

# Combustível de veículo. O botijão de GLP fica fora do diário do carro:
# ele já tem botijao_glp e entra na cesta mensal da casa.
COMBUSTIVEIS = (
    "gasolina_c",
    "gasolina_aditivada",
    "etanol",
    "diesel_s10",
    "diesel_s500",
    "gnv",
)
GASOLINAS = ("gasolina_c", "gasolina_aditivada")

# Faixa plausível de consumo para aceitar um par como válido. Fora dela,
# o provável é erro de digitação de odômetro ou de litros: o par é
# descartado e declarado, em vez de virar consumo do carro.
CONSUMO_MINIMO = 1.0
CONSUMO_MAXIMO = 60.0

REGRA_REFERENCIA = 0.70

OBSERVACAO = (
    "Diário local: os abastecimentos ficam num arquivo desta máquina, "
    "fora da base de preços, e nada sai daqui por este servidor. Sem "
    "conta, sincronização, GPS ou leitura automática de nota fiscal. "
    "Apagar o arquivo do diário apaga todos os registros. O cartão "
    "mensal traz o gasto do mês registrado: confira o texto antes de "
    "compartilhar, porque compartilhar é uma ação de quem usa."
)

METODO = (
    "Consumo medido só com pares válidos de tanque cheio com odômetro "
    "do mesmo combustível: consumo = (odômetro final − odômetro "
    "inicial) ÷ litros colocados depois do primeiro tanque cheio até o "
    "segundo, inclusive; o denominador (litros, quilômetros e número de "
    "pares) vem declarado. Par com combustível misturado, odômetro que "
    "não avança ou consumo fora de 1 a 60 km por unidade é descartado e "
    "declarado. Custo por km registrado = valor dos abastecimentos do "
    "denominador ÷ quilômetros do par. Paridade etanol × gasolina com o "
    "rendimento medido da pessoa; sem pares suficientes, regra de "
    "referência dos 70% rotulada. Preços de comparação: medianas da ANP "
    "na cidade e na semana, um preço por revenda, sem peso por volume; "
    "custo por km calculado = mediana ANP ÷ consumo. Coleta semanal da "
    "ANP, não tempo real; cidade fora da amostra não recebe preço "
    "estimado."
)


class _ErroDiario(Exception):
    def __init__(self, mensagem: str, **extras: Any) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.extras = extras


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _resolver_caminho_diario(caminho_diario: Path | None) -> Path:
    if caminho_diario is not None:
        return Path(caminho_diario)
    do_ambiente = os.environ.get(ENV_DIARIO, "").strip()
    return Path(do_ambiente) if do_ambiente else DESTINO_PADRAO_DIARIO


def _erro_corrompido(caminho: Path, detalhe: str) -> _ErroDiario:
    return _ErroDiario(
        f"O arquivo do diário em {caminho} está corrompido ou num "
        f"formato inesperado ({detalhe}). Nada foi alterado: corrija o "
        "arquivo ou apague-o para começar do zero (apagar o arquivo "
        "apaga todos os abastecimentos registrados).",
        arquivo_diario=str(caminho),
    )


def _numero(valor: Any) -> float | None:
    if isinstance(valor, bool):
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return numero if math.isfinite(numero) else None


def _validar_registro_guardado(item: Any, caminho: Path) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise _erro_corrompido(caminho, "abastecimento que não é um objeto")
    obrigatorios = (
        "id", "data", "combustivel", "litros", "valor_total_rs",
        "odometro_km", "tanque_cheio", "criado_em", "ordem",
    )
    faltando = [campo for campo in obrigatorios if campo not in item]
    if faltando:
        raise _erro_corrompido(
            caminho, f"abastecimento sem os campos {', '.join(faltando)}"
        )
    if item["combustivel"] not in COMBUSTIVEIS:
        raise _erro_corrompido(caminho, "combustível desconhecido")
    try:
        date.fromisoformat(str(item["data"]))
    except ValueError:
        raise _erro_corrompido(caminho, "data que não é uma data válida")
    litros = _numero(item["litros"])
    valor = _numero(item["valor_total_rs"])
    if litros is None or litros <= 0 or valor is None or valor <= 0:
        raise _erro_corrompido(caminho, "litros ou valor fora da faixa")
    if item["odometro_km"] is not None:
        odometro = _numero(item["odometro_km"])
        if odometro is None or odometro < 0:
            raise _erro_corrompido(caminho, "odômetro fora da faixa")
    if not isinstance(item["tanque_cheio"], bool):
        raise _erro_corrompido(caminho, "tanque_cheio que não é sim/não")
    if not isinstance(item["ordem"], int) or isinstance(item["ordem"], bool):
        raise _erro_corrompido(caminho, "ordem de registro inválida")
    return item


def _ler_registros(caminho: Path) -> list[dict[str, Any]]:
    """Registros guardados; arquivo ausente é diário vazio."""
    if not caminho.is_file():
        return []
    try:
        conteudo = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _erro_corrompido(caminho, str(exc)) from exc
    if not isinstance(conteudo, dict) or not isinstance(
        conteudo.get("abastecimentos"), list
    ):
        raise _erro_corrompido(
            caminho, "esperado um objeto com a lista 'abastecimentos'"
        )
    registros = [
        _validar_registro_guardado(item, caminho)
        for item in conteudo["abastecimentos"]
    ]
    return sorted(registros, key=lambda r: (r["data"], r["ordem"]))


def _gravar_registros(caminho: Path, registros: list[dict[str, Any]]) -> None:
    """Grava por troca atômica: falha no meio mantém o arquivo anterior."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(caminho.name + ".tmp")
    temporario.write_text(
        json.dumps(
            {"versao": 1, "abastecimentos": registros},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    os.replace(temporario, caminho)


def _resposta_erro(erro: _ErroDiario) -> dict[str, Any]:
    return {
        "erro": erro.mensagem,
        **erro.extras,
        "observacao": OBSERVACAO,
        "fonte": montar_fonte(metodo=METODO),
    }


def _unidade_quantidade(combustivel: str) -> str:
    return "m³" if combustivel == "gnv" else "litro"


def _registro_dict(registro: dict[str, Any]) -> dict[str, Any]:
    combustivel = registro["combustivel"]
    litros = float(registro["litros"])
    valor = float(registro["valor_total_rs"])
    return {
        "id": registro["id"],
        "data": registro["data"],
        "combustivel": consultas._produto_dict(combustivel),
        "litros": litros,
        "quantidade": litros,
        "unidade_quantidade": _unidade_quantidade(combustivel),
        "valor_total_rs": round(valor, 2),
        "preco_unitario_rs": round(valor / litros, 3),
        "odometro_km": registro["odometro_km"],
        "tanque_cheio": registro["tanque_cheio"],
        "criado_em": registro["criado_em"],
    }


# ---------------------------------------------------------------- validação


def _validar_data(data: str) -> str:
    texto = str(data or "").strip()
    dia: date | None = None
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            dia = datetime.strptime(texto, formato).date()
            break
        except ValueError:
            continue
    if dia is None:
        raise _ErroDiario(
            f"Data inválida: {data!r}. Use '2026-12-20' ou '20/12/2026'."
        )
    if dia > date.today():
        raise _ErroDiario(
            f"Data no futuro: {dia.isoformat()}. O diário registra "
            "abastecimento já feito; confira a data."
        )
    if dia.year < 1990:
        raise _ErroDiario(
            f"Data fora da faixa: {dia.isoformat()}. Confira o ano."
        )
    return dia.isoformat()


def _validar_combustivel(combustivel: str) -> str:
    try:
        codigo = consultas._resolver_produto(combustivel)
    except consultas._ErroConsulta as erro:
        raise _ErroDiario(erro.mensagem, **erro.extras) from erro
    if codigo not in COMBUSTIVEIS:
        raise _ErroDiario(
            "O diário é do carro: o botijão de GLP P13 fica fora dele "
            "(preço em botijao_glp e gasto da casa em cesta_mensal). "
            "Combustíveis do diário: gasolina, gasolina aditivada, "
            "etanol, diesel S10, diesel S500 e GNV."
        )
    return codigo


def _validar_positivo(
    nome: str, valor: Any, maximo: float, exemplo: str
) -> float:
    numero = _numero(valor)
    if numero is None or numero <= 0 or numero > maximo:
        raise _ErroDiario(
            f"{nome} inválido: {valor!r}. Informe um número positivo "
            f"de até {maximo:g}, como {exemplo}."
        )
    return numero


def _validar_odometro(odometro_km: float | None) -> float | None:
    if odometro_km is None:
        return None
    numero = _numero(odometro_km)
    if numero is None or numero < 0 or numero > 2_000_000:
        raise _ErroDiario(
            f"Odômetro inválido: {odometro_km!r}. Informe os "
            "quilômetros do painel, como 84500, ou deixe sem odômetro "
            "(sem odômetro não há consumo medido, só gasto)."
        )
    return round(numero, 1)


def _validar_mes(mes: str | None, registros: list[dict[str, Any]]) -> str:
    """Mês do gasto: o pedido, ou o do registro mais recente."""
    if mes is None or not str(mes).strip():
        if registros:
            return str(registros[-1]["data"])[:7]
        return date.today().strftime("%Y-%m")
    texto = str(mes).strip()
    casamento = re.fullmatch(r"(\d{4})[-/](\d{1,2})", texto)
    if casamento:
        ano, numero = int(casamento.group(1)), int(casamento.group(2))
    else:
        casamento = re.fullmatch(r"(\d{1,2})/(\d{4})", texto)
        if not casamento:
            raise _ErroDiario(
                f"Mês inválido: {mes!r}. Use '2026-12' ou '12/2026'."
            )
        numero, ano = int(casamento.group(1)), int(casamento.group(2))
    if not 1 <= numero <= 12 or not 1990 <= ano <= 2100:
        raise _ErroDiario(f"Mês fora da faixa: {mes!r}. Use '2026-12'.")
    return f"{ano:04d}-{numero:02d}"


# ---------------------------------------------------------------- contas


def _intervalos(
    registros: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Pares de tanque cheio com odômetro: válidos e descartados."""
    validos: list[dict[str, Any]] = []
    descartados: list[dict[str, Any]] = []
    ancoras = [
        indice
        for indice, registro in enumerate(registros)
        if registro["tanque_cheio"] and registro["odometro_km"] is not None
    ]
    for inicio, fim in zip(ancoras, ancoras[1:]):
        primeiro, ultimo = registros[inicio], registros[fim]
        trecho = registros[inicio : fim + 1]
        colocados = registros[inicio + 1 : fim + 1]
        km = float(ultimo["odometro_km"]) - float(primeiro["odometro_km"])
        litros = sum(float(r["litros"]) for r in colocados)
        valor = sum(float(r["valor_total_rs"]) for r in colocados)
        combustiveis = sorted({r["combustivel"] for r in trecho})
        comum = {
            "data_inicial": primeiro["data"],
            "data_final": ultimo["data"],
            "odometro_inicial_km": primeiro["odometro_km"],
            "odometro_final_km": ultimo["odometro_km"],
            "km": round(km, 1),
            "litros_denominador": round(litros, 3),
            "abastecimentos_no_denominador": len(colocados),
        }
        if km <= 0:
            descartados.append(
                {
                    **comum,
                    "motivo": (
                        "Odômetro final não é maior que o inicial; par "
                        "descartado sem corrigir o registro."
                    ),
                }
            )
            continue
        if len(combustiveis) > 1:
            rotulos = ", ".join(
                consultas.PRODUTOS[codigo][2] for codigo in combustiveis
            )
            descartados.append(
                {
                    **comum,
                    "combustiveis_no_trecho": combustiveis,
                    "motivo": (
                        f"Combustível misturado no trecho ({rotulos}); "
                        "o consumo não é atribuído a um combustível só."
                    ),
                }
            )
            continue
        consumo = km / litros
        if not CONSUMO_MINIMO <= consumo <= CONSUMO_MAXIMO:
            descartados.append(
                {
                    **comum,
                    "combustivel": consultas._produto_dict(combustiveis[0]),
                    "consumo_calculado_km_por_unidade": round(consumo, 2),
                    "motivo": (
                        "Consumo calculado fora da faixa plausível de "
                        f"{CONSUMO_MINIMO:g} a {CONSUMO_MAXIMO:g} km por "
                        "unidade; provável erro de odômetro ou de "
                        "litros, par descartado e declarado."
                    ),
                }
            )
            continue
        validos.append(
            {
                **comum,
                "combustivel": consultas._produto_dict(combustiveis[0]),
                "unidade_quantidade": _unidade_quantidade(combustiveis[0]),
                "valor_denominador_rs": round(valor, 2),
                "consumo_km_por_unidade": round(consumo, 2),
                "custo_por_km_rs": round(valor / km, 4),
            }
        )
    return validos, descartados


def _consumo_por_combustivel(
    validos: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    por_codigo: dict[str, list[dict[str, Any]]] = {}
    for intervalo in validos:
        por_codigo.setdefault(
            intervalo["combustivel"]["codigo"], []
        ).append(intervalo)
    resultado = []
    for codigo in COMBUSTIVEIS:
        intervalos = por_codigo.get(codigo)
        if not intervalos:
            continue
        km = sum(item["km"] for item in intervalos)
        litros = sum(item["litros_denominador"] for item in intervalos)
        valor = sum(item["valor_denominador_rs"] for item in intervalos)
        resultado.append(
            {
                "combustivel": consultas._produto_dict(codigo),
                "pares_validos": len(intervalos),
                "km_total": round(km, 1),
                "litros_denominador": round(litros, 3),
                "unidade_quantidade": _unidade_quantidade(codigo),
                "consumo_km_por_unidade": round(km / litros, 2),
                "custo_por_km_rs": round(valor / km, 4),
                "periodo": {
                    "primeiro_par": intervalos[0]["data_inicial"],
                    "ultimo_par": intervalos[-1]["data_final"],
                },
            }
        )
    return resultado


def _agregado(
    validos: list[dict[str, Any]], codigos: tuple[str, ...]
) -> dict[str, Any] | None:
    intervalos = [
        item for item in validos if item["combustivel"]["codigo"] in codigos
    ]
    if not intervalos:
        return None
    km = sum(item["km"] for item in intervalos)
    litros = sum(item["litros_denominador"] for item in intervalos)
    return {
        "pares_validos": len(intervalos),
        "km_total": round(km, 1),
        "litros_denominador": round(litros, 3),
        "consumo_km_l": round(km / litros, 2),
    }


def _paridade(validos: list[dict[str, Any]]) -> dict[str, Any]:
    """Rendimento etanol × gasolina: medido, ou referência rotulada."""
    gasolina = _agregado(validos, GASOLINAS)
    etanol = _agregado(validos, ("etanol",))
    base: dict[str, Any] = {
        "gasolina_medida": gasolina,
        "etanol_medido": etanol,
        "formula": (
            "paridade de equilíbrio = consumo do etanol (km/l) ÷ "
            "consumo da gasolina (km/l); custo por km = preço do litro "
            "÷ consumo (km/l)"
        ),
    }
    if gasolina and etanol:
        razao = etanol["consumo_km_l"] / gasolina["consumo_km_l"]
        return {
            **base,
            "origem": "medido_no_diario",
            "consumo_gasolina_km_l": gasolina["consumo_km_l"],
            "consumo_etanol_km_l": etanol["consumo_km_l"],
            "razao_etanol_gasolina": round(razao, 4),
            "declaracao": (
                "Rendimento medido no diário, com pares válidos de "
                "tanque cheio dos dois combustíveis (gasolina comum e "
                "aditivada somadas como gasolina)."
            ),
        }
    if gasolina or etanol:
        if gasolina:
            consumo_gasolina = gasolina["consumo_km_l"]
            consumo_etanol = round(consumo_gasolina * REGRA_REFERENCIA, 2)
            medido = "gasolina"
        else:
            consumo_etanol = etanol["consumo_km_l"]  # type: ignore[union-attr]
            consumo_gasolina = round(consumo_etanol / REGRA_REFERENCIA, 2)
            medido = "etanol"
        return {
            **base,
            "origem": "regra_de_referencia_70_com_um_medidos",
            "consumo_gasolina_km_l": consumo_gasolina,
            "consumo_etanol_km_l": consumo_etanol,
            "razao_etanol_gasolina": REGRA_REFERENCIA,
            "declaracao": (
                f"Só há pares válidos de {medido} no diário; o outro "
                "consumo vem da regra de referência dos 70% (etanol "
                "rendendo 70% da gasolina), rotulada como referência, "
                "não como medição deste carro."
            ),
        }
    return {
        **base,
        "origem": "regra_de_referencia_70",
        "consumo_gasolina_km_l": None,
        "consumo_etanol_km_l": None,
        "razao_etanol_gasolina": REGRA_REFERENCIA,
        "declaracao": (
            "Sem pares válidos de tanque cheio com odômetro para medir "
            "o rendimento; a paridade usa a regra de referência dos "
            "70%, rotulada como referência. Registre dois abastecimentos "
            "de tanque cheio do mesmo combustível com odômetro para "
            "medir o consumo do carro."
        ),
    }


def _gasto_do_mes(
    registros: list[dict[str, Any]], mes: str
) -> dict[str, Any]:
    ano, numero = int(mes[:4]), int(mes[5:7])
    ultimo_dia = monthrange(ano, numero)[1]
    do_mes = [r for r in registros if str(r["data"])[:7] == mes]
    por_combustivel = []
    for codigo in COMBUSTIVEIS:
        itens = [r for r in do_mes if r["combustivel"] == codigo]
        if not itens:
            continue
        por_combustivel.append(
            {
                "combustivel": consultas._produto_dict(codigo),
                "abastecimentos": len(itens),
                "quantidade": round(
                    sum(float(r["litros"]) for r in itens), 3
                ),
                "unidade_quantidade": _unidade_quantidade(codigo),
                "valor_total_rs": round(
                    sum(float(r["valor_total_rs"]) for r in itens), 2
                ),
            }
        )
    return {
        "mes": mes,
        "periodo": {
            "inicio": f"{mes}-01",
            "fim": f"{mes}-{ultimo_dia:02d}",
        },
        "abastecimentos": len(do_mes),
        "valor_total_rs": round(
            sum(float(r["valor_total_rs"]) for r in do_mes), 2
        ),
        "por_combustivel": por_combustivel,
    }


def _gasto_por_mes(registros: list[dict[str, Any]]) -> list[dict[str, Any]]:
    meses = sorted({str(r["data"])[:7] for r in registros}, reverse=True)
    return [
        {
            "mes": mes,
            "abastecimentos": sum(
                1 for r in registros if str(r["data"])[:7] == mes
            ),
            "valor_total_rs": round(
                sum(
                    float(r["valor_total_rs"])
                    for r in registros
                    if str(r["data"])[:7] == mes
                ),
                2,
            ),
        }
        for mes in meses[:12]
    ]


# ---------------------------------------------------------------- cartão


def _fmt_numero(valor: float, casas: int = 1) -> str:
    texto = f"{valor:,.{casas}f}"
    return texto.replace(",", "§").replace(".", ",").replace("§", ".")


def _montar_cartao(
    *,
    municipio: str,
    uf: str,
    semana: str,
    gasto_mes: dict[str, Any],
    paridade: dict[str, Any],
    comparacao: dict[str, Any],
) -> str:
    """Cartão mensal dentro do limite, com semana, amostra e fonte.

    Para caber, saem primeiro o gasto do mês e os links; semana,
    amostra, fonte ANP e a ausência de indicação nunca saem.
    """
    dia = date.fromisoformat(semana).strftime("%d/%m/%Y")
    fmt = consultas._fmt_preco_cartao
    etanol = comparacao["etanol"]
    gasolina = comparacao["gasolina"]

    def linha_gasto() -> str:
        mes = gasto_mes["mes"]
        return (
            f"Mês {mes[5:7]}/{mes[:4]}: "
            f"{fmt(gasto_mes['valor_total_rs'])} em "
            f"{gasto_mes['abastecimentos']} abastecimento(s)."
        )

    def linha_rendimento() -> str:
        if paridade["origem"] == "medido_no_diario":
            return (
                "Consumo medido: gasolina "
                f"{_fmt_numero(paridade['consumo_gasolina_km_l'])} · "
                f"etanol {_fmt_numero(paridade['consumo_etanol_km_l'])} "
                "km/l."
            )
        if paridade["consumo_gasolina_km_l"] is not None:
            return (
                "Rendimento: um lado medido, outro pela referência "
                "de 70%."
            )
        return "Rendimento: regra de referência de 70% (sem medição)."

    def linha_precos() -> str:
        return (
            "Mediana ANP: gasolina "
            f"{fmt(gasolina['mediana'])}/litro · etanol "
            f"{fmt(etanol['mediana'])}/litro."
        )

    def linha_custo() -> str:
        custo = comparacao.get("custo_por_km_calculado") or {}
        if not custo.get("disponivel"):
            return (
                "Paridade de preço: "
                f"{_fmt_numero(100 * comparacao['paridade_preco_mediana'], 1)}"
                "%; equilíbrio de referência: "
                f"{_fmt_numero(100 * paridade['razao_etanol_gasolina'], 1)}%."
            )
        return (
            "Custo/km: gasolina "
            f"{fmt(custo['gasolina_rs'])} · etanol "
            f"{fmt(custo['etanol_rs'])}; diferença estimada de "
            f"{fmt(custo['diferenca_estimada_1000km_rs'])}/1.000 km."
        )

    amostra_texto = (
        f"Amostra ANP: gasolina {gasolina['amostra_postos']}, etanol "
        f"{etanol['amostra_postos']} revendas."
    )
    if comparacao["amostra_pequena"]:
        amostra_texto += " ⚠️ Pequena: indicativo."
    rodape = [
        amostra_texto,
        "Fonte: ANP — Levantamento de Preços de Combustíveis.",
        "Sem recomendação de posto nem de combustível.",
    ]
    formula = "Fórmula: custo/km = mediana ANP ÷ consumo."

    def montar(nome_cidade: str, *, gasto: bool, links: bool,
               com_formula: bool) -> str:
        linhas = [
            f"⛽ Diário do meu carro em {nome_cidade}/{uf} — semana de {dia}",
        ]
        if gasto:
            linhas.append(linha_gasto())
        linhas += [linha_rendimento(), linha_precos(), linha_custo()]
        if com_formula:
            linhas.append(formula)
        linhas += rodape
        if links:
            linhas.append(f"{consultas.URL_VITRINE} · {consultas.URL_PROJETO}")
        return "\n".join(linhas)

    for opcoes in (
        {"gasto": True, "links": True, "com_formula": True},
        {"gasto": False, "links": True, "com_formula": True},
        {"gasto": False, "links": False, "com_formula": True},
        {"gasto": False, "links": False, "com_formula": False},
    ):
        cartao = montar(municipio, **opcoes)
        if len(cartao) <= consultas.LIMITE_CARACTERES_CARTAO:
            return cartao
    # Cidade com nome muito longo: corta o nome, nunca semana/amostra/fonte.
    sobra = len(cartao) - consultas.LIMITE_CARACTERES_CARTAO
    corte = max(8, len(municipio) - sobra - 1)
    return montar(
        municipio[:corte].rstrip() + "…",
        gasto=False, links=False, com_formula=False,
    )


# ---------------------------------------------------------------- ferramentas


def registrar_abastecimento(
    data: str,
    combustivel: str,
    litros: float,
    valor_total_rs: float,
    odometro_km: float | None = None,
    tanque_cheio: bool = False,
    caminho_diario: Path | None = None,
) -> dict[str, Any]:
    caminho = _resolver_caminho_diario(caminho_diario)
    try:
        data_ok = _validar_data(data)
        codigo = _validar_combustivel(combustivel)
        litros_ok = _validar_positivo("Litros", litros, 1000, "38,5")
        valor_ok = _validar_positivo(
            "Valor total", valor_total_rs, 100_000, "232,40"
        )
        odometro_ok = _validar_odometro(odometro_km)
        if not isinstance(tanque_cheio, bool):
            raise _ErroDiario(
                "tanque_cheio deve ser true (encheu o tanque) ou false."
            )
        registros = _ler_registros(caminho)
    except _ErroDiario as erro:
        return _resposta_erro(erro)
    existentes = {r["id"] for r in registros}
    identificador = uuid.uuid4().hex[:12]
    while identificador in existentes:
        identificador = uuid.uuid4().hex[:12]
    registro = {
        "id": identificador,
        "data": data_ok,
        "combustivel": codigo,
        "litros": round(litros_ok, 3),
        "valor_total_rs": round(valor_ok, 2),
        "odometro_km": odometro_ok,
        "tanque_cheio": tanque_cheio,
        "criado_em": _agora(),
        "ordem": max((r["ordem"] for r in registros), default=0) + 1,
    }
    alertas = []
    if any(
        r["data"] == data_ok
        and r["combustivel"] == codigo
        and float(r["litros"]) == registro["litros"]
        and float(r["valor_total_rs"]) == registro["valor_total_rs"]
        and r["odometro_km"] == odometro_ok
        for r in registros
    ):
        alertas.append(
            "Já havia um abastecimento idêntico registrado (mesma data, "
            "combustível, litros, valor e odômetro); este entrou como "
            "registro novo. Se foi duplicidade, remova um com "
            "remover_abastecimento."
        )
    if odometro_ok is None or not tanque_cheio:
        alertas.append(
            "Sem odômetro e tanque cheio, o registro entra no gasto, "
            "mas não forma par de consumo medido."
        )
    registros.append(registro)
    try:
        _gravar_registros(caminho, registros)
    except OSError as exc:
        return _resposta_erro(
            _ErroDiario(
                f"Não foi possível gravar o arquivo do diário em "
                f"{caminho} ({exc}).",
                arquivo_diario=str(caminho),
            )
        )
    resposta: dict[str, Any] = {
        "abastecimento_registrado": _registro_dict(registro),
        "total_registros": len(registros),
        "arquivo_diario": str(caminho),
        "observacao": OBSERVACAO,
        "fonte": montar_fonte(metodo=METODO),
    }
    if alertas:
        resposta["alertas"] = alertas
    return resposta


def listar_abastecimentos(
    combustivel: str | None = None,
    mes: str | None = None,
    limite: int = 50,
    caminho_diario: Path | None = None,
) -> dict[str, Any]:
    caminho = _resolver_caminho_diario(caminho_diario)
    try:
        registros = _ler_registros(caminho)
        codigo = _validar_combustivel(combustivel) if combustivel else None
        mes_ok = _validar_mes(mes, registros) if mes else None
        limite_numero = _numero(limite)
        if (
            limite_numero is None
            or limite_numero != int(limite_numero)
            or not 1 <= limite_numero <= 200
        ):
            raise _ErroDiario(
                f"Limite inválido: {limite!r}. Use um número de 1 a 200."
            )
    except _ErroDiario as erro:
        return _resposta_erro(erro)
    filtrados = [
        r
        for r in registros
        if (codigo is None or r["combustivel"] == codigo)
        and (mes_ok is None or str(r["data"])[:7] == mes_ok)
    ]
    recentes = list(reversed(filtrados))[: int(limite_numero)]
    return {
        "abastecimentos": [_registro_dict(r) for r in recentes],
        "ordenacao": "mais recente primeiro",
        "filtros": {"combustivel": codigo, "mes": mes_ok},
        "total_registros": len(registros),
        "total_filtrados": len(filtrados),
        "retornados": len(recentes),
        "truncado": len(recentes) < len(filtrados),
        "arquivo_diario": str(caminho),
        "observacao": OBSERVACAO,
        "fonte": montar_fonte(metodo=METODO),
    }


def remover_abastecimento(
    abastecimento_id: str, caminho_diario: Path | None = None
) -> dict[str, Any]:
    caminho = _resolver_caminho_diario(caminho_diario)
    try:
        registros = _ler_registros(caminho)
    except _ErroDiario as erro:
        return _resposta_erro(erro)
    alvo = (abastecimento_id or "").strip()
    restantes = [r for r in registros if r["id"] != alvo]
    if len(restantes) == len(registros):
        return _resposta_erro(
            _ErroDiario(
                f"Abastecimento não encontrado: {abastecimento_id!r}. "
                "Use listar_abastecimentos para ver os ids guardados.",
                arquivo_diario=str(caminho),
            )
        )
    removido = next(r for r in registros if r["id"] == alvo)
    try:
        _gravar_registros(caminho, restantes)
    except OSError as exc:
        return _resposta_erro(
            _ErroDiario(
                f"Não foi possível gravar o arquivo do diário em "
                f"{caminho} ({exc}).",
                arquivo_diario=str(caminho),
            )
        )
    return {
        "abastecimento_removido": _registro_dict(removido),
        "total_registros": len(restantes),
        "arquivo_diario": str(caminho),
        "observacao": OBSERVACAO,
        "fonte": montar_fonte(metodo=METODO),
    }


def _comparacao_anp(
    *,
    cidade: str,
    uf: str | None,
    semana: str | None,
    paridade: dict[str, Any],
    caminho_base: Path | None,
) -> tuple[dict[str, Any], list[str], list[str], dict[str, Any] | None]:
    """Medianas ANP da cidade e custo/km calculado, ou indisponível.

    Devolve (bloco, falhas_parciais, alertas, fonte) — cidade fora da
    amostra ou base ausente não derruba o diário: o bloco vem
    indisponível com o motivo e nenhum preço é estimado.
    """
    try:
        municipio = consultas._resolver_cidade(cidade, uf)
    except consultas._ErroConsulta as erro:
        motivo = (
            "Comparação com a ANP indisponível: " + erro.mensagem
        )
        bloco: dict[str, Any] = {
            "disponivel": False,
            "motivo": motivo,
        }
        if erro.extras.get("candidatos"):
            bloco["candidatos"] = erro.extras["candidatos"]
        return bloco, [motivo], [], None
    recorte = {
        "tipo": "municipio",
        "municipio": municipio.nome,
        "uf": municipio.uf,
        "codigo_ibge": municipio.codigo_ibge,
    }
    try:
        base = consultas._Base(caminho_base)
    except consultas._ErroConsulta as erro:
        motivo = (
            "Comparação com a ANP indisponível nesta consulta: "
            + erro.mensagem
        )
        return (
            {"disponivel": False, "recorte": recorte, "motivo": motivo},
            [motivo],
            [],
            None,
        )
    try:
        semana_pedida = consultas._resolver_semana(base, semana)
        if semana_pedida is None:
            semanas_ambos = [
                registro[0]
                for registro in base.conexao.execute(
                    "SELECT semana FROM precos WHERE codigo_ibge = ? AND "
                    "produto IN ('etanol', 'gasolina_c') GROUP BY semana "
                    "HAVING COUNT(DISTINCT produto) = 2 ORDER BY semana",
                    (municipio.codigo_ibge,),
                )
            ]
            semana_pedida = semanas_ambos[-1] if semanas_ambos else None
        semana_usada, linhas_gasolina = consultas._linhas(
            base, produto="gasolina_c", semana=semana_pedida,
            codigo_ibge=municipio.codigo_ibge,
        )
        _, linhas_etanol = consultas._linhas(
            base, produto="etanol", semana=semana_usada,
            codigo_ibge=municipio.codigo_ibge,
        )
    except consultas._ErroConsulta as erro:
        motivo = (
            "Comparação com a ANP indisponível nesta cidade e semana: "
            + erro.mensagem
        )
        bloco = {"disponivel": False, "recorte": recorte, "motivo": motivo}
        if erro.extras.get("cidades_da_uf_na_amostra"):
            bloco["cidades_da_uf_na_amostra"] = erro.extras[
                "cidades_da_uf_na_amostra"
            ]
        if erro.extras.get("semanas_disponiveis"):
            bloco["semanas_disponiveis"] = erro.extras["semanas_disponiveis"]
        return bloco, [motivo], [], None
    finally:
        base.fechar()

    gasolina = consultas._estatisticas(linhas_gasolina)
    etanol = consultas._estatisticas(linhas_etanol)
    paridade_preco = etanol["mediana"] / gasolina["mediana"]
    amostra_pequena = (
        min(gasolina["amostra_postos"], etanol["amostra_postos"])
        < consultas.AMOSTRA_PEQUENA
    )
    consumo_gasolina = paridade["consumo_gasolina_km_l"]
    consumo_etanol = paridade["consumo_etanol_km_l"]
    if consumo_gasolina and consumo_etanol:
        custo_gasolina = gasolina["mediana"] / consumo_gasolina
        custo_etanol = etanol["mediana"] / consumo_etanol
        diferenca = custo_etanol - custo_gasolina
        menor = (
            "empate"
            if abs(diferenca) < 0.0005
            else "etanol" if diferenca < 0 else "gasolina"
        )
        custo: dict[str, Any] = {
            "disponivel": True,
            "gasolina_rs": round(custo_gasolina, 4),
            "etanol_rs": round(custo_etanol, 4),
            "diferenca_etanol_menos_gasolina_rs_por_km": round(diferenca, 4),
            "diferenca_estimada_1000km_rs": round(abs(diferenca) * 1000, 2),
            "menor_custo_calculado": menor,
            "formula": (
                "custo por km = mediana ANP do litro ÷ consumo (km/l); "
                "diferença estimada por 1.000 km = diferença do custo "
                "por km × 1.000. Estimativa sobre a mediana da semana e "
                "o rendimento declarado; não desconta deslocamento nem "
                "tempo, e a mediana pode mudar na semana seguinte."
            ),
        }
    else:
        custo = {
            "disponivel": False,
            "motivo": (
                "Sem consumo medido nem um lado medido para derivar o "
                "outro, o custo por km absoluto não é calculado; a "
                "comparação fica na paridade de preço contra a regra de "
                "referência dos 70%."
            ),
        }
    bloco = {
        "disponivel": True,
        "recorte": recorte,
        "semana_referencia": semana_usada,
        "gasolina": {
            "produto": consultas._produto_dict("gasolina_c"),
            **gasolina,
        },
        "etanol": {
            "produto": consultas._produto_dict("etanol"),
            **etanol,
        },
        "paridade_preco_mediana": round(paridade_preco, 4),
        "paridade_equilibrio": paridade["razao_etanol_gasolina"],
        "origem_rendimento": paridade["origem"],
        "amostra_pequena": amostra_pequena,
        "custo_por_km_calculado": custo,
    }
    alertas = consultas._alertas_amostra(
        min(gasolina["amostra_postos"], etanol["amostra_postos"])
    )
    fonte = montar_fonte(
        semana_referencia=semana_usada,
        datas_coleta=[
            linha["data_coleta"]
            for linha in linhas_gasolina + linhas_etanol
        ],
        amostra=len(linhas_gasolina) + len(linhas_etanol),
        metodo=METODO,
    )
    return bloco, [], alertas, fonte


def diario_do_meu_carro(
    cidade: str | None = None,
    uf: str | None = None,
    mes: str | None = None,
    semana: str | None = None,
    caminho_base: Path | None = None,
    caminho_diario: Path | None = None,
) -> dict[str, Any]:
    """Consumo real, custo por km, gasto do mês e paridade com a ANP.

    Sem cidade, responde só com o diário (consumo, custo por km
    registrado, gasto do mês e paridade de rendimento), sem cartão.
    Com cidade na amostra, cruza com as medianas ANP da semana e monta
    o cartão mensal de até 600 caracteres. Cidade fora da amostra ou
    base ausente vem como bloco indisponível com o motivo, sem preço
    estimado e sem derrubar o diário.
    """
    caminho = _resolver_caminho_diario(caminho_diario)
    try:
        registros = _ler_registros(caminho)
        mes_ok = _validar_mes(mes, registros)
    except _ErroDiario as erro:
        return _resposta_erro(erro)

    validos, descartados = _intervalos(registros)
    paridade = _paridade(validos)
    gasto_mes = _gasto_do_mes(registros, mes_ok)

    km_total = sum(item["km"] for item in validos)
    valor_total = sum(item["valor_denominador_rs"] for item in validos)
    custo_registrado: dict[str, Any] = {
        "disponivel": bool(validos),
        "pares_validos": len(validos),
        "km_denominador": round(km_total, 1) if validos else 0,
        "valor_denominador_rs": round(valor_total, 2) if validos else 0,
        "custo_por_km_rs": (
            round(valor_total / km_total, 4) if validos else None
        ),
        "formula": (
            "custo por km registrado = valor dos abastecimentos do "
            "denominador dos pares válidos ÷ quilômetros desses pares"
        ),
    }
    if not validos:
        custo_registrado["motivo"] = (
            "Sem par válido de tanque cheio com odômetro ainda; o "
            "custo por km registrado não é estimado."
        )

    alertas: list[str] = []
    if not registros:
        alertas.append(
            "Diário vazio: registre o primeiro abastecimento com "
            "registrar_abastecimento (data, combustível, litros, valor "
            "e, para medir consumo, odômetro com tanque_cheio=true)."
        )
    if descartados:
        alertas.append(
            f"{len(descartados)} par(es) de tanque cheio descartado(s) "
            "do consumo, com o motivo em intervalos_descartados."
        )
    if paridade["origem"] != "medido_no_diario":
        alertas.append(paridade["declaracao"])

    falhas: list[str] = []
    fonte: dict[str, Any] | None = None
    cartao: str | None = None
    if cidade:
        comparacao, falhas, alertas_anp, fonte = _comparacao_anp(
            cidade=cidade,
            uf=uf,
            semana=semana,
            paridade=paridade,
            caminho_base=caminho_base,
        )
        alertas.extend(alertas_anp)
        if comparacao["disponivel"]:
            recorte = comparacao["recorte"]
            cartao = _montar_cartao(
                municipio=recorte["municipio"],
                uf=recorte["uf"],
                semana=comparacao["semana_referencia"],
                gasto_mes=gasto_mes,
                paridade=paridade,
                comparacao=comparacao,
            )
    else:
        comparacao = {
            "disponivel": False,
            "motivo": (
                "Informe a cidade para cruzar o diário com as medianas "
                "ANP da semana e gerar o cartão mensal; sem cidade, "
                "nenhum preço é consultado nem estimado."
            ),
        }

    resposta: dict[str, Any] = {
        "arquivo_diario": str(caminho),
        "total_registros": len(registros),
        "periodo_registrado": {
            "primeiro": registros[0]["data"] if registros else None,
            "ultimo": registros[-1]["data"] if registros else None,
        },
        "gasto_mes": gasto_mes,
        "gasto_por_mes": _gasto_por_mes(registros),
        "consumo": {
            "por_combustivel": _consumo_por_combustivel(validos),
            "intervalos_validos": validos,
            "intervalos_descartados": descartados,
            "denominador": (
                "Litros colocados depois do primeiro tanque cheio até o "
                "segundo, inclusive, sobre a distância entre os "
                "odômetros; pares e denominadores declarados por "
                "combustível."
            ),
        },
        "custo_por_km_registrado": custo_registrado,
        "paridade_etanol_gasolina": paridade,
        "comparacao_anp": comparacao,
        "cartao_compartilhavel": cartao,
        "caracteres_cartao": len(cartao) if cartao else None,
        "limite_caracteres_cartao": consultas.LIMITE_CARACTERES_CARTAO,
        "falhas_parciais": falhas,
        "observacao": OBSERVACAO,
        "fonte": fonte or montar_fonte(metodo=METODO),
    }
    if alertas:
        resposta["alertas"] = alertas
    return resposta
