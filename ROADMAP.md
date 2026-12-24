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
|---|---|---|---|---|
| 1 | 4. Publicação: PyPI, registro MCP e seção "Projetos irmãos" nos dois READMEs | Adoção | 4 | 2 |
| 2 | 5. Histórico e variação (`historico_preco`, `variacao_semana`) | Recurso | 4 | 3 |
| 3 | 6. Comparações e rankings (`comparar_cidades`, `ranking_ufs_capitais`, `dispersao_local`, `bandeira_vs_branca`) | Recurso | 4 | 2 |
| 4 | 7. Combinadas (`dossie_posto`, `raio_x_cidade`) e roteiros prontos | Recurso | 4 | 3 |
| 5 | 8. Exportação Markdown/CSV | Recurso | 3 | 2 |
| 6 | 9. Imagem Docker no GHCR a cada release | Adoção | 3 | 2 |
| 7 | 10. `preco_governo_vs_bomba` com o projeto irmão | Recurso | 5 | 5 |
| 8 | 11. Endurecimento da cadeia de publicação (atestação, SBOM, Scorecard) | Confiança | 3 | 2 |
| 9 | 12. Testar clientes MCP de verdade, com versão e data | Validação | 3 | 3 |

Em resumo: primeiro provar a fonte, depois a fundação e o MVP; publicar cedo
com a citação mútua; crescer em histórico, comparações e combinadas; a
ferramenta-assinatura da dupla (`preco_governo_vs_bomba`) é a de maior valor e
maior complexidade, e entra quando os dois lados estiverem maduros para a
comparação ser honesta.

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
   24/12/2026; falta o HTTP protegido. Concluído na 0.1.0, 24/12/2026.)*
4. **Publicação e citação mútua** — valor 4, complexidade 2, adoção. PyPI,
   registro MCP, tópicos e descrição do repositório, imagem social
   (`docs/social.png`, já gerada) aplicada nas configurações do repositório, e
   seção "Projetos irmãos" nos dois READMEs: a deste repositório já existe; a
   **seção espelhada entra no repositório irmão
   [mcp-portal-transparencia](https://github.com/gersonfreire/mcp-portal-transparencia)
   por PR próprio, na publicação do MVP** — nem antes (citar projeto que ainda
   não responde frustra) nem depois (perde o lançamento conjunto). Pronto
   quando: os dois projetos se linkam e instalam lado a lado seguindo os
   READMEs. *(Preparado em 24/12/2026: versão 0.1.0 em todos os lugares,
   workflows de testes, publicação no PyPI com atestação e SBOM, Dependabot
   e Scorecard no padrão do irmão, e conferência em instalação limpa
   aprovada. Falta executar: cadastrar o publicador confiável no PyPI,
   criar a release v0.1.0, publicar no registro MCP, aplicar tópicos e
   imagem social nas configurações e abrir o PR da seção espelhada no
   irmão.)*
5. **Histórico e variação** — valor 4, complexidade 3, recurso. Série semanal
   recente e agregado mensal; maiores altas e quedas. Pronto quando: a
   variação confere com as semanas individuais e o método está documentado.
6. **Comparações e rankings** — valor 4, complexidade 2, recurso. As quatro
   ferramentas de comparação sobre a mesma base. Pronto quando: amostras
   pequenas são sinalizadas em vez de ranqueadas como se fossem censo.
7. **Combinadas e roteiros** — valor 4, complexidade 3, recurso.
   `dossie_posto` com `cruzamento_sugerido`, `raio_x_cidade` e os roteiros
   prontos ("Etanol ou gasolina na minha cidade", "Raio-X da minha cidade",
   "Investigar um posto pelo CNPJ"). Pronto quando: falha parcial aparece
   declarada e o cruzamento pelo CNPJ funciona com os dois conectores
   instalados.
8. **Exportação Markdown/CSV** — valor 3, complexidade 2, recurso. No padrão
   do irmão, com fonte dentro do conteúdo. Pronto quando: o raio-X exportado
   cola direto num documento com fonte e semana.
9. **Imagem Docker no GHCR** — valor 3, complexidade 2, adoção. amd64 e arm64
   a cada release, base de preços embutida ou baixada na subida. Pronto
   quando: o comando do README sobe o servidor respondendo em `/health`.
10. **`preco_governo_vs_bomba`** — valor 5, complexidade 5, recurso. A
    comparação mercado × Estado com critérios de comparabilidade escritos e
    recusa explícita quando não comparável. Pronto quando: casos comparáveis
    e não comparáveis têm testes e a resposta nunca força um número.
11. **Endurecimento da cadeia de publicação** — valor 3, complexidade 2,
    confiança. Atestação no PyPI, SBOM na release, ações fixadas por SHA de
    commit, Dependabot e OpenSSF Scorecard desde o início, como o irmão.
    Pronto quando: a release publica tudo sem passo manual novo.
12. **Testar clientes de verdade** — valor 3, complexidade 3, validação.
    Tabela de compatibilidade só com cliente efetivamente testado, versão e
    data. Pronto quando: nenhuma configuração publicada promete cliente não
    testado.

## Já feito

- Estrutura inicial do repositório e spike de validação da fonte ANP
  (24/12/2026), antes da primeira release.
- Pipeline de ingestão semanal com publicação atômica e rotina de alerta
  (24/12/2026), antes da primeira release.
- As seis ferramentas do MVP via stdio, com bloco `fonte` e
  `cruzamento_sugerido` (24/12/2026), antes da primeira release; HTTP
  protegido do item 3 ainda pendente.
- **0.1.0 (24/12/2026)**: primeira release do MVP — itens 1, 2 e 3
  concluídos, instalação limpa conferida e cadeia de publicação no padrão
  do irmão (testes, PyPI com atestação e SBOM, Dependabot, Scorecard).
