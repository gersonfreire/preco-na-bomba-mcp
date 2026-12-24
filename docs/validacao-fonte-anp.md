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
