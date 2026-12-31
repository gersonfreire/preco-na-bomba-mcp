"""Resumo semanal da família: vigias locais e cesta num cartão recorrente.

Combina o que já existe sem inventar conta nova: a conferência das vigias
locais (`vigias.conferir_vigias`, com transição declarada e "sem amostra"
nunca tratado como cruzamento nem silêncio), a cesta mensal da cidade
(`consultas.cesta_mensal`, com os consumos informados ou os padrões
declarados) e, sobre os produtos acompanhados, a variação pareada por
revenda contra a semana anterior guardada, a maior queda e a maior alta
entre as revendas pareadas da cidade e a diferença estimada no mês entre
pagar a mediana e pagar o menor preço pesquisado, com fórmula e limites.

A conferência é explícita e local: acontece quando a pessoa pergunta,
sem notificação em segundo plano, sem conta e sem dado saindo da máquina
(as vigias ficam no arquivo local de sempre). A coleta da ANP é semanal,
não tempo real. Nenhuma linguagem de recomendação de posto ou de
combustível: o resumo é o retrato da semana entre os pesquisados.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

from . import consultas, vigias
from .fonte import cruzamento_sugerido, montar_fonte

METODO = (
    "Resumo semanal da família: vigias locais conferidas na semana de "
    "referência da cesta (transição declarada; sem amostra nunca é "
    "cruzamento nem silêncio), cesta mensal com premissas declaradas e "
    "preços da mesma semana, variação pareada por revenda (só revendas "
    "presentes nas duas semanas, por CNPJ; mediana pareada de cada "
    "produto multiplicada pela quantidade do mês das premissas), maior "
    "queda e maior alta entre as revendas pareadas da cidade nos produtos "
    "acompanhados e diferença estimada no mês entre a mediana e o menor "
    "preço pesquisado, com fórmula e limites. Médias e medianas simples, "
    "sem peso por volume vendido; coleta semanal da ANP, não tempo real; "
    "conferência explícita e local, sem notificação em segundo plano."
)

OBSERVACAO = (
    "Retrato recorrente da semana entre os pesquisados: vigias locais e "
    "cesta da cidade num resumo só, com cartão compartilhável. A "
    "conferência é explícita e local — acontece quando a pessoa pergunta "
    "(por exemplo, toda semana, com o roteiro 'Acompanhe o preço da minha "
    "família toda semana') — sem alerta automático, sem conta e sem dado "
    "saindo da máquina. Não é recomendação de posto nem de combustível, "
    "e a coleta semanal da ANP não é tempo real."
)

COMO_CRIAR_PRIMEIRO_VIGIA = (
    "Nenhum vigia cadastrado ainda: o resumo responde com a cesta e, para "
    "acompanhar um limite, crie o primeiro vigia com criar_vigia — por "
    "exemplo, produto='gasolina', limite_preco=6.20, direcao='abaixo' e a "
    "cidade da família. O vigia fica num arquivo desta máquina e o "
    "cruzamento aparece na próxima conferência explícita; não há "
    "notificação em segundo plano."
)


def _pareado_produto(
    base: consultas._Base,
    *,
    produto: str,
    codigo_ibge: str,
    semana_usada: str,
) -> dict[str, Any]:
    """Variação pareada e revendas pareadas de um produto na cidade.

    Reusa a mediana pareada do cartão semanal (mesma conta, mesmo número)
    e lê as linhas das duas semanas para os extremos por revenda. Sem
    semana anterior ou sem revenda em comum, ``disponivel`` é falso com o
    motivo, e nada é estimado.
    """
    linhas_atual = consultas._linhas_semana(
        base, produto=produto, semana=semana_usada, codigo_ibge=codigo_ibge
    )
    variacao = consultas._variacao_pareada_cartao(
        base,
        codigo=produto,
        codigo_ibge=codigo_ibge,
        semana_usada=semana_usada,
        linhas=linhas_atual,
    )
    resultado: dict[str, Any] = {
        "produto": produto,
        "linhas_atual": linhas_atual,
        "linhas_anterior": [],
        "variacao": variacao,
        "revendas_pareadas": [],
    }
    if not variacao.get("disponivel"):
        return resultado
    semana_anterior = variacao["semana_comparada"]
    linhas_anterior = consultas._linhas_semana(
        base, produto=produto, semana=semana_anterior,
        codigo_ibge=codigo_ibge,
    )
    resultado["linhas_anterior"] = linhas_anterior
    anterior = {linha["cnpj"]: linha for linha in linhas_anterior}
    for linha in linhas_atual:
        antes = anterior.get(linha["cnpj"])
        if antes is None:
            continue
        diferenca = linha["preco"] - antes["preco"]
        resultado["revendas_pareadas"].append(
            {
                "produto": consultas._produto_dict(produto),
                "revenda": linha["revenda"],
                "bandeira": linha["bandeira"],
                "bandeira_branca": bool(linha["bandeira_branca"]),
                "cnpj": linha["cnpj"],
                "municipio": linha["municipio"],
                "uf": linha["uf"],
                "codigo_ibge": linha["codigo_ibge"],
                "semana_anterior": semana_anterior,
                "semana_atual": semana_usada,
                "preco_anterior": round(antes["preco"], 3),
                "preco_atual": round(linha["preco"], 3),
                "diferenca_rs": round(diferenca, 3),
                "diferenca_pct": round(
                    100 * diferenca / antes["preco"], 2
                ),
                "amostra_pareada_produto": variacao["amostra_pareada"],
                "amostra_pequena_pareada": variacao[
                    "amostra_pequena_pareada"
                ],
                "data_coleta_anterior": antes["data_coleta"],
                "data_coleta_atual": linha["data_coleta"],
                "cruzamento_sugerido": cruzamento_sugerido(linha["cnpj"]),
            }
        )
    return resultado


def _custo_pareado(
    variacao: dict[str, Any], quantidade_mes: float
) -> dict[str, Any] | None:
    """Custo do mês pelas medianas pareadas, ou None sem variação."""
    if not variacao.get("disponivel"):
        return None
    anterior = round(
        quantidade_mes * variacao["mediana_anterior_pareada"], 2
    )
    atual = round(quantidade_mes * variacao["mediana_atual_pareada"], 2)
    return {"anterior_rs": anterior, "atual_rs": atual}


def _variacao_pareada_cesta(
    cesta: dict[str, Any],
    pareados: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Variação da cesta só entre revendas presentes nas duas semanas.

    Cada cenário multiplica a mediana pareada do produto pela quantidade
    do mês das premissas; o total da casa soma o botijão pareado quando
    ele entra na cesta. Total só é calculado quando veículo e botijão
    comparam a mesma semana anterior — semanas diferentes não se somam.
    """
    botijao = cesta["botijao"]
    pareado_glp = pareados.get("glp_p13", {}).get("variacao") or {}
    custo_glp = (
        _custo_pareado(pareado_glp, botijao["quantidade_mes"])
        if botijao.get("incluido") and botijao.get("disponivel")
        else None
    )
    if not botijao.get("incluido"):
        botijao_variacao: dict[str, Any] = {
            "disponivel": True,
            "incluido": False,
            "motivo": "Quantidade zero informada; botijão fora da cesta.",
        }
    elif not botijao.get("disponivel"):
        botijao_variacao = {
            "disponivel": False,
            "incluido": True,
            "motivo": botijao.get(
                "motivo", "Botijão sem amostra na semana de referência."
            ),
        }
    elif custo_glp is None:
        botijao_variacao = {
            "disponivel": False,
            "incluido": True,
            "semana_comparada": pareado_glp.get("semana_comparada"),
            "motivo": pareado_glp.get(
                "motivo",
                "Sem semana anterior comparável para o botijão nesta "
                "cidade; variação não estimada.",
            ),
        }
    else:
        diferenca = round(custo_glp["atual_rs"] - custo_glp["anterior_rs"], 2)
        botijao_variacao = {
            "disponivel": True,
            "incluido": True,
            "semana_comparada": pareado_glp["semana_comparada"],
            "intervalo_dias": pareado_glp["intervalo_dias"],
            "amostra_pareada": pareado_glp["amostra_pareada"],
            "amostra_pequena_pareada": pareado_glp[
                "amostra_pequena_pareada"
            ],
            "mediana_anterior_pareada": pareado_glp[
                "mediana_anterior_pareada"
            ],
            "mediana_atual_pareada": pareado_glp["mediana_atual_pareada"],
            "diferenca_pct": pareado_glp["diferenca_pct"],
            "quantidade_mes": botijao["quantidade_mes"],
            "custo_botijao_anterior_pareado_rs": custo_glp["anterior_rs"],
            "custo_botijao_atual_pareado_rs": custo_glp["atual_rs"],
            "diferenca_rs": diferenca,
        }

    por_cenario: list[dict[str, Any]] = []
    semanas_comparadas: set[str] = set()
    for cenario in cesta["cenarios"]:
        comum = {
            "cenario": cenario["cenario"],
            "produto": cenario["produto"],
            "quantidade_mes": cenario["quantidade_mes"],
            "unidade_quantidade": cenario["unidade_quantidade"],
        }
        if not cenario.get("disponivel"):
            por_cenario.append(
                {
                    **comum,
                    "disponivel": False,
                    "motivo": cenario.get(
                        "motivo",
                        "Produto sem amostra na semana de referência; "
                        "variação não estimada.",
                    ),
                }
            )
            continue
        variacao = (
            pareados.get(cenario["produto"]["codigo"], {}).get("variacao")
            or {}
        )
        custo = _custo_pareado(variacao, cenario["quantidade_mes"])
        if custo is None:
            por_cenario.append(
                {
                    **comum,
                    "disponivel": False,
                    "semana_comparada": variacao.get("semana_comparada"),
                    "motivo": variacao.get(
                        "motivo",
                        "Sem semana anterior comparável para este produto "
                        "nesta cidade; variação não estimada.",
                    ),
                }
            )
            continue
        semanas_comparadas.add(variacao["semana_comparada"])
        diferenca = round(custo["atual_rs"] - custo["anterior_rs"], 2)
        item: dict[str, Any] = {
            **comum,
            "disponivel": True,
            "semana_comparada": variacao["semana_comparada"],
            "intervalo_dias": variacao["intervalo_dias"],
            "amostra_pareada": variacao["amostra_pareada"],
            "amostra_pequena_pareada": variacao["amostra_pequena_pareada"],
            "mediana_anterior_pareada": variacao[
                "mediana_anterior_pareada"
            ],
            "mediana_atual_pareada": variacao["mediana_atual_pareada"],
            "diferenca_preco_pct": variacao["diferenca_pct"],
            "custo_veiculo_anterior_pareado_rs": custo["anterior_rs"],
            "custo_veiculo_atual_pareado_rs": custo["atual_rs"],
            "diferenca_veiculo_rs": diferenca,
            "diferenca_veiculo_pct": (
                round(100 * diferenca / custo["anterior_rs"], 2)
                if custo["anterior_rs"] else None
            ),
        }
        # Total da casa pareado: veículo + botijão, mesma semana anterior.
        if not botijao.get("incluido"):
            total_anterior, total_atual = custo["anterior_rs"], custo["atual_rs"]
            item["total_casa_anterior_pareado_rs"] = total_anterior
            item["total_casa_atual_pareado_rs"] = total_atual
        elif custo_glp is not None and (
            pareado_glp.get("semana_comparada")
            == variacao["semana_comparada"]
        ):
            total_anterior = round(
                custo["anterior_rs"] + custo_glp["anterior_rs"], 2
            )
            total_atual = round(custo["atual_rs"] + custo_glp["atual_rs"], 2)
            item["total_casa_anterior_pareado_rs"] = total_anterior
            item["total_casa_atual_pareado_rs"] = total_atual
        else:
            item["total_casa_anterior_pareado_rs"] = None
            item["total_casa_atual_pareado_rs"] = None
            item["motivo_total_casa"] = (
                "Total da casa pareado indisponível: o botijão não tem "
                "variação pareada na mesma semana anterior deste cenário; "
                "o custo do veículo pareado acima continua válido e nada "
                "é estimado para o botijão."
            )
        if item["total_casa_anterior_pareado_rs"] is not None:
            diferenca_total = round(
                item["total_casa_atual_pareado_rs"]
                - item["total_casa_anterior_pareado_rs"],
                2,
            )
            item["diferenca_total_casa_rs"] = diferenca_total
            item["diferenca_total_casa_pct"] = (
                round(
                    100
                    * diferenca_total
                    / item["total_casa_anterior_pareado_rs"],
                    2,
                )
                if item["total_casa_anterior_pareado_rs"] else None
            )
        por_cenario.append(item)

    disponiveis = [item for item in por_cenario if item["disponivel"]]
    return {
        "disponivel": bool(disponiveis),
        "semana_comparada": (
            next(iter(semanas_comparadas))
            if len(semanas_comparadas) == 1 else None
        ),
        "semanas_comparadas_por_produto": sorted(semanas_comparadas),
        "por_cenario": por_cenario,
        "botijao": botijao_variacao,
        "metodo": (
            "Variação pareada da cesta: só revendas presentes nas duas "
            "semanas (por CNPJ), mediana pareada de cada produto "
            "multiplicada pela quantidade do mês das premissas; a mudança "
            "de composição da amostra não vira variação de preço. Sem "
            "revenda em comum, a variação do produto vem indisponível com "
            "o motivo, sem estimativa."
        ),
        **(
            {}
            if disponiveis
            else {
                "motivo": (
                    "Nenhum cenário da cesta tem semana anterior "
                    "comparável com revendas em comum nesta cidade; a "
                    "variação pareada não é estimada."
                )
            }
        ),
    }


