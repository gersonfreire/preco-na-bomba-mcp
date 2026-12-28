# Validação da fonte ANP (spike)

Rodada executada em 24/12/2026, com download real dos arquivos oficiais do
Levantamento de Preços de Combustíveis (LPC) da ANP. Todos os números abaixo
foram medidos ou contados nesta rodada. Os arquivos baixados **não** fazem
parte deste repositório: a base bruta não é redistribuída aqui.

## O que foi baixado

Da página oficial da série histórica
(<https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/serie-historica-de-precos-de-combustiveis>,
atualizada em 18/12/2026), os três arquivos de "quatro últimas semanas" e os
três arquivos mensais de novembro de 2026:

| Arquivo | Tamanho | Linhas | Coletas |
|---|---:|---:|---|
| ultimas-4-semanas-gasolina-etanol.csv | 7,75 MB | 45.304 | 23/11 a 18/12/2026 |
| ultimas-4-semanas-diesel-gnv.csv | 3,45 MB | 20.326 | 23/11 a 18/12/2026 |
| ultimas-4-semanas-glp.csv | 2,15 MB | 12.706 | 23/11 a 18/12/2026 |
| 11-gasolina-etanol.csv | 9,02 MB | 52.746 | 02/11 a 30/11/2026 |
| 11-diesel-gnv.csv | 4,03 MB | 23.711 | 02/11 a 30/11/2026 |
| 11-glp.csv | 2,47 MB | 14.541 | 02/11 a 30/11/2026 |

## Formato medido

- **CSV com separador `;`**, codificação **UTF-8 com BOM**, fim de linha CRLF.
- **16 colunas**, idênticas nos seis arquivos: `Regiao - Sigla`,
  `Estado - Sigla`, `Municipio`, `Revenda`, `CNPJ da Revenda`, `Nome da Rua`,
  `Numero Rua`, `Complemento`, `Bairro`, `Cep`, `Produto`, `Data da Coleta`,
  `Valor de Venda`, `Valor de Compra`, `Unidade de Medida`, `Bandeira`.
- **Preço** em texto com vírgula decimal e duas casas (`7,29`): 100% das
  78.336 linhas das quatro últimas semanas seguem o padrão, sem exceção.
- **Data da coleta** em `DD/MM/AAAA`, sempre em dia útil do início da semana.
- **Município** em caixa alta e **sem acentos** (`AGUAS LINDAS DE GOIAS`):
  414 nomes distintos, nenhum acentuado. Resolver para o código IBGE exige
  normalizar acentos dos dois lados.
- **CEP** no formato `00000-000` em 100% das linhas.
- **Produtos** (7): `GASOLINA`, `GASOLINA ADITIVADA`, `ETANOL`, `DIESEL`
  (o S500), `DIESEL S10`, `GNV` e `GLP`, com unidades `R$ / litro`,
  `R$ / m³` (GNV) e `R$ / 13 kg` (GLP P13).

## Cobertura medida

- Quatro últimas semanas somam **78.336 linhas**, cerca de **19,4 mil por
  semana** (19.424, 19.922, 19.600 e 19.390 nas semanas de 23/11, 30/11,
  07/12 e 14/12/2026).
- Na semana mais recente (coleta a partir de 14/12/2026): **19.390 preços**,
  **386 municípios**, **7.303 revendas** (CNPJs distintos), as 27 UFs.
  No conjunto das quatro semanas são 412 a 414 municípios por arquivo — a
  amostra anunciada é de cerca de 459 localidades, e nem toda localidade
  entra em toda semana nem em todo produto.
- Postos por cidade na semana mais recente (mediana): gasolina 8, etanol 8,
  diesel S10 7, GLP 7, diesel S500 4, GNV 2 (só 101 cidades têm GNV, 41 com
  um único posto). Amostra pequena precisa ser sinalizada, não ranqueada
  como censo.
- Os arquivos mensais e os de quatro semanas **se sobrepõem**: 29.020 linhas
  idênticas (CNPJ + produto + data + preço) aparecem nos dois conjuntos. O
  pipeline deve deduplicar pela chave CNPJ + produto + data da coleta.

## Qualidade medida

