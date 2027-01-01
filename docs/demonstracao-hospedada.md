# Endpoint hospedado de demonstração: decisão e operação

Documento da issue #21. Registra a decisão sobre um endpoint hospedado
de demonstração (somente leitura, sem chave para quem experimenta), o
que já está pronto em código e o que falta decidir antes de qualquer
hospedagem existir.

## Decisão registrada

**Não hospedar ainda.** Nenhuma hospedagem foi contratada, nenhum custo
foi gerado e nenhuma URL pública de demonstração existe. O que esta
frente entrega é o código do modo demonstração pronto para hospedar —
somente leitura, limite de taxa, teto de uso e desligamento simples —
para a decisão de hospedar ser só decisão de custo e operação, não de
engenharia.

Hospedar passa a ser possível quando quem mantém o projeto aprovar,
nesta ordem:

1. **Teto financeiro mensal rígido**, em valor, com a plataforma
   configurada para parar (não só avisar) ao bater o teto, e sem
   cobrança automática por excedente. Sem esse número aprovado, nada é
   contratado — o teto de requisições do código freia o uso, mas não é
   garantia de fatura (ver Limitações).
2. **Onde hospedar**: um contêiner pequeno com a imagem já publicada
   (`ghcr.io/gersonfreire/preco-na-bomba-mcp`), volume para a base e
   HTTPS terminado na plataforma ou num proxy confiável. Custo estimado
   só existe com cotação do provedor escolhido; este documento não
   inventa preço de provedor nenhum.
3. **Domínio e anúncio**: URL pública, `MCP_ALLOWED_HOSTS` com o
   domínio, e só então a URL entra no README e na vitrine dos projetos.
   Anunciar antes de estar no ar frustra quem chega.

Critérios de desligamento, decididos desde já: bater o teto financeiro
ou o teto de uso de forma recorrente, abuso que os limites não
seguram, base sem atualizar por duas semanas seguidas, ou custo de
operação maior que o ganho de descoberta medido (ver Medição).
Desligar é parar o serviço ou tirar `MCP_DEMO` — sem a variável e sem
proteção, o servidor volta a se recusar a iniciar fora da máquina
local, então não existe estado intermediário "público sem limites" por
esquecimento.

Fora desta frente, registrado para não reabrir sem decisão nova: o
mcp-portal-transparencia não ganha demonstração hospedada, porque ele
exige a chave pessoal de quem consulta na API do Portal, e hospedar
uma chave própria mudaria o modelo do projeto. Aqui a fonte (ANP) não
pede chave nenhuma, e é isso que torna a vitrine possível.

## O que o código já faz (`MCP_DEMO=1`, só no HTTP)

- **Somente leitura.** As nove ferramentas locais — vigias
  (`criar_vigia`, `listar_vigias`, `apagar_vigia`, `conferir_vigias`),
  resumo da família (`resumo_semanal_da_familia`) e diário
  (`registrar_abastecimento`, `listar_abastecimentos`,
  `remover_abastecimento`, `diario_do_meu_carro`) — não aparecem em
  `tools/list` e são recusadas em `tools/call` antes de chegar ao
  servidor, com explicação e o caminho da instalação local. O roteiro
  do resumo da família também sai de `prompts/list`/`prompts/get`.
  Nenhum arquivo de vigias ou diário é lido ou escrito e nenhum dado
  pessoal é guardado. Restam as 22 consultas sobre a base ANP na main
  (21 na 0.20.0 publicada), que já
  abre em modo somente leitura.
- **Sem chave, sem conta, sem cobrança.** Demonstração não combina com
  token, caminho secreto nem OAuth — a combinação é recusada na
  inicialização. O modo local/stdio continua gratuito e completo e não
  é substituído pela vitrine; no stdio, `MCP_DEMO` é recusado.
- **Aviso na sessão.** A resposta do `initialize` acrescenta às
  instruções que é uma demonstração somente leitura, com limites, sem
  as ferramentas locais e sem promessa de disponibilidade. Cada
  resposta de consulta continua trazendo o bloco `fonte` com semana,
  datas de coleta e amostra, como no modo local.
- **Limites com padrões conservadores**, todos configuráveis e sem
  valor "sem limite" (valor inválido recusa a inicialização):

  | Variável | Padrão | O que freia |
  |---|---|---|
  | `MCP_DEMO_LIMITE_POR_MINUTO` | 30/min | requisições por origem (janela deslizante) |
  | `MCP_DEMO_LIMITE_GLOBAL_POR_MINUTO` | 300/min | requisições no total, contra origem distribuída |
  | `MCP_DEMO_TETO_REQUISICOES_MES` | 100.000/mês | uso no mês civil (UTC); ao bater, 503 até virar o mês |
  | `MCP_DEMO_MAX_SIMULTANEAS` | 8 | requisições em curso ao mesmo tempo |
  | `MCP_DEMO_CONFIAR_PROXY` | desligado | usar o primeiro IP de `X-Forwarded-For` como origem |

  Estouro de taxa responde 429 com `Retry-After`; teto mensal e
  simultâneas respondem 503 com `Retry-After` e o motivo. O corpo da
  requisição continua limitado a 4 MiB.
