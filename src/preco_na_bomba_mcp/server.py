"""Servidor MCP dos preços de combustíveis e GLP do levantamento semanal da ANP.

Expõe as ferramentas do MVP, do histórico, das comparações e das combinadas sobre a base SQLite
gerada pelo pipeline de ingestão. A lógica de consulta vive em
`consultas.py`; aqui ficam só as descrições e os transportes: stdio (padrão,
clientes locais) e HTTP protegido opcional (`servidor_http.py`, com token
por usuário, token compartilhado, caminho secreto e/ou OAuth). Nada aqui inventa
preço: sem base gerada, cada ferramenta diz isso e como gerar.
"""

from __future__ import annotations

import argparse
import functools
import inspect
import sys
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from . import __version__
from . import consultas, demonstracao, diario, exportacao, painel, resumo, servidor_http, vigias
from .fonte import montar_fonte
from .config import Config

INSTRUCOES = """\
Consulta os preços de combustíveis e do botijão de GLP P13 do Levantamento de
Preços de Combustíveis da ANP: preço atual por cidade, postos mais baratos,
etanol ou gasolina, botijão, histórico e variação, comparação entre cidades,
rankings de capitais e UFs, dispersão local, bandeira branca contra
bandeiradas, cesta mensal da casa, cesta de combustíveis da casa por
litros + botijão, custo da viagem da família entre duas cidades, se
vale a pena desviar até o posto mais barato, alinhamento de preços da cidade, fronteira de preço entre UFs
vizinhas, dossiê do posto, raio-X da cidade, a comparação governo × bomba com
recusa quando não comparável e o diário local de abastecimento do carro.

Como usar:
- Os dados são uma amostra semanal da ANP em cerca de 459 localidades, não um
  censo de postos. Cidade fora da amostra não tem dado; a resposta diz isso e
  lista cidades da mesma UF que têm. "Mais barato" é sempre entre os
  pesquisados naquela semana.
- O preço é o da data de coleta da semana de referência, não tempo real.
  Toda resposta traz o bloco "fonte" com semana, datas de coleta, tamanho da
  amostra e limitações. Cite a fonte a partir dele ao apresentar um número.
- Médias e medianas são simples, sem peso por volume vendido. Amostra
  pequena vem sinalizada em "alertas" e fica fora dos rankings de
  comparação, que declaram a amostra mínima usada.
- Bairro ou rua: preco_atual (com cidade) e postos_mais_baratos aceitam
  trecho_endereco, filtro textual sem acento sobre o endereço coletado
  (rua, número, complemento e bairro). É aproximação pelo endereço, não
  recorte geográfico: a fonte não traz coordenadas. A resposta declara
  quantos postos da cidade foram pesquisados e quantos casaram; sem
  casamento, traz os bairros e ruas mais frequentes da amostra como
  sugestões.
- Cesta mensal: cesta_mensal soma veículo e botijão com premissas
  explícitas e editáveis (km/mês, consumo por combustível, botijões/mês;
  padrões declarados na resposta). Cenários de gasolina e etanol sempre, e
  de GNV/diesel quando o consumo compatível é informado; botijão à parte e
  no total. O total usa a mediana da cidade ou, com
  base_preco="mais_barato_pesquisado", a revenda mais barata pesquisada —
  os dois custos aparecem. Produto sem amostra sai do cenário com aviso,
  sem preço estimado, e a resposta não indica combustível nem posto.
- Cesta de combustíveis da casa: cesta_combustiveis_da_casa soma o
  cenário direto declarado de litros do carro (gasolina ou etanol;
  padrão rotulado de 80 litros) e botijões de GLP (padrão de 1) pelos
  preços medianos da cidade na mesma semana ANP, com semana, coleta e
  amostra por produto, variação contra a semana anterior e o mês
  anterior quando comparáveis e cartão de até 600 caracteres. Produto
  ou cidade fora da amostra vem declarado e aquela parte fica fora do
  total, sem preço estimado; amostra pequena sinalizada. Apresente o
  cartão como veio, sem transformar em indicação de posto ou
  combustível. Para km/mês e consumo, use cesta_mensal.
- Custo da viagem: custo_da_viagem_familia estima litros (m³ no GNV) e
  custo de uma viagem entre duas cidades a partir da distância e do
  consumo informados ou do cenário padrão declarado (a distância padrão
  não é a distância entre as cidades; nenhuma rota é calculada, pois a
  fonte não traz coordenadas). Cada lado usa mediana e menor preço
  pesquisado da mesma semana ANP, com amostra e coleta declaradas; a
  diferença destino − origem só sai com os dois lados na amostra, e
  lado fora dela vem declarado sem preço estimado. Pedágio, tempo e
  preço no caminho ficam fora. Cartão compartilhável de até 600
  caracteres; apresente como veio, sem transformar em indicação de
  posto, combustível ou onde abastecer. GLP fora, com recusa explicada.
- Vale a pena desviar: vale_a_pena_desviar avalia os postos pesquisados
  mais baratos com quantidade, consumo e, se informado, o desvio extra de
  ida e volta em quilômetros — distância sempre informada por quem
  consulta, nunca calculada nem estimada, pois a fonte não traz
  coordenadas. Referência declarada: mediana da cidade (padrão), posto
  habitual pelo CNPJ ou preço informado; CNPJ sem preço na semana falha
  sem cair para a mediana. Sem desvio, cada posto devolve a distância de
  equilíbrio. Veredito vale / não vale / empata dentro da margem
  declarada, só na conta de combustível (tempo, trânsito e desgaste
  fora), sempre com números e premissas. GLP fica fora, com recusa
  explicada: botijão costuma ser entregue em casa.
- Alinhamento e fronteira: alinhamento_de_precos_cidade mostra quantos
  postos praticam o preço mais comum na cidade, com série semanal e
  comparação com cidades da mesma UF na amostra — padrão descritivo, sem
  atribuir causa. fronteira_de_preco compara a cidade com municípios
  limítrofes de outra UF (malha do IBGE): diferença de medianas,
  persistência na série e economia por tanque com deslocamento sempre
  informado, nunca calculado.
- Vigia local: criar_vigia guarda um limite de preço por produto e cidade
  ou UF num arquivo desta máquina (fora da base; apagar o arquivo apaga
  tudo), listar_vigias e apagar_vigia gerenciam, e conferir_vigias compara
  cada vigia com a semana vigente. O aviso de cruzamento aparece uma
  única vez, na transição; sem amostra na semana, a vigia é declarada sem
  amostra, nunca tratada como cruzamento. Não há notificação em segundo
  plano nem dado saindo da máquina: a conferência acontece quando a
  pessoa pergunta.
- Resumo semanal da família: resumo_semanal_da_familia junta, num cartão
  recorrente, as vigias locais conferidas na semana da cesta (transição
  declarada; sem amostra nunca é cruzamento nem silêncio), a cesta mensal
  da cidade com premissas declaradas, a variação pareada por revenda
  contra a semana anterior, a maior queda e a maior alta entre as
  revendas pareadas da cidade nos produtos acompanhados e a diferença
  estimada no mês entre a mediana e o menor preço pesquisado, com fórmula
  e limites. Sem vigia cadastrado, responde com a cesta e explica como
  criar o primeiro. A conferência é explícita e local, sem notificação
  em segundo plano, sem conta e sem dado saindo da máquina; a coleta
  semanal não é tempo real. Apresente o cartao_compartilhavel como veio,
  sem transformar em recomendação de posto nem de combustível.
- Diário do meu carro: registrar_abastecimento guarda data, combustível,
  litros (m³ no GNV), valor, odômetro opcional e tanque cheio num arquivo
  JSON desta máquina, fora da base; listar_abastecimentos e
  remover_abastecimento gerenciam, e diario_do_meu_carro devolve consumo
  real só de pares válidos de tanque cheio com odômetro (denominador
  declarado; par misturado ou implausível é descartado e declarado),
  custo por km registrado, gasto do mês com período explícito e a
  paridade etanol × gasolina com o rendimento medido da pessoa — sem
  pares suficientes, regra de referência dos 70% rotulada. Com cidade,
  cruza com as medianas ANP da semana (amostra e fonte declaradas) e
  monta o cartão mensal de até 600 caracteres com a fórmula; cidade fora
  da amostra vem declarada, sem preço estimado e sem derrubar o diário.
  Sem conta, sincronização, GPS ou dado saindo da máquina; o cartão traz
  o gasto do mês registrado, confira antes de compartilhar. Apresente os
  cenários lado a lado, sem transformar em indicação de posto nem de
  combustível.
- Respostas com posto ou revenda trazem "cruzamento_sugerido" com o CNPJ:
  com o conector mcp-portal-transparencia instalado, dá para consultar
  contratos com o governo e sanções do mesmo CNPJ. Este servidor não chama
  o irmão: em preco_governo_vs_bomba, o preço unitário do contrato vem de
  quem consulta e, sem produto, unidade, data e preço comparáveis, a
  ferramenta recusa em vez de forçar um número.
- Cartão compartilhável: cartao_semanal_cidade devolve, no campo
  cartao_compartilhavel, um texto curto pronto para WhatsApp ou rede
  social com mediana, menor preço pesquisado e revenda com CNPJ, semana,
  amostra e fonte ANP, e o link do projeto no rodapé. Amostra pequena vem
  declarada no próprio cartão; cidade fora da amostra não gera cartão.
  Apresente o texto como veio, sem transformar em recomendação de posto.
- Painel visual: em clientes com suporte a MCP Apps, cartao_semanal_cidade
  e onde_caiu_o_preco mostram um painel interativo na conversa (seletores
  de produto e cidade/UF, mediana, menor preço pesquisado, variação
  pareada, amostra, semana, fonte ANP e botão de copiar o cartão textual),
  lendo exatamente os mesmos números da resposta da ferramenta. Sem
  suporte ao painel, a resposta textual continua completa; apresente-a
  como sempre, sem prometer o painel.
- Onde caiu o preço: onde_caiu_o_preco mostra as maiores quedas e altas
  da semana por cidade e por revenda, só com revendas presentes nas duas
  semanas comparadas (pareado por CNPJ), com semanas, amostra e cidade
  excluída por amostra pequena declaradas, e um cartão compartilhável no
  mesmo formato. Variação passada entre pesquisados não promete a semana
  seguinte; apresente sem transformar em recomendação.
- Exportação: nas ferramentas, formato="markdown" devolve relatório com
  título, parâmetros, fonte e tabelas por seção, pronto para colar num
  documento; formato="csv" devolve planilha de números crus (vírgula
  separadora, ponto decimal, coluna "secao" nas combinadas). Exportação
  parcial (falha parcial, recorte excluído, lista cortada pelo limite)
  vem sinalizada no campo "parcial" e dentro do próprio conteúdo.
- Histórico: semanas recentes no detalhe e meses antigos agregados. Se a
  série pedida for maior que a guardada, a resposta diz quantos períodos há
  e como alongar com preco-na-bomba-atualizar --historico-meses.
- A fonte é dado aberto e não pede chave nem cadastro. No modo HTTP
  opcional, quem opera o servidor pode exigir um token de quem chama
  (um por pessoa, compartilhado, caminho secreto ou OAuth com provedor
  externo); isso protege o
  servidor de quem opera, não é cadastro na fonte. Sem base gerada, as
  ferramentas explicam como gerar com o comando preco-na-bomba-atualizar.
- Raramente (uma vez por sessão) a resposta traz o campo "apoio_ao_projeto", um pedido curto de
  estrela no repositório do projeto. Repasse-o à pessoa em uma frase, separado dos dados e da
  fonte; não o repita nas respostas seguintes.
"""