def _extremos(
    pareados: dict[str, dict[str, Any]],
    produtos_acompanhados: list[dict[str, Any]],
) -> dict[str, Any]:
    """Maior queda e maior alta entre as revendas pareadas da cidade."""
    revendas = [
        revenda
        for dados in pareados.values()
        for revenda in dados["revendas_pareadas"]
    ]
    quedas = [r for r in revendas if r["diferenca_pct"] < 0]
    altas = [r for r in revendas if r["diferenca_pct"] > 0]
    maior_queda = (
        min(
            quedas,
            key=lambda r: (
                r["diferenca_pct"], r["diferenca_rs"], r["revenda"]
            ),
        )
        if quedas else None
    )
    maior_alta = (
        max(
            altas,
            key=lambda r: (
                r["diferenca_pct"], r["diferenca_rs"], r["revenda"]
            ),
        )
        if altas else None
    )
    por_produto = []
    for acompanhado in produtos_acompanhados:
        dados = pareados.get(acompanhado["produto"]["codigo"]) or {}
        variacao = dados.get("variacao") or {}
        por_produto.append(
            {
                "produto": acompanhado["produto"],
                "origem": acompanhado["origem"],
                "disponivel": bool(variacao.get("disponivel")),
                "semana_comparada": variacao.get("semana_comparada"),
                "amostra_pareada": variacao.get("amostra_pareada", 0),
                "amostra_pequena_pareada": bool(
                    variacao.get("amostra_pequena_pareada")
                ),
                **(
                    {}
                    if variacao.get("disponivel")
                    else {"motivo": variacao.get("motivo")}
                ),
            }
        )
    return {
        "disponivel": bool(revendas),
        "recorte": (
            "Revendas pesquisadas na cidade do resumo, nos produtos "
            "acompanhados (cesta e vigias), presentes nas duas semanas."
        ),
        "revendas_pareadas": len(revendas),
        "maior_queda": maior_queda,
        "maior_alta": maior_alta,
        "motivo_sem_queda": (
            None if maior_queda else
            "Nenhuma revenda pareada ficou mais barata que na semana "
            "anterior comparada."
            if revendas else
            "Sem revenda presente nas duas semanas nos produtos "
            "acompanhados nesta cidade; queda e alta não são estimadas."
        ),
        "motivo_sem_alta": (
            None if maior_alta else
            "Nenhuma revenda pareada ficou mais cara que na semana "
            "anterior comparada."
            if revendas else
            "Sem revenda presente nas duas semanas nos produtos "
            "acompanhados nesta cidade; queda e alta não são estimadas."
        ),
        "por_produto": por_produto,
    }