- **`GET /health`** segue aberto para a plataforma verificar o
  processo e, na demonstração, declara também os limites vigentes e as
  ferramentas fora da vitrine — nunca caminho, credencial ou dado de
  visitante.
- **Log de acesso desligado** na demonstração, para o endereço de quem
  visita não virar registro guardado pelo processo. Logs da plataforma
  e do proxy são de quem hospeda: definir retenção curta antes de
  anunciar.
- O pedido de estrela não aparece na demonstração (a contagem seria
  compartilhada entre visitantes).

Exemplo de subida, quando houver decisão e teto aprovados (não é um
serviço no ar):

```bash
docker run -d -p 8000:8000 -v preco-na-bomba-dados:/dados \
  -e MCP_TRANSPORT=http -e MCP_HOST=0.0.0.0 -e MCP_DEMO=1 \
  -e MCP_ALLOWED_HOSTS=mcp.exemplo.com.br \
  ghcr.io/gersonfreire/preco-na-bomba-mcp:latest
curl http://127.0.0.1:8000/health
```

`MCP_DEMO_CONFIAR_PROXY=1` só entra se o proxy da frente sobrescreve
`X-Forwarded-For`; sem isso, qualquer pessoa forja a origem e fura o
limite por origem (o global e o teto mensal continuam valendo). Atrás
de proxy, o padrão sem confiar faz todas as visitas dividirem a origem
do proxy — o limite por origem vira, na prática, um limite global mais
apertado. Escolher um dos dois conscientemente faz parte da decisão de
hospedar.

## Base da demonstração

A base é a mesma do modo local, gerada pelo pipeline semanal
(`preco-na-bomba-atualizar`) no volume de quem hospeda: rodar a
atualização toda semana, depois da publicação da ANP, no mesmo volume
montado pelo servidor. A publicação da base é por troca atômica de
arquivo e as consultas abrem o SQLite em somente leitura a cada
chamada, então a semana nova entra sem reiniciar o processo. Falha de
ingestão mantém a base vigente — e a resposta continua declarando a
semana e a amostra reais no bloco `fonte`, então base velha aparece
como base velha, nunca disfarçada de atual. Duas semanas sem atualizar
é critério de desligamento (acima). Não há backup a fazer: a base se
regenera da fonte pública.

## Medição honesta

Se hospedar, medir nas 4 semanas após o anúncio contra a média das 4
anteriores: visitas únicas da vitrine, estrelas e downloads — os
indicadores que o projeto já acompanha. Requisições ao endpoint não
são pessoas (um cliente faz várias chamadas por conversa, e robôs
também chamam) e não devem ser apresentadas como usuários. O número
de requisições serve só para saber se o teto de uso está apertado ou
folgado. Se a descoberta não se mover, o critério de desligamento por
custo de operação se aplica sem drama: a vitrine era um experimento
declarado, não uma promessa.

## Limitações declaradas

- **O teto de uso não é teto de fatura.** A contagem mensal vive em
  memória: reiniciar o processo zera, e várias réplicas somam os
  limites. O custo fixo de manter o serviço no ar existe mesmo sem
  requisição nenhuma. Por isso o teto financeiro rígido na plataforma
  é pré-requisito, não complemento.
- **Limite por origem é aproximado.** Endereço compartilhado (NAT,
  rede de empresa, proxy sem `X-Forwarded-For` confiável) faz várias
  pessoas dividirem o mesmo balde; origem distribuída só é segurada
  pelo limite global e pelo teto mensal.
- **Sem promessa de disponibilidade.** Ao bater o teto mensal, o
  endpoint responde 503 até o mês virar ou alguém reiniciar — de
  propósito, para o custo não escapar. Quem precisa do conector todo
  dia instala localmente.
- **Não testado hospedado.** O modo foi verificado por testes sem
  internet sobre o app ASGI (somente leitura, limites, teto, health,
  combinações recusadas), não num provedor real nem numa conversa
  completa de um cliente MCP apontando para uma URL pública. Essa
  conferência faz parte do ato de hospedar, se ele acontecer.
- A demonstração não cria contas, não cobra, não tem ferramenta paga e
  não substitui a instalação local — fora de escopo permanente desta
  frente, como registrado na issue #21.
