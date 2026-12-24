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
