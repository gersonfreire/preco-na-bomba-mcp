# Roadmap

Itens numerados (número estável), classificados por valor para o usuário e
complexidade (1 a 5), com a ordem de execução pela tabela. Sem datas
prometidas. Mesmo padrão do projeto irmão
[mcp-portal-transparencia](https://github.com/gersonfreire/mcp-portal-transparencia).

## MVP bem delimitado

O MVP é a **versão 0.1.0 publicada**: pipeline semanal funcionando, base das
últimas semanas, servidor stdio + HTTP, e **seis ferramentas** —
`preco_atual`, `postos_mais_baratos`, `etanol_ou_gasolina`, `botijao_glp`,
`consultar_posto_cnpj` e `cobertura_e_metodologia` — com bloco `fonte`,
testes, README honesto e seção "Projetos irmãos". Fora do MVP, de propósito:
histórico longo, rankings, combinadas, exportação, Docker e registro MCP.
Critério de pronto do MVP: uma pessoa instala, pergunta "etanol ou gasolina na
minha cidade?" e recebe resposta com semana de coleta, amostra e fonte — e
cidade fora da amostra recebe explicação, não erro seco.

## Tabela de prioridade

| Ordem | Item | Tipo | Valor | Complexidade |
|---|---|---|---|
| — | Fila vazia | — | — | — |

Em resumo: os arquivos semestrais anteriores a 2023 entraram na
0.11.0, a coleta dos testes foi corrigida na 0.11.1, o apoio pelo
Patreon foi ativado na 0.11.2 e o item 16 (issue #5,
`vale_a_pena_desviar`, 21ª ferramenta) foi publicado na 0.12.0 e o item
17 (issue #7, OAuth com provedor externo, sem cobrança) foi publicado na
0.13.0 (28/12/2026), junto com os aliases de município dos semestrais
antigos; a fila registrada está vazia. As validações reais da issue #6
foram concluídas em 28/12/2026 (ver docs/validacao-fonte-anp.md):
ingestão semestral completa ponta a ponta contra arquivos reais da ANP
(2022-S2, 2013-S1 e 2004-S1, zero descartes após dois aliases de
município medidos), visibilidade pública da imagem no GHCR sem
autenticação e a base oficial de licença para redistribuir a base
derivada creditando a fonte. Os itens 18 (issue #8,
`alinhamento_de_precos_cidade`, 22ª ferramenta) e 19 (issue #9,
`fronteira_de_preco`, 23ª ferramenta) foram publicados na 0.14.0
(29/12/2026) e o item 20 (issue #10, `cartao_semanal_cidade`, 24ª
ferramenta) foi publicado na 0.15.0 (29/12/2026) e o item 21 (issue
#11, `onde_caiu_o_preco`, 25ª ferramenta) foi publicado na 0.16.0
(29/12/2026), o item 22 (issue #12, painel visual MCP App) foi
publicado na 0.17.0 (30/12/2026), o item 23 (issue #13,
`resumo_semanal_da_familia`, 26ª ferramenta) foi publicado na 0.18.0
(30/12/2026) e o item 24 (issue #19, diário local de abastecimento do
meu carro, ferramentas 27ª a 30ª) foi publicado na 0.19.0
(31/12/2026) e o item 25 (issue #21, demonstração hospedada somente
leitura) foi publicado na 0.20.0 (31/12/2026), com a hospedagem em si
pendente de teto de custo aprovado, e o item 26 (issue #20,
`custo_da_viagem_familia`, 31ª ferramenta) foi publicado na 0.21.0
(01/01/2027) e o item 27 (issue #22,
`cesta_combustiveis_da_casa`, 32ª ferramenta) foi publicado na
0.22.0 (01/01/2027); a fila de implementação segue vazia.

## Itens, em ordem

1. **Spike de validação da fonte ANP** — valor 5, complexidade 2, validação.
   Download real, schema, qualidade, cobertura e tamanho, com relatório
   público em [docs/validacao-fonte-anp.md](docs/validacao-fonte-anp.md).
   Pronto quando: o relatório diz, com números, o que a fonte entrega e o que
   não entrega. *(Concluído na 0.1.0, 24/12/2026.)*
2. **Pipeline de ingestão semanal + base tratada** — valor 5, complexidade 4,
   fundação. Descoberta dos arquivos na página oficial, validação com descarte
   contado, normalização (produto, município para código IBGE, CNPJ só
   dígitos), publicação atômica e metadados de frescor. Pronto quando: duas
   semanas seguidas entram sem passo manual e falha de ingestão alerta sem
   derrubar a base vigente. *(Implementado em 24/12/2026, com rodada real sem
   descartes e rotina semanal de alerta; a confirmação de duas semanas
   seguidas vem com a rotina em produção. Concluído na 0.1.0,
   24/12/2026.)*
3. **Servidor MCP com as 6 ferramentas do MVP (0.1.0)** — valor 5,
   complexidade 3, recurso. stdio + HTTP protegido, bloco `fonte` e
   `cruzamento_sugerido`, descrições ricas com teto testado, testes sem
   internet, README honesto. Pronto quando: o critério do MVP acima passa numa
   instalação limpa. *(Ferramentas implementadas em 24/12/2026, via stdio,
   com testes sobre base sintética e conferência em instalação limpa em
   24/12/2026; o HTTP protegido entrou na 0.10.0 — ver o item 3 no fim
   da lista. Concluído na 0.1.0, 24/12/2026.)*
4. **Publicação e citação mútua** — valor 4, complexidade 2, adoção. PyPI,
   registro MCP, tópicos e descrição do repositório, imagem social
   (`docs/social.png`, já gerada) aplicada nas configurações do repositório, e
   seção "Projetos irmãos" nos dois READMEs: a deste repositório já existe; a
   **seção espelhada entra no repositório irmão
   [mcp-portal-transparencia](https://github.com/gersonfreire/mcp-portal-transparencia)
   por PR próprio, na publicação do MVP** — nem antes (citar projeto que ainda
   não responde frustra) nem depois (perde o lançamento conjunto). Pronto
   quando: os dois projetos se linkam e instalam lado a lado seguindo os
   READMEs. *(Concluído na 0.1.1, 24/12/2026: GitHub, PyPI e registro MCP,
   tópicos e imagem social aplicados e seção espelhada no irmão.)*
5. **Histórico e variação** — valor 4, complexidade 3, recurso. Série semanal
   recente e agregado mensal; maiores altas e quedas. Pronto quando: a
   variação confere com as semanas individuais e o método está documentado.
   *(Concluído na 0.2.0, 24/12/2026: ingestão dos arquivos mensais oficiais
   desde 2023-01, detalhe retido por 52 semanas e agregados mensais antes
   do corte; `historico_preco` e `variacao_semana` com testes sem internet
   e método em
   [docs/historico-e-combinadas.md](docs/historico-e-combinadas.md).)*
6. **Comparações e rankings** — valor 4, complexidade 2, recurso. As quatro
   ferramentas de comparação sobre a mesma base. Pronto quando: amostras
   pequenas são sinalizadas em vez de ranqueadas como se fossem censo.
   *(Concluído na 0.3.0, 24/12/2026: `comparar_cidades`,
   `ranking_ufs_capitais`, `dispersao_local` e `bandeira_vs_branca` na mesma
   semana, com amostra mínima declarada para entrar em ranking, recortes
   pequenos listados sem posição, falha parcial declarada e testes sem
   internet.)*
7. **Combinadas e roteiros** — valor 4, complexidade 3, recurso.
   `dossie_posto` com `cruzamento_sugerido`, `raio_x_cidade` e os roteiros
   prontos ("Etanol ou gasolina na minha cidade", "Raio-X da minha cidade",
   "Investigar um posto pelo CNPJ"). Pronto quando: falha parcial aparece
   declarada e o cruzamento pelo CNPJ funciona com os dois conectores
   instalados. *(Concluído na 0.2.0, 24/12/2026, com falha parcial declarada
   e os três roteiros registrados; o cruzamento com os dois conectores
   instalados ainda não foi testado em cliente de verdade, item 12.)*
8. **Exportação Markdown/CSV** — valor 3, complexidade 2, recurso. No padrão
   do irmão, com fonte dentro do conteúdo. Pronto quando: o raio-X exportado
   cola direto num documento com fonte e semana. *(Concluído na 0.4.0,
   24/12/2026: `formato="markdown"`/`"csv"` nas quinze
   ferramentas, relatório por seções com fonte, semana e aviso de
   parcialidade dentro do conteúdo, CSV de números crus com coluna `secao`
   nas combinadas e testes sem internet, incluindo o raio-X exportado.)*
9. **Imagem Docker no GHCR** — valor 3, complexidade 2, adoção. amd64 e arm64
   a cada release. Pronto quando: os comandos do README geram a base num
   volume e sobem o servidor stdio respondendo sobre ela. (O critério
   original citava `/health`, que é do modo HTTP do item 3 — entrou
   na 0.10.0, opt-in na mesma imagem; a base não vai
   embutida na imagem enquanto a licença da base derivada não for
   confirmada.) *(Concluído na 0.5.0, 24/12/2026:
   `Dockerfile` no padrão do irmão — `python:3.12-slim`, usuário não-root
   uid 10001, sem porta nem healthcheck HTTP —, workflow
   `.github/workflows/docker.yml` com ações fixadas por SHA de commit
   publicando amd64 e arm64 a cada release, e uso documentado nos dois
   READMEs, com a base gerada em volume por `preco-na-bomba-atualizar`.)*
10. **`preco_governo_vs_bomba`** — valor 5, complexidade 5, recurso. A
    comparação mercado × Estado com critérios de comparabilidade escritos e
    recusa explícita quando não comparável. Pronto quando: casos comparáveis
    e não comparáveis têm testes e a resposta nunca força um número.
    *(Concluído na 0.2.0, 24/12/2026: o preço unitário do
    contrato é informado por quem consulta — nenhum servidor chama o outro —
    e os critérios e recusas estão em
    [docs/historico-e-combinadas.md](docs/historico-e-combinadas.md), com
    testes dos casos comparável e não comparável.)*
11. **Endurecimento da cadeia de publicação** — valor 3, complexidade 2,
    confiança. Atestação no PyPI, SBOM na release, ações fixadas por SHA de
    commit, Dependabot e OpenSSF Scorecard desde o início, como o irmão.
    Pronto quando: a release publica tudo sem passo manual novo.
    *(Concluído na 0.1.0, 24/12/2026, junto com a publicação.)*
12. **Testar clientes de verdade** — valor 3, complexidade 3, validação.
    Tabela de compatibilidade só com cliente efetivamente testado, versão e
    data. Pronto quando: nenhuma configuração publicada promete cliente não
    testado. *(Concluído em 26/12/2026, com limitação registrada: Codex
    (codex-cli 0.164.0-alpha.9) reconheceu a configuração publicada e o
    Cursor (CLI 2026.12.23-045d656) subiu o servidor e listou as 20
    ferramentas; a consulta real foi conferida pelo protocolo MCP com o
    mesmo comando da configuração, sobre base gerada da fonte real. VS Code
    segue sem teste — o CLI headless não sobe servidor MCP sem a sessão do
    Copilot — e a conversa completa com o modelo, em qualquer cliente,
    ainda não foi verificada; a configuração do VS Code é publicada como
    não testada, sem promessa.)*

13. **Postos por bairro, rua ou trecho do endereço** (issue #2) — valor 4,
    complexidade 2, usabilidade. A fonte não traz coordenadas e o CEP vem
    sempre zerado, então não existe “perto de mim” oficial; mas o endereço
    coletado permite filtrar e ordenar postos por trecho do endereço —
    bairro, rua ou avenida — sem prometer distância nem geolocalização que a
    fonte não tem. Parâmetro de trecho de endereço em `postos_mais_baratos`
    e, se fizer sentido no desenho, em `preco_atual`, com busca sem acento e
    sem diferença de maiúsculas; resposta declarando quantos postos da
    cidade casaram com o trecho, quantos foram pesquisados na cidade e que o
    recorte é textual, não geográfico; trecho sem correspondência devolve os
    bairros/trechos mais frequentes entre os postos pesquisados da cidade
    como sugestões, em vez de erro seco; amostra pequena sinalizada,
    exportação e bloco `fonte` no padrão atual e exemplos nos dois READMEs.
    Pronto quando: buscar um bairro conhecido devolve só postos cujo
    endereço contém o trecho, ordenados por preço, com CNPJ e cruzamento
    sugerido, nenhuma resposta fala em distância, raio ou “mais perto”, e
    trecho sem correspondência devolve explicação e sugestões reais da
    amostra. *(Concluído na 0.7.0, 25/12/2026: parâmetro `trecho_endereco`
    em `postos_mais_baratos` e em `preco_atual` com cidade, busca textual
    sem acento sobre o endereço coletado, amostra do recorte declarada,
    sugestões reais sem casamento e testes sem internet.)*
14. **Cesta mensal de combustíveis da casa** (issue #3) — valor 4,
    complexidade 3, recurso. As ferramentas respondem preço por produto e
    paridade etanol × gasolina, mas a pergunta doméstica é quanto sai do
    bolso por mês, somando o carro e o botijão, e quanto isso muda entre
    cidades ou entre etanol e gasolina. Calculadora de cesta mensal com
    premissas explícitas e editáveis — cidade, quilômetros por mês, consumo
    do carro em km/l para gasolina e etanol e botijões por mês, com padrões
    declarados —, usando preços da mesma semana e declarando a amostra de
    cada produto. Cenários lado a lado (gasolina, etanol e, quando houver
    amostra, GNV e diesel para consumo compatível), botijão somado à parte e
    no total, preço usado por produto com escolha declarada entre mediana da
    cidade e posto mais barato pesquisado, comparação opcional com outra
    cidade na mesma semana e variação contra a semana anterior e o mesmo mês
    do ano anterior quando houver série; falha parcial por produto sem
    amostra, exportação Markdown/CSV e bloco `fonte` com semana, amostra e
    premissas. Pronto quando: a conta confere à mão a partir dos preços e
    premissas devolvidos, produto sem amostra sai do cenário com aviso e sem
    preço estimado, e a resposta nunca recomenda combustível ou posto.
    *(Concluído na 0.8.0, 25/12/2026: ferramenta `cesta_mensal` com
    premissas declaradas, cenários na mesma semana, comparação entre cidades,
    variações e testes sem internet.)*
15. **Vigia local de preço** (issue #4) — valor 4, complexidade 3, recurso.
    Preço de combustível é decisão repetida: muita gente só quer saber quando
    a gasolina da cidade cair abaixo de um valor, ou quando o botijão subir
    além de outro. O servidor é local e não envia notificação por conta
    própria, mas pode guardar limites definidos pela pessoa e conferir, a
    cada consulta ou atualização da base, se algum foi cruzado desde a
    última semana verificada. Ferramentas para criar, listar e apagar vigias
    por produto e cidade ou UF, com limite de preço e direção (abaixo/acima),
    guardadas em arquivo local configurável por variável de ambiente, fora
    da base de preços; conferência explícita comparando cada vigia com a
    semana vigente e com a última semana já conferida, sem repetir o mesmo
    aviso a cada consulta e com opção de conferir sem marcar como visto;
    limites honestos nos READMEs (sem notificação em segundo plano, sem
    conta, sem dado saindo da máquina) e exportação da conferência em
    Markdown/CSV com bloco `fonte`. Pronto quando: criar uma vigia,
    atualizar a base com semana nova e conferir devolve o cruzamento uma
    única vez, com preço, semana e amostra, vigia sem amostra é declarada, e
    apagar o arquivo de vigias apaga tudo. *(Concluído na 0.9.0,
    26/12/2026: ferramentas `criar_vigia`, `listar_vigias`, `apagar_vigia` e
    `conferir_vigias`, limites em arquivo local da pessoa, conferência
    explícita sem repetir aviso, vigia sem amostra declarada, exportação
    Markdown/CSV e testes sem internet.)*
3. **HTTP protegido (restante do item 3)** — valor 3, complexidade 4,
   fundação. O servidor nasceu só via stdio; falta o modo HTTP protegido,
   com autenticação e os mesmos cuidados do irmão, para quem quiser expor o
   conector a outras pessoas. Pronto quando: o modo HTTP sobe protegido,
   recusa acesso sem credencial e as ferramentas respondem igual ao stdio,
   com a base local de quem opera. *(Concluído na 0.10.0, 26/12/2026:
   transporte `streamable-http` opcional por
   `MCP_TRANSPORT=http` ou `--transporte http`, token por usuário
   (`MCP_TOKENS_POR_USUARIO`, com arquivo de vigias separado por pessoa e
   revogação individual), token compartilhado (`MCP_TOKEN`) e/ou caminho
   secreto (`MCP_SEGREDO_URL`), recusa de exposição sem proteção fora da
   máquina local, rota `/health`, limites declarados e testes sem
   internet; stdio continua o padrão. Ainda não testado numa conversa
   completa dentro de um cliente HTTP de verdade.)*
- **Arquivos semestrais anteriores a 2023** — valor 3, complexidade 4,
  fundação. A série histórica começa nos arquivos mensais de 2023-01; os
  arquivos semestrais anteriores alongam a série, depois de conferido o
  schema deles contra o atual. Pronto quando: os arquivos semestrais entram
  na ingestão com a mesma validação e deduplicação dos mensais, ou a
  incompatibilidade fica registrada com o motivo. *(Concluído na
  0.11.0, 26/12/2026: descoberta dos semestrais desde 2004 nos
  dois grupos oficiais, opções `--historico-semestres`,
  `--historico-semestre-desde` e `--historico-semestre-ate`, leitura
  defensiva de ZIP/codificação legada/cabeçalho acentuado, grafias
  antigas de produto, faixa de preço da era, agregados com origem
  declarada e testes offline. Limite honesto: nenhum arquivo semestral
  real foi baixado nem medido ainda; a conferência contra a fonte real
  fica pendente.)*

16. **Vale a pena desviar? Economia líquida e distância de equilíbrio**
    (issue #5) — valor 5, complexidade 2, recurso.
    `postos_mais_baratos` diz onde o litro está mais barato na amostra,
    mas não se compensa desviar até lá: o desvio de ida e volta queima
    combustível e pode comer a economia, sobretudo em abastecimento
    pequeno. Nova ferramenta `vale_a_pena_desviar` sobre os mesmos
    candidatos e a mesma semana, com litros pretendidos, consumo do
    carro e desvio extra em quilômetros informado por quem consulta —
    a fonte não traz coordenadas, então distância nunca é calculada nem
    prometida — e preço de referência declarado à escolha: mediana da
    cidade (padrão), posto habitual pelo CNPJ ou preço informado. Para
    cada posto mais barato pesquisado (com `trecho_endereco` opcional):
    economia bruta, custo do combustível do desvio, economia líquida,
    distância de equilíbrio (quantos quilômetros extras aquele posto
    suporta antes de a economia zerar) e veredito vale / não vale /
    empata sempre com números e premissas; GLP fora, com recusa
    explicada, porque botijão costuma ser entregue em casa. Pronto
    quando: a conta confere à mão a partir dos preços e premissas
    devolvidos, desvio além da distância de equilíbrio devolve economia
    líquida negativa sem esconder o posto, referência por CNPJ sem preço
    na semana falha de forma declarada sem cair para a mediana, e
    exportação Markdown/CSV leva premissas, semana e fonte dentro do
    conteúdo, com exemplos nos dois READMEs e testes sem internet.
    *(Concluído na 0.12.0, 27/12/2026: ferramenta
    `vale_a_pena_desviar` com referência mediana/CNPJ/preço informado,
    desvio informado por quem consulta, distância de equilíbrio sem
    desvio, recusa explicada do GLP, exportação Markdown/CSV e testes
    sem internet cobrindo vale, empata, não vale, GNV e sem amostra.)*

17. **OAuth 2.1 com provedor externo, sem cobrança** (issue #7) — valor
    3, complexidade 5, autenticação. Por último na fila registrada, como
    pedido: o modo local/stdio continua gratuito e completo, sem
    autenticação, e no HTTP quem se autentica usa as vinte e uma
    ferramentas — nenhum recurso pago, nenhum plano. O servidor vira
    *resource server*: valida access token JWT contra o JWKS do provedor
    de quem opera (descoberta OpenID Connect, cache, rotação de chave),
    conferindo emissor, audiência obrigatória, validade e escopos
    opcionais, só com algoritmos assimétricos; serve os metadados do
    recurso protegido (RFC 9728) e aponta para eles no 401, como pede a
    especificação de autorização do MCP; o `sub` separa as vigias por
    pessoa. Pronto quando: token válido entra, token expirado, de outro
    emissor/audiência, adulterado ou com algoritmo inseguro é recusado,
    escopo faltante recebe 403, e os limites estão declarados.
    *(Concluído na 0.13.0, 28/12/2026: validação JWT
    RS256/ES256 (configurável até RS512/ES512/EdDSA), descoberta e
    metadados RFC 9728, coexistência com os tokens estáticos e recusa de
    OAuth com caminho secreto, com testes sem internet. Limite honesto:
    token opaco não é aceito, revogação antes do vencimento é do
    provedor, e ainda não foi testado contra um provedor real nem numa
    conversa completa de cliente MCP com OAuth.)*

18. **Alinhamento de preços da cidade** (issue #8) — valor 4,
    complexidade 3, recurso. Concentração dos preços da cidade na
    amostra semanal: percentual de postos no preço mais comum, dispersão,
    série semanal e comparação com cidades da mesma UF. Padrão descritivo
    para cidadão, Procon e imprensa, sem atribuir causa. Pronto quando:
    concentração e dispersão sempre com denominador, série só sobre
    semanas armazenadas com lacunas declaradas, nenhuma linguagem
    acusatória (teste varre a resposta), exportação Markdown/CSV e testes
    sem internet com cidade concentrada, dispersa e amostra pequena.
    *(Concluído na 0.14.0, 29/12/2026:
    `alinhamento_de_precos_cidade`, 22ª ferramenta.)*

19. **Fronteira de preço entre UFs** (issue #9) — valor 4,
    complexidade 3, recurso. Comparação da cidade com municípios
    limítrofes de outra UF: diferença de medianas, persistência na série
    semanal e economia por tanque com deslocamento declarado. Pronto
    quando: pares limítrofes por código IBGE com método declarado,
    amostra de cada lado, vizinha sem dado declarada sem estimativa,
    exportação Markdown/CSV e testes sem internet. *(Concluído na
    0.14.0, 29/12/2026: `fronteira_de_preco`, 23ª ferramenta; 1.206
    pares derivados da malha municipal simplificada do IBGE em
    `fronteiras.json`.)*

20. **Cartão semanal compartilhável da cidade** (issue #10) — valor 5,
    complexidade 3, adoção. Texto curto pronto para WhatsApp/redes com
    mediana, menor preço pesquisado e revenda com CNPJ, semana, amostra e
    fonte ANP, e link do projeto no rodapé. Pronto quando: cartão gerado
    de dados reais com limite de tamanho testado, amostra pequena
    declarada no texto, cidade sem dado sem cartão inventado, nenhuma
    recomendação de posto/combustível, exportação Markdown/CSV e testes
    sem internet. *(Concluído na 0.15.0, 29/12/2026:
    `cartao_semanal_cidade`, 24ª ferramenta.)*

21. **Onde caiu o preço esta semana** (issue #11) — valor 5,
    complexidade 3, adoção. Maiores quedas e altas da semana por cidade e
    por revenda, só com revendas presentes nas duas semanas comparadas
    (pareado por CNPJ), amostra declarada e cartão compartilhável com
    fonte ANP. Pronto quando: ranking pareado com amostra mínima de
    cidade declarada e excluídas contadas, cartão dentro do limite
    testado, nenhuma recomendação, exportação Markdown/CSV e testes sem
    internet. *(Concluído na 0.16.0, 29/12/2026:
    `onde_caiu_o_preco`, 25ª ferramenta, e o roteiro "Onde caiu o preço
    esta semana".)*

22. **Cartão semanal visual interativo da cidade (MCP App)** (issue #12) —
    valor 5, complexidade 4, adoção. Painel visual para
    `cartao_semanal_cidade` e `onde_caiu_o_preco` no padrão da extensão
    MCP Apps (`io.modelcontextprotocol/ui`): `_meta.ui.resourceUri` nas
    duas ferramentas e recurso `ui://preco-na-bomba/cartao-semanal.html`
    (`text/html;profile=mcp-app`, documento único, sem recurso externo),
    seletores de produto e cidade/UF chamando as próprias ferramentas,
    mediana, menor preço pesquisado, variação pareada (mediana pareada por
    CNPJ, também na resposta textual e no cartão copiável), amostra,
    semana de coleta, fonte ANP, alerta de amostra pequena, estado vazio
    honesto fora da amostra e botão de copiar o cartão textual. Pronto
    quando: mesmos números da resposta textual sem cálculo paralelo,
    acessibilidade (rótulos, teclado, foco, contraste, queda/alta com
    palavra e sinal), fallback textual completo sem suporte ao painel,
    nenhuma recomendação e testes sem internet com queda, alta, amostra
    pequena e cidade fora da amostra. *(Concluído na 0.17.0,
    30/12/2026; testado sem internet, ainda não num cliente MCP Apps
    real — nenhum cliente declarado como testado para o painel.)*

23. **Resumo semanal da família** (issue #13) — valor 5,
    complexidade 3, adoção. Vigias locais e cesta da cidade num cartão
    recorrente: estado dos vigias na semana mais recente com transição
    declarada ("sem amostra" nunca é cruzamento nem silêncio), cesta com
    consumos informados ou padrões declarados e variação frente à semana
    anterior pareada por revenda, maior queda e maior alta entre as
    revendas pareadas nos produtos acompanhados, diferença estimada no
    mês entre a mediana e o menor preço pesquisado com fórmula e limites,
    cartão compartilhável curto com semana, amostra, fonte ANP e links
    da vitrine/projeto, e o roteiro "Acompanhe o preço da minha família
    toda semana", com conferência explícita e local, sem notificação em
    segundo plano, conta ou dado saindo da máquina. Pronto quando: sem
    vigia cadastrado o resumo responde com a cesta e explica como criar o
    primeiro; variação só entre revendas nas duas semanas, com amostra
    pequena e cidade fora da amostra declaradas e sem preço estimado;
    nenhuma linguagem de recomendação, com teste varrendo termos
    proibidos; cartão dentro do limite testado sem perder semana, amostra
    e fonte; exportação Markdown/CSV com fonte e parcialidade e testes
    sem internet dos estados do vigia e da cesta. *(Concluído na
    0.18.0, 30/12/2026: `resumo_semanal_da_familia`, 26ª ferramenta, e
    o quinto roteiro.)*

24. **Diário local de abastecimento do meu carro** (issue #19) — valor
    5, complexidade 3, adoção. Registrar, listar e remover
    abastecimentos (data, combustível, litros, valor, odômetro
    opcional e tanque cheio) em JSON local da pessoa, fora da base;
    consumo real só com pares válidos de tanque cheio com odômetro do
    mesmo combustível, denominador declarado e par misturado ou
    implausível descartado e declarado; custo por km registrado, gasto
    mensal com período explícito e paridade etanol × gasolina com o
    rendimento medido da pessoa — sem pares suficientes, regra de
    referência dos 70% rotulada — cruzada com as medianas ANP da cidade
    na semana, com cartão mensal compartilhável de até 600 caracteres,
    fórmula da diferença estimada por 1.000 km, semana, amostra e fonte
    ANP. Fora de escopo: conta, sincronização, GPS/rotas, leitura
    automática de nota fiscal e qualquer envio de dados. Pronto quando:
    registrar/listar/remover em JSON local, consumo só com pares
    válidos, paridade medida ou referência rotulada, custo por km e
    gasto mensal com período, cartão dentro do limite, cidade fora da
    amostra declarada sem preço estimado, nenhuma indicação de posto
    ou combustível e testes sem internet de consumo, paridade, arquivo
    corrompido e termos proibidos. *(Concluído na 0.19.0,
    31/12/2026: `registrar_abastecimento`, `listar_abastecimentos`,
    `remover_abastecimento` e `diario_do_meu_carro`, 27ª a 30ª
    ferramentas, arquivo local separado por pessoa no HTTP com token
    nomeado ou OAuth, exportação Markdown/CSV com fonte e
    parcialidade e testes sem internet. Total: trinta ferramentas e
    cinco roteiros.)*
25. **Endpoint hospedado de demonstração, somente leitura** (issue
    #21) — valor 5, complexidade 4 (decisão e operação, não só código),
    adoção. Vitrine pública sem chave para a primeira experiência não
    exigir instalação nem geração da base: só as 21 consultas sobre a
    base ANP, vigias/resumo da família/diário fora da lista e recusados
    na chamada, limite de taxa por origem e global, teto de uso mensal
    e de simultâneas, aviso de demonstração na sessão, health com
    limites declarados e desligamento simples tirando `MCP_DEMO`.
    Pronto quando: decisão registrada com teto de custo, código e
    testes prontos sem contratar hospedagem, e hospedar virar só
    decisão de custo/operação. *(Concluído na 0.20.0, 31/12/2026:
    modo `MCP_DEMO` implementado e testado sem internet, e a
    decisão registrada em docs/demonstracao-hospedada.md é **não
    hospedar ainda** — nenhuma hospedagem contratada, nenhum custo
    gerado; falta aprovar teto financeiro mensal rígido, escolher
    provedor e domínio, e só então anunciar a URL. Medição combinada:
    visitas únicas/estrelas/vitrine nas 4 semanas após vs. média
    anterior; requisições não são pessoas. O irmão do Portal fica fora
    desta frente: exige chave do usuário.)*

26. **Custo da viagem da família entre duas cidades** (issue #20) —
    valor 5, complexidade 3, adoção. Litros estimados (m³ no GNV) a
    partir da distância e do consumo informados ou do cenário padrão
    declarado (300 km; não é a distância entre as cidades e nenhuma
    rota é calculada), custeados pela mediana e pelo menor preço
    pesquisado de cada cidade na mesma semana ANP, com semana, coleta
    e amostra de cada lado e diferença destino − origem só com os
    dois lados na amostra comparável. Lado fora da amostra ou produto
    ausente declarado, sem preço estimado e sem diferença; pedágio,
    tempo e preço no caminho fora da conta. Cartão compartilhável de
    até 600 caracteres, exportação Markdown/CSV com fonte e
    parcialidade e nenhuma recomendação de posto, combustível ou
    rota; GLP fora, com recusa explicada. Pronto quando: conta
    confere à mão nos cenários padrão e informado, parcial e fora da
    amostra declarados, cartão dentro do limite e testes sem
    internet. *(Concluído na 0.21.0, 01/01/2027:
    `custo_da_viagem_familia`, 31ª ferramenta; total de trinta e uma
    ferramentas e cinco roteiros.
    Priorizado sobre a issue #22, cuja cesta carro + botijão já é
    atendida em grande parte pela `cesta_mensal` existente, e sobre a
    hospedagem da #21, que aguarda decisão de teto de custo,
    provedor e domínio.)*

27. **Cesta de combustíveis da casa (carro + botijão)** (issue #22) —
    valor 5, complexidade 3, adoção. Custo mensal direto do cenário
    declarado de litros do carro (gasolina ou etanol; padrão rotulado
    de 80 litros) somado aos botijões de GLP P13 (padrão de 1), pelos
    preços medianos da cidade na mesma semana ANP, com semana, coleta
    e amostra por produto, variação contra a semana anterior e o mês
    anterior quando há histórico comparável e cartão compartilhável
    de até 600 caracteres. Produto ou cidade fora da amostra declarado
    e fora do total, sem preço estimado; amostra pequena sinalizada;
    exportação Markdown/CSV com fonte e limites e nenhuma
    recomendação de posto ou combustível. Pronto quando: conta
    confere à mão nos cenários padrão e informado, GLP ausente,
    cidade fora da amostra e histórico insuficiente declarados,
    cartão dentro do limite e testes sem internet. *(Concluído na
    0.22.0, 01/01/2027: `cesta_combustiveis_da_casa`, 32ª ferramenta;
    total de trinta e duas ferramentas e cinco roteiros. A
    `cesta_mensal` existente segue para quem parte de km/mês e
    consumo.)*

## Já feito

- Estrutura inicial do repositório e spike de validação da fonte ANP
  (24/12/2026), antes da primeira release.
- Pipeline de ingestão semanal com publicação atômica e rotina de alerta
  (24/12/2026), antes da primeira release.
- As seis ferramentas do MVP via stdio, com bloco `fonte` e
  `cruzamento_sugerido` (24/12/2026), antes da primeira release.
- **0.1.0 (24/12/2026)**: primeira release do MVP — itens 1, 2 e 3
  concluídos, instalação limpa conferida e cadeia de publicação no padrão
  do irmão (testes, PyPI com atestação e SBOM, Dependabot, Scorecard).
- **0.1.1 (24/12/2026)**: publicação completa nos três lugares e citação
  mútua com o irmão — itens 4 e 11 concluídos.
- **0.2.0 (24/12/2026)**: histórico agregado, combinadas, roteiros e
  `preco_governo_vs_bomba` publicados — itens 5, 7 e 10 concluídos.
- **0.3.0 (24/12/2026)**: comparações e rankings dedicados publicados —
  item 6 concluído.
- **0.4.0 (24/12/2026)**: exportação Markdown/CSV publicada — item 8
  concluído.
- **0.5.0 (24/12/2026)**: imagem Docker publicada no GHCR a cada release —
  item 9 concluído.
- **0.6.0 (25/12/2026)**: pedido de estrela no GitHub na resposta do
  conector, uma vez por sessão e desligável, no mesmo padrão do irmão.
- **0.7.0 (25/12/2026)**: postos por bairro, rua ou trecho do endereço
  publicados — item 13 concluído.
- **0.8.0 (25/12/2026)**: cesta mensal de combustíveis e botijão publicada
  — item 14 concluído.
- **0.9.0 (26/12/2026)**: vigia local de preço publicado — item 15
  concluído.
- **0.10.0 (26/12/2026)**: HTTP protegido opcional publicado (restante
  do item 3), com token por usuário, token compartilhado e/ou caminho
  secreto, rota `/health` e limites declarados; stdio continua o padrão.
  A seção de instalação e clientes testados também entrou nesta versão.
- **0.11.0 (26/12/2026)**: arquivos semestrais anteriores a 2023 na
  ingestão histórica publicados, com origem declarada dos agregados e
  cobertura do histórico em `cobertura_e_metodologia`. Limite honesto:
  ainda sem conferência contra um arquivo semestral real da ANP.
- **0.11.1 (26/12/2026)**: correção da coleta dos testes dos arquivos
  semestrais no CI, sem mudança de comportamento do servidor.
- **0.11.2 (27/12/2026)**: apoio pelo Patreon ativado — botão Sponsor
  do GitHub via `.github/FUNDING.yml`
  (`patreon: gersonamorim`) e link nos READMEs para
  <https://www.patreon.com/gersonamorim>, com o registro de que o apoio
  é voluntário e nenhuma funcionalidade depende dele. Conferência
  pendente: o botão Sponsor aparecer no repositório e levar à página.
- **0.12.0 (27/12/2026)**: `vale_a_pena_desviar` publicada (21ª
  ferramenta) — item 16 concluído: economia líquida, distância de
  equilíbrio e veredito com premissas, desvio sempre informado por
  quem consulta.
- **0.13.0 (28/12/2026)**: OAuth 2.1 com provedor externo no modo HTTP
  publicado (item 17, issue #7), sem cobrança — stdio local gratuito e
  completo, vinte e uma ferramentas —, com os aliases de município dos
  semestrais antigos validados ponta a ponta (issue #6) e badges/seção
  "Onde o projeto aparece" nos READMEs.
- **0.14.0 (29/12/2026)**: itens 18 e 19 publicados —
  `alinhamento_de_precos_cidade` (issue #8, 22ª ferramenta) e
  `fronteira_de_preco` (issue #9, 23ª ferramenta, pares limítrofes entre
  UFs derivados da malha municipal simplificada do IBGE), com testes sem
  internet e exportação Markdown/CSV. Total: vinte e três ferramentas.
- **0.15.0 (29/12/2026)**: item 20 publicado —
  `cartao_semanal_cidade` (issue #10, 24ª ferramenta), cartão semanal
  compartilhável da cidade com limite de 600 caracteres testado, amostra
  pequena declarada no texto e nenhuma recomendação de posto ou
  combustível. Total: vinte e quatro ferramentas.
- **0.16.0 (29/12/2026)**: item 21 publicado —
  `onde_caiu_o_preco` (issue #11, 25ª ferramenta), maiores quedas e
  altas da semana por cidade e por revenda, pareado por CNPJ, com
  cartão compartilhável, fonte ANP e quarto roteiro pronto, sem
  recomendação de posto ou combustível. Total: vinte e cinco
  ferramentas e quatro roteiros.
- **0.17.0 (30/12/2026)**: item 22 publicado — painel semanal visual
  interativo da cidade (MCP App, issue #12) para `cartao_semanal_cidade`
  e `onde_caiu_o_preco`, com variação pareada da mediana no cartão e na
  resposta textual, seletores de produto e cidade/UF, amostra, semana de
  coleta e fonte ANP, sem cálculo paralelo e com fallback textual
  completo; testado sem internet, ainda não num cliente MCP Apps real.
  Total: vinte e cinco ferramentas e quatro roteiros.
- **0.18.0 (30/12/2026)**: item 23 publicado — resumo semanal da
  família (`resumo_semanal_da_familia`, issue #13, 26ª ferramenta):
  vigias locais e cesta da cidade num cartão recorrente de até 600
  caracteres, variação pareada por revenda, maior queda e alta entre as
  pareadas, diferença estimada no mês entre a mediana e o menor preço
  pesquisado com fórmula e limites, e o quinto roteiro pronto, com
  conferência explícita e local, sem alerta automático, conta ou dado
  saindo da máquina e sem recomendação de posto ou combustível.
  Total: vinte e seis ferramentas e cinco roteiros.
- **0.19.0 (31/12/2026)**: item 24 publicado — diário local de
  abastecimento do meu carro (issue #19, ferramentas 27ª a 30ª):
  consumo real de pares válidos de tanque cheio, custo por km, gasto
  mensal e paridade com rendimento medido cruzada com as medianas ANP
  da cidade, cartão mensal de até 600 caracteres, sem conta,
  sincronização ou dado saindo da máquina. Total: trinta ferramentas
  e cinco roteiros.
- **0.20.0 (31/12/2026)**: item 25 publicado — modo demonstração
  hospedado somente leitura (issue #21, `MCP_DEMO=1` no HTTP): só as
  21 consultas sobre a base ANP, sem chave e sem conta, com limite de
  taxa por origem e global, teto de uso mensal e de requisições
  simultâneas, aviso de demonstração na sessão e log de acesso
  desligado; as nove ferramentas locais fora da lista e recusadas na
  chamada. Nenhuma demonstração está hospedada: falta aprovar teto
  financeiro mensal rígido, escolher provedor e domínio. Total: trinta
  ferramentas e cinco roteiros.
- **0.21.0 (01/01/2027)**: item 26 publicado — custo da viagem da
  família entre duas cidades (issue #20, `custo_da_viagem_familia`,
  31ª ferramenta): litros estimados (m³ no GNV) da distância e do
  consumo informados ou do cenário padrão declarado (300 km, sem
  calcular rota), custeados pela mediana e pelo menor preço
  pesquisado de cada cidade na mesma semana ANP, diferença destino −
  origem só com os dois lados na amostra, cartão de até 600
  caracteres e pedágio, tempo e preço no caminho fora da conta.
  Total: trinta e uma ferramentas e cinco roteiros.
- **0.22.0 (01/01/2027)**: item 27 publicado — cesta de
  combustíveis da casa (issue #22, `cesta_combustiveis_da_casa`,
  32ª ferramenta): custo mensal direto do cenário declarado de
  litros do carro somado aos botijões de GLP P13, pelos preços
  medianos da cidade na mesma semana ANP, com variação contra a
  semana e o mês anteriores quando há histórico comparável e
  cartão de até 600 caracteres; fora da amostra declarado e fora
  do total, sem preço estimado. Total: trinta e duas ferramentas
  e cinco roteiros.