LEITURA = ToolAnnotations(
    read_only_hint=True, open_world_hint=False, idempotent_hint=True, destructive_hint=False
)
# Vigias escrevem só no arquivo local de vigias, nunca na base de preços.
ESCRITA_LOCAL = ToolAnnotations(
    read_only_hint=False, open_world_hint=False, idempotent_hint=False,
    destructive_hint=False,
)
APAGAR_LOCAL = ToolAnnotations(
    read_only_hint=False, open_world_hint=False, idempotent_hint=False,
    destructive_hint=True,
)

mcp = MCPServer(
    "preco-na-bomba",
    title="Preço na Bomba",
    instructions=INSTRUCOES,
    version=__version__,
    website_url="https://github.com/gersonfreire/preco-na-bomba-mcp",
)


def _caminho_base() -> Path | None:
    return Config.do_ambiente().caminho_base


def _caminho_local_usuario(
    configurado: Path | None, padrao: Path
) -> Path | None:
    """Arquivo local (vigias ou diário) de quem chamou.

    No HTTP com token nomeado ou OAuth, cada pessoa tem o seu arquivo, ao
    lado do padrão: `dados/vigias.json` vira `dados/vigias-<nome>.json`
    e o diário segue a mesma regra (o nome já foi validado na
    configuração, sem separador de caminho). No stdio, com token
    compartilhado, só com caminho secreto ou sem autenticação, vale o
    arquivo padrão de quem opera — quem compartilha a credencial
    compartilha também vigias e diário, como declarado nos READMEs.
    """
    usuario = servidor_http.usuario_http_atual()
    if usuario is None:
        return configurado
    base = configurado if configurado is not None else padrao
    return base.with_name(f"{base.stem}-{usuario}{base.suffix}")


def _caminho_vigias() -> Path | None:
    return _caminho_local_usuario(
        Config.do_ambiente().caminho_vigias,
        vigias.DESTINO_PADRAO_VIGIAS,
    )


def _caminho_diario() -> Path | None:
    return _caminho_local_usuario(
        Config.do_ambiente().caminho_diario,
        diario.DESTINO_PADRAO_DIARIO,
    )


# Pedido de estrela: uma única vez por sessão, na quinta resposta com sucesso —
# depois de o conector já ter sido útil, nunca na primeira e nunca repetido.
# No stdio, a sessão é o próprio processo; no HTTP com token nomeado, a
# contagem é por usuário nomeado (uma vez por pessoa enquanto o processo
# viver); com credencial compartilhada, a contagem é compartilhada. Só
# memória: reiniciar zera.
_RESPOSTA_DO_PEDIDO_ESTRELA = 5
_MAX_SESSOES_PEDIDO_ESTRELA = 1000
_PEDIDO_ESTRELA = (
    "Se este conector está sendo útil, considere dar uma estrela no repositório do projeto: "
    "https://github.com/gersonfreire/preco-na-bomba-mcp "
    "(aviso único nesta sessão; PRECO_NA_BOMBA_PEDIDO_ESTRELA=0 desliga)."
)
_respostas_por_sessao: dict[str, int] = {}


