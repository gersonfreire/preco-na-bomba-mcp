# Changelog

Todas as mudanças relevantes deste projeto são registradas aqui, no formato
[Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/), e as versões
seguem [versionamento semântico](https://semver.org/lang/pt-BR/).

## [Não lançado]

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
