"""Exportação das respostas em Markdown e CSV, com a fonte dentro do conteúdo.

Mesmo padrão do projeto irmão mcp-portal-transparencia: ``formato="markdown"``
devolve um relatório pronto para colar num documento (título, parâmetros,
fonte, aviso de parcialidade e tabelas por seção) e ``formato="csv"`` devolve
uma planilha só, com números crus (vírgula separadora, ponto decimal), fonte e
aviso nas linhas ``#`` do topo e a coluna ``secao`` identificando a parte de
cada registro nas respostas combinadas. Funções puras: recebem a resposta já
consultada e não guardam relatório nenhum no servidor.
"""

from __future__ import annotations

import csv
import io
import json
from typing import Any

FORMATOS = ("json", "markdown", "csv")

TITULOS = {
    "preco_atual": "Preço na Bomba — preço atual",
    "postos_mais_baratos": "Preço na Bomba — postos mais baratos",
    "cartao_semanal_cidade": "Preço na Bomba — cartão semanal da cidade",
    "etanol_ou_gasolina": "Preço na Bomba — etanol ou gasolina",
    "botijao_glp": "Preço na Bomba — botijão de GLP",
    "consultar_posto_cnpj": "Preço na Bomba — ficha do posto",
    "cobertura_e_metodologia": "Preço na Bomba — cobertura e metodologia",
    "historico_preco": "Preço na Bomba — histórico de preço",
    "variacao_semana": "Preço na Bomba — variação da semana",
    "onde_caiu_o_preco": "Preço na Bomba — onde caiu o preço esta semana",
    "dossie_posto": "Preço na Bomba — dossiê do posto",
    "raio_x_cidade": "Preço na Bomba — raio-X da cidade",
    "preco_governo_vs_bomba": "Preço na Bomba — governo × bomba",
    "comparar_cidades": "Preço na Bomba — comparação entre cidades",
    "ranking_ufs_capitais": "Preço na Bomba — ranking de capitais e UFs",
    "dispersao_local": "Preço na Bomba — dispersão local",
    "bandeira_vs_branca": "Preço na Bomba — bandeira branca × bandeiradas",
    "cesta_mensal": "Preço na Bomba — cesta mensal da casa",
    "cesta_combustiveis_da_casa": "Preço na Bomba — cesta de combustíveis da casa",
    "custo_da_viagem_familia": "Preço na Bomba — custo da viagem da família",
    "vale_a_pena_desviar": "Preço na Bomba — vale a pena desviar?",
    "alinhamento_de_precos_cidade": "Preço na Bomba — alinhamento de preços da cidade",
    "fronteira_de_preco": "Preço na Bomba — fronteira de preço entre UFs",
    "criar_vigia": "Preço na Bomba — vigia local criada",
    "listar_vigias": "Preço na Bomba — vigias locais de preço",
    "apagar_vigia": "Preço na Bomba — vigia local apagada",
    "conferir_vigias": "Preço na Bomba — conferência das vigias locais",
    "resumo_semanal_da_familia": "Preço na Bomba — resumo semanal da família",
    "registrar_abastecimento": "Preço na Bomba — abastecimento registrado no diário",
    "listar_abastecimentos": "Preço na Bomba — diário local de abastecimento",
    "remover_abastecimento": "Preço na Bomba — abastecimento removido do diário",
    "diario_do_meu_carro": "Preço na Bomba — diário do meu carro",
}


def normalizar_formato(formato: str | None) -> str:
    """'json' (padrão), 'markdown' ou 'csv'; qualquer outro é erro claro."""
    texto = str(formato or "json").strip().lower()
    if texto not in FORMATOS:
        raise ValueError(
            f"Formato desconhecido: {formato!r}. Use 'json' (padrão), "
            "'markdown' ou 'csv'."
        )
    return texto


# ---------------------------------------------------------------- células


def achatar(item: Any, prefixo: str = "") -> dict[str, Any]:
    """Achata um registro: objetos aninhados viram colunas com ponto.

    Listas dentro do registro viram JSON compacto numa célula só, para não
    perder o conteúdo nem quebrar a tabela (o cruzamento sugerido, por
    exemplo, viaja inteiro na linha do posto).
    """
    if not isinstance(item, dict):
        return {prefixo or "valor": _celula(item)}
    plano: dict[str, Any] = {}
    for chave, valor in item.items():
        nome = f"{prefixo}.{chave}" if prefixo else str(chave)
        if isinstance(valor, dict) and valor:
            plano.update(achatar(valor, nome))
        else:
            plano[nome] = _celula(valor)
    return plano


def _celula(valor: Any) -> Any:
    if isinstance(valor, (list, dict)):
        return json.dumps(valor, ensure_ascii=False, separators=(",", ":"))
    return valor


def _colunas(planos: list[dict[str, Any]]) -> list[str]:
    colunas: list[str] = []
    for plano in planos:
        for nome in plano:
            if nome not in colunas:
                colunas.append(nome)
    return colunas


def _texto(valor: Any) -> str:
    """Valor como texto da célula: número cru, sem formatação de moeda."""
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "true" if valor else "false"
    if isinstance(valor, (list, dict)):
        return json.dumps(valor, ensure_ascii=False, separators=(",", ":"))
    return str(valor)


def _celula_markdown(valor: Any) -> str:
    return (
        _texto(valor)
        .replace("|", "\\|")
        .replace("\r\n", "<br>")
        .replace("\n", "<br>")
    )