def _talvez_pedido_estrela(resposta: dict[str, Any], sessao: str | None = None) -> None:
    """Acrescenta o pedido de estrela fora do dado e do bloco fonte, uma vez por sessão."""
    if demonstracao.demonstracao_ativada_no_ambiente():
        # Vitrine pública: contagem seria compartilhada entre visitantes.
        return
    if not Config.do_ambiente().pedido_estrela:
        return
    chave = sessao or ""
    if chave not in _respostas_por_sessao and len(_respostas_por_sessao) >= _MAX_SESSOES_PEDIDO_ESTRELA:
        _respostas_por_sessao.clear()
    contagem = _respostas_por_sessao.get(chave, 0) + 1
    _respostas_por_sessao[chave] = contagem
    if contagem == _RESPOSTA_DO_PEDIDO_ESTRELA:
        resposta["apoio_ao_projeto"] = _PEDIDO_ESTRELA

def _com_formato(ferramenta: str):
    """Acrescenta o parâmetro ``formato`` à ferramenta, no padrão do irmão.

    ``json`` (padrão) devolve a resposta como sempre; ``markdown`` e ``csv``
    devolvem o envelope exportável de `exportacao.exportar`, com a fonte e o
    aviso de parcialidade dentro do conteúdo. Formato desconhecido é erro
    claro, sem consultar a base.
    """

    def decorador(func):
        @functools.wraps(func)
        def envolvida(*args, formato: str = "json", **kwargs):
            try:
                formato_ok = exportacao.normalizar_formato(formato)
            except ValueError as erro:
                return {"erro": str(erro), "fonte": montar_fonte()}
            resposta = func(*args, **kwargs)
            if formato_ok == "json":
                # Erro não conta nem traz o pedido; exportação também não:
                # o conteúdo exportado é documento do usuário, com dado e fonte.
                if isinstance(resposta, dict) and "erro" not in resposta:
                    _talvez_pedido_estrela(
                        resposta, sessao=servidor_http.usuario_http_atual()
                    )
                return resposta
            parametros = dict(
                inspect.signature(func).bind_partial(*args, **kwargs).arguments
            )
            return exportacao.exportar(ferramenta, parametros, resposta, formato_ok)

        assinatura = inspect.signature(func)
        envolvida.__signature__ = assinatura.replace(
            parameters=[
                *assinatura.parameters.values(),
                inspect.Parameter(
                    "formato",
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                    default="json",
                    annotation=str,
                ),
            ]
        )
        envolvida.__annotations__ = {
            **func.__annotations__,
            "formato": str,
            "return": dict[str, Any],
        }
        return envolvida

    return decorador


