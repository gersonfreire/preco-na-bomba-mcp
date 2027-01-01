# Segurança do modo HTTP

Documento do modo HTTP protegido (item 3 do [ROADMAP](../ROADMAP.md)),
publicado na 0.10.0. Descreve as proteções existentes, os limites conhecidos
do desenho e o plano de resposta a incidentes para quem opera o servidor.
É uma revisão do próprio projeto, **não uma auditoria de segurança
independente**, no mesmo padrão do projeto irmão
[mcp-portal-transparencia](https://github.com/gersonfreire/mcp-portal-transparencia).

O transporte padrão continua stdio, para clientes locais na mesma máquina.
O HTTP é opcional (`MCP_TRANSPORT=http` ou `--transporte http`) e serve
para expor o conector a outras pessoas sobre a base local de quem opera.
A fonte (ANP) continua sem chave nem cadastro: o token protege o servidor
de quem opera, não é credencial da fonte.

O servidor não tem contas próprias nem cobrança: o modo local/stdio é
gratuito e completo, sem autenticação nenhuma, e no HTTP todas as
ferramentas respondem igual para quem se autentica — não há recurso pago
nem plano. No modo HTTP, o acesso é protegido por token por usuário, por
token compartilhado, por caminho secreto, por combinação de token com
caminho secreto, ou por OAuth 2.1 com um provedor de identidade externo
(este servidor como *resource server*, item 17 do roadmap, issue #7).
Quem conhece um dos valores estáticos é tratado como autorizado; no
OAuth, quem apresenta um access token válido do provedor configurado.

## Superfícies revisadas

### Token por usuário, token compartilhado e caminho secreto

- Fora da máquina local, o servidor se recusa a iniciar sem
  `MCP_TOKENS_POR_USUARIO`, `MCP_TOKEN`, `MCP_SEGREDO_URL` ou OAuth
  (`MCP_OAUTH_ISSUER`), salvo se
  quem opera definir explicitamente `MCP_PERMITIR_SEM_AUTENTICACAO=1`
  por já ter outra proteção na frente. Nesse caso, quem souber a URL usa
  o servidor e os arquivos padrão de vigias e do diário de quem opera.
- `MCP_TOKENS_POR_USUARIO` aceita um token por pessoa, no formato
  `nome=token,outra=token` (no máximo 100), exigido como
  `Authorization: Bearer <token>`. O nome identifica quem chamou dentro
  do processo: os arquivos de vigias e do diário são separados por
  pessoa (`vigias-<nome>.json` e `diario-abastecimentos-<nome>.json`,
  ao lado dos arquivos padrão) e o pedido de estrela
  conta por pessoa. Revogar uma pessoa é tirar a entrada dela e
  reiniciar, sem trocar o token das outras. Nome repetido, token repetido
  ou nome com caractere fora de letras, números, `.`, `-` e `_` são
  recusados na inicialização.
- `MCP_TOKEN` é um token compartilhado, também como
  `Authorization: Bearer <token>`. Não há identidade: quem compartilha o
  token compartilha também os arquivos padrão de vigias e do diário de
  quem opera — qualquer pessoa com o token pode criar, listar e apagar
  as vigias e registrar, listar e remover os abastecimentos desses
  arquivos.
- `MCP_SEGREDO_URL` muda o endpoint para `/mcp/<segredo>` (ou o caminho
  base configurado mais o segredo), para clientes que não enviam
  cabeçalho de autenticação próprio. O caminho comum responde 404. Também
  não há identidade por pessoa: vigias e diário são os dos arquivos
  padrão.
  Token e caminho secreto podem ser usados juntos; nesse caso, os dois
  são exigidos.
- A comparação de token usa `hmac.compare_digest`, contra todos os
  tokens configurados, sem parar no primeiro acerto. A resposta 401 não
  mostra token nenhum, não guarda cache e não detalha se o problema foi
  ausência, esquema ou valor do cabeçalho.
- Valores com menos de 16 caracteres são recusados. Valores entre 16 e
  31 caracteres são aceitos com aviso na inicialização. Para uso
  público, gere pelo menos 32 bytes aleatórios, por exemplo com
  `python -c "import secrets; print(secrets.token_urlsafe(32))"`, e não
  use palavra, nome do projeto ou valor reaproveitado de outro serviço.
- Não há papéis nem permissões por ferramenta: quem entra pode chamar as
  ferramentas (trinta e uma na main; trinta publicadas até a 0.20.0),
  inclusive criar e apagar vigias e registrar e remover abastecimentos
  do próprio arquivo (token nomeado) ou do arquivo compartilhado
  (token compartilhado, caminho secreto ou dispensa). Não há período de sobreposição na
  rotação: trocar um valor e reiniciar invalida o antigo na hora.
- O aplicativo não limita tentativas de autenticação nem de adivinhação
  do caminho. A entropia do valor gerado é a proteção principal; quem
  opera um servidor público deve aplicar limite de taxa e alertas no
  proxy ou na plataforma. Não registre o cabeçalho `Authorization` nem a
  URL completa com o segredo nos logs do proxy.
- O processo serve HTTP. Em produção, termine HTTPS num proxy confiável
  e impeça acesso direto à porta do aplicativo; sem isso, token e
  caminho secreto podem ser observados no caminho.

Verificação: `tests/test_http.py` cobre token ausente e errado, token por
usuário com vigias e diário separados, caminho secreto, uso cumulativo
dos dois,
recusa de exposição sem proteção, valores curtos ou inválidos e avisos de
configuração.

### OAuth 2.1 com provedor externo (resource server)

- Configuração: `MCP_OAUTH_ISSUER` (URL https do provedor; http só em
  localhost, para desenvolvimento) e audiência obrigatória —
  `MCP_OAUTH_AUDIENCE` (identificador deste serviço no provedor) ou
  `MCP_OAUTH_RESOURCE` (URL pública do endpoint MCP, que também vira a
  audiência). Sem conferir a audiência, token emitido para outro serviço
  do mesmo provedor entraria aqui; por isso a inicialização recusa OAuth
  sem audiência. Opcionais: `MCP_OAUTH_JWKS_URL` (sem ela, as chaves são
  descobertas pelo documento OpenID Connect do provedor, com o `issuer`
  do documento conferido contra o configurado), `MCP_OAUTH_SCOPES`
  (escopos exigidos, todos) e `MCP_OAUTH_ALGORITHMS` (padrão
  `RS256,ES256`).
- Descoberta pelo cliente: `GET /.well-known/oauth-protected-resource`
  (e a variante com o caminho do endpoint) serve os metadados do recurso
  protegido (RFC 9728) apontando o provedor, e a resposta 401 leva
  `WWW-Authenticate` com `resource_metadata`, como pede a especificação
  de autorização do MCP. Os metadados são públicos por desenho e não
  contêm segredo nenhum. Sem `MCP_OAUTH_RESOURCE`, a URL do recurso é
  derivada do cabeçalho `Host` — atrás de proxy isso pode sair errado, e
  a inicialização avisa.
- Validação do token: só access token JWT, com assinatura conferida
  contra o JWKS do provedor (cache de 1 hora; `kid` desconhecido força
  uma busca nova, no máximo uma por minuto, para acompanhar rotação de
  chave sem virar vetor de abuso). São conferidos emissor, audiência,
  `exp` (obrigatório), `nbf`/`iat` quando presentes, com 60 segundos de
  tolerância de relógio, e os escopos exigidos. Só algoritmos
  assimétricos (RS256/384/512, ES256/384/512, EdDSA): `none` e HMAC são
  recusados sempre, inclusive se listados na configuração, para não
  haver confusão entre chave pública e segredo compartilhado. Token
  válido sem os escopos exigidos recebe 403 `insufficient_scope`
  (RFC 6750); provedor inacessível para buscar as chaves recebe 503 com
  `Retry-After`, sem culpar a credencial de quem chamou.
- Identidade: o `sub` do token separa vigias e diário por pessoa,
  como o token nomeado. `sub` fora do formato de nome de arquivo vira
  `oauth-<hash>` estável, sem dado pessoal no nome do arquivo.
- Combinações: OAuth pode coexistir com token compartilhado e tokens
  nomeados (qualquer credencial válida entra — útil para migração e para
  clientes que não fazem OAuth). OAuth com caminho secreto é recusado na
  inicialização: cliente OAuth envia cabeçalho, e o segredo vazaria nos
  metadados de descoberta.
- Limites: este servidor **não** é um authorization server — não tem
  contas, senhas, tela de login, registro dinâmico de clientes nem
  cobrança; quem emite token é o provedor de quem opera. Token opaco
  (que exigiria introspecção RFC 7662) não é aceito. Revogação antes do
  vencimento é do provedor: aqui, token revogado mas ainda válido e com
  assinatura boa entra até expirar — vida curta do access token é a
  mitigação usual. Não há papéis nem permissão por ferramenta. A
  validação foi verificada por testes sem internet com chaves geradas no
  teste e provedor falso em memória; **não** foi testada contra um
  provedor real nem numa conversa completa de um cliente MCP com OAuth.

Verificação: `tests/test_oauth.py` cobre token RS256/ES256 válido,
expirado, emissor/audiência errados, assinatura adulterada, `none`/HS256
recusados, `kid` desconhecido e cache do JWKS, descoberta com emissor
divergente, escopo insuficiente (403), metadados RFC 9728, 401 apontando
os metadados, coexistência com token estático, vigias separadas por
`sub`, provedor indisponível (503) e configurações inválidas recusadas
na inicialização.

### Host, Origin e DNS rebinding

Com `MCP_ALLOWED_HOSTS` definido, o SDK valida os cabeçalhos `Host` e
`Origin` do endpoint MCP contra os domínios informados e também aceita a
origem `https://claude.ai`. Em `127.0.0.1`, `localhost` ou `::1`, o SDK
ativa a proteção local padrão. Fora da máquina local e sem
`MCP_ALLOWED_HOSTS`, o servidor avisa na inicialização que essa validação
não está ativa; nesse caso, ela precisa ser feita pelo proxy.

Essa proteção não substitui token, caminho secreto nem HTTPS. Ela reduz o
risco de um site ou nome inesperado alcançar o endpoint, mas não
identifica usuários.

### Limites declarados

- No máximo 1.000 sessões HTTP e 30 minutos de ociosidade por sessão.
- Corpo de requisição MCP de até 4 MiB.
- No máximo 100 tokens nomeados em `MCP_TOKENS_POR_USUARIO`.
- O app é stateless e responde JSON: cada requisição se basta e a
  identidade, quando há token nomeado, vem do cabeçalho de cada chamada.
  Reiniciar o processo zera a contagem do pedido de estrela.
- Não há limite de taxa, cota por pessoa ou por endereço no HTTP
  protegido. Abuso por quem já tem acesso pode consumir CPU e disco de
  vigias e do diário de quem opera; limite de taxa e cotas pertencem ao
  proxy quando o servidor é público. A exceção é o modo demonstração
  abaixo, que tem limites próprios porque é público sem chave.

### Modo demonstração (`MCP_DEMO=1`)

Endpoint público somente leitura, sem chave, pensado para primeira
experiência hospedada (issue #21) — **nenhuma demonstração está no ar
hoje**; a decisão registrada é não hospedar sem teto financeiro mensal
rígido aprovado e provedor escolhido, e o código está pronto para
quando isso acontecer (decisão completa em
[demonstracao-hospedada.md](demonstracao-hospedada.md)).

- Somente leitura: as nove ferramentas locais (vigias, resumo da
  família e diário) não aparecem em `tools/list` e são recusadas em
  `tools/call` antes de chegar ao servidor; o roteiro da família sai
  de `prompts/list`/`prompts/get`. Nenhum arquivo de vigias ou diário é
  lido ou escrito, nenhum dado pessoal é guardado e a base ANP abre em
  somente leitura, como sempre.
- Limites em memória, configuráveis e sem valor "sem limite" (inválido
  recusa a inicialização): 30 requisições/min por origem, 300/min no
  global, teto de 100.000 requisições por mês civil (UTC; ao bater,
  503 até virar o mês) e 8 simultâneas. Estouro de taxa é 429 com
  `Retry-After`. A origem é o endereço de quem chamou;
  `MCP_DEMO_CONFIAR_PROXY=1` usa o primeiro IP de `X-Forwarded-For` e
  só deve ser ligado se o proxy sobrescreve o cabeçalho.
- Não combina com token, caminho secreto nem OAuth (recusado na
  inicialização) e não existe no stdio. Fora da máquina local, a
  demonstração dispensa a proteção porque é pública de propósito — com
  os limites acima no lugar dela. Tirar `MCP_DEMO` desliga a vitrine e
  o servidor volta a se recusar a iniciar público sem proteção.
- O teto de uso não é garantia de fatura: a contagem zera ao reiniciar
  e réplicas somam os limites. Quem hospeda precisa de teto rígido de
  gasto na plataforma, HTTPS, `MCP_ALLOWED_HOSTS` e retenção curta de
  logs. O log de acesso do processo fica desligado na demonstração.
- Sem promessa de disponibilidade, contas, cobrança ou ferramenta
  paga; o stdio local segue gratuito e completo.

Verificação: `tests/test_demonstracao.py` cobre somente leitura (lista
e chamada, sem tocar arquivo), aviso no `initialize`, limite por
origem com 429, limitador global/mensal/simultâneas com virada de mês,
origem via proxy só quando confiado, combinações recusadas, health com
limites declarados e recusa no stdio. Não foi testado num provedor
real nem em cliente MCP contra URL pública, porque nada está hospedado.

### Rota `/health`

`GET /health` fica aberta mesmo com token e caminho secreto, para
plataformas de deploy poderem verificar o processo. Ela devolve somente
status, versão e se a base de preços está no lugar — nunca caminho,
token, segredo, nome de usuário ou sessão. A resposta leva
`Cache-Control: no-store` e `X-Content-Type-Options: nosniff`.

Mesmo assim, ela revela a versão e se há base a quem alcançar o servidor.
Se isso não for aceitável no seu ambiente, restrinja `/health` no proxy à
rede da plataforma de monitoramento.

Verificação: `tests/test_http.py` confere a rota aberta com as proteções
ligadas e a ausência dos segredos na resposta.

### Logs e mensagens de erro

- O log de acesso do Uvicorn fica desligado quando há caminho secreto,
  para a URL com segredo não ir ao log do processo. Com somente token, o
  log de acesso pode ficar ligado; ele não deve registrar o cabeçalho
  `Authorization`.
- No modo HTTP, um filtro mascara nos logs do SDK e do servidor valores
  de `Authorization`, `mcp-session-id` e identificadores em formato
  UUID, inclusive em texto de exceção. O aviso de inicialização mascara
  o caminho secreto e mostra só a quantidade de tokens nomeados, nunca
  nomes nem valores. Isso não alcança logs de proxy, plataforma ou
  cliente.
- O projeto não mantém trilha de auditoria de quem chamou cada
  ferramenta. Isso reduz exposição de dados, mas limita a investigação:
  sem logs do proxy, o operador pode não conseguir saber quem usou o
  servidor, quantas chamadas fez ou quais consultas foram feitas.

## O que não existe

- Authorization server próprio, contas, senhas, registro dinâmico de
  clientes, cobrança, papéis ou permissões por ferramenta. O OAuth aqui
  é só validação de token de provedor externo (resource server).
- Auditoria de segurança independente.
- Garantia de disponibilidade, de limite de abuso por pessoa ou de
  identificação do autor de uma chamada além do nome do token nomeado
  ou do `sub` do token OAuth, dentro do processo.
- Teste numa conversa completa dentro de um cliente HTTP de verdade: o
  modo HTTP (inclusive o OAuth) foi verificado por testes sem internet
  sobre o app ASGI, não num cliente com sessão autenticada nem contra
  um provedor de identidade real.
- Proteção contra quem já conhece um token ou o caminho secreto, além da
  revogação e dos limites descritos acima.

## Plano de resposta a incidentes

Este plano é para quem opera um servidor público ou compartilhado. Ele
assume acesso ao painel ou ambiente onde as variáveis são definidas e
capacidade de reiniciar o processo. Não cole segredos em issue, chat,
captura de tela ou registro do incidente.

### Primeiros passos, em qualquer suspeita

1. **Contenha.** Se houver uso indevido em andamento, retire o servidor
   do ar no proxy ou restrinja o acesso à sua rede. Não espere
   identificar o autor antes de conter.
2. **Preserve o mínimo de evidência.** Guarde horário, sinais
   observados, versão, contagens e trechos de log já mascarados. Não
   copie token, segredo ou identificador de sessão para o registro.
3. **Rotacione o acesso.** Com token por usuário, tire a entrada da
   pessoa suspeita (ou troque só o token dela) e reinicie; as outras não
   são afetadas. Com token compartilhado ou caminho secreto, gere
   valores novos, atualize o ambiente e reinicie: o valor antigo deixa
   de valer imediatamente, sem período de sobreposição. Atualize os
   clientes legítimos pelo canal já usado para distribuir a
   configuração.
4. **Confira vigias e diário.** Revise os arquivos `vigias*.json` e
   `diario-abastecimentos*.json` de quem opera: vigia ou abastecimento
   criado ou apagado por quem não devia é sinal de acesso indevido ao
   arquivo correspondente (o da pessoa, no token nomeado; o padrão,
   nas credenciais compartilhadas).
5. **Verifique.** Confira `/health`, uma chamada legítima com a
   configuração nova e a recusa com a configuração antiga. Observe erros
   401/404 e volume no proxy sem registrar segredos.
6. **Avise os usuários.** Diga o que foi trocado e o que cada pessoa
   precisa atualizar. Não afirme que "nada foi acessado" se os logs
   disponíveis não permitem provar isso.
7. **Registre e corrija.** Anote linha do tempo, impacto conhecido,
   impacto desconhecido, ações, comunicações e a mudança que evita
   repetição. Falha de segurança do projeto deve ser relatada pelo canal
   privado descrito em [SECURITY.md](../SECURITY.md), não em issue
   pública.

### Acesso OAuth indevido

Contenha no provedor: desabilite a conta ou o cliente, revogue as
sessões/refresh tokens e, se a chave de assinatura do provedor vazou,
rotacione o JWKS no provedor — este servidor busca as chaves novas pelo
`kid` desconhecido (no máximo uma busca por minuto) e o cache vence em
1 hora. Access token já emitido continua válido aqui até expirar, mesmo
revogado no provedor; se isso não for aceitável durante o incidente,
tire o servidor do ar no proxy até os tokens vencerem ou troque a
audiência configurada. Confira vigias e diário dos arquivos
`vigias-*.json` e `diario-abastecimentos-*.json` como nos demais
modos.

### Token ou caminho secreto vazado

Trate qualquer pessoa que viu o valor como autorizada até a rotação.
Gere um valor novo com pelo menos 32 bytes aleatórios, atualize o
ambiente, reinicie e redistribua somente para quem deve usar. Se token e
caminho secreto estiverem ativos e não der para saber qual vazou, troque
os dois. Revise onde o valor antigo pode ter ficado: histórico de
conversa, configuração do cliente, logs do proxy, capturas de tela,
arquivos `.env` e backups. Apagar a cópia visível não substitui a
rotação.