def _linhas_fonte(fonte: dict[str, Any] | None) -> list[str]:
    """Resumo da fonte em linhas de texto, a partir do bloco `fonte`."""
    if not fonte:
        return []
    linhas = [f"Fonte oficial: {fonte.get('fonte_oficial', 'ANP')}"]
    if fonte.get("url_fonte"):
        linhas.append(f"URL da fonte: {fonte['url_fonte']}")
    if fonte.get("semana_referencia"):
        linhas.append(f"Semana de referência: {fonte['semana_referencia']}")
    if fonte.get("datas_coleta"):
        linhas.append(
            "Datas de coleta: " + ", ".join(str(d) for d in fonte["datas_coleta"])
        )
    if fonte.get("amostra") is not None:
        linhas.append(f"Amostra: {fonte['amostra']} preço(s) coletado(s)")
    if fonte.get("metodo"):
        linhas.append(f"Método: {fonte['metodo']}")
    for limitacao in fonte.get("limitacoes") or []:
        linhas.append(f"Limitação: {limitacao}")
    return linhas


# ---------------------------------------------------------------- tabelas


def _tabela(itens: list[Any]) -> list[str]:
    planos = [achatar(item) for item in itens]
    colunas = _colunas(planos)
    if not colunas:
        return ["Nenhum registro nesta seção."]
    linhas = [
        "| " + " | ".join(_celula_markdown(c) for c in colunas) + " |",
        "|" + "---|" * len(colunas),
    ]
    linhas += [
        "| " + " | ".join(_celula_markdown(plano.get(c)) for c in colunas) + " |"
        for plano in planos
    ]
    return linhas


def para_markdown_secoes(
    titulo: str,
    parametros: dict[str, Any] | None,
    secoes: list[tuple[str, list[Any]]],
    fonte: dict[str, Any] | None = None,
    aviso: str | None = None,
) -> str:
    """Relatório em Markdown: título, parâmetros, fonte, aviso e seções."""
    partes = [f"# {titulo}", ""]
    if parametros:
        partes += ["## Parâmetros da consulta", "", "| Parâmetro | Valor |", "|---|---|"]
        partes += [
            f"| {_celula_markdown(k)} | {_celula_markdown(v)} |"
            for k, v in parametros.items()
        ]
        partes.append("")
    linhas_fonte = _linhas_fonte(fonte)
    if linhas_fonte:
        partes += ["## Fonte", ""]
        partes += [f"- {linha}" for linha in linhas_fonte]
        partes.append("")
    if aviso:
        partes += [f"> **Aviso:** {aviso}", ""]
    for nome, itens in secoes:
        partes += [f"## {nome} ({len(itens)})", ""]
        partes += _tabela(itens)
        partes.append("")
    return "\n".join(partes) + "\n"


def para_csv_secoes(
    secoes: list[tuple[str, list[Any]]],
    fonte: dict[str, Any] | None = None,
    aviso: str | None = None,
) -> str:
    """CSV de uma tabela só, com a coluna ``secao`` e números crus.

    Separador vírgula e decimal em ponto, para abrir em planilha e em
    pandas sem conversão. Fonte e aviso vão nas linhas ``#`` do topo
    (``pandas.read_csv(..., comment='#')`` as ignora).
    """
    saida = io.StringIO()
    for linha in _linhas_fonte(fonte):
        saida.write(f"# {linha}\n")
    if aviso:
        saida.write(f"# Aviso: {aviso}\n")
    planos: list[dict[str, Any]] = []
    for nome, itens in secoes:
        for item in itens:
            planos.append({"secao": nome, **achatar(item)})
    colunas = _colunas(planos)
    if not colunas:
        saida.write("# Nenhum registro retornado nesta consulta.\n")
        return saida.getvalue()
    escritor = csv.writer(saida, lineterminator="\n")
    escritor.writerow(colunas)
    for plano in planos:
        escritor.writerow([_texto(plano.get(coluna)) for coluna in colunas])
    return saida.getvalue()


# ---------------------------------------------------------------- seções


def _linhas_texto(valores: Any, campo: str) -> list[dict[str, Any]]:
    if not valores:
        return []
    if isinstance(valores, str):
        valores = [valores]
    return [{campo: valor} for valor in valores]


def _linhas_dict(dicionario: Any, campo_chave: str) -> list[dict[str, Any]]:
    """{'etanol': {...}, ...} vira uma linha por chave, com a chave em coluna."""
    if not isinstance(dicionario, dict):
        return []
    linhas = []
    for chave, valor in dicionario.items():
        if isinstance(valor, dict):
            linhas.append({campo_chave: chave, **valor})
        else:
            linhas.append({campo_chave: chave, "valor": valor})
    return linhas


def _resumo(resposta: dict[str, Any], chaves: tuple[str, ...]) -> list[dict[str, Any]]:
    linha = {chave: resposta[chave] for chave in chaves if chave in resposta}
    return [linha] if linha else []


