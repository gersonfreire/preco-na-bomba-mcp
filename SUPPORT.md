# Suporte e continuidade

Este é um projeto individual e de código aberto, mantido por uma pessoa, sem suporte comercial
e sem SLA. Esta página diz o que esperar de suporte e o que acontece se o mantenedor ficar
indisponível, para quem depende do servidor poder decidir com essa informação.

## Versões com correção

Correções saem só na versão mais recente publicada. A tabela de versões com suporte de
segurança está em [SECURITY.md](SECURITY.md). Antes de relatar um erro, atualize para a versão
mais recente: é possível que ele já tenha sido corrigido.

## Onde relatar

- **Erro ou sugestão:** abra uma issue neste repositório. Descreva o que você fez, o que
  esperava e o que aconteceu, sem incluir dados pessoais.
- **Falha de segurança:** não abra issue pública. Use o relato privado descrito em
  [SECURITY.md](SECURITY.md).
- **Problema nos arquivos ou no site da ANP:** é com a ANP, não com este projeto, que apenas
  lê os arquivos públicos do levantamento.
- **Preço errado de um posto específico:** o dado é o coletado pela ANP na data declarada na
  resposta; divergência com o preço de hoje na bomba não é erro do servidor.

## Tempo de resposta esperado

Não há prazo garantido. Issues e pull requests são lidos e respondidos conforme a
disponibilidade do mantenedor, em geral em dias, não em horas; períodos de férias ou de maior
carga de trabalho podem alongar esse tempo. A única expectativa registrada é a do relato privado
de segurança, em [SECURITY.md](SECURITY.md).

## Se o mantenedor ficar indisponível

- O código continua disponível sob a licença MIT, e as versões já publicadas continuam
  instaláveis. Quem usa o servidor localmente (stdio) não depende de nenhum serviço do
  projeto para continuar consultando a base de preços que já tem.
- Sem mantenedor, ninguém publica correções, novas versões nem atualizações da base de
  preços: o servidor passa a responder com a última semana publicada, declarando qual é.

## Projeto irmão

Este projeto faz dupla com o
[mcp-portal-transparencia](https://github.com/gersonfreire/mcp-portal-transparencia),
do mesmo mantenedor, e segue as mesmas convenções de suporte.