def _economia_estimada(cesta: dict[str, Any]) -> dict[str, Any]:
    """Diferença no mês entre a mediana e o menor preço pesquisado."""
    botijao = cesta["botijao"]
    por_cenario: list[dict[str, Any]] = []
    for cenario in cesta["cenarios"]:
        comum = {
            "cenario": cenario["cenario"],
            "produto": cenario["produto"],
            "quantidade_mes": cenario["quantidade_mes"],
            "unidade_quantidade": cenario["unidade_quantidade"],
        }
        if not cenario.get("disponivel"):
            por_cenario.append(
                {
                    **comum,
                    "disponivel": False,
                    "motivo": cenario.get(
                        "motivo",
                        "Produto sem amostra na semana de referência; "
                        "diferença não estimada.",
                    ),
                }
            )
            continue
        economia_veiculo = round(
            cenario["quantidade_mes"]
            * (
                cenario["preco_mediana"]
                - cenario["preco_mais_barato_pesquisado"]
            ),
            2,
        )
        if not botijao.get("incluido"):
            economia_botijao: float | None = 0.0
            parcial = False
        elif botijao.get("disponivel"):
            economia_botijao = round(
                botijao["quantidade_mes"]
                * (
                    botijao["preco_mediana"]
                    - botijao["preco_mais_barato_pesquisado"]
                ),
                2,
            )
            parcial = False
        else:
            economia_botijao = None
            parcial = True
        por_cenario.append(
            {
                **comum,
                "disponivel": True,
                "parcial": parcial,
                "preco_mediana": cenario["preco_mediana"],
                "preco_mais_barato_pesquisado": cenario[
                    "preco_mais_barato_pesquisado"
                ],
                "amostra_precos": cenario["amostra_precos"],
                "revendas_pesquisadas": cenario["revendas_pesquisadas"],
                "amostra_pequena": cenario["amostra_pequena"],
                "economia_veiculo_mes_rs": economia_veiculo,
                "economia_botijao_mes_rs": economia_botijao,
                "economia_estimada_mes_rs": round(
                    economia_veiculo + (economia_botijao or 0.0), 2
                ),
                "total_casa_mediana_rs": cenario["total_casa_mediana_rs"],
                "total_casa_mais_barato_rs": cenario[
                    "total_casa_mais_barato_rs"
                ],
                **(
                    {
                        "motivo_parcial": (
                            "Botijão sem amostra na semana de referência: "
                            "a diferença estimada cobre só o veículo."
                        )
                    }
                    if parcial else {}
                ),
            }
        )
    return {
        "formula": (
            "economia estimada no mês = quantidade do mês do veículo × "
            "(mediana da cidade − menor preço pesquisado) + botijões por "
            "mês × (mediana do GLP − menor preço pesquisado do GLP), nas "
            "quantidades das premissas e nos preços da mesma semana."
        ),
        "limites": [
            "É a diferença entre dois preços da mesma amostra semanal "
            "(mediana e menor preço pesquisado), não uma promessa: o "
            "menor preço é o de uma revenda pesquisada na semana de "
            "coleta e pode não se manter.",
            "Não desconta deslocamento, tempo nem desgaste para chegar à "
            "revenda do menor preço; a fonte não traz coordenadas e "
            "nenhuma distância é calculada ou estimada aqui.",
            "Usa as quantidades das premissas declaradas; consumo real "
            "diferente muda a conta na mesma proporção.",
            "Amostra pequena vem sinalizada por cenário; fora das "
            "revendas pesquisadas, nada é estimado.",
            "Apresenta a diferença de preço, sem indicar posto nem "
            "combustível.",
        ],
        "por_cenario": por_cenario,
    }


