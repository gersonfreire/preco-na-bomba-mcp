# Histórico e ferramentas combinadas: método e critérios

Como a série longa é guardada, como as combinadas respondem e quando a
comparação governo × bomba se recusa a dar um número.

## Histórico: detalhe recente, agregado mensal antigo

A ANP publica três agrupamentos dos mesmos preços semanais: as quatro
últimas semanas, os arquivos mensais (na página oficial, desde janeiro de
2023) e os arquivos semestrais mais antigos (desde 2004). O pipeline usa
os três:

```bash
preco-na-bomba-atualizar --historico-meses 24
preco-na-bomba-atualizar --historico-desde 2023-01 --historico-ate 2026-11
preco-na-bomba-atualizar --historico-semestre-desde 2004-S1
preco-na-bomba-atualizar --historico-semestres 10
```

- A descoberta lê a página oficial e localiza os arquivos mensais pelo mês e
  pela família de produtos (diesel/GNV, gasolina/etanol e GLP). Mês
  selecionado sem os três grupos aborta a carga: histórico parcial em
  silêncio é pior que nenhum histórico.
- Os arquivos semestrais anteriores a 2023 entram com
  `--historico-semestres N`, `--historico-semestre-desde AAAA-S1/S2` e
  `--historico-semestre-ate`; `--historico-desde` anterior a 2023-01
  puxa os semestrais do trecho antigo e os mensais de 2023 em diante
  numa carga só. São dois grupos por semestre (combustíveis automotivos
  e GLP P13); semestre incompleto aborta a carga. A leitura aceita ZIP
  com CSV dentro, codificação legada como alternativa ao UTF-8 e
  cabeçalho casado ignorando acento e caixa; coluna a mais, a menos ou
  renomeada aborta tudo, como nos mensais. Grafias antigas de produto
  (`ALCOOL`, `OLEO DIESEL` e afins) apontam para o mesmo vocabulário
  fechado, e a faixa de preço plausível usa piso largo por produto para
  coleta anterior a 2023, para não descartar preço nominal antigo
  legítimo. Mesma deduplicação e mesmos descartes contados por motivo
  em qualquer era.
- Limite honesto: nenhum arquivo semestral real foi baixado nem medido
  ainda; a ingestão foi desenhada defensivamente e os testes são
  offline. A conferência contra a fonte real fica pendente.
- A sobreposição entre arquivo mensal e janela semanal é deduplicada pela
  chave CNPJ + produto + data da coleta; a leitura mais recente vence.
- **Retenção:** o detalhe por revenda guarda as 52 semanas mais recentes da
  base combinada (`--semanas-detalhe` ajusta). Antes do corte, só o
  agregado mensal.
- **Agregado mensal:** por produto e recorte (município, UF e Brasil), com
  média, mediana, mínimo, máximo, amostra de preços, revendas e semanas.
  Método: um preço por revenda e semana (o da coleta mais recente), mês da
  semana de referência, média e mediana simples sem peso por volume — o
  mesmo método das consultas semanais, para a série mensal conferir com as
  semanas individuais.
- Agregado calculado de arquivo oficial é marcado `completo`, com a
  origem declarada por era (`arquivo_semestral` antes de 2023-01,
  `arquivo_mensal` depois), e nunca é substituído por um parcial
  calculado do detalhe retido. Os meses do detalhe também ganham
  agregado (parcial, declarado), para a série mensal ser uniforme até o
  mês corrente. Os metadados da carga registram `cobertura_historico`
  (arquivos por tipo e períodos lidos), e `cobertura_e_metodologia`
  declara os agregados por origem.
- As cargas semanais seguintes preservam detalhe e agregados; a poda do
  detalhe que envelhece acontece na publicação, depois de agregar.

`historico_preco` devolve a série semanal do detalhe ou a mensal dos
agregados. Se a base guarda menos períodos que o pedido, a resposta traz os
disponíveis e um alerta com o comando para alongar — nada é estimado.
`variacao_semana` compara médias de amostras semanais e declara a
composição: recortes abaixo da amostra mínima nas duas semanas são
excluídos e contados, e a comparação pareada mostra a variação só nas
revendas presentes nas duas semanas.

## Combinadas

- `dossie_posto`: ficha, preços atuais e posição entre os pesquisados da
  cidade, comparação com a mesma bandeira e com bandeira branca ×
  bandeiradas, histórico por produto no detalhe retido e
  `cruzamento_sugerido` pelo CNPJ. O que falta (semana única, bandeira com
  amostra pequena) vai em `falhas_parciais`, não some.
- `raio_x_cidade`: retrato de uma semana só, a mesma para todos os
  produtos: estatísticas, mais baratos entre os pesquisados, dispersão,
  tendência das últimas semanas do detalhe e posição da cidade nos rankings
  estadual e nacional por média. Produto sem dado na semana entra como
  seção indisponível com motivo, e o resto responde.

## Governo × bomba: critérios e recusa

`preco_governo_vs_bomba` não chama o projeto irmão
[mcp-portal-transparencia](https://github.com/gersonfreire/mcp-portal-transparencia)
nem qualquer outro servidor. Quem consulta obtém o preço do item do
contrato — por exemplo, no conector do Portal da Transparência, pelo CNPJ —
e o informa na chamada. A resposta declara esse preço como **informado, não
verificado aqui**, e compara com a referência da ANP: o preço do posto,
quando o CNPJ consta na amostra, ou a mediana do recorte.

A comparação só acontece se todos os critérios obrigatórios passarem:

| Critério | Regra |
|---|---|
| Preço unitário | Informado e dentro da faixa plausível do produto; valor total ou de lote é recusado |
| Mesmo produto | Produto do contrato, quando declarado, é o mesmo da referência |
| Mesma unidade | Litro, m³ (GNV) ou botijão de 13 kg (GLP), conforme o produto |
| Mesmo período | Data do preço do contrato a até 31 dias da semana de referência |
| Sem entrega embutida | Preço com entrega ao órgão não se compara ao preço na revenda |
| Impostos comparáveis | Preço sem impostos não se compara ao preço de bomba, que os inclui |

Produto não declarado, entrega desconhecida, impostos desconhecidos e
quantidade informada não recusam sozinhos: viram ressalvas declaradas na
resposta. Qualquer critério obrigatório reprovado devolve
`comparavel: false`, os motivos da recusa e a instrução de obtenção do dado
que falta — **sem** campo de diferença. Quando compara, a leitura é
"acima/abaixo da referência", com o aviso de que diferença, sozinha, não é
prova de sobrepreço nem de irregularidade: volume, prazo, entrega e
condições do contrato podem explicar parte dela.
