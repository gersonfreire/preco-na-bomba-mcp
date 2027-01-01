# Preço na Bomba

<!-- mcp-name: io.github.gersonfreire/preco-na-bomba-mcp -->

[![PyPI](https://img.shields.io/pypi/v/preco-na-bomba-mcp)](https://pypi.org/project/preco-na-bomba-mcp/) [![Downloads](https://img.shields.io/pypi/dm/preco-na-bomba-mcp)](https://pypi.org/project/preco-na-bomba-mcp/) [![Estrelas no GitHub](https://img.shields.io/github/stars/gersonfreire/preco-na-bomba-mcp)](https://github.com/gersonfreire/preco-na-bomba-mcp) [![Licença MIT](https://img.shields.io/github/license/gersonfreire/preco-na-bomba-mcp)](LICENSE)

[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/gersonfreire/preco-na-bomba-mcp/badge)](https://securityscorecards.dev/viewer/?uri=github.com/gersonfreire/preco-na-bomba-mcp)

**Pergunte ao seu assistente quanto custa abastecer e cozinhar na sua cidade —
com fonte, semana de coleta e CNPJ do posto.**

Servidor MCP (Model Context Protocol) em Python que traduz o Levantamento de
Preços de Combustíveis (LPC) da ANP — hoje arquivos CSV semanais para download —
em perguntas em linguagem comum: preço atual por cidade, postos mais baratos,
etanol ou gasolina, preço do botijão de GLP, histórico, variação da semana,
comparação entre cidades, rankings de capitais e UFs, dispersão local,
bandeira branca contra bandeiradas, a cesta mensal da casa, se vale a pena
desviar até o posto mais barato, o custo da viagem da família entre
duas cidades, o vigia local de preço e o diário
local de abastecimento do carro.

**Sem chave, sem cadastro e sem custo para quem usa:** a fonte é dado aberto e
não pede credencial nenhuma. No modo HTTP opcional, quem opera o servidor pode
exigir um token de quem chama — proteção do servidor, não cadastro na fonte.

> **Projeto independente e não oficial.** Sem vínculo com a Agência Nacional do
> Petróleo, Gás Natural e Biocombustíveis (ANP). Usa apenas os arquivos públicos
> do levantamento semanal que a ANP disponibiliza.

## ⭐ Se você baixar ou usar, deixe uma estrela

Se este projeto for útil para você, **dê uma estrela no repositório no GitHub**:
<https://github.com/gersonfreire/preco-na-bomba-mcp>

É rápido, não custa nada e ajuda outras pessoas a encontrar o projeto — e quem mantém a saber
que ele está sendo usado.

Para quem usa pelo conector e nunca passa por aqui, o servidor inclui esse pedido uma única vez
por sessão — na quinta resposta com sucesso, num campo separado (`apoio_ao_projeto`), fora dos
dados e do bloco `fonte`, e nunca dentro de uma exportação em Markdown ou CSV. A exibição à
pessoa depende de o cliente repassar o aviso, o que ainda não foi verificado numa conversa
completa dentro de um cliente. Quem opera o servidor ou não quer o aviso desliga com
`PRECO_NA_BOMBA_PEDIDO_ESTRELA=0`.

## Apoie a manutenção pelo Patreon

Quem quiser apoiar a manutenção com um valor mensal pode fazê-lo pelo
Patreon: <https://www.patreon.com/gersonamorim>. O apoio é voluntário e
nenhuma funcionalidade depende dele: o servidor continua gratuito e
completo para quem não apoiar, e a estrela acima segue sendo a forma
imediata de ajudar.

## Estado do projeto e validação

**Versão 0.22.0 (01/01/2027)**: cesta de combustíveis da casa
(`cesta_combustiveis_da_casa`, 32ª ferramenta, item 27 do roadmap,
issue #22) — custo mensal direto do cenário declarado de litros do
carro (gasolina ou etanol; padrão rotulado de 80 litros) somado aos
botijões de GLP P13 (padrão de 1), pelos preços medianos da cidade na
mesma semana ANP, com semana, coleta e amostra por produto, custo
pelo menor preço pesquisado também mostrado, variação contra a
semana e o mês anteriores quando há histórico comparável e cartão de
até 600 caracteres; produto ou cidade fora da amostra declarado e
fora do total, sem preço estimado. Testado sem internet. Da 0.21.0, o
custo da viagem da família entre duas
cidades (`custo_da_viagem_familia`, 31ª ferramenta, item 26 do roadmap,
issue #20) — litros e custo pela mediana e pelo menor preço pesquisado
de cada cidade na mesma semana ANP, distância e consumo informados ou
cenário padrão declarado (sem calcular rota), diferença destino −
origem só com os dois lados na amostra, cartão de até 600 caracteres e
pedágio, tempo e preço no caminho fora da conta. Testado sem internet.
Da 0.20.0, o modo demonstração hospedado somente
leitura (`MCP_DEMO=1` no HTTP, item 25 do roadmap, issue #21) —
endpoint público sem chave e sem conta, só com as consultas sobre a
base ANP, com limite de taxa por origem e global, teto de uso mensal e
de requisições simultâneas, aviso de demonstração na sessão e log de
acesso desligado; as nove ferramentas locais não aparecem nem
respondem e nenhum arquivo local é lido ou escrito. Nenhuma
demonstração está hospedada: a decisão registrada em
[docs/demonstracao-hospedada.md](docs/demonstracao-hospedada.md) é não
hospedar sem teto financeiro mensal rígido aprovado, provedor e
domínio escolhidos. Testado sem internet. Da 0.19.0, o diário local de
abastecimento do meu carro (`registrar_abastecimento`,
`listar_abastecimentos`,
`remover_abastecimento` e `diario_do_meu_carro`, 27ª a 30ª
ferramentas, item 24 do roadmap, issue #19) — consumo real só de pares
válidos de tanque cheio com odômetro, custo por km, gasto do mês e
paridade etanol × gasolina com o rendimento medido da pessoa, cruzada
com as medianas ANP da cidade num cartão mensal de até 600 caracteres,
sem conta, sincronização ou dado saindo da máquina. Testado sem
internet. Da 0.18.0, o resumo semanal da família
(`resumo_semanal_da_familia`, 26ª ferramenta, item 23 do roadmap,
issue #13) — vigias locais e cesta da cidade num cartão recorrente,
variação pareada por revenda, maior queda e alta entre as pareadas e
diferença estimada entre a mediana e o menor preço pesquisado, com
fórmula e limites, sem recomendação e sem dado saindo da máquina;
conferência explícita e local, sem alerta automático nem coleta em
tempo real. Quinto roteiro pronto, "Acompanhe o preço da minha
família toda semana". Testado sem internet. Da 0.17.0, o painel
semanal visual interativo da cidade (MCP App, item 22 do roadmap,
issue #12) para `cartao_semanal_cidade` e `onde_caiu_o_preco`, com
variação pareada da mediana no cartão e na resposta textual — em
cliente com suporte à extensão MCP Apps, seletores de produto e
cidade/UF, mediana, menor preço pesquisado, variação pareada,
amostra, semana de coleta e fonte ANP dentro da conversa, sem
cálculo paralelo e com a resposta textual completa sem suporte ao
painel; testado sem internet, ainda não num cliente MCP Apps real.
Da 0.16.0, onde caiu o preço esta semana
(`onde_caiu_o_preco`, 25ª ferramenta). Da 0.15.0, o cartão
semanal compartilhável da cidade (`cartao_semanal_cidade`, 24ª
ferramenta). Da 0.14.0, o
alinhamento de preços da cidade (`alinhamento_de_precos_cidade`, 22ª
ferramenta) e a fronteira de preço entre UFs (`fronteira_de_preco`, 23ª
ferramenta). Pipeline semanal, trinta e duas ferramentas via stdio
(publicadas na 0.22.0), o
modo HTTP protegido opcional do item 3 do roadmap, com OAuth 2.1 e provedor externo sem cobrança (0.13.0) — o
stdio local continua gratuito e completo, e quem se autentica no HTTP
usa as mesmas ferramentas — e os arquivos semestrais anteriores a 2023
na ingestão histórica — incluindo histórico com agregados mensais,
combinadas, a comparação governo × bomba, as comparações e rankings
dedicados, a exportação Markdown/CSV, o filtro por bairro, rua ou trecho
do endereço (`trecho_endereco`), a cesta mensal da casa (`cesta_mensal`),
o vigia local de preço (`criar_vigia`, `listar_vigias`, `apagar_vigia`,
`conferir_vigias`) e se vale a pena desviar (`vale_a_pena_desviar`,
0.12.0) —, imagem Docker no GHCR e bloco `fonte` em toda resposta.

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
- **HTTP protegido (0.10.0):** transporte `streamable-http`
  opcional por `MCP_TRANSPORT=http` ou `--transporte http`, com token por
  usuário, token compartilhado e/ou caminho secreto, rota `/health` e
  limites declarados, coberto por testes sem internet
  (`tests/test_http.py`). Ainda não foi testado numa conversa completa
  dentro de um cliente HTTP de verdade; o stdio continua o padrão.
- **Clientes testados em 26/12/2026** (detalhes em "Instalação e clientes"
  abaixo): o Codex reconheceu a configuração publicada e o Cursor subiu o
  servidor e listou as 20 ferramentas; a consulta real de preço foi conferida
  pelo protocolo MCP com o mesmo comando da configuração. Conversa completa
  com o modelo, em qualquer cliente, ainda não foi verificada, e o VS Code
  segue sem teste.

## Ferramentas

Trinta e duas ferramentas (publicadas na 0.22.0), todas com o bloco
`fonte` (semana de referência, datas de coleta, tamanho da amostra,
método e limitações) e,
nas respostas com posto ou revenda, o bloco `cruzamento_sugerido` com o
CNPJ:

| Ferramenta | Responde |
|---|---|
| `preco_atual` | Média, mediana, mínimo e máximo de um produto na cidade, na UF ou no Brasil; com cidade, filtra por bairro/rua (`trecho_endereco`) |
| `postos_mais_baratos` | Ranking dos postos pesquisados na cidade, com endereço, bandeira e CNPJ; filtra por bairro/rua (`trecho_endereco`) |
| `cartao_semanal_cidade` | Cartão curto compartilhável da semana (WhatsApp/redes): mediana, menor preço pesquisado e revenda com CNPJ, variação pareada, amostra e fonte; painel visual em clientes MCP Apps |
| `etanol_ou_gasolina` | Paridade na cidade, regra dos 70% como referência e economia por tanque |
| `botijao_glp` | Preço do GLP P13, revendas mais baratas e variação da semana e do ano |
| `consultar_posto_cnpj` | Ficha da revenda pelo CNPJ, preços atuais, posição na cidade e histórico recente |
| `cobertura_e_metodologia` | Semana vigente, cobertura da amostra por produto, método e limitações |
| `historico_preco` | Série semanal recente ou mensal longa (agregados), com variação período a período |
| `variacao_semana` | Maiores altas e quedas da semana por cidade, UF ou capital, com comparação pareada |
| `onde_caiu_o_preco` | Onde o preço mais caiu e subiu na semana, por cidade e por revenda (pareado por CNPJ), com cartão compartilhável e fonte ANP; painel visual em clientes MCP Apps |
| `dossie_posto` | Dossiê da revenda: ficha, bandeira, histórico por produto e cruzamento pelo CNPJ |
| `raio_x_cidade` | Retrato semanal da cidade: produtos, paridade, dispersão, tendência e rankings |
| `preco_governo_vs_bomba` | Preço público informado × preço de bomba, com critérios e recusa quando não comparável |
| `comparar_cidades` | Duas ou mais cidades lado a lado na mesma semana, com diferença e amostra de cada uma |
| `ranking_ufs_capitais` | Ranking por capitais e/ou UFs, com extremos e a posição da cidade pedida |
| `dispersao_local` | Diferença entre o posto mais caro e o mais barato da cidade, quartis e economia potencial |
| `bandeira_vs_branca` | Bandeira branca contra bandeiradas e preço por bandeira, na cidade, na UF ou no Brasil |
| `cesta_mensal` | Quanto a casa gasta por mês com veículo e botijão, cenários lado a lado e premissas declaradas |
| `cesta_combustiveis_da_casa` | Custo mensal direto por litros do carro + botijões, mediana da cidade, variação semana/mês anterior e cartão |
| `custo_da_viagem_familia` | Custo de combustível de uma viagem entre duas cidades: litros, mediana × menor pesquisado de cada lado, diferença e cartão |
| `vale_a_pena_desviar` | Se desviar até o posto pesquisado mais barato compensa: economia líquida, distância de equilíbrio e veredito com premissas |
| `alinhamento_de_precos_cidade` | Concentração dos preços da cidade: percentual de postos no preço mais comum, série semanal e comparação com a UF |
| `fronteira_de_preco` | Cidade × municípios limítrofes de outra UF: diferença de medianas, persistência e economia por tanque |
| `criar_vigia` | Cria uma vigia local de preço por produto e cidade ou UF, com limite e direção |
| `listar_vigias` | Lista as vigias locais guardadas e a última conferência de cada uma |
| `apagar_vigia` | Apaga uma vigia local pelo id |
| `conferir_vigias` | Confere as vigias contra a semana vigente: cruzou, continua cruzado, não cruzou ou sem amostra |
| `resumo_semanal_da_familia` | Resumo recorrente da família: vigias locais e cesta num cartão, variação pareada por revenda, maior queda/alta e diferença mediana × menor pesquisado com fórmula e limites |
| `registrar_abastecimento` | Registra abastecimento no diário local do carro: data, combustível, litros, valor, odômetro e tanque cheio opcionais |
| `listar_abastecimentos` | Lista os abastecimentos do diário local, com filtro por combustível e mês |
| `remover_abastecimento` | Remove um abastecimento do diário local pelo id |
| `diario_do_meu_carro` | Consumo real, custo por km, gasto do mês e paridade com rendimento medido, cruzada com as medianas ANP da cidade e cartão mensal |

Cinco roteiros prontos acompanham o servidor: "Etanol ou gasolina na
minha cidade", "Raio-X da minha cidade", "Onde caiu o preço esta semana", "Acompanhe o preço
da minha família toda semana" e "Investigar um posto pelo CNPJ" (este
encadeia o cruzamento com o projeto irmão).

Produtos: `gasolina_c`, `gasolina_aditivada`, `etanol`, `diesel_s10`,
`diesel_s500`, `gnv` e `glp_p13` (apelidos como `gasolina`, `diesel` e `glp`
também funcionam). Cidade aceita nome com ou sem acento e UF
(`"Vitória, ES"`) ou código IBGE; nome ambíguo devolve os candidatos, e
cidade fora da amostra recebe explicação com as cidades da mesma UF que têm
dado. Amostra pequena vem sinalizada em `alertas`.

**Bairro ou rua:** `postos_mais_baratos` e `preco_atual` (este com cidade)
aceitam `trecho_endereco` — por exemplo `"Jardim Camburi"`, `"Av. Paulista"`
ou um trecho parcial — com busca sem acento nem diferença de maiúsculas
sobre o endereço coletado (rua, número, complemento e bairro). A resposta
declara quantos postos da cidade foram pesquisados e quantos casaram com o
trecho; se nenhum casar, devolve os bairros e ruas mais frequentes da
amostra como sugestões. É recorte textual pelo endereço, não geográfico: a
fonte não traz coordenadas.

**Cartão semanal compartilhável:** `cartao_semanal_cidade` devolve, no
campo `cartao_compartilhavel`, um texto curto (até 600 caracteres, limite
testado) pronto para colar no WhatsApp ou numa rede social: produto,
cidade/UF, semana de coleta, mediana, menor preço pesquisado e a revenda
com CNPJ, tamanho da amostra, fonte ANP e o link do projeto no rodapé.
Amostra pequena vem declarada dentro do próprio cartão, e cidade fora da
amostra não gera cartão — recebe a explicação de sempre, sem preço
inventado. É o retrato da semana entre os pesquisados, sem recomendação
de posto nem de combustível. Exemplo: "Manda o cartão da gasolina em
Vitória para eu compartilhar". A resposta traz também
`variacao_pareada`: a mediana pareada por CNPJ contra a semana anterior
guardada (só revendas presentes nas duas semanas), que entra no cartão
textual; sem semana anterior ou sem revenda em comum, a indisponibilidade
vem declarada com o motivo, sem estimativa.

**Painel visual interativo (MCP App):** em clientes com
suporte à extensão MCP Apps (`io.modelcontextprotocol/ui`),
`cartao_semanal_cidade` e `onde_caiu_o_preco` declaram
`_meta.ui.resourceUri` para o recurso
`ui://preco-na-bomba/cartao-semanal.html`
(`text/html;profile=mcp-app`, documento único e autossuficiente, sem
recurso externo). O painel mostra, dentro da conversa, seletores de
produto e cidade/UF, mediana, menor preço pesquisado com revenda e CNPJ,
variação pareada com palavra e sinal (queda/alta, nunca só por cor),
tamanho da amostra, semana e datas de coleta e fonte ANP, alerta de
amostra pequena, estado vazio honesto para cidade fora da amostra (sem
preço estimado) e botão de copiar o cartão textual exatamente como veio
— produto, cidade, semana, amostra, fonte e links. Os seletores chamam
as próprias ferramentas pelo cliente (`tools/call`) e o painel lê os
mesmos campos da resposta textual (`structuredContent`), sem cálculo
paralelo. Acessibilidade: rótulos nos campos, navegação por teclado,
foco visível, contraste nos temas claro e escuro e aviso para leitores
de tela. Sem suporte ao painel, nada muda: a resposta textual continua
completa. Limite honesto: o painel foi testado sem internet (registro do
recurso e das ferramentas, documento e renderização sobre base
sintética com queda, alta, amostra pequena e cidade fora da amostra),
mas **ainda não foi testado num cliente MCP Apps real**; nenhum cliente
é declarado como testado para o painel.

**Onde caiu o preço:** `onde_caiu_o_preco` lista as maiores quedas e altas da semana por cidade e por
revenda, só com revendas presentes nas duas semanas comparadas
(pareado por CNPJ, para a mudança de composição da amostra não virar
variação de preço). Cidade só ranqueia com amostra pareada mínima
declarada; as excluídas vêm contadas. O cartão compartilhável (até 600
caracteres) traz as maiores quedas, a maior alta, as duas semanas, a
amostra e a fonte ANP. Variação passada entre pesquisados, sem
recomendação de posto nem de combustível. Exemplo: "Onde caiu a
gasolina esta semana no ES?".

**Cesta mensal:** `cesta_mensal` soma o veículo e o botijão com premissas
explícitas e editáveis — quilômetros por mês, consumo em km/l para gasolina
e etanol (e km/m³ para GNV ou km/l para diesel, quando informados) e
botijões por mês. Sem informar, valem os padrões declarados na resposta:
1.000 km/mês, 12 km/l na gasolina, 8,4 km/l no etanol (70% do consumo de
gasolina usado, como referência) e 1 botijão por mês; GNV e diesel só
entram com consumo informado. Os cenários usam preços da mesma semana, com
a amostra de cada produto, e mostram o custo pela mediana da cidade e pelo
posto ou revenda mais barato pesquisado — o total usa a mediana, ou o mais
barato com `base_preco="mais_barato_pesquisado"`. O botijão aparece à parte
e no total. Dá para comparar com outra cidade na mesma semana
(`cidade_comparacao`) e ver a variação da cesta contra a semana anterior e
o mesmo mês do ano anterior, quando a base guarda. Produto sem amostra sai
do cenário com aviso, sem preço estimado de outra cidade ou semana, e a
resposta não indica combustível nem posto: apresenta os cenários e a
paridade etanol × gasolina com as ressalvas da regra dos 70%.

**Cesta de combustíveis da casa:** `cesta_combustiveis_da_casa` faz a
conta direta de quem já sabe quantos litros usa: litros do carro
(gasolina ou etanol) e botijões de GLP por mês, informados ou no
cenário padrão declarado de 80 litros + 1 botijão, custeados pelos
preços medianos da cidade na mesma semana ANP. A resposta traz semana,
coleta e amostra de cada produto, o custo pelo menor preço pesquisado
de cada parte, a variação contra a semana anterior e o mês anterior
quando há histórico comparável e um cartão compartilhável de até 600
caracteres. Produto ou cidade fora da amostra vem declarado e aquela
parte fica fora do total, sem preço estimado; amostra pequena vem
sinalizada. Sem recomendação de posto ou combustível. Para partir de
km/mês e consumo do carro, a ferramenta é a `cesta_mensal` acima.

**Vale a pena desviar:** `vale_a_pena_desviar` pega os
postos pesquisados mais baratos da cidade — os mesmos candidatos de
`postos_mais_baratos`, com `trecho_endereco` opcional — e faz a conta que
decide o abastecimento: com a quantidade pretendida (litros, ou m³ no GNV),
o consumo do carro (km/l, ou km/m³ no GNV) e, se informado, o desvio extra
de ida e volta em quilômetros, cada posto devolve economia bruta, custo do
combustível queimado no desvio, **economia líquida**, **distância de
equilíbrio** (quantos quilômetros extras aquele posto suporta antes de a
economia zerar) e veredito vale / não vale / empata dentro de uma margem
declarada (R$ 0,50 por padrão, editável). O preço de referência é declarado
e escolhido por quem consulta: mediana da cidade (padrão), posto habitual
pelo CNPJ ou preço informado; referência por CNPJ sem preço do produto na
semana falha de forma declarada, sem cair silenciosamente para a mediana.
Sem desvio informado, não há veredito fechado: a distância de equilíbrio de
cada posto é o limite para comparar com o próprio trajeto. A distância é
**sempre informada por quem consulta** — a fonte não traz coordenadas e o
servidor não calcula nem estima rota — e o mesmo desvio informado é
aplicado a cada candidato como cenário. A conta é só de combustível: tempo,
trânsito e desgaste não entram, e isso é declarado na resposta. GLP fica
fora, com recusa explicada: o botijão costuma ser entregue em casa.
Exemplo: "Vale a pena desviar 6 km para abastecer 40 litros de gasolina em
Vitória, com o carro fazendo 12 km/l?".

**Alinhamento e fronteira:**
`alinhamento_de_precos_cidade` mede quantos postos da cidade praticam
exatamente o preço mais comum, com dispersão, série das últimas semanas
armazenadas (lacunas declaradas), comparação com as outras cidades da
mesma UF na amostra e alerta descritivo quando 90% ou mais ficam no
mesmo preço por três ou mais semanas seguidas. É padrão descritivo para
estudo mais profundo: preço igual, por si só, não mostra a causa — custos
regionais semelhantes e mesma distribuidora também produzem preços
parecidos. `fronteira_de_preco` compara a cidade com os municípios
limítrofes de outra UF (pares derivados da malha municipal simplificada
do IBGE, guardados em `fronteiras.json` com fonte e método): diferença de
medianas, persistência na série semanal, posto mais barato de cada lado e
economia por tanque com deslocamento sempre informado, nunca calculado.
Vizinha sem dado na semana é declarada, nunca estimada, e a diferença não
atribui causa (imposto, logística e concorrência local não são medidos).

**Vigia local:** `criar_vigia` guarda um limite de preço por produto e
cidade ou UF — por exemplo, gasolina abaixo de R$ 6,20 em Vitória, ou o
botijão acima de R$ 125 na UF — num arquivo JSON desta máquina
(`dados/vigias.json`, configurável por `PRECO_NA_BOMBA_VIGIAS`), fora da
base de preços. O preço de referência é a mediana da semana (ou média, ou
mínimo, com `metrica`), e cruzou quando ele fica no limite ou além dele, na
direção escolhida. `conferir_vigias` compara cada vigia com a semana
vigente e avisa o cruzamento **uma única vez**, na transição: enquanto o
preço seguir do mesmo lado, a conferência diz que continua cruzado, sem
repetir o aviso; `marcar_como_visto=false` confere sem consumir o aviso.
Vigia sem amostra na semana vigente é declarada sem amostra — nunca
tratada como cruzamento nem como silêncio — e a exportação da conferência
vem parcial. Limites honestos: **sem notificação em segundo plano, sem
conta e sem dado saindo da máquina**; a conferência acontece quando a
pessoa pergunta, ou ao atualizar a base se ela ligar a opção
`preco-na-bomba-atualizar --conferir-vigias`. Apagar o arquivo de vigias
apaga todas, e nenhum dado de vigia entra na base de preços.

**Resumo semanal da família:**
`resumo_semanal_da_familia` junta, num cartão recorrente de até 600
caracteres, as vigias locais conferidas na semana da cesta (transição
declarada; "sem amostra" nunca é cruzamento nem silêncio), a cesta
mensal da cidade com os consumos informados ou os padrões declarados,
a variação frente à semana anterior **pareada por revenda** (só
revendas presentes nas duas semanas, por CNPJ; mediana pareada de
cada produto multiplicada pela quantidade do mês), a maior queda e a
maior alta entre as revendas pareadas da cidade nos produtos
acompanhados (cesta e vigias), com amostra e semana de coleta, e a
diferença estimada no mês entre pagar a mediana e pagar o menor preço
pesquisado, com fórmula e limites (não desconta deslocamento nem
tempo, o menor preço pode não se manter e amostra pequena vem
sinalizada). Sem vigia cadastrado, o resumo ainda responde com a
cesta e explica como criar o primeiro vigia; cidade fora da amostra
não gera cartão nem preço estimado. O `cartao_compartilhavel` traz
semana, amostra por produto, fonte ANP e os links da vitrine e do
projeto, dentro do limite testado. O roteiro "Acompanhe o preço da
minha família toda semana" deixa claro que a conferência é explícita
e local, quando a pessoa pergunta: **não há alerta automático, conta,
sincronização nem dado saindo da máquina, e a coleta semanal não é
tempo real**. Sem recomendação de posto nem de combustível. Exemplo:
"Como ficou o preço da minha família esta semana em Vitória?"

**Diário do meu carro:**
`registrar_abastecimento` guarda data, combustível, litros (m³ no
GNV), valor, odômetro opcional e se encheu o tanque num arquivo JSON
desta máquina (`dados/diario-abastecimentos.json`, configurável por
`PRECO_NA_BOMBA_DIARIO`), fora da base de preços;
`listar_abastecimentos` e `remover_abastecimento` gerenciam os
registros. `diario_do_meu_carro` calcula o consumo real só com **pares
válidos de tanque cheio com odômetro** do mesmo combustível: o
denominador é a soma dos litros colocados depois do primeiro tanque
cheio até o segundo, inclusive, sobre a distância entre os odômetros,
com pares, quilômetros e litros declarados. Par com combustível
misturado, odômetro que não avança ou consumo fora da faixa plausível
é descartado e declarado, nunca corrigido em silêncio. A resposta traz
ainda o custo por km registrado, o gasto do mês com período explícito
e a paridade etanol × gasolina com o **rendimento medido da pessoa** —
sem pares suficientes, a regra de referência dos 70% aparece rotulada
como referência. Com a cidade, cruza com as medianas ANP da semana
(amostra e fonte declaradas) e monta o cartão mensal compartilhável de
até 600 caracteres, com a fórmula da diferença estimada por 1.000 km;
cidade fora da amostra vem declarada, sem preço estimado e sem
derrubar o diário. Limites honestos: **sem conta, sincronização, GPS,
leitura automática de nota ou dado saindo da máquina**; apagar o
arquivo do diário apaga todos os registros, e o cartão traz o gasto do
mês registrado — confira o texto antes de compartilhar. Sem indicação
de posto nem de combustível: os cenários aparecem lado a lado.
Exemplo: "Registre 38 litros de gasolina por R$ 232, odômetro 84500,
tanque cheio" e depois "Quanto meu carro consome e gastou no mês em
Vitória?"

- "Etanol ou gasolina em Campinas esta semana?"
- "Quais os postos de diesel S10 mais baratos em Curitiba?"
- "Postos de gasolina mais baratos em Jardim Camburi, Vitória?"
- "Quanto está o botijão de gás na minha cidade? Subiu?"
- "Esse posto, pelo CNPJ, cobra quanto e como vem precificando?"
- "Como o diesel S10 evoluiu em Curitiba no último ano?"
- "Onde a gasolina mais subiu esta semana?"
- "O governo pagou mais caro que o preço da bomba?"
- "Gasolina em São Paulo, Rio e Belo Horizonte: onde está mais barata?"
- "Qual capital tem a gasolina mais cara do país?"
- "Posto sem bandeira é mais barato em Recife?"
- "Quanto minha casa gasta por mês com combustível e botijão em Vitória, rodando 800 km?"
- "Vale a pena desviar 6 km para abastecer 40 litros de gasolina em Vitória?"
- "Me avise quando a gasolina em Vitória cair abaixo de R$ 6,20"
- "Como ficou o preço da minha família esta semana em Vitória?"
- "Quanto meu carro consome de verdade, e quanto gastei no mês?"

Nos rankings de comparação, recorte com amostra menor que a mínima
declarada (5 preços, por padrão) fica fora do ranking e aparece sinalizado,
sem posição — amostra pequena não vira manchete.

**Exportação:** toda ferramenta aceita `formato="markdown"` ou
`formato="csv"` (o padrão é `json`, a resposta de sempre). O Markdown é um
relatório pronto para colar num documento — título, parâmetros, fonte com
semana de coleta e limitações, aviso de parcialidade e tabelas por seção; o
raio-X exportado, por exemplo, cola direto com fonte e semana. O CSV é uma
planilha só, com números crus (vírgula separadora, ponto decimal), fonte e
aviso nas linhas `#` do topo e a coluna `secao` identificando a parte de
cada registro nas combinadas. Exportação parcial — falha parcial, cidade
sem dado, produto da cesta sem amostra, recorte excluído do ranking, lista
cortada pelo limite pedido ou série mais curta que a pedida — vem
sinalizada no campo `parcial` e dentro
do próprio conteúdo, no mesmo padrão do projeto irmão.

## Limites honestos

- **Não é censo de postos.** O levantamento da ANP é uma **amostra** em cerca de
  459 localidades (386 municípios na semana mais recente medida). Cidade fora
  da amostra não tem dado — a resposta diz isso, em vez de estimar. "Postos
  mais baratos" significa "entre os pesquisados naquela semana", e a resposta
  declara quantos foram.
- **Não é tempo real.** O preço é o da **data de coleta** da semana de
  referência. Toda resposta traz semana e datas de coleta no bloco `fonte`.
- **Sem "perto de mim" oficial.** A fonte traz endereço e CEP, não coordenadas.
  O filtro por bairro/rua (`trecho_endereco`) é textual sobre o endereço
  coletado: aproxima pelo nome do bairro ou da rua, sem prometer distância.
- **Média simples, não ponderada.** Médias e medianas são calculadas sobre os
  preços coletados, sem peso por volume vendido, e o método é declarado.
- **Desvio informado, nunca calculado.** Em `vale_a_pena_desviar`, a
  distância do desvio vem de quem consulta; sem ela, a resposta devolve a
  distância de equilíbrio de cada posto em vez de um veredito fechado. A
  conta é só de combustível — tempo, trânsito e desgaste ficam fora, de
  forma declarada.
- **Vigia sem notificação.** O vigia local só confere quando a pessoa
  pergunta (ou na atualização da base, com a opção ligada); ele não vigia
  em segundo plano nem envia aviso por conta própria. O resumo semanal
  da família segue a mesma regra: conferência explícita e local, sem
  alerta automático e sem dado saindo da máquina.
- **Diário só nesta máquina.** Os abastecimentos do diário ficam num
  arquivo JSON local, fora da base; sem conta, sincronização ou envio.
  Consumo só com pares válidos de tanque cheio com odômetro — sem par,
  a paridade usa a regra de referência dos 70%, rotulada. No HTTP com
  credencial compartilhada, quem compartilha a credencial compartilha
  também o diário padrão de quem opera (ver modo HTTP abaixo).
- **Não recomenda posto nem marca.** Ordena por preço coletado e mostra os
  dados; qualidade de combustível e atendimento não são medidos pela fonte.
- **Painel visual depende do cliente.** O painel MCP App só
  aparece em clientes com suporte à extensão; nos demais, a resposta
  textual é completa. O painel ainda não foi testado num cliente MCP Apps
  real — só o registro, o documento e a renderização sobre base sintética.

## Onde o projeto aparece

- **Página dos projetos:** https://gersonfreire.github.io/ — vitrine dos quatro servidores MCP de dados abertos
- **Registro oficial de servidores MCP:** `io.github.gersonfreire/preco-na-bomba-mcp` (versão atual publicada)
- **Glama:** nota A na avaliação do diretório — https://glama.ai/mcp/servers/gersonfreire/preco-na-bomba-mcp
- **LightNow:** https://lightnow.ai/servers/io.github.gersonfreire/preco-na-bomba-mcp

Downloads e clones incluem automação de diretórios e instaladores;
não são contagem de usuários.


## Projetos irmãos

Este projeto faz parte de um conjunto de quatro servidores MCP do mesmo
mantenedor, ligados pelo **código IBGE do município** e, onde existe, pelo
**CNPJ** da revenda ou do fornecedor. Os quatro citam-se mutuamente;
nenhum servidor chama o outro — quem cruza é o assistente, com os
conectores instalados lado a lado.

| Projeto | Responde |
|---|---|
| **Preço na Bomba** (`preco-na-bomba-mcp`, este) | Quanto custa no mercado, por posto, cidade e semana (ANP) |
| **[Portal da Transparência](https://github.com/gersonfreire/mcp-portal-transparencia)** | Quanto o governo federal pagou, a quem, e com que sanções (CGU) |
| **[Escola da Minha Cidade](https://github.com/gersonfreire/escola-da-minha-cidade-mcp)** | Como estão as escolas e o IDEB da cidade (INEP) |
| **[SICONFI — minha cidade fiscal](https://github.com/gersonfreire/siconfi-mcp)** | Quanto a prefeitura e o estado arrecadaram e gastaram (Tesouro Nacional) |

Com os conectores instalados lado a lado, dá para responder perguntas que
nenhum deles responde sozinho:

- "Esse posto vende para o governo? Está sancionado?" (Preço na Bomba +
  Portal, pelo CNPJ)
- "O preço que o órgão pagou pelo diesel está acima do preço da bomba na
  cidade?" (Preço na Bomba + Portal)
- "A cidade onde o botijão é mais barato também tem boas escolas?" (Preço
  na Bomba + Escola da Minha Cidade, pelo código IBGE)
- "O gasto por habitante subiu — e o botijão, no mesmo período?" (SICONFI
  + Preço na Bomba, contexto de custo de vida, sem fingir causalidade)
- "Quanto a União repassou para a educação da minha cidade — e como está
  o IDEB da rede municipal?" (Portal + Escola da Minha Cidade)

Toda resposta com posto ou revenda traz o bloco `cruzamento_sugerido` com o
CNPJ e as consultas sugeridas no projeto irmão. Nos projetos novos, as
respostas com município estão previstas para trazer o mesmo bloco com o
código IBGE e as consultas sugeridas nos irmãos.

## Instalação e clientes

Primeiro gere a base de preços (baixa os arquivos semanais da ANP e publica
o SQLite; repita nas semanas seguintes para atualizar):

```bash
uvx --from preco-na-bomba-mcp preco-na-bomba-atualizar --destino /caminho/para/precos.db
```

Nas configurações abaixo, troque `/caminho/para/precos.db` pelo caminho da
base gerada e garanta o `uvx` no PATH que o cliente enxerga. Na primeira
execução o `uvx` baixa o pacote do PyPI; depois usa o cache local.

### Compatibilidade

Clientes efetivamente testados pelo projeto:

| Cliente | Transporte | Versão e data do teste | O que foi provado | Limitações conhecidas |
|---|---|---|---|---|
| Codex | stdio | codex-cli 0.164.0-alpha.9, 26/12/2026 | Reconheceu a configuração `config.toml` abaixo (`codex mcp list`/`get`, servidor habilitado) | Sem sessão autenticada do modelo: a conversa completa não foi verificada (ver abaixo) |
| Cursor | stdio | Cursor CLI 2026.12.23-045d656, 26/12/2026 | Subiu o servidor pela configuração abaixo e listou as 20 ferramentas (`cursor-agent mcp list-tools`), mesmo sem login | Conversa completa com o modelo não verificada |

A consulta real foi conferida em 26/12/2026 pelo protocolo MCP, com o mesmo
comando, argumentos e variável das configurações abaixo e a base gerada da
fonte real: o servidor (versão 0.9.0, via `uvx`) listou as 20 ferramentas e
os 3 roteiros e respondeu `preco_atual` para gasolina em Vitória/ES —
mediana de R$ 6,47 na semana de referência de 14/12/2026, amostra de 12
preços, com o bloco `fonte`. Isso prova o servidor e a configuração; não
prova a conversa dentro de um cliente, que depende de sessão autenticada de
cada um.

O VS Code tem configuração pronta abaixo, seguindo a documentação oficial,
mas ainda **não foi testado** — o CLI headless não sobe servidor MCP sem a
sessão do Copilot — e por isso não entra na tabela. Se você usar um cliente
fora da tabela, conte o resultado nas issues: é assim que um cliente entra
nela, com versão e data reais.

**Codex (stdio, testado).** Em `~/.codex/config.toml`:

```toml
[mcp_servers.preco-na-bomba]
command = "uvx"
args = ["preco-na-bomba-mcp"]
env = { PRECO_NA_BOMBA_BASE = "/caminho/para/precos.db" }
```

**Cursor (stdio, testado).** Em `~/.cursor/mcp.json` (todos os projetos) ou
`.cursor/mcp.json` (um projeto):

```json
{
  "mcpServers": {
    "preco-na-bomba": {
      "command": "uvx",
      "args": ["preco-na-bomba-mcp"],
      "env": { "PRECO_NA_BOMBA_BASE": "/caminho/para/precos.db" }
    }
  }
}
```

**VS Code (stdio, não testado).** O VS Code atual lê o formato portátil
`mcpServers` de `~/.copilot/mcp-config.json` (todos os espaços de trabalho)
ou de `.mcp.json` na raiz do projeto (compartilhável com a equipe):

```json
{
  "mcpServers": {
    "preco-na-bomba": {
      "type": "stdio",
      "command": "uvx",
      "args": ["preco-na-bomba-mcp"],
      "env": { "PRECO_NA_BOMBA_BASE": "/caminho/para/precos.db" }
    }
  }
}
```

## Uso com Docker

A cada release, uma imagem é publicada no GitHub Container Registry
(`ghcr.io/gersonfreire/preco-na-bomba-mcp`, para amd64 e arm64), então não
é preciso instalar Python. O padrão da imagem é stdio: o contêiner roda
com `-i`, sem porta publicada; o HTTP protegido é opt-in (seção abaixo).

A imagem **não embute a base de preços** — a base derivada não é
redistribuída enquanto a licença não for confirmada. Gere a base num
volume, uma vez, e monte o mesmo volume ao subir o servidor:

```bash
# 1. Gerar (e, nas semanas seguintes, atualizar) a base no volume
docker run --rm -v preco-na-bomba-dados:/dados \
  ghcr.io/gersonfreire/preco-na-bomba-mcp:latest \
  preco-na-bomba-atualizar --destino /dados/precos.db

# 2. Servidor MCP via stdio, lendo a base do volume
docker run --rm -i -v preco-na-bomba-dados:/dados \
  ghcr.io/gersonfreire/preco-na-bomba-mcp:latest
```

A imagem já define `PRECO_NA_BOMBA_BASE=/dados/precos.db` e
`PRECO_NA_BOMBA_VIGIAS=/dados/vigias.json` e
`PRECO_NA_BOMBA_DIARIO=/dados/diario-abastecimentos.json`, para vigias
e diário também ficarem no volume. Para alongar a
série na primeira carga, acrescente `--historico-meses 24` ao comando de
atualização. Quem preferir montar uma pasta do hospedeiro no lugar do
volume nomeado (`-v /caminho/para/dados:/dados`) precisa garantir escrita
para o usuário do contêiner (uid 10001). Para construir localmente:
`docker build -t preco-na-bomba-mcp .`

## Modo HTTP protegido (opcional)

O padrão continua stdio, para clientes locais. Para expor o conector a
outras pessoas — por exemplo, um conector personalizado que fala
`streamable-http` —, suba o mesmo servidor em HTTP:

```bash
MCP_TRANSPORT=http preco-na-bomba-mcp
# equivalente: preco-na-bomba-mcp --transporte http
```

Por padrão ele escuta só em `127.0.0.1:8000`, com o endpoint MCP em
`/mcp` e a rota aberta `GET /health` (status, versão e se a base está no
lugar — nunca caminho nem credencial). As ferramentas respondem
igual ao stdio, sobre a base local de quem opera.

**Proteção.** Fora da máquina local (`MCP_HOST` diferente de `127.0.0.1`),
o servidor **se recusa a iniciar** sem uma destas proteções, salvo
dispensa explícita (`MCP_PERMITIR_SEM_AUTENTICACAO=1`, para quem já
protege de outro jeito, como autenticação num proxy ou rede privada):

- `MCP_TOKENS_POR_USUARIO`: um token por pessoa, no formato
  `nome=token,outra=token`, exigido como `Authorization: Bearer <token>`.
  Cada nome identifica quem chamou dentro do processo: o arquivo de
  vigias e o diário são separados por pessoa (`dados/vigias-<nome>.json`
  e `dados/diario-abastecimentos-<nome>.json`, ao lado dos padrões) e
  revogar alguém é tirar a entrada dela e reiniciar, sem
  trocar o token das outras. No máximo 100 tokens nomeados.
- `MCP_TOKEN`: um token compartilhado, também como
  `Authorization: Bearer <token>`, para clientes que permitem configurar
  cabeçalhos. Sem identidade: quem compartilha o token compartilha
  também os arquivos padrão de vigias e do diário de quem opera.
- `MCP_SEGREDO_URL`: caminho secreto; o endpoint passa a ser
  `/mcp/<segredo>`, para clientes que não enviam cabeçalho de
  autenticação próprio. Trate a URL completa como uma senha. Também sem
  identidade por pessoa: vigias e diário são os dos arquivos padrão.
- **OAuth 2.1 com provedor externo** (`MCP_OAUTH_ISSUER`): para quem já
  tem um provedor de identidade (Keycloak, Auth0, Google, Microsoft
  Entra etc.), o servidor valida o access token JWT de quem chama
  contra as chaves públicas do provedor (JWKS), conferindo emissor,
  audiência e validade, e serve os metadados de descoberta do recurso
  protegido (RFC 9728) para o cliente achar o provedor sozinho. O `sub`
  do token separa vigias e diário por pessoa. É só validação: sem contas
  próprias, sem tela de login e sem cobrança — o stdio local continua
  gratuito e completo, e no HTTP quem se autentica usa as mesmas
  ferramentas. Configuração mínima:

  ```bash
  MCP_TRANSPORT=http MCP_HOST=0.0.0.0 \
    MCP_OAUTH_ISSUER=https://provedor.exemplo.com.br \
    MCP_OAUTH_RESOURCE=https://mcp.exemplo.com.br/mcp \
    preco-na-bomba-mcp
  ```

  `MCP_OAUTH_RESOURCE` é a URL pública do endpoint e vira a audiência
  esperada do token (ou defina `MCP_OAUTH_AUDIENCE` com o identificador
  deste serviço no provedor). Opcionais: `MCP_OAUTH_SCOPES` (escopos
  exigidos), `MCP_OAUTH_JWKS_URL` e `MCP_OAUTH_ALGORITHMS` (padrão
  `RS256,ES256`; só algoritmos assimétricos). Token opaco não é aceito,
  e a validação ainda não foi testada contra um provedor real nem num
  cliente MCP com OAuth — detalhe e limites em
  [docs/seguranca-http.md](docs/seguranca-http.md).

Token e caminho secreto podem ser usados juntos; nesse caso, os dois são
exigidos. OAuth pode coexistir com os tokens (qualquer credencial válida
entra), mas não com o caminho secreto. Cada valor precisa ter pelo menos 16 caracteres, mas para uso
público gere pelo menos 32 bytes aleatórios —
`python -c "import secrets; print(secrets.token_urlsafe(32))"` —; valores
mais curtos geram aviso na inicialização. Com caminho secreto, o log de
acesso do processo fica desligado para o segredo não ir parar nos logs.

**Limites declarados:** no máximo 1.000 sessões HTTP, 30 minutos de
ociosidade por sessão, corpo de requisição MCP de até 4 MiB e 100 tokens
nomeados. Não há limite de taxa nem cota por pessoa no HTTP protegido,
nem contas próprias: quem expõe o servidor publicamente termina HTTPS
num proxy confiável, aplica limite de taxa e alertas nele e define
`MCP_ALLOWED_HOSTS` com o domínio público (validação de Host/Origin
contra DNS rebinding). O detalhe, com o plano de resposta a incidentes,
está em [docs/seguranca-http.md](docs/seguranca-http.md).

**Demonstração hospedada (0.20.0; preparada, não no ar).** `MCP_DEMO=1` no
transporte HTTP liga o modo demonstração: endpoint público somente
leitura, sem chave e sem conta, só com as 22 consultas sobre a base ANP
— vigias locais, resumo da família e diário não aparecem nem respondem,
e nenhum dado pessoal é guardado —, com limite de taxa por origem
(30/min) e global (300/min), teto de uso mensal (100.000 requisições;
ao bater, 503 até virar o mês) e teto de requisições simultâneas (8),
todos configuráveis e sem valor "sem limite". Não combina com token,
caminho secreto nem OAuth, e o stdio local continua gratuito e
completo. **Nenhuma demonstração está hospedada hoje**: a decisão
registrada é não hospedar sem teto financeiro mensal rígido aprovado e
provedor escolhido, e o código está pronto para quando isso acontecer.
Decisão, limites, atualização semanal da base, medição e critérios de
desligamento em
[docs/demonstracao-hospedada.md](docs/demonstracao-hospedada.md).

Com Docker, o HTTP é opt-in na mesma imagem (o padrão da imagem segue
stdio): publique a porta, escute em `0.0.0.0` dentro do contêiner e
defina a proteção:

```bash
docker run -d -p 8000:8000 -v preco-na-bomba-dados:/dados \
  -e MCP_TRANSPORT=http -e MCP_HOST=0.0.0.0 \
  -e MCP_TOKENS_POR_USUARIO="ana=<token-longo-e-aleatorio>" \
  ghcr.io/gersonfreire/preco-na-bomba-mcp:latest
curl http://127.0.0.1:8000/health
```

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

Para alongar a série, rode uma vez com os arquivos oficiais agrupados:

```bash
preco-na-bomba-atualizar --historico-meses 24
# ou um intervalo: --historico-desde 2023-01 --historico-ate 2026-11
# antes de 2023, os arquivos semestrais (desde 2004):
preco-na-bomba-atualizar --historico-semestre-desde 2004-S1
# ou os últimos semestres: --historico-semestres 10
```

O modo histórico baixa os arquivos mensais (a página agrupa mensalmente
desde janeiro de 2023) e, quando pedido, os semestrais anteriores a 2023
(desde 2004, nos dois grupos oficiais — combustíveis automotivos e GLP
P13; semestre incompleto aborta a carga). `--historico-desde` anterior a
2023-01 puxa os semestrais do trecho antigo e os mensais de 2023 em
diante numa carga só. A ingestão deduplica a sobreposição com a janela
semanal e guarda o detalhe por revenda só das 52 semanas mais recentes
(`--semanas-detalhe` ajusta). Antes do corte, ficam agregados mensais por
produto e recorte (município, UF e Brasil): média, mediana, mínimo, máximo,
amostra, revendas e semanas, calculados de um preço por revenda e semana,
com o mês da semana de referência. Agregado vindo de arquivo oficial
(mensal ou semestral) é marcado completo, com a origem declarada
(`arquivo_mensal` ou `arquivo_semestral`), e nunca é rebaixado por um
parcial calculado do detalhe. As cargas semanais seguintes preservam
detalhe e agregados, e `cobertura_e_metodologia` declara os agregados
por origem e a cobertura do histórico da carga.

Limite honesto: a ingestão semestral foi desenhada defensivamente
(arquivo em ZIP ou CSV, codificação legada, cabeçalho com acento, grafias
antigas de produto e faixa de preço da era) e coberta por testes
offline; a conferência contra um arquivo semestral real da ANP ainda
está pendente. Schema diferente do esperado aborta a carga inteira,
como nos mensais.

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
| `PRECO_NA_BOMBA_VIGIAS` | Caminho do arquivo JSON das vigias locais de preço (padrão `dados/vigias.json`, fora da base) |
| `PRECO_NA_BOMBA_DIARIO` | Caminho do arquivo JSON do diário local de abastecimento (padrão `dados/diario-abastecimentos.json`, fora da base) |
| `PRECO_NA_BOMBA_PEDIDO_ESTRELA` | `0` desliga o pedido de estrela no GitHub que aparece uma vez por sessão, na quinta resposta com sucesso, fora dos dados e do bloco `fonte` |
| `MCP_TRANSPORT` | `stdio` (padrão) ou `http` (streamable-http protegido) |
| `MCP_HOST` | Endereço do modo HTTP (padrão `127.0.0.1`; `0.0.0.0` em contêiner) |
| `PORT` ou `MCP_PORT` | Porta do modo HTTP (padrão 8000) |
| `MCP_HTTP_PATH` | Caminho do endpoint MCP no modo HTTP (padrão `/mcp`) |
| `MCP_TOKENS_POR_USUARIO` | Um token por pessoa: `nome=token,outra=token` |
| `MCP_TOKEN` | Token compartilhado do modo HTTP |
| `MCP_SEGREDO_URL` | Caminho secreto: o endpoint vira `/mcp/<segredo>` |
| `MCP_ALLOWED_HOSTS` | Domínios aceitos no cabeçalho Host (proteção contra DNS rebinding) |
| `MCP_PERMITIR_SEM_AUTENTICACAO` | `1` dispensa a proteção fora da máquina local |
| `MCP_DEMO` | `1` liga o modo demonstração somente leitura no HTTP (sem chave, com limites; não combina com token/OAuth) |
| `MCP_DEMO_LIMITE_POR_MINUTO` | Limite da demonstração por origem (padrão 30/min) |
| `MCP_DEMO_LIMITE_GLOBAL_POR_MINUTO` | Limite global da demonstração (padrão 300/min) |
| `MCP_DEMO_TETO_REQUISICOES_MES` | Teto de uso mensal da demonstração (padrão 100.000; ao bater, 503) |
| `MCP_DEMO_MAX_SIMULTANEAS` | Requisições simultâneas na demonstração (padrão 8) |
| `MCP_DEMO_CONFIAR_PROXY` | `1` usa o primeiro IP de `X-Forwarded-For` como origem na demonstração (só se o proxy sobrescreve o cabeçalho) |

## Documentação

- [ROADMAP.md](ROADMAP.md) — itens numerados e priorizados por valor e
  complexidade.
- [docs/validacao-fonte-anp.md](docs/validacao-fonte-anp.md) — spike de
  validação da fonte, com números medidos.
- [docs/historico-e-combinadas.md](docs/historico-e-combinadas.md) — método
  do histórico agregado e critérios de comparabilidade governo × bomba.
- [docs/seguranca-http.md](docs/seguranca-http.md) — proteções, limites e
  plano de resposta a incidentes do modo HTTP.
- [docs/demonstracao-hospedada.md](docs/demonstracao-hospedada.md) —
  decisão sobre o endpoint hospedado de demonstração (não hospedar sem
  teto de custo aprovado), limites do modo `MCP_DEMO` e operação.
- [CHANGELOG.md](CHANGELOG.md), [SECURITY.md](SECURITY.md) e
  [SUPPORT.md](SUPPORT.md).

## Licença

[MIT](LICENSE). Os dados de preços são do levantamento público da ANP, citados
como fonte em toda resposta; este repositório não redistribui a base bruta.
