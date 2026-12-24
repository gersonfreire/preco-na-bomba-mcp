# Preço na Bomba

**Ask your assistant what it costs to fill up and cook in your city — with
source, survey week and the station's CNPJ (tax ID).**

An MCP (Model Context Protocol) server in Python that turns Brazil's ANP
weekly fuel price survey (Levantamento de Preços de Combustíveis) — today a
set of weekly CSV downloads — into plain-language questions: current price by
city, cheapest stations, ethanol or gasoline, the LPG canister price, history
and weekly change.

**No key, no sign-up, no cost to use:** the source is open data and the server
asks for no credential at all.

> **Independent, unofficial project.** Not affiliated with ANP (Agência
> Nacional do Petróleo, Gás Natural e Biocombustíveis). It only reads the
> public files of ANP's weekly survey.

If this project is useful to you, consider starring the
[repository](https://github.com/gersonfreire/preco-na-bomba-mcp) — it helps
other people find it.

## Project status and validation

Under construction; the initial 0.1.0 is not published yet.

- **Proven:** the data source was validated with a real download on
  2026-12-24 — format, coverage, quality and size measured in
  [docs/validacao-fonte-anp.md](docs/validacao-fonte-anp.md) (in Portuguese).
  The weekly ingestion pipeline ([ROADMAP.md](ROADMAP.md), item 2) ran against
  the real source the same day: 78,336 rows read from the three
  last-four-weeks files, zero discards, SQLite database published atomically
  with load metadata. The six MVP tools ([ROADMAP.md](ROADMAP.md), item 3)
  answer over stdio on the database the pipeline generates, each with a
  `fonte` (source) block, declared sample size and a `cruzamento_sugerido`
  cross-check block by CNPJ; the test suite runs offline on a synthetic
  database built by the pipeline itself. With no database generated, every
  tool says so and how to generate one, instead of inventing prices.
- **Not yet proven:** end-to-end use in a clean install (install, generate
  the database, ask) and the 0.1.0 publication ([ROADMAP.md](ROADMAP.md),
  item 4). The protected HTTP mode from item 3 has not landed yet; transport
  is stdio for now.
- **No continuous-use validation yet:** no MCP client has been tested for
  real; a compatibility table will only list clients actually tested, with
  version and date.

## Honest limits

- **Not a census of stations.** ANP's survey is a **sample** across roughly
  459 localities (386 municipalities in the most recent week measured). A
  city outside the sample has no data, and the answer says so instead of
  estimating. "Cheapest stations" means "among those surveyed that week",
  and the answer states how many.
- **Not real time.** Each price is from the **collection date** of its
  reference week. Every answer carries the week and collection dates in a
  `fonte` (source) block.
- **No official "near me".** The source has address and postal code, not
  coordinates.
- **Simple, unweighted averages.** Means and medians are computed over the
  collected prices, with no volume weighting, and the method is declared.
- **No station or brand recommendations.** It sorts by collected price and
  shows the data; fuel quality and service are not measured by the source.

## Sibling projects

This project pairs with
[mcp-portal-transparencia](https://github.com/gersonfreire/mcp-portal-transparencia):
market price on one side, price paid by the State on the other, linked by the
retailer/supplier **CNPJ** (tax ID).

| Project | Answers |
|---|---|
| **Preço na Bomba** (this one) | What it costs on the market, by station, city and week (ANP) |
| **[Portal da Transparência](https://github.com/gersonfreire/mcp-portal-transparencia)** | What the federal government paid, to whom, and with what sanctions (CGU) |

With both connectors installed side by side, questions neither answers alone
become answerable:

- "Does this station sell to the government? Is it sanctioned?"
- "Is the price the agency paid for diesel above the pump price in that city?"
- "Is the city expensive to fill up in — and for the government to buy in?"

Every answer naming a station or retailer carries a `cruzamento_sugerido`
(suggested cross-check) block with the CNPJ and the suggested queries on the
sibling project. Neither server calls the other: the assistant does the
crossing, with both installed.

## Development

Requires Python 3.10 or newer.

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest
.venv/bin/preco-na-bomba-atualizar   # downloads from ANP, builds dados/precos.db
.venv/bin/preco-na-bomba-mcp         # MCP server over stdio
```

Tools: `preco_atual`, `postos_mais_baratos`, `etanol_ou_gasolina`,
`botijao_glp`, `consultar_posto_cnpj` and `cobertura_e_metodologia` — see the
[Portuguese README](README.md) for the full table.

## License

[MIT](LICENSE). Price data comes from ANP's public survey and is cited as the
source in every answer; this repository does not redistribute the raw base.