def _secoes_e_motivos(
    ferramenta: str, resposta: dict[str, Any]
) -> tuple[list[tuple[str, list[Any]]], list[str]]:
    """Seções exportáveis da resposta e motivos de parcialidade.

    Parcial é o que a própria resposta declara incompleto: falha parcial,
    cidade sem dado, recorte excluído do ranking, lista cortada pelo limite
    pedido ou série mais curta que a pedida. Alerta de amostra pequena não
    torna a exportação parcial — ele viaja na seção Alertas e no aviso.
    """
    secoes: list[tuple[str, list[Any]]] = []
    motivos: list[str] = []

    def secao(nome: str, itens: Any, *, sempre: bool = False) -> None:
        if itens is None:
            itens = []
        if isinstance(itens, dict):
            itens = [itens]
        if itens or sempre:
            secoes.append((nome, list(itens)))

    def falhas() -> None:
        valores = resposta.get("falhas_parciais") or []
        if valores:
            secao("Falhas parciais", _linhas_texto(valores, "falha"))
            motivos.extend(f"falha parcial: {valor}" for valor in valores)

    def alertas() -> None:
        secao("Alertas", _linhas_texto(resposta.get("alertas"), "alerta"))

    def cruzamentos() -> None:
        secao("Cruzamentos sugeridos", resposta.get("cruzamentos_sugeridos"))
        if resposta.get("cruzamento_sugerido"):
            secao("Cruzamento sugerido", [resposta["cruzamento_sugerido"]])

    if "erro" in resposta:
        linha = {"erro": resposta["erro"]}
        for chave in (
            "instrucao", "estado", "alternativa", "arquivo_vigias",
            "arquivo_diario",
        ):
            if resposta.get(chave):
                linha[chave] = resposta[chave]
        secao("Erro", [linha], sempre=True)
        if resposta.get("produto"):
            secao("Produto", [resposta["produto"]])
        if resposta.get("recorte"):
            secao("Recorte", [resposta["recorte"]])
        if resposta.get("referencia"):
            secao("Referência", [resposta["referencia"]])
        if resposta.get("premissas"):
            secao("Premissas", [resposta["premissas"]])
        secao("Produtos sem amostra", resposta.get("produtos_sem_amostra"))
        secao("Lados sem amostra", resposta.get("lados_sem_amostra"))
        if resposta.get("filtro_endereco"):
            secao("Filtro de endereço", [resposta["filtro_endereco"]])
        secao("Sugestões de endereço", resposta.get("sugestoes_endereco"))
        secao("Candidatos", resposta.get("candidatos"))
        secao("Vizinhos de outra UF", resposta.get("vizinhos_outra_uf"))
        secao("Vizinhos sem dado", resposta.get("vizinhos_sem_dado"))
        secao(
            "Cidades da UF na amostra",
            _linhas_texto(resposta.get("cidades_da_uf_na_amostra"), "municipio"),
        )
        secao(
            "Semanas disponíveis",
            _linhas_texto(resposta.get("semanas_disponiveis"), "semana"),
        )
        if resposta.get("disponivel"):
            secao(
                "Disponível",
                _linhas_dict(resposta["disponivel"], "produto"),
            )
        if resposta.get("produtos"):
            secao("Produtos", _linhas_dict(resposta["produtos"], "codigo"))
        if resposta.get("metodo"):
            secao("Método", [{"metodo": resposta["metodo"]}])
        cruzamentos()
        if "Sem base" in str(resposta.get("estado", "")):
            motivos.append("a base de preços ainda não foi gerada")
        else:
            motivos.append("a consulta não retornou o resultado pedido")
        return secoes, motivos

    if ferramenta == "preco_atual":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "produto", "recorte", "semana_referencia", "media",
                    "mediana", "minimo", "maximo", "amostra_postos",
                    "amostra_cidade", "filtro_endereco",
                ),
            ),
            sempre=True,
        )
        secao("Variações", _linhas_dict(resposta.get("variacoes"), "periodo"))
    elif ferramenta == "postos_mais_baratos":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "produto", "recorte", "semana_referencia",
                    "amostra_postos", "amostra_cidade", "retornados",
                    "mediana_cidade", "mais_caro_cidade",
                    "mais_caro_da_amostra", "mediana_trecho",
                    "mais_caro_do_trecho", "filtro_endereco", "observacao",
                ),
            ),
            sempre=True,
        )
        secao("Postos", resposta.get("postos"), sempre=True)
        secao("Sugestões de endereço", resposta.get("sugestoes_endereco"))
        if resposta.get("filtro_endereco") and not resposta.get("amostra_postos"):
            motivos.append(
                "nenhum posto pesquisado na cidade casou com o trecho de "
                "endereço pedido; as sugestões são os bairros e ruas da "
                "amostra"
            )
        if (resposta.get("retornados") or 0) < (resposta.get("amostra_postos") or 0):
            motivos.append(
                f"ranking cortado pelo limite pedido: "
                f"{resposta.get('retornados')} de "
                f"{resposta.get('amostra_postos')} postos da amostra"
            )
    elif ferramenta == "cartao_semanal_cidade":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "produto", "recorte", "semana_referencia", "media",
                    "mediana", "minimo", "maximo", "amostra_postos",
                    "amostra_pequena", "caracteres_cartao",
                    "limite_caracteres_cartao", "observacao",
                ),
            ),
            sempre=True,
        )
        secao(
            "Variação pareada",
            [resposta["variacao_pareada"]]
            if resposta.get("variacao_pareada") else [],
        )
        secao(
            "Cartão compartilhável",
            [{"cartao": resposta.get("cartao_compartilhavel")}],
            sempre=True,
        )
        secao(
            "Posto mais barato pesquisado",
            [resposta["posto_mais_barato"]]
            if resposta.get("posto_mais_barato") else [],
            sempre=True,
        )
    elif ferramenta == "etanol_ou_gasolina":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "recorte", "semana_referencia", "paridade_media",
                    "paridade_minimos", "recomendacao_pelas_medias",
                    "regra_dos_70",
                ),
            ),
            sempre=True,
        )
        secao("Etanol", [resposta["etanol"]] if resposta.get("etanol") else [])
        secao("Gasolina", [resposta["gasolina"]] if resposta.get("gasolina") else [])
        secao("Tanque", [resposta["tanque"]] if resposta.get("tanque") else [])
    elif ferramenta == "botijao_glp":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "produto", "recorte", "semana_referencia", "media",
                    "mediana", "minimo", "maximo", "amostra_postos",
                ),
            ),
            sempre=True,
        )
        secao(
            "Revendas mais baratas",
            resposta.get("revendas_mais_baratas"),
            sempre=True,
        )
        secao(
            "Variações",
            _linhas_dict(
                {
                    "semana_anterior": resposta.get("variacao_semana_anterior"),
                    "ano_anterior": resposta.get("variacao_ano_anterior"),
                },
                "periodo",
            ),
        )
        retornadas = len(resposta.get("revendas_mais_baratas") or [])
        if retornadas < (resposta.get("amostra_postos") or 0):
            motivos.append(
                f"revendas cortadas pelo limite pedido: {retornadas} de "
                f"{resposta.get('amostra_postos')} da amostra"
            )
    elif ferramenta in ("consultar_posto_cnpj", "dossie_posto"):
        secao(
            "Ficha",
            _resumo(
                resposta,
                (
                    "revenda", "bandeira", "bandeira_branca", "cnpj",
                    "endereco", "observacao",
                ),
            ),
            sempre=True,
        )
        secao("Preços atuais", resposta.get("precos_atuais"), sempre=True)
        secao("Histórico recente", resposta.get("historico_recente"))
        if ferramenta == "dossie_posto":
            secao(
                "Presença na base",
                [resposta["presenca_na_base"]]
                if resposta.get("presenca_na_base")
                else [],
            )
            secao("Comparação de bandeira", resposta.get("comparacao_bandeira"))
            for produto, historico in (
                resposta.get("historico_por_produto") or {}
            ).items():
                rotulo = (historico.get("produto") or {}).get("rotulo", produto)
                pontos = [
                    {**ponto, "variacao_no_periodo": historico.get("variacao_no_periodo")}
                    if indice == 0
                    else ponto
                    for indice, ponto in enumerate(historico.get("pontos") or [])
                ]
                secao(f"Histórico — {rotulo}", pontos)
            falhas()
    elif ferramenta == "cobertura_e_metodologia":
        secao(
            "Resumo",
            _resumo(
                resposta,
                ("estado", "semana_vigente", "recorte", "metodo"),
            ),
            sempre=True,
        )
        secao(
            "Semanas na base",
            _linhas_texto(resposta.get("semanas_na_base"), "semana"),
        )
        secao(
            "Cobertura da semana vigente",
            [resposta["cobertura_semana_vigente"]]
            if resposta.get("cobertura_semana_vigente")
            else [],
        )
        secao("Por produto", resposta.get("por_produto"))
        secao(
            "Histórico",
            [resposta["historico"]] if resposta.get("historico") else [],
        )
        secao("Carga", [resposta["carga"]] if resposta.get("carga") else [])
        secao("Produtos", _linhas_dict(resposta.get("produtos"), "codigo"))
        if resposta.get("erro") or "Sem base" in str(resposta.get("estado", "")):
            motivos.append("a base de preços ainda não foi gerada")
    elif ferramenta == "historico_preco":
        secao(
            "Resumo",
            _resumo(
                resposta,
                ("produto", "recorte", "agregacao", "periodo_pedido"),
            ),
            sempre=True,
        )
        secao("Série", resposta.get("serie"), sempre=True)
        secao(
            "Resumo da série",
            [resposta["resumo"]] if resposta.get("resumo") else [],
        )
        if resposta.get("alertas"):
            motivos.append(
                "a série guardada é mais curta que a pedida (ver Alertas)"
            )
    elif ferramenta == "variacao_semana":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "produto", "recorte", "semana_referencia",
                    "semana_comparada", "intervalo_dias", "amostra_minima",
                    "recortes_comparados",
                    "recortes_excluidos_amostra_pequena", "observacao",
                ),
            ),
            sempre=True,
        )
        secao("Maiores altas", resposta.get("maiores_altas"), sempre=True)
        secao("Maiores quedas", resposta.get("maiores_quedas"), sempre=True)
        excluidos = resposta.get("recortes_excluidos_amostra_pequena") or 0
        if excluidos:
            motivos.append(
                f"{excluidos} recorte(s) fora do ranking por amostra "
                "menor que a mínima declarada"
            )
    elif ferramenta == "onde_caiu_o_preco":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "produto", "recorte", "semana_referencia",
                    "semana_comparada", "intervalo_dias",
                    "amostra_minima_cidade", "postos_comparados",
                    "postos_sem_par", "cidades_comparadas",
                    "cidades_excluidas_amostra_pequena",
                    "caracteres_cartao", "limite_caracteres_cartao",
                    "observacao",
                ),
            ),
            sempre=True,
        )
        secao(
            "Cartão compartilhável",
            [{"cartao": resposta.get("cartao_compartilhavel")}],
            sempre=True,
        )
        secao(
            "Cidades — maiores quedas",
            resposta.get("cidades_maiores_quedas"),
            sempre=True,
        )
        secao(
            "Cidades — maiores altas",
            resposta.get("cidades_maiores_altas"),
            sempre=True,
        )
        secao(
            "Revendas — maiores quedas",
            resposta.get("postos_maiores_quedas"),
            sempre=True,
        )
        secao(
            "Revendas — maiores altas",
            resposta.get("postos_maiores_altas"),
            sempre=True,
        )
        excluidas = resposta.get("cidades_excluidas_amostra_pequena") or 0
        if excluidas:
            motivos.append(
                f"{excluidas} cidade(s) fora do ranking por amostra "
                "pareada menor que a mínima declarada"
            )
        if resposta.get("postos_sem_par"):
            motivos.append(
                "revendas presentes em só uma das semanas ficam fora da "
                "comparação pareada"
            )
    elif ferramenta == "comparar_cidades":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "produto", "semana_referencia", "amostra_minima_ranking",
                    "mais_barata_elegivel", "mais_cara_elegivel",
                    "amplitude_entre_elegiveis", "observacao",
                ),
            ),
            sempre=True,
        )
        secao("Cidades", resposta.get("cidades"), sempre=True)
        secao("Cidades sem dado", resposta.get("cidades_sem_dado"))
        secao("Cidades não resolvidas", resposta.get("cidades_nao_resolvidas"))
        falhas()
    elif ferramenta == "ranking_ufs_capitais":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "produto", "recorte", "semana_referencia",
                    "amostra_minima_ranking", "media_nacional_amostra",
                    "observacao",
                ),
            ),
            sempre=True,
        )
        for tipo, ranking in (resposta.get("rankings") or {}).items():
            rotulo = "capitais" if tipo == "capitais" else "UFs"
            secao(f"Ranking — {rotulo}", ranking.get("ranking"), sempre=True)
            secao(
                f"Excluídos por amostra pequena — {rotulo}",
                ranking.get("excluidos_amostra_pequena"),
            )
            extremos = ranking.get("extremos") or {}
            secao(
                f"Extremos — {rotulo}",
                _linhas_dict(extremos, "extremo"),
            )
            excluidos = len(ranking.get("excluidos_amostra_pequena") or [])
            if excluidos:
                motivos.append(
                    f"{excluidos} recorte(s) de {rotulo} fora do ranking "
                    "por amostra menor que a mínima declarada"
                )
        if resposta.get("cidade"):
            secao("Cidade pedida", [resposta["cidade"]])
        falhas()
    elif ferramenta == "dispersao_local":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "produto", "recorte", "semana_referencia", "media",
                    "mediana", "minimo", "maximo", "amostra_postos",
                    "amostra_pequena", "observacao", "motivo_sem_economia",
                ),
            ),
            sempre=True,
        )
        secao(
            "Dispersão",
            [resposta["dispersao"]] if resposta.get("dispersao") else [],
        )
        secao(
            "Posto mais barato",
            [resposta["posto_mais_barato"]]
            if resposta.get("posto_mais_barato")
            else [],
        )
        secao(
            "Posto mais caro",
            [resposta["posto_mais_caro"]] if resposta.get("posto_mais_caro") else [],
        )
        secao(
            "Economia potencial",
            [resposta["economia_potencial"]]
            if resposta.get("economia_potencial")
            else [],
        )
    elif ferramenta == "bandeira_vs_branca":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "produto", "recorte", "semana_referencia",
                    "amostra_minima_ranking", "amostra_postos", "observacao",
                ),
            ),
            sempre=True,
        )
        secao(
            "Bandeira branca",
            [resposta["bandeira_branca"]] if resposta.get("bandeira_branca") else [],
        )
        secao(
            "Bandeiradas",
            [resposta["bandeiradas"]] if resposta.get("bandeiradas") else [],
        )
        secao(
            "Comparação",
            [resposta["comparacao"]] if resposta.get("comparacao") else [],
        )
        secao("Por bandeira", resposta.get("por_bandeira"))
        falhas()
    elif ferramenta == "cesta_mensal":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "recorte", "semana_referencia", "premissas",
                    "paridade_etanol_gasolina", "observacao",
                ),
            ),
            sempre=True,
        )
        secao("Cenários", resposta.get("cenarios"), sempre=True)
        secao(
            "Botijão",
            [resposta["botijao"]] if resposta.get("botijao") else [],
            sempre=True,
        )
        secao("Produtos sem amostra", resposta.get("produtos_sem_amostra"))
        comparacao = resposta.get("comparacao_outra_cidade") or {}
        if comparacao:
            secao(
                "Comparação com outra cidade",
                [
                    {
                        chave: valor
                        for chave, valor in comparacao.items()
                        if chave not in (
                            "cenarios", "botijao", "produtos_sem_amostra",
                            "diferencas_por_cenario", "diferenca_botijao",
                        )
                    }
                ],
            )
            secao(
                "Comparação — cenários",
                comparacao.get("cenarios"),
            )
            secao(
                "Comparação — botijão",
                [comparacao["botijao"]] if comparacao.get("botijao") else [],
            )
            secao(
                "Comparação — produtos sem amostra",
                comparacao.get("produtos_sem_amostra"),
            )
            secao(
                "Comparação — diferenças por cenário",
                comparacao.get("diferencas_por_cenario"),
            )
            secao(
                "Comparação — diferença do botijão",
                [comparacao["diferenca_botijao"]]
                if comparacao.get("diferenca_botijao") else [],
            )
        for periodo, variacao in (resposta.get("variacoes_cesta") or {}).items():
            rotulo = (
                "semana anterior" if periodo == "semana_anterior"
                else "mesmo mês do ano anterior"
            )
            secao(
                f"Variação — {rotulo}",
                [
                    {
                        chave: valor
                        for chave, valor in variacao.items()
                        if chave not in (
                            "cenarios", "botijao", "produtos_sem_amostra",
                            "diferencas_por_cenario", "diferenca_botijao",
                        )
                    }
                ],
            )
            secao(f"Variação — {rotulo} — cenários", variacao.get("cenarios"))
            secao(
                f"Variação — {rotulo} — botijão",
                [variacao["botijao"]] if variacao.get("botijao") else [],
            )
            secao(
                f"Variação — {rotulo} — produtos sem amostra",
                variacao.get("produtos_sem_amostra"),
            )
            secao(
                f"Variação — {rotulo} — diferenças por cenário",
                variacao.get("diferencas_por_cenario"),
            )
            secao(
                f"Variação — {rotulo} — diferença do botijão",
                [variacao["diferenca_botijao"]]
                if variacao.get("diferenca_botijao") else [],
            )
        falhas()
    elif ferramenta == "cesta_combustiveis_da_casa":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "recorte", "semana_referencia", "premissas",
                    "total_disponivel", "total_casa_mediana_rs",
                    "total_casa_mais_barato_rs", "total_casa_rs",
                    "formula_total", "caracteres_cartao",
                    "limite_caracteres_cartao", "observacao",
                ),
            ),
            sempre=True,
        )
        secao(
            "Carro",
            [resposta["carro"]] if resposta.get("carro") else [],
            sempre=True,
        )
        secao(
            "Botijão",
            [resposta["botijao"]] if resposta.get("botijao") else [],
            sempre=True,
        )
        secao("Produtos sem amostra", resposta.get("produtos_sem_amostra"))
        for periodo, variacao in (resposta.get("variacoes") or {}).items():
            rotulo = (
                "semana anterior" if periodo == "semana_anterior"
                else "mês anterior"
            )
            secao(
                f"Variação — {rotulo}",
                [
                    {
                        chave: valor
                        for chave, valor in variacao.items()
                        if chave not in (
                            "carro", "botijao", "produtos_sem_amostra",
                        )
                    }
                ],
                sempre=True,
            )
            secao(
                f"Variação — {rotulo} — carro",
                [variacao["carro"]] if variacao.get("carro") else [],
            )
            secao(
                f"Variação — {rotulo} — botijão",
                [variacao["botijao"]] if variacao.get("botijao") else [],
            )
            secao(
                f"Variação — {rotulo} — produtos sem amostra",
                variacao.get("produtos_sem_amostra"),
            )
        secao(
            "Cartão compartilhável",
            [{"cartao": resposta.get("cartao_compartilhavel")}],
            sempre=True,
        )
        falhas()
    elif ferramenta == "custo_da_viagem_familia":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "produto", "semana_referencia", "premissas",
                    "diferenca_destino_menos_origem", "caracteres_cartao",
                    "limite_caracteres_cartao", "observacao",
                ),
            ),
            sempre=True,
        )
        secao(
            "Origem",
            [resposta["origem"]] if resposta.get("origem") else [],
            sempre=True,
        )
        secao(
            "Destino",
            [resposta["destino"]] if resposta.get("destino") else [],
            sempre=True,
        )
        secao(
            "Cartão compartilhável",
            [{"cartao": resposta.get("cartao_compartilhavel")}],
            sempre=True,
        )
        falhas()
    elif ferramenta == "vale_a_pena_desviar":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "produto", "recorte", "semana_referencia",
                    "amostra_postos", "amostra_cidade", "retornados",
                    "mediana_cidade", "referencia", "premissas",
                    "filtro_endereco", "observacao",
                ),
            ),
            sempre=True,
        )
        secao("Postos avaliados", resposta.get("postos"), sempre=True)
        secao("Sugestões de endereço", resposta.get("sugestoes_endereco"))
        if resposta.get("filtro_endereco") and not resposta.get("amostra_postos"):
            motivos.append(
                "nenhum posto pesquisado na cidade casou com o trecho de "
                "endereço pedido; nenhum candidato foi avaliado e as "
                "sugestões são os bairros e ruas da amostra"
            )
        if (resposta.get("retornados") or 0) < (resposta.get("amostra_postos") or 0):
            motivos.append(
                f"candidatos cortados pelo limite pedido: "
                f"{resposta.get('retornados')} de "
                f"{resposta.get('amostra_postos')} postos da amostra"
            )
    elif ferramenta == "alinhamento_de_precos_cidade":
        secao(
            "Resumo",
            _resumo(
                resposta,
                ("recorte", "semana_referencia", "semanas_pedidas", "observacao"),
            ),
            sempre=True,
        )
        for dados in resposta.get("produtos") or []:
            rotulo = (dados.get("produto") or {}).get("rotulo", "produto")
            secao(f"Atual — {rotulo}", [dados.get("atual") or {}], sempre=True)
            secao(f"Série semanal — {rotulo}", dados.get("serie_semanal"))
            secao(
                f"Semanas sem dado — {rotulo}",
                _linhas_texto(dados.get("semanas_sem_dado_na_serie"), "semana"),
            )
            if dados.get("comparacao_uf"):
                secao(f"Comparação com a UF — {rotulo}", [dados["comparacao_uf"]])
            secao(
                f"Cidades de comparação — {rotulo}",
                dados.get("cidades_comparacao"),
            )
        falhas()
    elif ferramenta == "fronteira_de_preco":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "produto", "recorte", "semana_referencia",
                    "semanas_pedidas", "observacao",
                ),
            ),
            sempre=True,
        )
        secao("Vizinhos de outra UF", resposta.get("vizinhos_outra_uf"))
        for par in resposta.get("pares") or []:
            vizinha = par.get("vizinha") or {}
            rotulo = f"{vizinha.get('municipio', 'vizinha')}/{vizinha.get('uf', '')}"
            secao(f"Par — {rotulo} — cidade", [par.get("cidade") or {}], sempre=True)
            secao(f"Par — {rotulo} — vizinha", [vizinha], sempre=True)
            secao(
                f"Par — {rotulo} — diferença",
                [
                    {
                        "diferenca_mediana_vizinha_menos_cidade": par.get(
                            "diferenca_mediana_vizinha_menos_cidade"
                        ),
                        "diferenca_minimo_vizinha_menos_cidade": par.get(
                            "diferenca_minimo_vizinha_menos_cidade"
                        ),
                        "lado_mais_barato_mediana": par.get(
                            "lado_mais_barato_mediana"
                        ),
                        "persistencia": par.get("persistencia"),
                        "economia_por_tanque": par.get("economia_por_tanque"),
                        "motivo_sem_economia": par.get("motivo_sem_economia"),
                    }
                ],
                sempre=True,
            )
            secao(f"Par — {rotulo} — série semanal", par.get("serie_semanal"))
        secao("Vizinhos sem dado", resposta.get("vizinhos_sem_dado"))
        falhas()
    elif ferramenta in ("criar_vigia", "apagar_vigia"):
        chave = "vigia_criada" if ferramenta == "criar_vigia" else "vigia_apagada"
        secao(
            "Vigia",
            [resposta[chave]] if resposta.get(chave) else [],
            sempre=True,
        )
        secao(
            "Resumo",
            _resumo(
                resposta,
                ("total_vigias", "arquivo_vigias", "observacao"),
            ),
            sempre=True,
        )
    elif ferramenta == "listar_vigias":
        secao("Vigias", resposta.get("vigias"), sempre=True)
        secao(
            "Resumo",
            _resumo(
                resposta,
                ("total_vigias", "arquivo_vigias", "observacao"),
            ),
            sempre=True,
        )
    elif ferramenta == "conferir_vigias":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "semana_referencia", "avisos_novos",
                    "marcado_como_visto", "total_vigias",
                    "arquivo_vigias", "observacao",
                ),
            ),
            sempre=True,
        )
        secao("Conferências", resposta.get("conferencias"), sempre=True)
        secao("Vigias sem amostra", resposta.get("vigias_sem_amostra"))
        if resposta.get("vigias_sem_amostra"):
            motivos.append(
                "vigia(s) sem amostra na semana de referência: "
                "cruzamento não pôde ser conferido, sem estimativa"
            )
    elif ferramenta == "resumo_semanal_da_familia":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "recorte", "semana_referencia",
                    "produtos_acompanhados", "caracteres_cartao",
                    "limite_caracteres_cartao", "observacao",
                ),
            ),
            sempre=True,
        )
        secao(
            "Cartão compartilhável",
            [{"cartao": resposta.get("cartao_compartilhavel")}],
            sempre=True,
        )
        vigias_bloco = resposta.get("vigias") or {}
        secao(
            "Vigias — resumo",
            [
                {
                    chave: valor
                    for chave, valor in vigias_bloco.items()
                    if chave not in ("conferencias", "vigias_sem_amostra")
                }
            ],
            sempre=True,
        )
        secao(
            "Vigias — conferências",
            vigias_bloco.get("conferencias"),
            sempre=True,
        )
        secao(
            "Vigias sem amostra",
            vigias_bloco.get("vigias_sem_amostra"),
        )
        cesta_bloco = resposta.get("cesta") or {}
        secao(
            "Cesta — premissas",
            [cesta_bloco["premissas"]] if cesta_bloco.get("premissas") else [],
            sempre=True,
        )
        secao("Cesta — cenários", cesta_bloco.get("cenarios"), sempre=True)
        secao(
            "Cesta — botijão",
            [cesta_bloco["botijao"]] if cesta_bloco.get("botijao") else [],
            sempre=True,
        )
        secao(
            "Produtos sem amostra",
            cesta_bloco.get("produtos_sem_amostra"),
        )
        variacao = resposta.get("variacao_pareada_cesta") or {}
        secao(
            "Variação pareada da cesta — resumo",
            [
                {
                    chave: valor
                    for chave, valor in variacao.items()
                    if chave not in ("por_cenario", "botijao")
                }
            ],
            sempre=True,
        )
        secao(
            "Variação pareada da cesta — por cenário",
            variacao.get("por_cenario"),
            sempre=True,
        )
        secao(
            "Variação pareada da cesta — botijão",
            [variacao["botijao"]] if variacao.get("botijao") else [],
        )
        extremos = resposta.get("maior_queda_e_alta") or {}
        secao(
            "Maior queda e maior alta — resumo",
            [
                {
                    chave: valor
                    for chave, valor in extremos.items()
                    if chave
                    not in ("maior_queda", "maior_alta", "por_produto")
                }
            ],
            sempre=True,
        )
        secao(
            "Maior queda pareada",
            [extremos["maior_queda"]] if extremos.get("maior_queda") else [],
        )
        secao(
            "Maior alta pareada",
            [extremos["maior_alta"]] if extremos.get("maior_alta") else [],
        )
        secao(
            "Extremos — amostra pareada por produto",
            extremos.get("por_produto"),
        )
        economia = resposta.get("economia_estimada") or {}
        secao(
            "Economia estimada — fórmula e limites",
            [
                {
                    "formula": economia.get("formula"),
                    "limites": economia.get("limites"),
                }
            ],
            sempre=True,
        )
        secao(
            "Economia estimada — por cenário",
            economia.get("por_cenario"),
            sempre=True,
        )
        falhas()
    elif ferramenta in ("registrar_abastecimento", "remover_abastecimento"):
        chave = (
            "abastecimento_registrado"
            if ferramenta == "registrar_abastecimento"
            else "abastecimento_removido"
        )
        secao(
            "Abastecimento",
            [resposta[chave]] if resposta.get(chave) else [],
            sempre=True,
        )
        secao(
            "Resumo",
            _resumo(
                resposta,
                ("total_registros", "arquivo_diario", "observacao"),
            ),
            sempre=True,
        )
    elif ferramenta == "listar_abastecimentos":
        secao("Abastecimentos", resposta.get("abastecimentos"), sempre=True)
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "ordenacao", "filtros", "total_registros",
                    "total_filtrados", "retornados", "truncado",
                    "arquivo_diario", "observacao",
                ),
            ),
            sempre=True,
        )
        if resposta.get("truncado"):
            motivos.append(
                "lista cortada pelo limite pedido: "
                f"{resposta.get('retornados')} de "
                f"{resposta.get('total_filtrados')} abastecimentos "
                "filtrados"
            )
    elif ferramenta == "diario_do_meu_carro":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "arquivo_diario", "total_registros",
                    "periodo_registrado", "caracteres_cartao",
                    "limite_caracteres_cartao", "observacao",
                ),
            ),
            sempre=True,
        )
        secao(
            "Gasto do mês",
            [resposta["gasto_mes"]] if resposta.get("gasto_mes") else [],
            sempre=True,
        )
        secao(
            "Gasto do mês — por combustível",
            (resposta.get("gasto_mes") or {}).get("por_combustivel"),
        )
        secao("Gasto por mês", resposta.get("gasto_por_mes"))
        consumo = resposta.get("consumo") or {}
        secao(
            "Consumo — por combustível",
            consumo.get("por_combustivel"),
            sempre=True,
        )
        secao(
            "Consumo — intervalos válidos",
            consumo.get("intervalos_validos"),
            sempre=True,
        )
        secao(
            "Consumo — intervalos descartados",
            consumo.get("intervalos_descartados"),
        )
        secao(
            "Custo por km registrado",
            [resposta["custo_por_km_registrado"]]
            if resposta.get("custo_por_km_registrado") else [],
            sempre=True,
        )
        secao(
            "Paridade etanol × gasolina",
            [resposta["paridade_etanol_gasolina"]]
            if resposta.get("paridade_etanol_gasolina") else [],
            sempre=True,
        )
        comparacao = resposta.get("comparacao_anp") or {}
        secao(
            "Comparação ANP",
            [
                {
                    chave: valor
                    for chave, valor in comparacao.items()
                    if chave not in ("gasolina", "etanol")
                }
            ],
            sempre=True,
        )
        secao(
            "Comparação ANP — gasolina",
            [comparacao["gasolina"]] if comparacao.get("gasolina") else [],
        )
        secao(
            "Comparação ANP — etanol",
            [comparacao["etanol"]] if comparacao.get("etanol") else [],
        )
        secao(
            "Cartão compartilhável",
            [{"cartao": resposta.get("cartao_compartilhavel")}],
            sempre=True,
        )
        falhas()
    elif ferramenta == "raio_x_cidade":
        secao(
            "Resumo",
            _resumo(
                resposta,
                (
                    "recorte", "semana_referencia", "resumo_medias",
                    "paridade_etanol_gasolina", "observacao",
                ),
            ),
            sempre=True,
        )
        for produto, dados in (resposta.get("produtos") or {}).items():
            rotulo = (dados.get("produto") or {}).get("rotulo", produto)
            resumo = {
                chave: valor
                for chave, valor in dados.items()
                if chave != "mais_baratos"
            }
            secao(f"Produto — {rotulo}", [resumo])
            secao(f"Mais baratos — {rotulo}", dados.get("mais_baratos"))
        falhas()
    elif ferramenta == "preco_governo_vs_bomba":
        secao(
            "Resumo",
            [{"comparavel": resposta.get("comparavel")}],
            sempre=True,
        )
        secao(
            "Mercado (ANP)",
            [resposta["mercado"]] if resposta.get("mercado") else [],
        )
        secao(
            "Governo (informado)",
            [resposta["governo"]] if resposta.get("governo") else [],
        )
        secao(
            "Critérios de comparabilidade",
            resposta.get("criterios_comparabilidade"),
            sempre=True,
        )
        if resposta.get("comparacao"):
            secao("Comparação", [resposta["comparacao"]])
        secao(
            "Motivos da recusa",
            _linhas_texto(resposta.get("motivos_recusa"), "motivo"),
        )
        if resposta.get("instrucao"):
            secao("Instrução", [{"instrucao": resposta["instrucao"]}])
        secao("Ressalvas", _linhas_texto(resposta.get("ressalvas"), "ressalva"))
        if not resposta.get("comparavel"):
            motivos.append(
                "comparação recusada: sem número de diferença, pelos "
                "critérios declarados"
            )
    else:  # ferramenta futura: nenhuma parte da resposta se perde
        resumo = {
            chave: valor
            for chave, valor in resposta.items()
            if chave not in ("fonte", "alertas", "falhas_parciais")
            and not isinstance(valor, list)
        }
        secao("Resumo", [resumo] if resumo else [], sempre=True)
        for chave, valor in resposta.items():
            if isinstance(valor, list) and chave not in (
                "alertas",
                "falhas_parciais",
            ):
                secao(chave, valor)
        falhas()

    alertas()
    cruzamentos()
    return secoes, motivos