- **Valor de venda**: nenhum vazio nos seis arquivos.
- **Valor de compra**: vazio em **100%** das linhas. Não contar com ele.
- **CNPJ da revenda**: nenhum vazio e **nenhum dígito verificador inválido**
  nas 169.334 linhas dos seis arquivos. O CNPJ vem formatado e com um espaço
  inicial (` 08.220.930/0001-62`); normalizar para só dígitos.
- **Bandeira**: nenhum vazio; 46 bandeiras distintas nos combustíveis e 13 no
  GLP. `BRANCA` é a mais comum (cerca de um terço das linhas), seguida de
  Vibra, Ipiranga e Raízen nos combustíveis.
- **Complemento** vazio em cerca de 75% das linhas; **Bairro** vazio em 0,2%.
- **Duplicatas** de CNPJ + produto + data da coleta dentro do mesmo arquivo:
  nenhuma.
- **Preços** (quatro últimas semanas, mediana nacional): gasolina R$ 6,49,
  gasolina aditivada R$ 6,69, etanol R$ 4,49, diesel S500 R$ 6,95, diesel
  S10 R$ 7,12, GNV R$ 4,89/m³, GLP R$ 115,00/botijão. Extremos existem
  (gasolina até R$ 8,99; aditivada até R$ 9,99; GLP de R$ 79,99 a
  R$ 161,00), mas os percentis 1 e 99 são bem mais estreitos — faixa
  plausível por produto e mediana ao lado da média são necessárias para um
  erro de coleta não virar manchete.

## Tamanho e armazenamento

- Uma semana completa tem cerca de 19,4 mil linhas e 3,3 MB de CSV somando
  os três arquivos; um mês, cerca de 15,5 MB.
- Base tratada em SQLite com as quatro semanas normalizadas e dois índices:
  **17,1 MB**. Extrapolando, um ano de detalhe semanal fica na ordem de
  **220 MB** — grande para embutir no pacote. Isso confirma a decisão de
  guardar semanas recentes no detalhe e agregar a série longa por mês
  (ver ROADMAP e o desenho do produto).

## Conclusões do spike

1. A fonte é utilizável como desenhado: schema estável entre os arquivos
   recentes, sem chave nem cadastro, qualidade alta nos campos que importam
   (preço, CNPJ, data, município).
2. O pipeline precisa: aceitar BOM e separador `;`, converter vírgula
   decimal, normalizar município sem acento para código IBGE, deduplicar a
   sobreposição entre arquivo mensal e de quatro semanas, e ignorar o campo
   valor de compra.
3. Cobertura real por semana é menor que as 459 localidades anunciadas
   (386 municípios na semana mais recente): a resposta precisa declarar a
   amostra, e cidade fora dela recebe explicação, não estimativa.
4. SQLite resolve o armazenamento das semanas recentes; histórico longo
   pede agregação mensal.

## O que ficou sem prova

- Schema dos arquivos antigos da série (desde 2004): só os recentes foram
  conferidos. A ingestão do histórico precisa validar década a década.
- Licença exata para redistribuir uma base derivada: ainda a confirmar.
  Até lá, este repositório não redistribui a base bruta nem a tratada.
- Estabilidade dos nomes e URLs dos arquivos ao longo dos meses: a
  descoberta pelo pipeline precisa ler a página oficial, não fixar nomes.
- Se a publicação semanal atrasa em feriados (a página estava atualizada em
  18/12/2026, com coleta até 18/12): o servidor deve declarar a semana real
  dos dados em vez de presumir frescor.

## Validação semestral, GHCR e licença (28/12/2026)

Rodada da issue #6, com download real da página oficial da série histórica.
Foram conferidos os dois grupos (combustíveis automotivos e GLP P13) do
semestre mais recente anterior a 2023 (2022-S2) e do mais antigo listado
(2004-S1), aplicando às linhas as mesmas regras de descarte da ingestão
(linha incompleta, produto desconhecido, CNPJ inválido, data inválida,
preço inválido e preço fora da faixa pré-2023). A resolução de município
para código IBGE não entrou nesta medição; ela só se prova rodando a
ingestão completa, que segue pendente (ver fim desta seção).

