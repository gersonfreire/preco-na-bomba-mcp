# Política de segurança

## Versões com suporte

| Versão | Suporte |
| ------ | ------- |
| 0.12.x | Sim     |
| < 0.12 | Não     |

## Como relatar uma vulnerabilidade

Não abra issue pública para falhas de segurança.

Use o relato privado do GitHub: na aba **Security** do repositório, clique em
**Report a vulnerability**. Descreva o problema, como reproduzi-lo e o impacto possível.

A resposta inicial deve vir em até 7 dias. Se a falha for confirmada, a correção sai em uma nova
versão e o relato é creditado a quem o enviou, se essa pessoa quiser.

## Credenciais

A fonte não pede chave nem cadastro: é o levantamento público da ANP. No
modo HTTP opcional, quem opera o servidor pode exigir token de quem chama
(`MCP_TOKENS_POR_USUARIO`, `MCP_TOKEN`, `MCP_SEGREDO_URL` ou OAuth com
provedor externo, `MCP_OAUTH_ISSUER`); esses valores
são segredos de quem opera — gere-os aleatórios, guarde-os só no ambiente do
servidor e nunca os inclua em código, issues, pull requests ou logs. O
detalhe está em [docs/seguranca-http.md](docs/seguranca-http.md).

## Escopo

Este projeto apenas lê os arquivos públicos do Levantamento de Preços de
Combustíveis da ANP. Problemas nos próprios arquivos ou no site da ANP devem
ser relatados à ANP, não aqui. Projeto independente e não oficial, sem
vínculo com a ANP.