def exportar(
    ferramenta: str,
    parametros: dict[str, Any] | None,
    resposta: dict[str, Any],
    formato: str,
) -> dict[str, Any]:
    """Resposta exportável: conteúdo pronto, parcialidade e fonte declaradas.

    O envelope segue o padrão do irmão: ``formato``, ``registros`` (linhas
    exportadas, somando as seções), ``parcial``, ``conteudo`` e, quando
    parcial, ``aviso`` — o mesmo aviso que vai dentro do conteúdo, para o
    relatório colado num documento não perder a ressalva.
    """
    formato_ok = normalizar_formato(formato)
    secoes, motivos = _secoes_e_motivos(ferramenta, resposta)
    avisos = list(motivos)
    for alerta in resposta.get("alertas") or []:
        if alerta not in avisos:
            avisos.append(str(alerta))
    aviso = ". ".join(
        parte[:1].upper() + parte[1:] for parte in avisos if parte
    )
    if aviso and not aviso.endswith("."):
        aviso += "."
    fonte = resposta.get("fonte")
    parametros_limpos = {
        chave: valor
        for chave, valor in (parametros or {}).items()
        if valor is not None
    }
    if formato_ok == "csv":
        conteudo = para_csv_secoes(secoes, fonte, aviso or None)
    else:
        conteudo = para_markdown_secoes(
            TITULOS.get(ferramenta, "Preço na Bomba — relatório da consulta"),
            parametros_limpos,
            secoes,
            fonte,
            aviso or None,
        )
    saida: dict[str, Any] = {
        "formato": formato_ok,
        "registros": sum(len(itens) for _, itens in secoes),
        "parcial": bool(motivos),
        "conteudo": conteudo,
    }
    if aviso:
        saida["aviso"] = aviso
    if fonte:
        saida["fonte"] = fonte
    return saida