| Arquivo | Linhas | Coletas | Descartes medidos |
|---|---:|---|---:|
| ca-2022-02.zip (CSV de 64,9 MB dentro) | 378.078 | 01/07 a 30/12/2022 | 0 |
| glp-2022-02.csv | 67.371 | 01/07 a 30/12/2022 | 0 |
| ca-2004-01.csv | 281.531 | 10/05 a 30/06/2004 | 0 |
| glp-2004-01.csv | 45.925 | 10/05 a 30/06/2004 | 0 |

- **Schema idêntico nas duas eras**: as mesmas 16 colunas, separador `;`,
  UTF-8 com BOM, município em caixa alta sem acentos (460 a 616 nomes por
  arquivo, nenhum acentuado) e CEP `00000-000` em 100% das linhas. O ZIP
  semestral de 2022 traz um único CSV dentro, como a ingestão espera.
- **Grafias de produtos**: só as atuais nas duas eras — `GASOLINA`,
  `GASOLINA ADITIVADA`, `ETANOL`, `DIESEL`, `DIESEL S10`, `GNV` e `GLP`
  em 2022; em 2004 só `GASOLINA`, `ETANOL`, `DIESEL`, `GNV` e `GLP`
  (sem aditivada nem S10, que ainda não existiam na pesquisa). Nenhuma
  grafia antiga (`ALCOOL` etc.) apareceu; os aliases da ingestão seguem
  como rede de segurança, não como necessidade medida. Unidades:
  `R$ / litro`, `R$ / m³` (GNV) e `R$ / 13 kg` (GLP).
- **Preços dentro da faixa pré-2023** em todas as linhas: em 2004,
  gasolina de R$ 1,529 a R$ 2,89, etanol de R$ 0,59 a R$ 2,40, diesel de
  R$ 1,15 a R$ 1,99, GNV de R$ 0,84 a R$ 1,288 e GLP de R$ 22,99 a
  R$ 48,90 — o piso largo pré-2023 não descartaria história legítima, e
  o piso atual descartaria. Em 2022-S2, gasolina de R$ 3,49 a R$ 8,75 e
  GLP de R$ 68,00 a R$ 160,00. Nenhuma duplicata de CNPJ + produto +
  data dentro de cada arquivo; 13.467 CNPJs distintos nos automotivos
  de 2022-S2 e 16.281 nos de 2004-S1.
- **Valor de compra**: vazio em 100% de 2022-S2; em 2004-S1 vinha
  preenchido na maioria das linhas (vazio em 86.296 de 281.531 nos
  automotivos e 31.089 de 45.925 no GLP). A ingestão ignora o campo nas
  duas eras, sem perda.
- **GHCR público, provado sem autenticação** em 28/12/2026: token
  anônimo de leitura emitido pelo próprio registro e manifesto OCI
  respondendo 200 para `ghcr.io/gersonfreire/preco-na-bomba-mcp:0.12.0`
  e `:latest` (mesmo digest
  `sha256:74af47b1e8bdde5c1b737a3eb3e1ac4e0a8511d37a35b2dcce7370962b8b3737`),
  com as tags 0.5.0 a 0.12.0 listáveis anonimamente. O contêiner não foi
  executado nesta conferência.
- **Licença**: a página da série não nomeia uma licença própria do
  conjunto de dados; o rodapé do site cita Creative Commons
  Atribuição-SemDerivações 3.0 para o conteúdo do site, o que não é uma
  licença de dados abertos e não deve ser lido como a licença da série.
  A ANP apresenta a série como dados abertos conforme o Decreto
  nº 8.777/2016, que define dados abertos como disponibilizados sob
  licença aberta de livre utilização, consumo ou cruzamento, limitando-se
  a creditar a autoria ou a fonte (art. 2º, III), estabelece a permissão
  irrestrita de reuso das bases publicadas em formato aberto (art. 3º,
  IV) e declara os dados do Poder Executivo federal de livre utilização
  pela sociedade, com utilização gratuita das bases cuja titularidade é
  da União (art. 4º). É essa a base oficial para redistribuir a base
  derivada, sempre creditando a ANP/LPC como fonte. Não foi localizada
  licença nomeada específica do conjunto (por exemplo CC BY) na página
  da série nem nos metadados oficiais; por decisão de tamanho, e não de
  licença, este repositório continua sem embutir a base bruta nem a
  tratada — o pipeline baixa e gera a base onde o servidor roda.