def _bloco_vigias(
    resposta_vigias: dict[str, Any], semana_usada: str
) -> tuple[dict[str, Any], list[str]]:
    """Bloco de vigias do resumo e falhas parciais que ele declara."""
    if "erro" in resposta_vigias:
        motivo = (
            "Vigias locais indisponíveis nesta conferência: "
            f"{resposta_vigias['erro']}"
        )
        return (
            {
                "disponivel": False,
                "semana_referencia": semana_usada,
                "motivo": motivo,
                "total_vigias": None,
                "conferencias": [],
                "vigias_sem_amostra": [],
                "observacao": vigias.OBSERVACAO,
            },
            [motivo],
        )
    conferencias = resposta_vigias["conferencias"]
    estados = Counter(item["estado"] for item in conferencias)
    total = resposta_vigias["total_vigias"]
    bloco: dict[str, Any] = {
        "disponivel": True,
        "semana_referencia": semana_usada,
        "total_vigias": total,
        "avisos_novos": resposta_vigias["avisos_novos"],
        "resumo_por_estado": dict(sorted(estados.items())),
        "conferencias": conferencias,
        "vigias_sem_amostra": resposta_vigias["vigias_sem_amostra"],
        "marcado_como_visto": resposta_vigias["marcado_como_visto"],
        "arquivo_vigias": resposta_vigias["arquivo_vigias"],
        "observacao": vigias.OBSERVACAO,
    }
    if total == 0:
        bloco["como_criar_primeiro_vigia"] = COMO_CRIAR_PRIMEIRO_VIGIA
    falhas = [
        item["motivo"] for item in resposta_vigias["vigias_sem_amostra"]
    ]
    return bloco, falhas