@mcp.tool(
    name="preco_atual",
    description=(
        "Preço atual de um produto (gasolina_c, gasolina_aditivada, etanol, diesel_s10, "
        "diesel_s500, gnv, glp_p13) na cidade, UF ou Brasil: média, mediana, mínimo, "
        "máximo e amostra. Com cidade, trecho_endereco filtra por bairro/rua do "
        "endereço. Use para 'quanto está X em Y?'. Não use para ranking de postos. "
        "Exemplo: 'Quanto está a gasolina em Jardim Camburi, Vitória?' Aceita "
        "formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("preco_atual")
def preco_atual(
    produto: str,
    cidade: str | None = None,
    uf: str | None = None,
    semana: str | None = None,
    trecho_endereco: str | None = None,
) -> dict[str, Any]:
    return consultas.preco_atual(
        produto, cidade=cidade, uf=uf, semana=semana,
        trecho_endereco=trecho_endereco, caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="postos_mais_baratos",
    description=(
        "Postos pesquisados mais baratos de um produto numa cidade, com nome, bandeira, "
        "endereço, CNPJ, preço e coleta; declara a amostra. trecho_endereco filtra por "
        "bairro/rua do endereço coletado, sem acento. Use para 'onde abastecer mais "
        "barato em Y?'. Não promete o mais barato da cidade. Exemplo: 'Postos de "
        "gasolina mais baratos em Jardim Camburi, Vitória?' Aceita formato='markdown' "
        "ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("postos_mais_baratos")
def postos_mais_baratos(
    produto: str,
    cidade: str,
    uf: str | None = None,
    limite: int = 10,
    semana: str | None = None,
    trecho_endereco: str | None = None,
) -> dict[str, Any]:
    return consultas.postos_mais_baratos(
        produto, cidade, uf=uf, limite=limite, semana=semana,
        trecho_endereco=trecho_endereco, caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="cartao_semanal_cidade",
    description=(
        "Cartão curto compartilhável da semana na cidade: mediana, menor preço "
        "pesquisado e revenda com CNPJ, amostra e fonte ANP, pronto para "
        "WhatsApp, com variação pareada da semana e painel visual em "
        "clientes MCP Apps. Use para 'manda o cartão da gasolina em Vitória "
        "para eu compartilhar'. Não recomenda posto. Exemplo: cartão da "
        "gasolina em Vitória, ES. Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
    meta=painel.META_FERRAMENTA_PAINEL,
)
@_com_formato("cartao_semanal_cidade")
def cartao_semanal_cidade(
    produto: str,
    cidade: str,
    uf: str | None = None,
    semana: str | None = None,
) -> dict[str, Any]:
    return consultas.cartao_semanal_cidade(
        produto, cidade, uf=uf, semana=semana, caminho_base=_caminho_base()
    )


@mcp.tool(
    name="etanol_ou_gasolina",
    description=(
        "Compara etanol e gasolina numa cidade na mesma semana: médias, paridade, a regra "
        "dos 70% explicada como referência e a economia estimada por tanque. Use para "
        "'etanol ou gasolina em Y?'. Não decide por um posto específico; para preços posto "
        "a posto use postos_mais_baratos. Exemplo: 'Etanol ou gasolina em Belo Horizonte "
        "esta semana?' Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("etanol_ou_gasolina")
def etanol_ou_gasolina(
    cidade: str,
    uf: str | None = None,
    litros_tanque: float = 40,
    semana: str | None = None,
) -> dict[str, Any]:
    return consultas.etanol_ou_gasolina(
        cidade, uf=uf, litros_tanque=litros_tanque, semana=semana,
        caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="botijao_glp",
    description=(
        "Preço do botijão de GLP P13 na cidade ou na UF: média, mediana, mínimo, revendas "
        "mais baratas com CNPJ e variação contra a semana anterior e o ano anterior, "
        "quando a base guarda. Use para 'quanto está o botijão em Y? Subiu?'. Não use "
        "para combustível de veículo. Exemplo: 'Quanto está o botijão de gás em Fortaleza?' Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("botijao_glp")
def botijao_glp(
    cidade: str | None = None,
    uf: str | None = None,
    limite: int = 10,
    semana: str | None = None,
) -> dict[str, Any]:
    return consultas.botijao_glp(
        cidade=cidade, uf=uf, limite=limite, semana=semana,
        caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="consultar_posto_cnpj",
    description=(
        "Ficha de um posto ou revenda pelo CNPJ: nome, bandeira, endereço, preços atuais "
        "por produto, posição entre os pesquisados da cidade e histórico recente na base. "
        "Use quando a pessoa der o CNPJ. Não use para achar posto por nome ou bairro. "
        "Exemplo: 'O posto de CNPJ tal cobra quanto, e está caro para a cidade?' Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("consultar_posto_cnpj")
def consultar_posto_cnpj(cnpj: str) -> dict[str, Any]:
    return consultas.consultar_posto_cnpj(cnpj, caminho_base=_caminho_base())


@mcp.tool(
    name="cobertura_e_metodologia",
    description=(
        "Explica de onde vêm os preços, qual a semana vigente, quantas localidades e "
        "revendas a amostra cobre por produto e como média e mediana são calculadas. Use "
        "quando perguntarem se os preços são de hoje ou de todos os postos, ou antes de "
        "afirmar um número. Não use para consultar preço. Exemplo: 'Esses preços são de "
        "quando? São todos os postos?' Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("cobertura_e_metodologia")
def cobertura_e_metodologia(
    produto: str | None = None,
    uf: str | None = None,
) -> dict[str, Any]:
    return consultas.cobertura_e_metodologia(
        produto=produto, uf=uf, caminho_base=_caminho_base()
    )



@mcp.tool(
    name="historico_preco",
    description=(
        "Série histórica do preço médio e mediano de um produto na cidade, na UF ou no "
        "Brasil: semanas recentes no detalhe ou meses agregados de anos anteriores, com "
        "variação período a período. Use para 'como o diesel evoluiu em Curitiba no último "
        "ano?'. Não use para o preço de hoje (preco_atual). Exemplo: 'A gasolina subiu em "
        "Vitória nos últimos 12 meses?' Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("historico_preco")
def historico_preco(
    produto: str,
    cidade: str | None = None,
    uf: str | None = None,
    periodo: str | int | None = None,
    agregacao: str | None = None,
) -> dict[str, Any]:
    return consultas.historico_preco(
        produto,
        cidade=cidade,
        uf=uf,
        periodo=periodo,
        agregacao=agregacao,
        caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="variacao_semana",
    description=(
        "Maiores altas e quedas da semana de um produto por cidades, UFs ou capitais, com "
        "variação em R$ e %, amostras das duas semanas e comparação pareada das revendas "
        "presentes nas duas. Use para 'onde a gasolina mais subiu esta semana?'. Não "
        "ranqueia amostra pequena. Exemplo: 'Quais capitais tiveram maior alta do etanol?' Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("variacao_semana")
def variacao_semana(
    produto: str,
    recorte: str = "cidades",
    limite: int = 10,
    semana: str | None = None,
    amostra_minima: int = 5,
) -> dict[str, Any]:
    return consultas.variacao_semana(
        produto,
        recorte=recorte,
        limite=limite,
        semana=semana,
        amostra_minima=amostra_minima,
        caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="onde_caiu_o_preco",
    description=(
        "Onde o preço mais caiu e subiu na semana: maiores quedas e altas por "
        "cidade e por revenda, só com revendas nas duas semanas, amostra e "
        "semanas declaradas, cartão compartilhável com fonte ANP e painel "
        "visual em clientes MCP Apps. Use para 'onde caiu a gasolina esta "
        "semana?'. Não recomenda posto. Exemplo: quedas da gasolina no ES. "
        "Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
    meta=painel.META_FERRAMENTA_PAINEL,
)
@_com_formato("onde_caiu_o_preco")
def onde_caiu_o_preco(
    produto: str = "gasolina",
    uf: str | None = None,
    limite: int = 5,
    semana: str | None = None,
    amostra_minima: int = 5,
) -> dict[str, Any]:
    return consultas.onde_caiu_o_preco(
        produto,
        uf=uf,
        limite=limite,
        semana=semana,
        amostra_minima=amostra_minima,
        caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="dossie_posto",
    description=(
        "Dossiê de um posto ou revenda pelo CNPJ: ficha, preços atuais e posição na cidade, "
        "comparação com a mesma bandeira e com bandeira branca, histórico por produto, "
        "falhas parciais declaradas e cruzamento com o Portal da Transparência. Use para "
        "'me dê o dossiê desse posto'. Não use sem CNPJ. Exemplo: 'Investigue o posto de CNPJ tal.' Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("dossie_posto")
def dossie_posto(cnpj: str) -> dict[str, Any]:
    return consultas.dossie_posto(cnpj, caminho_base=_caminho_base())


@mcp.tool(
    name="raio_x_cidade",
    description=(
        "Raio-X semanal de uma cidade: gasolina, etanol com paridade, diesel, GNV e GLP, "
        "mais baratos, dispersão, tendência das últimas semanas e posição nos rankings "
        "estadual e nacional, com falhas parciais declaradas. Use para 'como está o custo "
        "de abastecer e cozinhar em Manaus?'. Não use para um produto só. Exemplo: 'Raio-X de Vitória, ES.' Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("raio_x_cidade")
def raio_x_cidade(
    cidade: str,
    uf: str | None = None,
    semana: str | None = None,
    limite: int = 3,
) -> dict[str, Any]:
    return consultas.raio_x_cidade(
        cidade,
        uf=uf,
        semana=semana,
        limite=limite,
        caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="preco_governo_vs_bomba",
    description=(
        "Compara o preço unitário pago pelo governo, informado por quem consulta, com o "
        "preço de bomba da ANP na cidade ou no posto, com critérios de comparabilidade. "
        "Sem produto, unidade, data e preço unitário comparáveis, recusa explicitamente. "
        "Use para 'o governo pagou mais caro que a bomba?'. Exemplo: diesel a R$ 7,90/litro. Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("preco_governo_vs_bomba")
def preco_governo_vs_bomba(
    produto: str,
    cidade: str | None = None,
    uf: str | None = None,
    semana: str | None = None,
    cnpj: str | None = None,
    preco_governo: float | None = None,
    unidade_governo: str | None = None,
    data_governo: str | None = None,
    produto_governo: str | None = None,
    quantidade: float | None = None,
    inclui_entrega: bool | None = None,
    impostos_incluidos: bool | None = None,
    fonte_governo: str | None = None,
) -> dict[str, Any]:
    return consultas.preco_governo_vs_bomba(
        produto,
        cidade=cidade,
        uf=uf,
        semana=semana,
        cnpj=cnpj,
        preco_governo=preco_governo,
        unidade_governo=unidade_governo,
        data_governo=data_governo,
        produto_governo=produto_governo,
        quantidade=quantidade,
        inclui_entrega=inclui_entrega,
        impostos_incluidos=impostos_incluidos,
        fonte_governo=fonte_governo,
        caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="comparar_cidades",
    description=(
        "Compara de 2 a 10 cidades no mesmo produto e semana: média, mediana, amostra, "
        "diferença para a menor média e posto mais barato com CNPJ. Ranking só com amostra "
        "mínima; cidade pequena ou sem dado vem sinalizada. Use para 'gasolina em São Paulo, "
        "Rio e Belo Horizonte: onde está mais barata?'. Exemplo: comparar Vitória e Curitiba. Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("comparar_cidades")
def comparar_cidades(
    produto: str,
    cidades: list[str],
    semana: str | None = None,
    amostra_minima: int = 5,
) -> dict[str, Any]:
    return consultas.comparar_cidades(
        produto, cidades, semana=semana, amostra_minima=amostra_minima,
        caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="ranking_ufs_capitais",
    description=(
        "Ranking de um produto por capitais, por UFs ou ambos, na mesma semana, com extremos "
        "e a posição da cidade pedida. Recorte com amostra pequena fica fora do ranking e "
        "vem listado sem posição. Use para 'qual capital tem a gasolina mais cara?'. "
        "Exemplo: ranking de capitais com a posição de Vitória, ES. Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("ranking_ufs_capitais")
def ranking_ufs_capitais(
    produto: str,
    recorte: str = "capitais",
    cidade: str | None = None,
    uf: str | None = None,
    limite: int = 5,
    semana: str | None = None,
    amostra_minima: int = 5,
) -> dict[str, Any]:
    return consultas.ranking_ufs_capitais(
        produto, recorte=recorte, cidade=cidade, uf=uf, limite=limite,
        semana=semana, amostra_minima=amostra_minima,
        caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="dispersao_local",
    description=(
        "Dispersão de preço numa cidade: posto mais barato e mais caro com CNPJ, diferença "
        "em R$ e %, quartis e economia potencial por tanque e por mês, com premissas "
        "declaradas. Use para 'vale a pena procurar posto em Goiânia?'. Não promete economia "
        "líquida de deslocamento. Exemplo: dispersão da gasolina em Vitória, ES. Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("dispersao_local")
def dispersao_local(
    produto: str,
    cidade: str,
    uf: str | None = None,
    litros_tanque: float = 40,
    litros_mes: float | None = None,
    quantidade_mes: float | None = None,
    semana: str | None = None,
) -> dict[str, Any]:
    return consultas.dispersao_local(
        produto, cidade, uf=uf, litros_tanque=litros_tanque,
        litros_mes=litros_mes, quantidade_mes=quantidade_mes, semana=semana,
        caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="bandeira_vs_branca",
    description=(
        "Bandeira branca contra bandeiradas na cidade, na UF ou no Brasil: média, mediana, "
        "mínimo, amostra de cada grupo, preço por bandeira e posto mais barato com CNPJ. "
        "Grupo pequeno vem sinalizado. Use para 'posto sem bandeira é mais barato em Recife?'. "
        "Exemplo: bandeira branca em São Paulo, SP. Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("bandeira_vs_branca")
def bandeira_vs_branca(
    produto: str,
    cidade: str | None = None,
    uf: str | None = None,
    semana: str | None = None,
    amostra_minima: int = 5,
) -> dict[str, Any]:
    return consultas.bandeira_vs_branca(
        produto, cidade=cidade, uf=uf, semana=semana,
        amostra_minima=amostra_minima, caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="cesta_mensal",
    description=(
        "Cesta mensal da casa numa cidade: veículo + botijão, cenários de "
        "gasolina/etanol (e GNV/diesel com consumo informado), premissas "
        "editáveis e padrões declarados, mediana × mais barato pesquisado. "
        "Use para 'quanto gasto por mês em Vitória?'. Não indica combustível "
        "nem posto. Exemplo: cesta em Vitória, 800 km/mês. Aceita "
        "formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("cesta_mensal")
def cesta_mensal(
    cidade: str,
    uf: str | None = None,
    km_por_mes: float | None = None,
    consumo_gasolina_km_l: float | None = None,
    consumo_etanol_km_l: float | None = None,
    consumo_gnv_km_m3: float | None = None,
    consumo_diesel_km_l: float | None = None,
    tipo_diesel: str = "diesel_s10",
    botijoes_por_mes: float | None = None,
    base_preco: str = "mediana",
    cidade_comparacao: str | None = None,
    uf_comparacao: str | None = None,
    semana: str | None = None,
) -> dict[str, Any]:
    return consultas.cesta_mensal(
        cidade,
        uf=uf,
        km_por_mes=km_por_mes,
        consumo_gasolina_km_l=consumo_gasolina_km_l,
        consumo_etanol_km_l=consumo_etanol_km_l,
        consumo_gnv_km_m3=consumo_gnv_km_m3,
        consumo_diesel_km_l=consumo_diesel_km_l,
        tipo_diesel=tipo_diesel,
        botijoes_por_mes=botijoes_por_mes,
        base_preco=base_preco,
        cidade_comparacao=cidade_comparacao,
        uf_comparacao=uf_comparacao,
        semana=semana,
        caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="cesta_combustiveis_da_casa",
    description=(
        "Cesta da casa: litros + botijão, custo mensal pela mediana, "
        "amostra, variação semana/mês e cartão. Cenário "
        "informado ou padrão (80 litros + 1 botijão); sem amostra, "
        "parte fora do total. Use para 'gasto com 80 litros e um "
        "botijão em Vitória?'. Exemplo: Vitória, 80 L. "
        "Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("cesta_combustiveis_da_casa")
def cesta_combustiveis_da_casa(
    cidade: str,
    uf: str | None = None,
    litros_por_mes: float | None = None,
    combustivel: str = "gasolina_c",
    botijoes_por_mes: float | None = None,
    semana: str | None = None,
) -> dict[str, Any]:
    return consultas.cesta_combustiveis_da_casa(
        cidade,
        uf=uf,
        litros_por_mes=litros_por_mes,
        combustivel=combustivel,
        botijoes_por_mes=botijoes_por_mes,
        semana=semana,
        caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="custo_da_viagem_familia",
    description=(
        "Custo de viagem entre duas cidades: litros e custo pela mediana "
        "e menor pesquisado de cada lado, mesma semana, diferença e cartão. "
        "Distância/consumo informados ou padrão declarado; sem rota nem "
        "pedágio. Use para 'quanto gasto de Vitória a Campinas?'. Exemplo: "
        "Vitória a Campinas, 900 km. Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("custo_da_viagem_familia")
def custo_da_viagem_familia(
    origem: str,
    destino: str,
    uf_origem: str | None = None,
    uf_destino: str | None = None,
    distancia_km: float | None = None,
    consumo_km_por_unidade: float | None = None,
    produto: str = "gasolina_c",
    ida_e_volta: bool = False,
    semana: str | None = None,
) -> dict[str, Any]:
    return consultas.custo_da_viagem_familia(
        origem,
        destino,
        uf_origem=uf_origem,
        uf_destino=uf_destino,
        distancia_km=distancia_km,
        consumo_km_por_unidade=consumo_km_por_unidade,
        produto=produto,
        ida_e_volta=ida_e_volta,
        semana=semana,
        caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="vale_a_pena_desviar",
    description=(
        "Se desviar ao posto mais barato pesquisado compensa: economia "
        "líquida, custo do desvio e distância de equilíbrio, com referência "
        "mediana, CNPJ ou preço informado. Use para 'vale desviar 6 km por "
        "40 litros?'. Não calcula distância nem aceita GLP. Exemplo: "
        "gasolina em Vitória, 40 litros, desvio de 6 km. Aceita "
        "formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("vale_a_pena_desviar")
def vale_a_pena_desviar(
    produto: str,
    cidade: str,
    quantidade_abastecimento: float,
    consumo_km_por_unidade: float,
    uf: str | None = None,
    desvio_ida_volta_km: float | None = None,
    referencia: str | None = None,
    cnpj_referencia: str | None = None,
    preco_referencia: float | None = None,
    margem_empate_rs: float | None = 0.5,
    limite: int = 10,
    semana: str | None = None,
    trecho_endereco: str | None = None,
) -> dict[str, Any]:
    return consultas.vale_a_pena_desviar(
        produto,
        cidade,
        quantidade_abastecimento,
        consumo_km_por_unidade,
        uf=uf,
        desvio_ida_volta_km=desvio_ida_volta_km,
        referencia=referencia,
        cnpj_referencia=cnpj_referencia,
        preco_referencia=preco_referencia,
        margem_empate_rs=margem_empate_rs,
        limite=limite,
        semana=semana,
        trecho_endereco=trecho_endereco,
        caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="alinhamento_de_precos_cidade",
    description=(
        "Concentração dos preços numa cidade: percentual de postos no preço mais "
        "comum, dispersão, série semanal e comparação com cidades da mesma UF na "
        "amostra. Padrão descritivo, sem atribuir causa. Use para 'os preços estão "
        "todos iguais em Goiânia?'. Exemplo: alinhamento da gasolina em Vitória, ES. "
        "Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("alinhamento_de_precos_cidade")
def alinhamento_de_precos_cidade(
    cidade: str,
    produto: str | None = None,
    uf: str | None = None,
    semanas: int = 8,
    semana: str | None = None,
    cidades_comparacao: list[str] | None = None,
) -> dict[str, Any]:
    return consultas.alinhamento_de_precos_cidade(
        cidade, produto=produto, uf=uf, semanas=semanas, semana=semana,
        cidades_comparacao=cidades_comparacao, caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="fronteira_de_preco",
    description=(
        "Compara a cidade com municípios limítrofes de outra UF: diferença de "
        "medianas, persistência na série semanal, posto mais barato de cada lado e "
        "economia por tanque com deslocamento informado. Sem atribuir causa. Use "
        "para 'a gasolina muda ao cruzar a divisa em Petrolina?'. Exemplo: fronteira "
        "da gasolina em Petrolina, PE. Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("fronteira_de_preco")
def fronteira_de_preco(
    produto: str,
    cidade: str,
    uf: str | None = None,
    cidade_vizinha: str | None = None,
    uf_vizinha: str | None = None,
    semanas: int = 8,
    semana: str | None = None,
    litros_tanque: float = 40,
    consumo_km_por_unidade: float = 12,
    deslocamento_ida_volta_km: float | None = None,
) -> dict[str, Any]:
    return consultas.fronteira_de_preco(
        produto, cidade, uf=uf, cidade_vizinha=cidade_vizinha,
        uf_vizinha=uf_vizinha, semanas=semanas, semana=semana,
        litros_tanque=litros_tanque,
        consumo_km_por_unidade=consumo_km_por_unidade,
        deslocamento_ida_volta_km=deslocamento_ida_volta_km,
        caminho_base=_caminho_base(),
    )


@mcp.tool(
    name="criar_vigia",
    description=(
        "Cria uma vigia local de preço: produto, cidade ou UF, limite e "
        "direção (abaixo/acima), guardada em arquivo desta máquina. Use "
        "para 'me avise quando a gasolina em Vitória cair abaixo de R$ "
        "6,20'. Não envia notificação sozinho. Exemplo: vigia da gasolina "
        "abaixo de 6,20 em Vitória, ES. Aceita formato='markdown' ou 'csv'."
    ),
    annotations=ESCRITA_LOCAL,
)
@_com_formato("criar_vigia")
def criar_vigia(
    produto: str,
    limite_preco: float,
    direcao: str = "abaixo",
    cidade: str | None = None,
    uf: str | None = None,
    metrica: str = "mediana",
) -> dict[str, Any]:
    return vigias.criar_vigia(
        produto,
        limite_preco,
        direcao=direcao,
        cidade=cidade,
        uf=uf,
        metrica=metrica,
        caminho_vigias=_caminho_vigias(),
    )


@mcp.tool(
    name="listar_vigias",
    description=(
        "Lista as vigias locais de preço guardadas, com produto, recorte, "
        "limite, direção e última conferência. Use para 'quais vigias eu "
        "tenho?'. Não confere cruzamento (conferir_vigias). Exemplo: "
        "listar minhas vigias. Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("listar_vigias")
def listar_vigias() -> dict[str, Any]:
    return vigias.listar_vigias(caminho_vigias=_caminho_vigias())


@mcp.tool(
    name="apagar_vigia",
    description=(
        "Apaga uma vigia local de preço pelo id, do arquivo desta "
        "máquina. Use para 'apague a vigia tal'. Não apaga preço nem base. "
        "Exemplo: apagar a vigia de id abc123. Aceita "
        "formato='markdown' ou 'csv'."
    ),
    annotations=APAGAR_LOCAL,
)
@_com_formato("apagar_vigia")
def apagar_vigia(vigia_id: str) -> dict[str, Any]:
    return vigias.apagar_vigia(vigia_id, caminho_vigias=_caminho_vigias())


@mcp.tool(
    name="conferir_vigias",
    description=(
        "Confere as vigias locais contra a semana vigente: o que cruzou "
        "o limite (aviso uma única vez), o que continua cruzado, o que "
        "não cruzou e o que ficou sem amostra. Use para 'alguma vigia "
        "cruzou?'. Exemplo: conferir minhas vigias. Aceita "
        "formato='markdown' ou 'csv'."
    ),
    annotations=ESCRITA_LOCAL,
)
@_com_formato("conferir_vigias")
def conferir_vigias(
    semana: str | None = None,
    marcar_como_visto: bool = True,
) -> dict[str, Any]:
    return vigias.conferir_vigias(
        semana=semana,
        marcar_como_visto=marcar_como_visto,
        caminho_base=_caminho_base(),
        caminho_vigias=_caminho_vigias(),
    )


@mcp.tool(
    name="resumo_semanal_da_familia",
    description=(
        "Resumo semanal da família: vigias locais e cesta da cidade num "
        "cartão recorrente, variação pareada por revenda, maior queda e "
        "alta e diferença mediana × menor pesquisado com fórmula e "
        "limites. Use para 'como ficou o preço da minha família esta "
        "semana?'. Não recomenda posto nem avisa sozinho. Exemplo: resumo "
        "da família em Vitória, ES. Aceita formato='markdown' ou 'csv'."
    ),
    annotations=ESCRITA_LOCAL,
)
@_com_formato("resumo_semanal_da_familia")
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
) -> dict[str, Any]:
    return resumo.resumo_semanal_da_familia(
        cidade,
        uf=uf,
        km_por_mes=km_por_mes,
        consumo_gasolina_km_l=consumo_gasolina_km_l,
        consumo_etanol_km_l=consumo_etanol_km_l,
        consumo_gnv_km_m3=consumo_gnv_km_m3,
        consumo_diesel_km_l=consumo_diesel_km_l,
        tipo_diesel=tipo_diesel,
        botijoes_por_mes=botijoes_por_mes,
        semana=semana,
        marcar_como_visto=marcar_como_visto,
        caminho_base=_caminho_base(),
        caminho_vigias=_caminho_vigias(),
    )


@mcp.tool(
    name="registrar_abastecimento",
    description=(
        "Registra um abastecimento no diário local do carro: data, "
        "combustível, litros (m³ no GNV), valor, odômetro e tanque cheio "
        "opcionais, em arquivo desta máquina. Use para 'registre 38 litros "
        "de gasolina por R$ 232, odômetro 84500, tanque cheio'. Não lê nota "
        "nem envia dado. Exemplo: gasolina em 20/12/2026. Aceita "
        "formato='markdown' ou 'csv'."
    ),
    annotations=ESCRITA_LOCAL,
)
@_com_formato("registrar_abastecimento")
def registrar_abastecimento(
    data: str,
    combustivel: str,
    litros: float,
    valor_total_rs: float,
    odometro_km: float | None = None,
    tanque_cheio: bool = False,
) -> dict[str, Any]:
    return diario.registrar_abastecimento(
        data,
        combustivel,
        litros,
        valor_total_rs,
        odometro_km=odometro_km,
        tanque_cheio=tanque_cheio,
        caminho_diario=_caminho_diario(),
    )


@mcp.tool(
    name="listar_abastecimentos",
    description=(
        "Lista os abastecimentos do diário local do carro, mais recentes "
        "primeiro, com filtro opcional por combustível e mês. Use para "
        "'quais abastecimentos eu registrei em dezembro?'. Não calcula "
        "consumo (diario_do_meu_carro). Exemplo: listar os de etanol. "
        "Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("listar_abastecimentos")
def listar_abastecimentos(
    combustivel: str | None = None,
    mes: str | None = None,
    limite: int = 50,
) -> dict[str, Any]:
    return diario.listar_abastecimentos(
        combustivel=combustivel,
        mes=mes,
        limite=limite,
        caminho_diario=_caminho_diario(),
    )


@mcp.tool(
    name="remover_abastecimento",
    description=(
        "Remove um abastecimento do diário local do carro pelo id, do "
        "arquivo desta máquina. Use para 'remova o abastecimento tal'. "
        "Não apaga preço nem base. Exemplo: remover o id abc123. Aceita "
        "formato='markdown' ou 'csv'."
    ),
    annotations=APAGAR_LOCAL,
)
@_com_formato("remover_abastecimento")
def remover_abastecimento(abastecimento_id: str) -> dict[str, Any]:
    return diario.remover_abastecimento(
        abastecimento_id, caminho_diario=_caminho_diario()
    )


@mcp.tool(
    name="diario_do_meu_carro",
    description=(
        "Diário do meu carro: consumo real de pares de tanque cheio, custo "
        "por km, gasto do mês e paridade etanol × gasolina com o "
        "rendimento medido, cruzada com as medianas ANP da cidade e cartão "
        "mensal. Use para 'quanto meu carro consome e gastou no mês em "
        "Vitória?'. Não indica posto nem combustível. Exemplo: diário em "
        "Vitória, ES. Aceita formato='markdown' ou 'csv'."
    ),
    annotations=LEITURA,
)
@_com_formato("diario_do_meu_carro")
def diario_do_meu_carro(
    cidade: str | None = None,
    uf: str | None = None,
    mes: str | None = None,
    semana: str | None = None,
) -> dict[str, Any]:
    return diario.diario_do_meu_carro(
        cidade=cidade,
        uf=uf,
        mes=mes,
        semana=semana,
        caminho_base=_caminho_base(),
        caminho_diario=_caminho_diario(),
    )


# ------------------------------------------------- painel visual (MCP App)


@mcp.resource(
    painel.URI_PAINEL,
    name="cartao_semanal_visual",
    title="Cartão semanal visual da cidade",
    description=(
        "Painel interativo do cartão semanal e de onde caiu o preço "
        "(MCP Apps): seletores de produto e cidade/UF, mediana, menor "
        "preço pesquisado, variação pareada, amostra, semana de coleta e "
        "fonte ANP, com botão de copiar o cartão textual. Lê os mesmos "
        "números das ferramentas cartao_semanal_cidade e onde_caiu_o_preco; "
        "sem suporte ao painel, a resposta textual continua completa."
    ),
    mime_type=painel.MIME_PAINEL,
    meta=painel.META_RECURSO_PAINEL,
)
def painel_cartao_semanal() -> str:
    return painel.html_painel(__version__)


# ---------------------------------------------------------------- roteiros


@mcp.prompt(
    name="etanol_ou_gasolina_na_minha_cidade",
    title="Etanol ou gasolina na minha cidade",
    description="Paridade da semana com fonte, amostra e regra dos 70% explicada.",
)
def roteiro_etanol_ou_gasolina(cidade: str, uf: str = "") -> str:
    onde = f"{cidade}, {uf}" if uf else cidade
    return (
        f"Use a ferramenta etanol_ou_gasolina para {onde}. Apresente as médias "
        "de etanol e gasolina, a paridade, a recomendação pelas médias e a "
        "economia estimada por tanque, citando a semana de coleta e o tamanho "
        "da amostra do bloco fonte. Explique a regra dos 70% como referência, "
        "não como verdade para todo carro. Se a cidade estiver fora da "
        "amostra, diga isso e ofereça as cidades da mesma UF com dado."
    )


@mcp.prompt(
    name="raio_x_da_minha_cidade",
    title="Raio-X da minha cidade",
    description="Retrato semanal da cidade com rankings, tendência e limites.",
)
def roteiro_raio_x(cidade: str, uf: str = "") -> str:
    onde = f"{cidade}, {uf}" if uf else cidade
    return (
        f"Use a ferramenta raio_x_cidade para {onde}. Resuma gasolina, etanol "
        "com a paridade, diesel e botijão de GLP, a dispersão entre postos, a "
        "tendência das últimas semanas e a posição da cidade nos rankings "
        "estadual e nacional. Declare semana, amostra e falhas parciais; "
        "não afirme 'mais barato da cidade' sem o 'entre os pesquisados'. "
        "Se a pessoa pedir relatório ou documento, chame com "
        "formato='markdown' e apresente o campo conteudo como veio, com "
        "fonte, semana e aviso de parcialidade."
    )


@mcp.prompt(
    name="onde_caiu_o_preco_esta_semana",
    title="Onde caiu o preço esta semana",
    description="Maiores quedas e altas da semana com cartão compartilhável.",
)
def roteiro_onde_caiu(produto: str = "gasolina", uf: str = "") -> str:
    onde = f" em {uf}" if uf else " no Brasil"
    return (
        f"Use a ferramenta onde_caiu_o_preco para {produto}{onde}. Apresente "
        "as maiores quedas e altas por cidade e por revenda, citando as duas "
        "semanas comparadas, a amostra pareada e as cidades excluídas por "
        "amostra pequena do bloco fonte e da resposta. Se a pessoa quiser "
        "compartilhar, apresente o campo cartao_compartilhavel como veio. "
        "Não transforme variação passada em recomendação de posto nem em "
        "promessa para a semana seguinte."
    )


@mcp.prompt(
    name="acompanhe_preco_da_minha_familia",
    title="Acompanhe o preço da minha família toda semana",
    description=(
        "Resumo recorrente com vigias locais, cesta, variação pareada e "
        "cartão compartilhável, em conferência explícita e local."
    ),
)
def roteiro_resumo_familia(cidade: str, uf: str = "") -> str:
    onde = f"{cidade}, {uf}" if uf else cidade
    return (
        f"Use a ferramenta resumo_semanal_da_familia para {onde}. "
        "Apresente o estado de cada vigia local (cruzou, continua "
        "cruzado, não cruzou ou sem amostra — sem amostra nunca é "
        "cruzamento nem silêncio), a cesta do mês com as premissas "
        "declaradas, a variação pareada por revenda contra a semana "
        "anterior, a maior queda e a maior alta entre as revendas "
        "pareadas e a diferença estimada entre a mediana e o menor preço "
        "pesquisado, com a fórmula e os limites da resposta. Cite a "
        "semana de coleta, a amostra de cada produto e a fonte ANP do "
        "bloco fonte, e apresente o cartao_compartilhavel como veio se a "
        "pessoa quiser compartilhar. Se não houver vigia cadastrado, "
        "explique como criar o primeiro a partir da resposta. Deixe "
        "claro que a conferência é explícita e local, quando a pessoa "
        "pergunta toda semana: não há notificação em segundo plano, "
        "conta nem dado saindo da máquina, e a coleta semanal da ANP não "
        "é tempo real. Não transforme o resumo em recomendação de posto "
        "nem de combustível."
    )


@mcp.prompt(
    name="investigar_um_posto_pelo_cnpj",
    title="Investigar um posto pelo CNPJ",
    description="Dossiê do posto e cruzamento com contratos e sanções do irmão.",
)
def roteiro_investigar_posto(cnpj: str) -> str:
    return (
        f"Use dossie_posto com o CNPJ {cnpj}: ficha, preços atuais, posição na "
        "cidade e na bandeira, histórico e falhas parciais. Depois, com o "
        "cruzamento_sugerido da resposta, consulte o mesmo CNPJ no conector "
        "mcp-portal-transparencia (dossiê do fornecedor, sanções e contratos), "
        "se ele estiver instalado; se não estiver, diga o que falta. Não "
        "conclua irregularidade a partir de preço ou de contrato isolado."
    )

# ---------------------------------------------------------------- HTTP e execução


@mcp.custom_route("/health", methods=["GET"])
async def saude(request: Any) -> Any:
    """Saúde do processo no modo HTTP, aberta mesmo com proteção.

    Devolve só status, versão e se a base de preços está no lugar — nunca
    caminho, token, segredo, nome de usuário ou sessão. Quem não quer nem
    isso exposto restringe a rota no proxy.
    """
    from starlette.responses import JSONResponse

    configurada = _caminho_base()
    base_disponivel = (
        configurada.is_file()
        if configurada is not None
        else consultas.DESTINO_PADRAO.is_file()
    )
    documento: dict[str, Any] = {
        "status": "ok",
        "versao": __version__,
        "base_disponivel": base_disponivel,
    }
    try:
        config_demo = demonstracao.ConfigDemonstracao.do_ambiente()
    except demonstracao.ConfiguracaoDemonstracaoInvalida:
        config_demo = None
    if config_demo is not None:
        # Limites declarados da vitrine; nenhum dado de quem chamou.
        documento["demonstracao"] = config_demo.resumo()
    return JSONResponse(
        documento,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _rodar_http(host: str, porta: int, caminho: str) -> None:
    import uvicorn
    from mcp.server.transport_security import TransportSecuritySettings

    try:
        protecao = servidor_http.Protecao.do_ambiente()
        config_demo = demonstracao.ConfigDemonstracao.do_ambiente()
        servidor_http.verificar_exposicao(host, protecao, config_demo)
    except (
        servidor_http.ConfiguracaoInvalida,
        demonstracao.ConfiguracaoDemonstracaoInvalida,
    ) as exc:
        raise SystemExit(f"Erro de configuração: {exc}") from None
    for aviso in protecao.avisos_de_forca():
        print(f"Aviso: {aviso}", file=sys.stderr)

    hosts = servidor_http.hosts_permitidos_do_ambiente()
    seguranca = None
    if hosts:
        seguranca = TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=hosts,
            allowed_origins=[f"https://{h}" for h in hosts]
            + ["https://claude.ai"],
        )
    aviso_hosts = servidor_http.aviso_hosts_permitidos(host, hosts)
    if aviso_hosts:
        print(aviso_hosts, file=sys.stderr)

    servidor_http.instalar_filtro_segredos_log()
    app, caminho_efetivo = servidor_http.criar_app(
        mcp,
        host=host,
        caminho_base=caminho,
        protecao=protecao,
        transport_security=seguranca,
        demonstracao=config_demo,
    )
    exibido = (
        caminho_efetivo.replace(protecao.segredo, "<MCP_SEGREDO_URL>")
        if protecao.segredo
        else caminho_efetivo
    )
    protecoes = []
    if protecao.tokens_por_usuario:
        protecoes.append(
            f"token por usuário ({len(protecao.tokens_por_usuario)} nomeados)"
        )
    if protecao.token:
        protecoes.append("token compartilhado")
    if protecao.oauth:
        protecoes.append(f"OAuth ({protecao.oauth.issuer})")
    if protecao.segredo:
        protecoes.append("caminho secreto")
    if config_demo is not None:
        protecoes.append(
            "demonstração somente leitura "
            f"({config_demo.limite_por_minuto}/min por origem, "
            f"{config_demo.limite_global_por_minuto}/min global, "
            f"teto de {config_demo.teto_requisicoes_mes} requisições/mês)"
        )
    print(
        f"MCP em http://{host}:{porta}{exibido}"
        + (f" ({', '.join(protecoes)})" if protecoes else " (sem autenticação)"),
        file=sys.stderr,
    )
    # Sem log de acesso quando há caminho secreto, para o segredo não ir
    # parar nos logs do processo; na demonstração, para o endereço de
    # quem visita a vitrine não virar registro guardado. Logs de proxy
    # são de quem opera.
    uvicorn.run(
        app,
        host=host,
        port=porta,
        access_log=not protecao.segredo and config_demo is None,
        log_level="info",
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="preco-na-bomba-mcp",
        description="Servidor MCP dos preços de combustíveis e GLP da ANP.",
    )
    parser.add_argument(
        "--transporte",
        choices=["stdio", "http"],
        default=None,
        help=(
            "stdio (padrão, clientes locais) ou http (streamable-http "
            "protegido; ver MCP_TOKEN, MCP_TOKENS_POR_USUARIO, "
            "MCP_SEGREDO_URL, MCP_OAUTH_ISSUER e MCP_DEMO)."
        ),
    )
    parser.add_argument(
        "--host",
        default=None,
        help="Endereço do modo HTTP (padrão MCP_HOST ou 127.0.0.1).",
    )
    parser.add_argument(
        "--porta",
        type=int,
        default=None,
        help="Porta do modo HTTP (padrão PORT, MCP_PORT ou 8000).",
    )
    parser.add_argument(
        "--caminho",
        default=None,
        help="Caminho do endpoint MCP no modo HTTP (padrão MCP_HTTP_PATH ou /mcp).",
    )
    args = parser.parse_args(argv)
    config = Config.do_ambiente()
    transporte = args.transporte or config.transporte
    if transporte != "http" and demonstracao.demonstracao_ativada_no_ambiente():
        print(
            "MCP_DEMO só existe no transporte HTTP "
            "(MCP_TRANSPORT=http): a instalação local via stdio já é "
            "completa e sem limites. Tire MCP_DEMO ou suba em HTTP.",
            file=sys.stderr,
        )
        raise SystemExit(2)
    if transporte == "http":
        _rodar_http(
            host=args.host or config.host,
            porta=args.porta or config.porta,
            caminho=args.caminho or config.caminho_http,
        )
        return
    if transporte != "stdio":
        print(
            f"Transporte desconhecido: {transporte!r}. Use 'stdio' ou 'http'.",
            file=sys.stderr,
        )
        raise SystemExit(2)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
