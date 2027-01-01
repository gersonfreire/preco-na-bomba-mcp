# Changelog

Todas as mudanças relevantes deste projeto são registradas aqui, no formato
[Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/), e as versões
seguem [versionamento semântico](https://semver.org/lang/pt-BR/).

## [Não lançado]

## [0.22.0] - 2027-01-01

### Adicionado

- Cesta de combustíveis da casa (`cesta_combustiveis_da_casa`, 32ª
  ferramenta, issue #22, item 27 do roadmap): custo mensal direto do
  cenário declarado de litros do carro (gasolina ou etanol; padrão
  rotulado de 80 litros) somado aos botijões de GLP P13 (padrão de 1),
  pelos preços medianos da cidade na mesma semana ANP, com semana,
  coleta e amostra por produto e o custo pelo menor preço pesquisado
  de cada parte também mostrado. Variação contra a semana anterior e
  o mês anterior quando há histórico comparável; produto ou cidade
  fora da amostra vem declarado e aquela parte fica fora do total, sem
  preço estimado, com amostra pequena sinalizada. Cartão
  compartilhável de até 600 caracteres e exportação Markdown/CSV com
  fonte ANP e limites (coleta semanal, não tempo real), sem
  recomendação de posto ou combustível. Testes sem internet em
  `tests/test_cesta_combustiveis_da_casa.py`. Total: 32 ferramentas
  e 5 roteiros.

## [0.21.0] - 2027-01-01

### Adicionado

- Custo da viagem da família entre duas cidades
  (`custo_da_viagem_familia`, 31ª ferramenta, issue #20, item 26 do
  roadmap): litros estimados (m³ no GNV) a partir da distância e do
  consumo informados ou do cenário padrão declarado (300 km; a
  distância padrão não é a distância entre as cidades e nenhuma rota
  é calculada), custeados pela mediana e pelo menor preço pesquisado
  de cada cidade na mesma semana ANP, com semana, coleta e amostra de
  cada lado e diferença destino − origem só com os dois lados na
  amostra. Lado fora da amostra ou produto ausente vem declarado, sem
  preço estimado e sem diferença; semanas sem nenhuma em comum não
  são comparadas. Pedágio, tempo e preço no caminho fora da conta,
  declarados. Cartão compartilhável de até 600 caracteres e
  exportação Markdown/CSV com fonte e parcialidade, sem recomendação
  de posto, combustível ou rota; GLP fora, com recusa explicada.
  Testes sem internet em `tests/test_custo_viagem_familia.py`. Total:
  31 ferramentas e 5 roteiros.

## [0.20.0] - 2026-12-31

### Adicionado

- Modo demonstração hospedado somente leitura (`MCP_DEMO=1` no HTTP,
  issue #21, item 25 do roadmap): endpoint público sem chave e sem
  conta, só com as 21 consultas sobre a base ANP — as nove ferramentas
  locais (vigias, resumo da família e diário) não aparecem em
  `tools/list`, são recusadas em `tools/call` antes de chegar ao
  servidor e nenhum arquivo local é lido ou escrito; o roteiro da
  família também sai dos roteiros. Limite de taxa por origem (30/min)
  e global (300/min), teto de uso mensal (100.000 requisições, depois
  503 até virar o mês) e de requisições simultâneas (8), configuráveis
  por `MCP_DEMO_*` e sem valor "sem limite"; aviso de demonstração nas
  instruções da sessão, `/health` declarando os limites e log de
  acesso desligado. Não combina com token, caminho secreto nem OAuth,
  não existe no stdio e desligar é tirar a variável. Decisão
  registrada em `docs/demonstracao-hospedada.md`: **não hospedar
  ainda** — nenhuma hospedagem contratada e nenhum custo gerado; falta
  aprovar teto financeiro mensal rígido, escolher provedor e domínio.
  O teto de uso em memória não é garantia de fatura. Testes sem
  internet em `tests/test_demonstracao.py`.

## [0.19.0] - 2026-12-31

### Adicionado

- Diário local de abastecimento do meu carro
  (`registrar_abastecimento`, `listar_abastecimentos`,
  `remover_abastecimento` e `diario_do_meu_carro`, 27ª a 30ª
  ferramentas, issue #19, item 24 do roadmap): abastecimentos (data,
  combustível, litros — m³ no GNV —, valor, odômetro opcional e tanque
  cheio) guardados num arquivo JSON da própria pessoa
  (`dados/diario-abastecimentos.json`, configurável por
  `PRECO_NA_BOMBA_DIARIO`), fora da base de preços; apagar o arquivo
  apaga o diário, e nenhum registro sai da máquina por este servidor.
  Consumo real só com pares válidos de tanque cheio com odômetro do
  mesmo combustível, com denominador declarado (litros colocados
  depois do primeiro tanque cheio até o segundo, sobre a distância
  entre os odômetros); par com combustível misturado, odômetro que
  não avança ou consumo fora da faixa plausível é descartado e
  declarado. Custo por km registrado e gasto mensal com período
  explícito. Paridade etanol × gasolina com o rendimento medido da
  pessoa; sem pares suficientes, regra de referência dos 70% rotulada
  como referência. Com a cidade, cruza com as medianas ANP da semana
  (amostra e fonte declaradas) e monta o cartão mensal compartilhável
  de até 600 caracteres, com a fórmula da diferença estimada por
  1.000 km; cidade fora da amostra vem declarada, sem preço estimado
  e sem derrubar o diário. Sem conta, sincronização, GPS ou leitura
  automática de nota fiscal, e sem indicação de posto ou combustível,
  com teste varrendo termos proibidos. No HTTP com token nomeado ou
  OAuth, o arquivo do diário é separado por pessoa, como o das
  vigias; com credencial compartilhada, o diário padrão de quem opera
  é compartilhado, como declarado nos READMEs. Exportação
  Markdown/CSV com fonte e parcialidade. Total: 30 ferramentas e 5
  roteiros.

## [0.18.0] - 2026-12-30

### Adicionado

- Resumo semanal da família (`resumo_semanal_da_familia`, 26ª
  ferramenta, issue #13, item 23 do roadmap): vigias locais conferidos
  na semana da cesta (transição declarada; "sem amostra" nunca tratado
  como cruzamento nem silêncio) e cesta mensal da cidade com consumos
  informados ou padrões declarados, num cartão recorrente de até 600
  caracteres com semana, amostra por produto, fonte ANP e links da
  vitrine e do projeto. Variação frente à semana anterior pareada por
  revenda (só revendas presentes nas duas semanas, por CNPJ; mediana
  pareada de cada produto multiplicada pela quantidade do mês), maior
  queda e maior alta entre as revendas pareadas da cidade nos produtos
  acompanhados (cesta e vigias), com amostra e semana de coleta, e
  diferença estimada no mês entre pagar a mediana e pagar o menor preço
  pesquisado, com fórmula e limites declarados (sem descontar
  deslocamento ou tempo; o menor preço pode não se manter; amostra
  pequena sinalizada). Sem vigia cadastrado, responde com a cesta e
  explica como criar o primeiro; cidade fora da amostra não gera cartão
  nem preço estimado; arquivo de vigias corrompido vem como bloco
  indisponível com motivo e parcialidade declarada, sem derrubar a
  cesta. Nenhuma linguagem de recomendação de posto ou combustível, com
  teste varrendo termos proibidos na resposta inteira. Novo roteiro
  "Acompanhe o preço da minha família toda semana" (quinto), deixando
  claro que a conferência é explícita e local: sem alerta automático,
  conta, sincronização ou dado saindo da máquina, e a coleta semanal não
  é tempo real. Exportação Markdown/CSV com fonte e parcialidade.
  Total: 26 ferramentas e 5 roteiros.

## [0.17.0] - 2026-12-30

### Adicionado

- Painel semanal visual interativo da cidade (MCP App, issue #12, item 22
  do roadmap): `cartao_semanal_cidade` e `onde_caiu_o_preco` declaram
  `_meta.ui.resourceUri` para o recurso
  `ui://preco-na-bomba/cartao-semanal.html`
  (`text/html;profile=mcp-app`, documento único e autossuficiente, sem
  recurso externo), no padrão da extensão MCP Apps
  (`io.modelcontextprotocol/ui`). Em cliente com suporte, o painel mostra
  na conversa seletores de produto e cidade/UF (que chamam as próprias
  ferramentas via `tools/call`), mediana, menor preço pesquisado com
  revenda e CNPJ, variação pareada com palavra e sinal, tamanho da
  amostra, semana e datas de coleta, fonte ANP, alerta de amostra
  pequena, estado vazio honesto para cidade fora da amostra (sem preço
  estimado) e botão de copiar o cartão textual exatamente como veio, com
  produto, cidade, semana, amostra, fonte e links. Acessibilidade:
  rótulos, teclado, foco visível, contraste claro/escuro e aviso para
  leitores de tela; queda/alta nunca só por cor. O painel lê os mesmos
  campos da resposta textual (`structuredContent`), sem cálculo paralelo,
  e sem suporte ao painel a resposta textual continua completa. Limite
  honesto: testado sem internet (registro, documento e renderização sobre
  base sintética com queda, alta, amostra pequena e cidade fora da
  amostra), ainda não num cliente MCP Apps real. Total: 25 ferramentas
  e 4 roteiros.
- Variação pareada no cartão semanal: `cartao_semanal_cidade` passa a
  devolver `variacao_pareada` (mediana pareada por CNPJ contra a semana
  anterior guardada, só revendas nas duas semanas, com amostra pareada,
  intervalo e direção; indisponibilidade declarada com motivo, sem
  estimativa) e a linha entra no cartão compartilhável dentro do limite
  de 600 caracteres. Exportação Markdown/CSV ganha a seção da variação.

## [0.16.0] - 2026-12-29

### Adicionado

- Onde caiu o preço esta semana (`onde_caiu_o_preco`, 25ª ferramenta,
  issue #11): maiores quedas e altas da semana por cidade e por revenda,
  só com revendas presentes nas duas semanas comparadas (pareado por
  CNPJ), amostra e semanas declaradas, cidade excluída por amostra
  pareada pequena contada e cartão compartilhável de até 600 caracteres
  com fonte ANP e link do projeto. Sem recomendação de posto ou
  combustível. Novo roteiro "Onde caiu o preço esta semana" (quarto).
  Exportação Markdown/CSV com fonte e parcialidade. Total: 25
  ferramentas e 4 roteiros.

## [0.15.0] - 2026-12-29

### Adicionado

- Cartão semanal compartilhável da cidade (`cartao_semanal_cidade`, 24ª
  ferramenta, issue #10): texto curto pronto para WhatsApp ou redes
  sociais, com produto, cidade/UF, semana de coleta, mediana, menor preço
  pesquisado e revenda com CNPJ, tamanho da amostra, fonte ANP e link do
  projeto no rodapé. Limite de 600 caracteres testado (o nome da revenda
  é cortado para caber; os dados nunca saem), amostra pequena declarada
  dentro do próprio cartão, cidade fora da amostra sem cartão e sem preço
  inventado, e nenhuma recomendação de posto ou combustível.
  Exportação Markdown/CSV com fonte e parcialidade. Total: 24
  ferramentas e 3 roteiros.

## [0.14.0] - 2026-12-29

### Adicionado

- Alinhamento de preços da cidade (`alinhamento_de_precos_cidade`, 22ª
  ferramenta, issue #8): percentual de postos no preço mais comum,
  preços distintos, dispersão entre mínimo, mediana e máximo, série das
  últimas semanas armazenadas com lacunas declaradas, comparação com as
  outras cidades da mesma UF na amostra e alerta descritivo quando 90%
  ou mais ficam no mesmo preço por três ou mais semanas seguidas. Sem
  produto informado, responde para todos os produtos da cidade na
  semana. Padrão descritivo, sem atribuir causa; amostra pequena
  sinalizada e exportação Markdown/CSV com fonte e parcialidade.
- Fronteira de preço entre UFs (`fronteira_de_preco`, 23ª ferramenta,
  issue #9): comparação da cidade com os municípios limítrofes de outra
  UF — 1.206 pares derivados da malha municipal simplificada do IBGE
  (segmento de borda compartilhado), guardados em `fronteiras.json` com
  fonte e método. Diferença de medianas e de mínimos, persistência na
  série semanal, posto mais barato de cada lado com CNPJ e economia por
  tanque com deslocamento sempre informado (sem deslocamento, distância
  de equilíbrio). Vizinha sem dado declarada, nunca estimada; GLP sem
  conta de tanque. Total: 23 ferramentas e 3 roteiros.

## [0.13.0] - 2026-12-28

### Adicionado

- OAuth 2.1 no modo HTTP com provedor de identidade externo (issue #7):
  este servidor como *resource server* — validação de access token JWT
  contra o JWKS do provedor (descoberta OpenID Connect ou
  `MCP_OAUTH_JWKS_URL`, com cache e acompanhamento de rotação de
  chave), conferindo emissor (`MCP_OAUTH_ISSUER`), audiência obrigatória
  (`MCP_OAUTH_AUDIENCE` ou `MCP_OAUTH_RESOURCE`), validade e escopos
  opcionais (`MCP_OAUTH_SCOPES`); só algoritmos assimétricos
  (`MCP_OAUTH_ALGORITHMS`, padrão RS256/ES256 — `none` e HMAC sempre
  recusados). Metadados do recurso protegido (RFC 9728) em
  `/.well-known/oauth-protected-resource` e `WWW-Authenticate` com
  `resource_metadata` no 401, para o cliente descobrir o provedor; 403
  `insufficient_scope` sem os escopos exigidos e 503 se o provedor
  estiver inacessível. O `sub` do token separa as vigias por pessoa.
  Sem contas próprias e sem cobrança: o stdio local continua gratuito e
  completo, e no HTTP quem se autentica usa as vinte e uma ferramentas.
  OAuth coexiste com os tokens estáticos, mas não com o caminho secreto.
  Limites honestos: token opaco não é aceito, revogação antes do
  vencimento é do provedor, e a validação foi testada sem internet
  (chaves geradas no teste, provedor falso), ainda não contra um
  provedor real nem num cliente MCP com OAuth. Nova dependência:
  `cryptography` (verificação de assinatura). Ver
  docs/seguranca-http.md.

### Corrigido

- Resolução de município dos arquivos semestrais antigos: aliases para as
  grafias da ANP `SANTO ANTONIO DO LEVERGER` (MT) e `ESPIGAO DO OESTE`
  (RO), que não casavam com o IBGE (Santo Antônio de Leverger e Espigão
  D'Oeste) e descartavam linhas como `municipio_nao_resolvido` — medido
  na ingestão real de 2004-S1 (89 linhas) e 2013-S1 (264 linhas); após o
  ajuste, as duas cargas reexecutadas fecharam com zero descartes
  (issue #6, ver docs/validacao-fonte-anp.md).

### Documentação

- Badges e seção "Onde o projeto aparece" nos dois READMEs, e registro
  das validações reais da issue #6: ingestão semestral completa ponta a
  ponta contra arquivos reais da ANP, visibilidade pública da imagem no
  GHCR sem autenticação e a base oficial de licença para redistribuir a
  base derivada creditando a fonte (docs/validacao-fonte-anp.md).

## [0.12.0] - 2026-12-27

### Adicionado

- Vale a pena desviar? (`vale_a_pena_desviar`, 21ª ferramenta, issue #5):
  economia bruta e líquida, custo do combustível do desvio e distância de
  equilíbrio para cada posto pesquisado mais barato da cidade (mesmos
  candidatos e mesma semana de `postos_mais_baratos`, com
  `trecho_endereco` opcional), a partir da quantidade pretendida
  (litros, ou m³ no GNV), do consumo do carro (km/l, ou km/m³ no GNV) e,
  quando informado, do desvio extra de ida e volta em quilômetros —
  distância sempre informada por quem consulta, nunca calculada nem
  estimada, pois a fonte não traz coordenadas. Sem desvio informado, cada
  posto devolve a distância de equilíbrio em vez de veredito fechado.
  Preço de referência declarado à escolha: mediana da cidade (padrão),
  posto habitual pelo CNPJ ou preço informado; referência por CNPJ sem
  preço do produto na semana falha de forma declarada, sem cair para a
  mediana. Veredito vale / não vale / empata dentro de margem declarada
  (R$ 0,50 por padrão, editável), sempre com números e premissas; conta só
  de combustível, sem tempo, trânsito ou desgaste. GLP fora, com recusa
  explicada (botijão costuma ser entregue em casa). Exportação
  Markdown/CSV com premissas, semana e fonte dentro do conteúdo, no padrão
  atual. Total: 21 ferramentas e 3 roteiros.

## [0.11.2] - 2026-12-27

### Adicionado

- Apoio pelo Patreon ativado: botão Sponsor do GitHub via
  `.github/FUNDING.yml` (`patreon: gersonamorim`) e link nos READMEs
  para <https://www.patreon.com/gersonamorim>. O apoio é voluntário e
  nenhuma funcionalidade depende dele; o servidor continua gratuito e
  completo para quem não apoiar. A conferência de que o botão Sponsor
  aparece no repositório e leva à página segue pendente.

## [0.11.1] - 2026-12-26

### Corrigido

- Coleta dos testes dos arquivos semestrais no CI: o import dos
  ajudantes de `test_ingestao` não usa mais o prefixo de pacote
  `tests.`, seguindo o padrão dos demais testes.

## [0.11.0] - 2026-12-26

### Adicionado

- Arquivos semestrais anteriores a 2023 na ingestão histórica:
  `--historico-semestres N`, `--historico-semestre-desde AAAA-S1/S2` e
  `--historico-semestre-ate` baixam os agrupamentos semestrais oficiais
  (desde 2004, combustíveis automotivos e GLP P13; semestre incompleto
  aborta a carga), e `--historico-desde` anterior a 2023-01 combina
  semestrais e mensais numa carga só. Leitura defensiva de ZIP com CSV,
  codificação legada, cabeçalho com acento, grafias antigas de produto
  e faixa de preço da era; mesma deduplicação e descartes contados.
  Agregados antigos ganham origem declarada (`arquivo_semestral`) e
  `cobertura_e_metodologia` declara agregados por origem e a cobertura
  do histórico. Limite honesto: ainda sem conferência contra um
  arquivo semestral real da ANP; testes offline.

## [0.10.0] - 2026-12-26

### Adicionado

- Modo HTTP protegido opcional (restante do item 3 do roadmap):
  transporte `streamable-http` por `MCP_TRANSPORT=http` ou
  `--transporte http`, sem mudar o padrão stdio. Token por usuário
  (`MCP_TOKENS_POR_USUARIO=nome=token,outra=token`, arquivo de vigias
  separado por pessoa e revogação individual), token compartilhado
  (`MCP_TOKEN`) e/ou caminho secreto (`MCP_SEGREDO_URL`), exigidos como
  `Authorization: Bearer` ou no caminho; fora da máquina local o servidor
  se recusa a iniciar sem proteção, salvo
  `MCP_PERMITIR_SEM_AUTENTICACAO=1`. Rota aberta `GET /health` (status,
  versão e se a base está no lugar), limites declarados (1.000 sessões,
  30 minutos de ociosidade, corpo de até 4 MiB, 100 tokens nomeados),
  validação de Host/Origin por `MCP_ALLOWED_HOSTS`, máscara de
  credenciais nos logs e documento de segurança do modo HTTP
  (`docs/seguranca-http.md`), no padrão do projeto irmão. As vinte
  ferramentas respondem igual ao stdio; ainda não testado numa conversa
  completa dentro de um cliente HTTP de verdade.

- Seção "Instalação e clientes" nos dois READMEs, com tabela de
  compatibilidade só de cliente testado: Codex (codex-cli
  0.164.0-alpha.9, 26/12/2026) reconheceu a configuração publicada e o
  Cursor (CLI 2026.12.23-045d656, 26/12/2026) subiu o servidor e listou
  as 20 ferramentas; consulta real conferida pelo protocolo MCP com o
  mesmo comando da configuração. Configuração do VS Code publicada como
  não testada, com a limitação declarada (item 12 do roadmap).

## [0.9.0] - 2026-12-26

### Adicionado

- Vigia local de preço (`criar_vigia`, `listar_vigias`, `apagar_vigia`,
  `conferir_vigias`): limites por produto e cidade ou UF, com direção
  (abaixo/acima) e métrica declarada (mediana por padrão, média ou mínimo),
  guardados num arquivo JSON da própria pessoa (`dados/vigias.json`,
  configurável por `PRECO_NA_BOMBA_VIGIAS`), fora da base de preços —
  apagar o arquivo apaga todas. A conferência compara cada vigia com a
  semana vigente e avisa o cruzamento uma única vez, na transição, com
  preço, semana e amostra; enquanto seguir do mesmo lado, diz que continua
  cruzado sem repetir o aviso, e `marcar_como_visto=false` confere sem
  consumir o aviso. Vigia sem amostra na semana vigente é declarada, nunca
  tratada como cruzamento nem como silêncio. Sem notificação em segundo
  plano, sem conta e sem dado saindo da máquina: a conferência acontece na
  consulta ou, com a opção ligada, em
  `preco-na-bomba-atualizar --conferir-vigias`. Arquivo corrompido é erro
  claro, sem sobrescrever nada. Exportação Markdown/CSV da conferência com
  fonte e parcialidade no padrão atual. Total: 20 ferramentas e 3 roteiros.

## [0.8.0] - 2026-12-25

### Adicionado

- Cesta mensal da casa (`cesta_mensal`): calculadora de veículo + botijão
  com premissas explícitas e editáveis (km/mês, consumo de gasolina e
  etanol, GNV e diesel com consumo informado, botijões/mês) e padrões
  declarados na resposta. Cenários lado a lado na mesma semana, com amostra
  de cada produto, custo pela mediana da cidade e pelo posto ou revenda
  mais barato pesquisado, botijão à parte e no total, paridade etanol ×
  gasolina com as ressalvas da regra dos 70%, comparação opcional com outra
  cidade na mesma semana e variação da cesta contra a semana anterior e o
  mesmo mês do ano anterior quando a base guarda. Produto sem amostra sai
  do cenário com aviso, sem preço estimado, e a resposta não indica
  combustível nem posto. Exportação Markdown/CSV com premissas, fonte e
  parcialidade no padrão atual. Total: 16 ferramentas e 3 roteiros.

## [0.7.0] - 2026-12-25

### Adicionado

- Filtro por bairro, rua ou trecho do endereço (`trecho_endereco`) em
  `postos_mais_baratos` e em `preco_atual` com cidade: busca textual sem
  acento nem diferença de maiúsculas sobre o endereço coletado (rua, número,
  complemento e bairro), com abreviações comuns de logradouro expandidas
  ("Av." casa com "Avenida"). A resposta declara quantos postos da cidade
  foram pesquisados e quantos casaram (`filtro_endereco`, `amostra_cidade`),
  sinaliza amostra pequena do recorte e, sem casamento, devolve os bairros e
  ruas mais frequentes da amostra como sugestões. Recorte textual, não
  geográfico: a fonte não traz coordenadas. Em `preco_atual` com trecho, as
  variações vêm indisponíveis com o motivo, porque os agregados guardados são
  por cidade, UF e Brasil. Exportação Markdown/CSV inclui o filtro e as
  sugestões.

## [0.6.0] - 2026-12-25

### Adicionado

- Pedido de estrela no GitHub na resposta do conector: uma única vez por
  sessão, na quinta resposta com sucesso, num campo separado
  (`apoio_ao_projeto`), fora dos dados e do bloco `fonte`, e nunca dentro
  de uma exportação em Markdown ou CSV. `PRECO_NA_BOMBA_PEDIDO_ESTRELA=0`
  desliga.

## [0.5.0] - 2026-12-24

### Adicionado

- Imagem Docker publicada no GHCR a cada release
  (`ghcr.io/gersonfreire/preco-na-bomba-mcp`), servidor stdio com `-i` e
  base gerada em volume, sem base embutida na imagem.

## [0.4.0] - 2026-12-24

### Adicionado

- Exportação Markdown/CSV nas 15 ferramentas: parâmetro `formato`, fonte
  dentro do conteúdo nos dois formatos, parcialidade sinalizada e coluna
  `secao` no CSV das combinadas.

## [0.3.0] - 2026-12-24

### Adicionado

- Comparações e rankings: `comparar_cidades`, `ranking_ufs_capitais`,
  `dispersao_local` e `bandeira_vs_branca`, todos na mesma semana de
  referência, com amostra declarada, amostra pequena sinalizada e sem
  posição, e cruzamento sugerido por CNPJ. Total: 15 ferramentas e
  3 roteiros.

## [0.2.0] - 2026-12-24

### Adicionado

- Histórico mais longo (ROADMAP, item 5): ingestão dos arquivos mensais
  oficiais da ANP (`--historico-meses` ou `--historico-desde/--historico-ate`,
  desde 2023-01), com deduplicação da sobreposição com a janela semanal,
  detalhe por revenda retido nas 52 semanas mais recentes e agregados
  mensais por produto e recorte (município, UF e Brasil) antes do corte.
  Agregado completo do arquivo mensal nunca é rebaixado por parcial do
  detalhe, e as cargas semanais preservam detalhe e agregados.
- Ferramentas `historico_preco` (série semanal ou mensal, com variação
  período a período e alerta quando a base guarda menos que o pedido) e
  `variacao_semana` (maiores altas e quedas por cidade, UF ou capital, com
  amostra mínima, recortes excluídos contados e comparação pareada das
  revendas presentes nas duas semanas). `preco_atual` e `botijao_glp`
  ganharam variação contra semana, mês e ano anteriores, esta pelo
  agregado mensal quando falta a semana exata.
- Ferramentas combinadas (ROADMAP, item 7): `dossie_posto` (ficha, posição
  na cidade e na bandeira, bandeira branca × bandeiradas, histórico por
  produto, falhas parciais e `cruzamento_sugerido`) e `raio_x_cidade`
  (produtos, paridade, dispersão, tendência das últimas semanas, rankings
  estadual e nacional e falhas parciais), mais os três roteiros prontos.
- `preco_governo_vs_bomba`: compara o preço unitário público informado por
  quem consulta com a referência de bomba da ANP, com critérios escritos de
  comparabilidade (produto, unidade, período, entrega, impostos) e recusa
  explícita, sem forçar número, quando não comparável. Nenhum servidor
  chama o outro; o preço do contrato é declarado como informado, não
  verificado aqui. Método e critérios em
  `docs/historico-e-combinadas.md`.

## [0.1.1] - 2026-12-24

### Corrigido

- Marcador de propriedade `mcp-name` no README, exigido pelo registro oficial
  de servidores MCP para validar o pacote no PyPI.

## [0.1.0] - 2026-12-24

### Adicionado

- Estrutura inicial do projeto: pacote `preco-na-bomba-mcp`, esqueleto do
  servidor MCP (stdio) com a ferramenta `cobertura_e_metodologia`, módulos de
  configuração, proveniência (`fonte` e `cruzamento_sugerido`) e vocabulário
  de produtos, testes sem internet e documentação inicial.
- Spike de validação da fonte ANP com download real e relatório público em
  `docs/validacao-fonte-anp.md`: formato, cobertura, qualidade e tamanho
  medidos nos arquivos das quatro últimas semanas e de novembro de 2026.
- Pipeline de ingestão semanal (`preco-na-bomba-atualizar`): descoberta dos
  arquivos das quatro últimas semanas na página oficial da ANP, validação de
  schema com descarte contado por motivo, normalização (município para código
  IBGE com a lista do IBGE no pacote, preço com vírgula decimal, CNPJ só
  dígitos com dígitos verificadores, faixa de sanidade por produto),
  deduplicação por CNPJ + produto + data da coleta e publicação atômica da
  base SQLite com metadados da carga, preservando o histórico acumulado.
  Falha de ingestão mantém a base vigente. Rodada contra a fonte real em
  24/12/2026: 78.336 linhas, nenhum descarte.
- Rotina semanal no GitHub Actions (`.github/workflows/ingestao-semanal.yml`)
  que roda a ingestão real toda sexta após a publicação da ANP, registra o
  relatório da carga e abre uma única issue de alerta em caso de falha. A
  base gerada não é redistribuída enquanto a licença da base derivada não for
  confirmada.
- As seis ferramentas do MVP sobre a base do pipeline (`preco_atual`,
  `postos_mais_baratos`, `etanol_ou_gasolina`, `botijao_glp`,
  `consultar_posto_cnpj` e `cobertura_e_metodologia` completa), via stdio:
  bloco `fonte` em toda resposta, amostra e semana declaradas, amostra
  pequena sinalizada, cidade fora da amostra com explicação e cidades da
  mesma UF, nome ambíguo com candidatos, falha parcial declarada na
  paridade, variação do botijão contra a semana anterior e o ano anterior
  quando a base guarda, e `cruzamento_sugerido` por CNPJ citando o projeto
  irmão. Sem base gerada, cada ferramenta explica como gerar com
  `preco-na-bomba-atualizar`. Descrições ricas com teto testado (400
  caracteres por ferramenta, 2.400 no total).
- Publicação preparada no padrão do projeto irmão: testes no GitHub Actions
  (Python 3.10 e 3.12, mais conferência do pacote), publicação no PyPI por
  trusted publishing com atestação de procedência e SBOM anexado à release,
  ações fixadas por SHA de commit, Dependabot semanal e OpenSSF Scorecard.
  Conferência em instalação limpa em 24/12/2026: wheel com a lista de
  municípios do IBGE dentro, base gerada contra a fonte real e as seis
  ferramentas respondendo via stdio.

[Não lançado]: https://github.com/gersonfreire/preco-na-bomba-mcp/compare/v0.22.0...HEAD
[0.22.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.22.0
[0.21.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.21.0
[0.20.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.20.0
[0.19.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.19.0
[0.18.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.18.0
[0.17.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.17.0
[0.16.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.16.0
[0.15.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.15.0
[0.14.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.14.0
[0.13.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.13.0
[0.12.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.12.0
[0.11.2]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.11.2
[0.11.1]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.11.1
[0.11.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.11.0
[0.10.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.10.0
[0.9.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.9.0
[0.8.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.8.0
[0.7.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.7.0
[0.6.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.6.0
[0.5.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.5.0
[0.4.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.4.0
[0.3.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.3.0
[0.2.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.2.0
[0.1.1]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.1.1
[0.1.0]: https://github.com/gersonfreire/preco-na-bomba-mcp/releases/tag/v0.1.0