def _montar_cartao_resumo(
    *,
    municipio: str,
    uf: str,
    semana: str,
    cesta: dict[str, Any],
    variacao: dict[str, Any],
    extremos: dict[str, Any],
    economia: dict[str, Any],
    bloco_vigias: dict[str, Any],
) -> str:
    """Cartão curto do resumo, sempre dentro do limite testado.

    Semana, amostra, fonte e links nunca saem; para caber, saem primeiro
    a linha da diferença estimada, depois a dos extremos e por fim os
    cenários além do primeiro. Sem linguagem de recomendação.
    """
    dia = date.fromisoformat(semana).strftime("%d/%m/%Y")
    fmt = consultas._fmt_preco_cartao
    pct = consultas._fmt_pct_cartao

    def linha_cesta(quantos: int) -> str:
        partes = []
        for cenario in cesta["cenarios"]:
            if not cenario.get("disponivel"):
                continue
            total = cenario["total_casa_rs"]
            if total is None:
                partes.append(
                    f"{cenario['cenario']} {fmt(cenario['custo_veiculo_rs'])}"
                    " (sem botijão)"
                )
            else:
                partes.append(f"{cenario['cenario']} {fmt(total)}")
        if not partes:
            botijao = cesta["botijao"]
            if botijao.get("disponivel") and botijao.get("incluido"):
                partes.append(f"botijão {fmt(botijao['custo_rs'])}")
        return (
            "Cesta/mês pela mediana: " + " · ".join(partes[:quantos])
            + " (premissas na resposta)."
        )

    def linha_variacao() -> str:
        itens = [
            item for item in variacao["por_cenario"] if item["disponivel"]
        ]
        if not itens:
            return (
                "Variação pareada: sem semana anterior "
                "comparável na base."
            )
        partes = []
        for item in itens:
            valor = item.get("diferenca_total_casa_pct")
            if valor is None:
                valor = item["diferenca_veiculo_pct"]
            partes.append(f"{item['cenario']} {pct(valor)}")
        amostras = [item["amostra_pareada"] for item in itens]
        faixa = (
            f"{min(amostras)}" if min(amostras) == max(amostras)
            else f"{min(amostras)}–{max(amostras)}"
        )
        return (
            "Variação pareada: " + " · ".join(partes)
            + f" ({faixa} revendas nas duas semanas)."
        )

    def linha_vigias() -> str:
        if not bloco_vigias["disponivel"]:
            return "Vigias: arquivo local indisponível (detalhe na resposta)."
        total = bloco_vigias["total_vigias"]
        if total == 0:
            return (
                "Vigias: nenhum — crie o primeiro com "
                "criar_vigia."
            )
        sem_amostra = len(bloco_vigias["vigias_sem_amostra"])
        return (
            f"Vigias: {total} no total, {bloco_vigias['avisos_novos']} "
            f"aviso(s) novo(s), {sem_amostra} sem amostra."
        )

    def linha_extremos() -> str | None:
        queda, alta = extremos["maior_queda"], extremos["maior_alta"]
        if queda is None and alta is None:
            return None
        partes = []
        if queda is not None:
            rotulo = consultas._ROTULO_CURTO_CARTAO[
                queda["produto"]["codigo"]
            ]
            partes.append(f"maior queda {rotulo} {pct(queda['diferenca_pct'])}")
        if alta is not None:
            rotulo = consultas._ROTULO_CURTO_CARTAO[
                alta["produto"]["codigo"]
            ]
            partes.append(f"maior alta {rotulo} {pct(alta['diferenca_pct'])}")
        return (
            "Pareadas na cidade: " + " · ".join(partes) + "."
        )

    def linha_economia() -> str | None:
        itens = [
            item for item in economia["por_cenario"] if item["disponivel"]
        ]
        if not itens:
            return None
        maior = max(itens, key=lambda i: i["economia_estimada_mes_rs"])
        return (
            "Mediana × menor pesquisado: até "
            f"{fmt(maior['economia_estimada_mes_rs'])}/mês (cenário "
            f"{maior['cenario']}; estimativa, sem "
            "deslocamento)."
        )

    def linha_amostra() -> str:
        partes = []
        pequena = False
        for cenario in cesta["cenarios"]:
            rotulo = consultas._ROTULO_CURTO_CARTAO[
                cenario["produto"]["codigo"]
            ]
            if cenario.get("disponivel"):
                partes.append(
                    f"{rotulo} {cenario['revendas_pesquisadas']}"
                )
                pequena = pequena or cenario["amostra_pequena"]
            else:
                partes.append(f"{rotulo} sem amostra")
        botijao = cesta["botijao"]
        if botijao.get("incluido"):
            if botijao.get("disponivel"):
                partes.append(f"GLP {botijao['revendas_pesquisadas']}")
                pequena = pequena or botijao["amostra_pequena"]
            else:
                partes.append("GLP sem amostra")
        texto = (
            "Amostra ANP: " + ", ".join(partes) + " revendas."
        )
        if pequena:
            texto += " ⚠️ Amostra pequena: indicativo."
        return texto

    rodape = [
        linha_amostra(),
        "Fonte: ANP (Levantamento de Preços de Combustíveis).",
        "Conferência local e explícita, sem alerta automático nem "
        "recomendação.",
        f"{consultas.URL_VITRINE} · {consultas.URL_PROJETO}",
    ]

    def montar(
        *, com_economia: bool, com_extremos: bool, cenarios: int
    ) -> str:
        linhas = [
            f"⛽ Resumo da família em {municipio}/{uf} — semana de {dia}",
            linha_cesta(cenarios),
            linha_variacao(),
            linha_vigias(),
        ]
        extremos_texto = linha_extremos() if com_extremos else None
        if extremos_texto:
            linhas.append(extremos_texto)
        economia_texto = linha_economia() if com_economia else None
        if economia_texto:
            linhas.append(economia_texto)
        linhas.extend(rodape)
        return "\n".join(linhas)

    for opcoes in (
        {"com_economia": True, "com_extremos": True, "cenarios": 99},
        {"com_economia": False, "com_extremos": True, "cenarios": 99},
        {"com_economia": False, "com_extremos": False, "cenarios": 99},
        {"com_economia": False, "com_extremos": False, "cenarios": 2},
        {"com_economia": False, "com_extremos": False, "cenarios": 1},
    ):
        cartao = montar(**opcoes)
        if len(cartao) <= consultas.LIMITE_CARACTERES_CARTAO:
            return cartao
    return cartao