O que ficou sem prova depois daquela rodada — a ingestão semestral
completa ponta a ponta — foi executado em seguida, ainda em 28/12/2026,
como registrado na seção abaixo.

## Ingestão semestral ponta a ponta (28/12/2026)

Três cargas reais e completas, uma por semestre amostrado de cada década
da série, com o comando publicado
(`preco-na-bomba-atualizar --historico-semestre-desde AAAA-Sn
--historico-semestre-ate AAAA-Sn --recriar`, destino temporário fora do
repositório): descoberta dos arquivos na página oficial, download dos
dois grupos semestrais mais os três arquivos das quatro últimas semanas,
leitura, validação, resolução de município para código IBGE, agregados
mensais e publicação da base SQLite. Números do relatório de cada carga:

| Semestre | Linhas semestrais | Linhas totais (com 4 semanas) | Descartes | Agregados mensais |
|---|---:|---:|---:|---:|
| 2022-S2 | 445.449 | 523.785 | 0 | 19.948 |
| 2013-S1 | 873.632 | 951.968 | 0 após o ajuste abaixo | 26.532 |
| 2004-S1 | 327.456 | 405.792 | 0 após o ajuste abaixo | 10.655 |

- **2022-S2** (ca-2022-02.zip com 378.078 linhas e glp-2022-02.csv com
  67.371): nenhum descarte de nenhum motivo, nenhuma duplicada, 523.785
  registros aceitos. Agregados de 2022-06 a 2022-12 (junho só com a
  semana de referência de 27/06, coleta de 01/07) mais os meses do
  detalhe recente.
- **2004-S1 e 2013-S1** expuseram o único descarte que a medição anterior
  não cobria: `municipio_nao_resolvido`, 89 linhas em 2004-S1 e 264 em
  2013-S1, todas de duas grafias da ANP que não casam com o IBGE nem
  normalizando acentos e pontuação — `SANTO ANTONIO DO LEVERGER` (MT;
  IBGE: Santo Antônio de Leverger, 5107800) e `ESPIGAO DO OESTE` (RO;
  IBGE: Espigão D'Oeste, 1100098). O resolvedor ganhou esses dois
  aliases medidos, com teste, e as duas cargas foram reexecutadas do
  zero: **zero descartes de qualquer motivo** nos três semestres, com os
  agregados dos dois municípios recuperados entrando na base (2004-S1
  passou de 10.641 para 10.655 agregados e 2013-S1, de 26.505 para
  26.532).
- **Consulta de prova** sobre a base gerada de 2022-S2, pela própria
  ferramenta `historico_preco` (gasolina, agregação mensal, Brasil):
  2022-07 com mediana de R$ 5,97, média de R$ 6,058, amostra de 21.892
  preços e 8.792 revendas; 2022-12 com mediana de R$ 4,90 e amostra de
  13.184 preços, todos os meses do semestre marcados `completo` e com
  origem `arquivo_semestral`. Na base de 2004-S1, o agregado nacional de
  gasolina de 2004-06 tem mediana de R$ 2,069 e amostra de 50.002
  preços.
- As bases geradas ficaram entre 30 MB e 34 MB (detalhe das quatro
  semanas recentes mais agregados do semestre), fora do repositório.

Com isso, os três pontos da issue #6 estão provados contra a fonte real:
ingestão semestral pré-2023 ponta a ponta (2022-S2, 2013-S1 e 2004-S1,
zero descartes após os aliases medidos), visibilidade pública da imagem
no GHCR sem autenticação e a base oficial de licença para redistribuir a
base derivada creditando a ANP/LPC. O que continua sem prova é apenas o
que nenhuma amostragem prova: cada um dos demais semestres entre 2004 e
2022 arquivo a arquivo — a descoberta, o schema e as regras são os
mesmos medidos aqui, e um schema diferente aborta a carga sem publicar
base nova.
