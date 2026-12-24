# Preço na Bomba

<!-- mcp-name: io.github.gersonfreire/preco-na-bomba-mcp -->

[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/gersonfreire/preco-na-bomba-mcp/badge)](https://securityscorecards.dev/viewer/?uri=github.com/gersonfreire/preco-na-bomba-mcp)

**Pergunte ao seu assistente quanto custa abastecer e cozinhar na sua cidade —
com fonte, semana de coleta e CNPJ do posto.**

Servidor MCP (Model Context Protocol) em Python que traduz o Levantamento de
Preços de Combustíveis (LPC) da ANP — hoje arquivos CSV semanais para download —
em perguntas em linguagem comum: preço atual por cidade, postos mais baratos,
etanol ou gasolina, preço do botijão de GLP, histórico e variação da semana.

**Sem chave, sem cadastro e sem custo para quem usa:** a fonte é dado aberto e
o servidor não pede credencial nenhuma.

> **Projeto independente e não oficial.** Sem vínculo com a Agência Nacional do
> Petróleo, Gás Natural e Biocombustíveis (ANP). Usa apenas os arquivos públicos
> do levantamento semanal que a ANP disponibiliza.

Se este projeto for útil para você, considere dar uma estrela no
[repositório](https://github.com/gersonfreire/preco-na-bomba-mcp) — ajuda
outras pessoas a encontrá-lo.

## Estado do projeto e validação

**Versão 0.1.1 (24/12/2026)**, a primeira do MVP: pipeline semanal, seis
ferramentas via stdio e bloco `fonte` em toda resposta.

- **Provado:** a fonte foi validada com download real em 24/12/2026 — formato,
  cobertura, qualidade e tamanho medidos em
  [docs/validacao-fonte-anp.md](docs/validacao-fonte-anp.md). O pipeline de
  ingestão semanal ([ROADMAP.md](ROADMAP.md), item 2) rodou contra a fonte
  real no mesmo dia: 78.336 linhas lidas dos três arquivos das quatro últimas
  semanas, nenhum descarte, base SQLite publicada atomicamente com os
  metadados da carga. As seis ferramentas do MVP ([ROADMAP.md](ROADMAP.md),
  item 3) respondem via stdio sobre a base gerada pelo pipeline, com bloco
  `fonte`, amostra declarada e `cruzamento_sugerido` por CNPJ; a suíte de
  testes roda sem internet, sobre base sintética gerada pelo próprio
  pipeline. Sem base gerada, cada ferramenta diz isso e como gerar, em vez
  de inventar preço.
- **Provado também:** a instalação limpa de ponta a ponta em 24/12/2026 —
  wheel construído com a lista de municípios do IBGE dentro, instalado num
  ambiente limpo, base gerada pelo `preco-na-bomba-atualizar` contra a fonte
  real e as seis ferramentas respondendo via stdio.
- **Ainda não provado:** o modo HTTP protegido do item 3 ainda não entrou;
  por enquanto o transporte é stdio.
- **Sem validação em uso contínuo:** nenhum cliente MCP foi testado de verdade
  ainda; a tabela de compatibilidade só entra com cliente, versão e data reais.

## Ferramentas

Seis ferramentas, todas somente leitura, todas com o bloco `fonte` (semana de
referência, datas de coleta, tamanho da amostra, método e limitações) e, nas
respostas com posto ou revenda, o bloco `cruzamento_sugerido` com o CNPJ:

| Ferramenta | Responde |
|---|---|
| `preco_atual` | Média, mediana, mínimo e máximo de um produto na cidade, na UF ou no Brasil |
| `postos_mais_baratos` | Ranking dos postos pesquisados na cidade, com endereço, bandeira e CNPJ |
| `etanol_ou_gasolina` | Paridade na cidade, regra dos 70% como referência e economia por tanque |
| `botijao_glp` | Preço do GLP P13, revendas mais baratas e variação da semana e do ano |
| `consultar_posto_cnpj` | Ficha da revenda pelo CNPJ, preços atuais, posição na cidade e histórico recente |
| `cobertura_e_metodologia` | Semana vigente, cobertura da amostra por produto, método e limitações |

Produtos: `gasolina_c`, `gasolina_aditivada`, `etanol`, `diesel_s10`,
`diesel_s500`, `gnv` e `glp_p13` (apelidos como `gasolina`, `diesel` e `glp`
também funcionam). Cidade aceita nome com ou sem acento e UF
(`"Vitória, ES"`) ou código IBGE; nome ambíguo devolve os candidatos, e
cidade fora da amostra recebe explicação com as cidades da mesma UF que têm
dado. Amostra pequena vem sinalizada em `alertas`.

- "Etanol ou gasolina em Campinas esta semana?"
- "Quais os postos de diesel S10 mais baratos em Curitiba?"
- "Quanto está o botijão de gás na minha cidade? Subiu?"
- "Esse posto, pelo CNPJ, cobra quanto e como vem precificando?"

Histórico longo, rankings, combinadas e exportação estão no
[ROADMAP.md](ROADMAP.md), fora do MVP de propósito.

## Limites honestos

- **Não é censo de postos.** O levantamento da ANP é uma **amostra** em cerca de
  459 localidades (386 municípios na semana mais recente medida). Cidade fora
  da amostra não tem dado — a resposta diz isso, em vez de estimar. "Postos
  mais baratos" significa "entre os pesquisados naquela semana", e a resposta
  declara quantos foram.
- **Não é tempo real.** O preço é o da **data de coleta** da semana de
  referência. Toda resposta traz semana e datas de coleta no bloco `fonte`.
- **Sem "perto de mim" oficial.** A fonte traz endereço e CEP, não coordenadas.
- **Média simples, não ponderada.** Médias e medianas são calculadas sobre os
  preços coletados, sem peso por volume vendido, e o método é declarado.
- **Não recomenda posto nem marca.** Ordena por preço coletado e mostra os
  dados; qualidade de combustível e atendimento não são medidos pela fonte.

## Projetos irmãos

Este projeto faz dupla com o
[mcp-portal-transparencia](https://github.com/gersonfreire/mcp-portal-transparencia):
preço de mercado de um lado, preço pago pelo Estado do outro, ligados pelo
**CNPJ** da revenda/fornecedor.

| Projeto | Responde |
|---|---|
| **Preço na Bomba** (este) | Quanto custa no mercado, por posto, cidade e semana (ANP) |
| **[Portal da Transparência](https://github.com/gersonfreire/mcp-portal-transparencia)** | Quanto o governo federal pagou, a quem, e com que sanções (CGU) |

Com os dois conectores instalados lado a lado, dá para responder perguntas que
nenhum dos dois responde sozinho:

- "Esse posto vende para o governo? Está sancionado?"
- "O preço que o órgão pagou pelo diesel está acima do preço da bomba na
  cidade?"
- "A cidade está cara para abastecer — e para o governo comprar?"

Toda resposta com posto ou revenda traz o bloco `cruzamento_sugerido` com o
CNPJ e as consultas sugeridas no projeto irmão. Nenhum servidor chama o outro:
quem cruza é o assistente, com os dois instalados.

## Desenvolvimento

Requer Python 3.10 ou mais recente.

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest
.venv/bin/preco-na-bomba-atualizar   # baixa da ANP e publica dados/precos.db
.venv/bin/preco-na-bomba-mcp         # servidor MCP via stdio
```

## Pipeline de ingestão

`preco-na-bomba-atualizar` descobre os arquivos das quatro últimas semanas na
página oficial da ANP, baixa, valida o schema (16 colunas) com descarte
contado por motivo, normaliza (município para código IBGE, preço com vírgula
decimal, CNPJ só dígitos, produto para o vocabulário fechado), deduplica por
CNPJ + produto + data da coleta e publica a base SQLite por troca atômica de
arquivo: falha de ingestão mantém a base vigente e sai com código de erro. O
histórico já acumulado é preservado entre cargas, e os metadados da carga
(semana mais recente, contagens, descartes, arquivos e hashes) ficam gravados
na própria base e são impressos em JSON. Schema diferente do esperado aborta
a carga inteira — publicar base de arquivo que mudou de layout é pior que
manter a semana anterior.

Uma rotina semanal no GitHub Actions
(`.github/workflows/ingestao-semanal.yml`) roda a ingestão real toda sexta,
depois da publicação da ANP, registra o relatório da carga e abre uma única
issue de alerta em caso de falha. A base gerada não é redistribuída — nem
neste repositório nem como artefato — enquanto a licença da base derivada não
for confirmada; o pipeline roda onde o servidor roda.

Variáveis de ambiente (nenhuma obrigatória):

| Variável | Uso |
|---|---|
| `PRECO_NA_BOMBA_BASE` | Caminho do arquivo SQLite com a base tratada de preços |
| `MCP_TRANSPORT` | `stdio` (padrão); `http` protegido ainda não entrou (item 3) |
| `PORT` | Porta do modo HTTP (padrão 8000) |

## Documentação

- [ROADMAP.md](ROADMAP.md) — itens numerados e priorizados por valor e
  complexidade.
- [docs/validacao-fonte-anp.md](docs/validacao-fonte-anp.md) — spike de
  validação da fonte, com números medidos.
- [CHANGELOG.md](CHANGELOG.md), [SECURITY.md](SECURITY.md) e
  [SUPPORT.md](SUPPORT.md).

## Licença

[MIT](LICENSE). Os dados de preços são do levantamento público da ANP, citados
como fonte em toda resposta; este repositório não redistribui a base bruta.