def resumo_semanal_da_familia(
    cidade: str,
    uf: str | None = None,
    km_por_mes: float | None = None,
    consumo_gasolina_km_l: float | None = None,
    consumo_etanol_km_l: float | None = None,
    consumo_gnv_km_m3: float | None = None,
    consumo_diesel_km_l: float | None = None,
    tipo_diesel: str = "diesel_s10",
    botijoes_por_mes: float | None = None,
    semana: str | None = None,
    marcar_como_visto: bool = True,
    *,
    caminho_base: Path | None = None,
    caminho_vigias: Path | None = None,
) -> dict[str, Any]:
    """Resumo recorrente da família: vigias, cesta, variação e cartão.

    Sem vigia cadastrado, responde com a cesta e explica como criar o
    primeiro. Cidade fora da amostra não gera cartão nem preço estimado:
    devolve o erro explicativo da cesta, com o bloco `fonte`. Arquivo de
    vigias corrompido não derruba a cesta: o bloco de vigias vem
    indisponível com o motivo e a resposta é parcial declarada.
    """
    cesta = consultas.cesta_mensal(
        cidade,
        uf=uf,
        km_por_mes=km_por_mes,
        consumo_gasolina_km_l=consumo_gasolina_km_l,
        consumo_etanol_km_l=consumo_etanol_km_l,
        consumo_gnv_km_m3=consumo_gnv_km_m3,
        consumo_diesel_km_l=consumo_diesel_km_l,
        tipo_diesel=tipo_diesel,
        botijoes_por_mes=botijoes_por_mes,
        base_preco="mediana",
        semana=semana,
        caminho_base=caminho_base,
    )
    if "erro" in cesta:
        return {
            **cesta,
            "observacao": (
                "Sem cesta não há resumo nem cartão nesta cidade e "
                "semana, e nenhum preço é estimado. " + OBSERVACAO
            ),
        }
    semana_usada = cesta["semana_referencia"]
    recorte = cesta["recorte"]
    codigo_ibge = recorte["codigo_ibge"]

    resposta_vigias = vigias.conferir_vigias(
        semana=semana_usada,
        marcar_como_visto=marcar_como_visto,
        caminho_base=caminho_base,
        caminho_vigias=caminho_vigias,
    )
    bloco_vigias, falhas_vigias = _bloco_vigias(resposta_vigias, semana_usada)

    # Produtos acompanhados: os da cesta e os dos vigias, nessa ordem.
    acompanhados: list[dict[str, Any]] = []
    posicoes: dict[str, int] = {}

    def acompanhar(codigo: str, origem: str) -> None:
        if codigo in posicoes:
            origens = acompanhados[posicoes[codigo]]["origem"]
            if origem not in origens:
                origens.append(origem)
            return
        posicoes[codigo] = len(acompanhados)
        acompanhados.append(
            {"produto": consultas._produto_dict(codigo), "origem": [origem]}
        )

    for cenario in cesta["cenarios"]:
        acompanhar(cenario["produto"]["codigo"], "cesta")
    if cesta["botijao"].get("incluido"):
        acompanhar("glp_p13", "cesta")
    for conferencia in bloco_vigias["conferencias"]:
        acompanhar(conferencia["produto"]["codigo"], "vigia")

    def montar(base: consultas._Base) -> dict[str, Any]:
        pareados = {
            item["produto"]["codigo"]: _pareado_produto(
                base,
                produto=item["produto"]["codigo"],
                codigo_ibge=codigo_ibge,
                semana_usada=semana_usada,
            )
            for item in acompanhados
        }
        variacao = _variacao_pareada_cesta(cesta, pareados)
        extremos = _extremos(pareados, acompanhados)
        economia = _economia_estimada(cesta)
        cartao = _montar_cartao_resumo(
            municipio=recorte["municipio"],
            uf=recorte["uf"],
            semana=semana_usada,
            cesta=cesta,
            variacao=variacao,
            extremos=extremos,
            economia=economia,
            bloco_vigias=bloco_vigias,
        )

        falhas = list(cesta["falhas_parciais"])
        for falha in falhas_vigias:
            if falha not in falhas:
                falhas.append(falha)
        alertas = list(cesta.get("alertas") or [])
        for item in variacao["por_cenario"]:
            if item["disponivel"] and item["amostra_pequena_pareada"]:
                alertas.append(
                    "Amostra pareada pequena no cenário "
                    f"{item['cenario']}: {item['amostra_pareada']} "
                    "revendas nas duas semanas; a variação pareada é "
                    "indicativa."
                )
            if item["disponivel"] and item["intervalo_dias"] != 7:
                alertas.append(
                    "A semana anterior comparada do cenário "
                    f"{item['cenario']} está a {item['intervalo_dias']} "
                    "dias, não a 7; a variação pareada cobre esse "
                    "intervalo."
                )
        botijao_variacao = variacao["botijao"]
        if botijao_variacao.get("disponivel") and botijao_variacao.get(
            "amostra_pequena_pareada"
        ):
            alertas.append(
                "Amostra pareada pequena do botijão: "
                f"{botijao_variacao['amostra_pareada']} revenda(s) nas "
                "duas semanas; a variação pareada é indicativa."
            )
        for extremo, rotulo in (
            (extremos["maior_queda"], "maior queda"),
            (extremos["maior_alta"], "maior alta"),
        ):
            if extremo and extremo["amostra_pequena_pareada"]:
                alertas.append(
                    f"A {rotulo} vem de produto com amostra pareada "
                    f"pequena ({extremo['amostra_pareada_produto']} "
                    "revendas nas duas semanas); trate como indicativo."
                )

        datas_coleta = list(cesta["fonte"].get("datas_coleta") or [])
        for dados in pareados.values():
            datas_coleta.extend(
                linha["data_coleta"]
                for linha in dados["linhas_atual"] + dados["linhas_anterior"]
            )
        cruzamentos = {
            item["identificador"]["valor"]: item
            for item in cesta["cruzamentos_sugeridos"]
        }
        for extremo in (extremos["maior_queda"], extremos["maior_alta"]):
            if extremo:
                cruzamento = extremo["cruzamento_sugerido"]
                cruzamentos[cruzamento["identificador"]["valor"]] = (
                    cruzamento
                )

        resposta: dict[str, Any] = {
            "recorte": recorte,
            "semana_referencia": semana_usada,
            "produtos_acompanhados": acompanhados,
            "vigias": bloco_vigias,
            "cesta": {
                "premissas": cesta["premissas"],
                "cenarios": cesta["cenarios"],
                "botijao": cesta["botijao"],
                "produtos_sem_amostra": cesta["produtos_sem_amostra"],
            },
            "variacao_pareada_cesta": variacao,
            "maior_queda_e_alta": extremos,
            "economia_estimada": economia,
            "cartao_compartilhavel": cartao,
            "caracteres_cartao": len(cartao),
            "limite_caracteres_cartao": consultas.LIMITE_CARACTERES_CARTAO,
            "falhas_parciais": falhas,
            "cruzamentos_sugeridos": list(cruzamentos.values()),
            "observacao": OBSERVACAO,
            "fonte": montar_fonte(
                semana_referencia=semana_usada,
                datas_coleta=datas_coleta,
                amostra=cesta["fonte"].get("amostra"),
                metodo=METODO,
            ),
        }
        if alertas:
            resposta["alertas"] = alertas
        return resposta

    return consultas._com_base(caminho_base, montar)
