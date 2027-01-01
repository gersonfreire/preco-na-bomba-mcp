# Preço na Bomba

[![PyPI](https://img.shields.io/pypi/v/preco-na-bomba-mcp)](https://pypi.org/project/preco-na-bomba-mcp/) [![Downloads](https://img.shields.io/pypi/dm/preco-na-bomba-mcp)](https://pypi.org/project/preco-na-bomba-mcp/) [![GitHub stars](https://img.shields.io/github/stars/gersonfreire/preco-na-bomba-mcp)](https://github.com/gersonfreire/preco-na-bomba-mcp) [![MIT license](https://img.shields.io/github/license/gersonfreire/preco-na-bomba-mcp)](LICENSE)

[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/gersonfreire/preco-na-bomba-mcp/badge)](https://securityscorecards.dev/viewer/?uri=github.com/gersonfreire/preco-na-bomba-mcp)

**Ask your assistant what it costs to fill up and cook in your city — with
source, survey week and the station's CNPJ (tax ID).**

An MCP (Model Context Protocol) server in Python that turns Brazil's ANP
weekly fuel price survey (Levantamento de Preços de Combustíveis) — today a
set of weekly CSV downloads — into plain-language questions: current price by
city, cheapest stations, ethanol or gasoline, the LPG canister price, history,
weekly change, city comparisons, state-capital rankings, local price
dispersion, unbranded versus branded stations, the monthly household
basket, whether a detour to the cheapest surveyed station pays off,
the family trip cost between two cities and
a local fuel diary for your own car.

**No key, no sign-up, no cost to use:** the source is open data and asks for
no credential at all. In the optional HTTP mode, whoever operates the server
may require a token from callers — protection for the server, not a sign-up
with the source.

> **Independent, unofficial project.** Not affiliated with ANP (Agência
> Nacional do Petróleo, Gás Natural e Biocombustíveis). It only reads the
> public files of ANP's weekly survey.

## ⭐ If you download or use it, please star the repository

If this project is useful to you, **please give the GitHub repository a star**:
<https://github.com/gersonfreire/preco-na-bomba-mcp>

It is quick, costs nothing and helps other people find the project — and lets the maintainer
know it is being used.

For people who use the connector and never come here, the server includes this request once
per session — on the fifth successful response, in a separate field (`apoio_ao_projeto`),
outside the data and the `fonte` audit block, and never inside a Markdown or CSV export.
Whether it reaches the person depends on the client passing it along, which has not yet been
verified in a full conversation inside a client. Operators who do not want it can turn it off with
`PRECO_NA_BOMBA_PEDIDO_ESTRELA=0`.

## Support the maintenance on Patreon

Anyone who wants to support the maintenance with a monthly amount can do
so on Patreon: <https://www.patreon.com/gersonamorim>. Support is
voluntary and no feature depends on it: the server stays free and
complete for everyone, and the star above remains the immediate way to
help.

## Project status and validation

**Version 0.22.0 (2027-01-01)**: the household fuel basket
(`cesta_combustiveis_da_casa`, 32nd tool, roadmap item 27, issue
#22) — the direct monthly cost of a declared car-litres scenario
(gasoline or ethanol; labelled default of 80 litres) plus LPG P13
canisters (default 1), at the city median prices in the same ANP
week, with week, collection dates and sample per product, the cost
at the cheapest surveyed price also shown, change against the
previous week and month when comparable history exists, and a card
of up to 600 characters; a product or city outside the sample is
declared and left out of the total, with no estimated price. Tested
offline. From 0.21.0, the family trip cost between two
cities (`custo_da_viagem_familia`, 31st tool, roadmap item 26, issue
#20) — litres and cost from each city's median and cheapest surveyed
price in the same ANP week, distance and consumption supplied or from
a declared default scenario (no route is computed), destination −
origin difference only when both sides are in the sample, a card of up
to 600 characters, and tolls, travel time and en-route prices out of
the math. Tested offline. From 0.20.0, a hosted read-only demo mode
(`MCP_DEMO=1` over HTTP, roadmap item 25, issue #21) — a public
endpoint with no key and no account, serving only the 21 ANP database
queries, with per-origin and global rate limits, a monthly usage cap
and a concurrency cap, a demo notice in the session and access logging
off; the nine local tools neither appear nor answer and no local file
is read or written. No demo is hosted: the decision recorded in
[docs/demonstracao-hospedada.md](docs/demonstracao-hospedada.md) (in
Portuguese) is not to host without an approved hard monthly cost cap
and a chosen provider and domain. Tested offline. From 0.19.0, a local
fuel diary for your own car
(`registrar_abastecimento`, `listar_abastecimentos`,
`remover_abastecimento` and `diario_do_meu_carro`, 27th to 30th tools,
roadmap item 24, issue #19) — real consumption from valid full-tank
pairs with odometer readings only, cost per kilometre, monthly spend
and ethanol × gasoline parity using your own measured yield, crossed
with the city's ANP medians in a monthly card of up to 600 characters,
with no account, sync or data leaving the machine. Tested offline.
From 0.18.0, the family weekly summary
(`resumo_semanal_da_familia`, 26th tool, roadmap item 23, issue #13)
— local price watches and the city basket in one recurring card,
retailer-paired change against the previous week, the biggest fall
and rise among paired retailers and the estimated monthly difference
between the median and the cheapest surveyed price, with formula and
limits, no recommendation and no data leaving the machine; checking
is explicit and local, with no automatic alert and no real-time
collection. Fifth ready-made prompt, "Acompanhe o preço da minha
família toda semana" (track my family's price every week). Tested
offline. From 0.17.0, the interactive visual weekly city panel (MCP
App, roadmap item 22, issue #12) for `cartao_semanal_cidade` and
`onde_caiu_o_preco`, with the paired median change in the card and in
the textual answer — in clients that support the MCP Apps extension,
product and city/state selectors, median, cheapest surveyed price,
paired change, sample, collection week and ANP source inside the
conversation, with no parallel calculation and the textual answer
complete without panel support; tested offline, not yet in a real MCP
Apps client. From 0.16.0, where the price fell this week
(`onde_caiu_o_preco`, 25th tool). From 0.15.0, the weekly
shareable city card (`cartao_semanal_cidade`, 24th tool). From 0.14.0, city price alignment (`alinhamento_de_precos_cidade`, 22nd
tool) and the cross-state price border (`fronteira_de_preco`, 23rd
tool). Weekly pipeline, thirty-two tools over stdio (published in 0.22.0),
the optional
protected HTTP mode from roadmap item 3, with OAuth 2.1 and an external provider at no
charge (0.13.0) — local stdio stays free and complete, and whoever
authenticates over HTTP uses the same tools — and the pre-2023
semester files in the historical ingestion — including history with
monthly aggregates, combined tools, the government-versus-pump
comparison, dedicated comparisons and rankings, Markdown/CSV export, the
neighborhood/street address filter (`trecho_endereco`), the monthly
household basket (`cesta_mensal`), the local price watch (`criar_vigia`,
`listar_vigias`, `apagar_vigia`, `conferir_vigias`) and the detour check
(`vale_a_pena_desviar`, 0.12.0) —, a Docker image on GHCR and a `fonte`
(source) block in every answer.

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
- **Also proven:** end-to-end use in a clean install on 2026-12-24 — wheel
  built with the IBGE municipality list inside, installed into a clean
  environment, database generated by `preco-na-bomba-atualizar` against the
  real source and the six tools answering over stdio.
- **Protected HTTP (0.10.0):** optional `streamable-http`
  transport via `MCP_TRANSPORT=http` or `--transporte http`, with per-user
  tokens, a shared token and/or a secret path, a `/health` route and
  declared limits, covered by offline tests (`tests/test_http.py`). It has
  not yet been tested in a full conversation inside a real HTTP client;
  stdio remains the default.
- **Clients tested on 2026-12-26** (details under "Install and clients"
  below): Codex recognized the published configuration and Cursor started
  the server and listed the 20 tools; a real price query was checked over
  the MCP protocol with the same command from the configuration. A full
  model conversation, in any client, has not been verified yet, and VS Code
  remains untested.

## Honest limits

- **Not a census of stations.** ANP's survey is a **sample** across roughly
  459 localities (386 municipalities in the most recent week measured). A
  city outside the sample has no data, and the answer says so instead of
  estimating. "Cheapest stations" means "among those surveyed that week",
  and the answer states how many.
- **Not real time.** Each price is from the **collection date** of its
  reference week. Every answer carries the week and collection dates in a
  `fonte` (source) block.
- **Detour supplied, never computed.** In `vale_a_pena_desviar`, the
  detour distance comes from whoever asks; without it, the answer returns
  each station's break-even distance instead of a closed verdict. The math
  is fuel only — time, traffic and wear stay out, declared as such.
- **No official "near me".** The source has address and postal code, not
  coordinates. The neighborhood/street filter (`trecho_endereco`) is textual,
  over the collected address: it approximates by neighborhood or street name
  without promising distance.
- **Simple, unweighted averages.** Means and medians are computed over the
  collected prices, with no volume weighting, and the method is declared.
- **Watch without notifications.** The local price watch only checks when
  asked (or when updating the database with the option on); it does not
  monitor in the background or send alerts on its own. Watch limits live
  in a JSON file on this machine (`dados/vigias.json`, settable via
  `PRECO_NA_BOMBA_VIGIAS`), outside the price database; deleting the file
  deletes every watch, and no watch data leaves the machine. A crossing
  is reported once, on the transition; a watch with no sample in the
  current week is declared as such, never treated as a crossing.
- **Alignment and border.**
  `alinhamento_de_precos_cidade` measures how many stations in a city
  charge exactly the most common price, with a weekly series and a
  same-state comparison — a descriptive pattern only; equal prices alone
  do not show the cause. `fronteira_de_preco` compares a city with
  bordering municipalities in another state (pairs derived from IBGE's
  simplified municipal mesh, stored in `fronteiras.json` with source and
  method): median difference, persistence over the weekly series and
  per-tank savings with the detour always supplied, never computed.
- **Diary on this machine only.** Fuel-diary records live in a local
  JSON file (`dados/diario-abastecimentos.json`, settable via
  `PRECO_NA_BOMBA_DIARIO`), outside the price database; no account, no
  sync, no data leaving the machine. Consumption comes only from valid
  full-tank pairs with odometer readings — without a pair, parity uses
  the labelled 70% reference rule. Over HTTP with a shared credential,
  whoever shares the credential also shares the operator's default
  diary file.
- **No station or brand recommendations.** It sorts by collected price and
  shows the data; fuel quality and service are not measured by the source.
- **Visual panel depends on the client.** The MCP App panel
  only appears in clients that support the extension; elsewhere the
  textual answer is complete. The panel has not yet been tested in a real
  MCP Apps client — only its registration, document and rendering over a
  synthetic database.

## Where this project is listed

- **Project page:** https://gersonfreire.github.io/ — showcase of the four open-data MCP servers
- **Official MCP server registry:** `io.github.gersonfreire/preco-na-bomba-mcp` (current published version)
- **Glama:** grade A in the directory's evaluation — https://glama.ai/mcp/servers/gersonfreire/preco-na-bomba-mcp
- **LightNow:** https://lightnow.ai/servers/io.github.gersonfreire/preco-na-bomba-mcp

Downloads and clones include automation from directories and installers;
they are not a user count.


## Sibling projects

This project is one of four MCP servers by the same maintainer, linked by
the **IBGE municipality code** and, where it exists, the retailer or
supplier **CNPJ** (tax ID). All four cite each other; no server calls
another — the assistant does the cross-referencing, with the connectors
installed side by side.

| Project | Answers |
|---|---|
| **Preço na Bomba** (`preco-na-bomba-mcp`, this one) | What it costs on the market, by station, city and week (ANP) |
| **[Portal da Transparência](https://github.com/gersonfreire/mcp-portal-transparencia)** | What the federal government paid, to whom, and with what sanctions (CGU) |
| **[Escola da Minha Cidade](https://github.com/gersonfreire/escola-da-minha-cidade-mcp)** | How the city's schools and IDEB are doing (INEP) |
| **[SICONFI — minha cidade fiscal](https://github.com/gersonfreire/siconfi-mcp)** | How much the city hall and the state collected and spent (National Treasury) |

With the connectors installed side by side, questions none of them answers
alone become answerable:

- "Does this station sell to the government? Is it sanctioned?" (Preço na
  Bomba + Portal, by CNPJ)
- "Is the price the agency paid for diesel above the pump price in that
  city?" (Preço na Bomba + Portal)
- "Does the city with the cheapest cooking gas also have good schools?"
  (Preço na Bomba + Escola da Minha Cidade, by IBGE code)
- "Per-inhabitant spending rose — and the LPG cylinder, over the same
  period?" (SICONFI + Preço na Bomba, cost-of-living context, no implied
  causality)
- "How much did the federal government transfer to education in my city —
  and how is the municipal network's IDEB?" (Portal + Escola da Minha
  Cidade)

Every answer naming a station or retailer carries a `cruzamento_sugerido`
(suggested cross-check) block with the CNPJ and the suggested queries on
the sibling project. In the new projects, answers mentioning a
municipality are planned to carry the same block with the IBGE code and
suggested queries in the sibling projects.

## Install and clients

First generate the price database (downloads ANP's weekly files and
publishes the SQLite file; repeat in later weeks to update):

```bash
uvx --from preco-na-bomba-mcp preco-na-bomba-atualizar --destino /path/to/precos.db
```

In the configurations below, replace `/path/to/precos.db` with the path of
the generated database and make sure `uvx` is on the PATH the client sees.
On first run `uvx` downloads the package from PyPI; afterwards it uses the
local cache.

### Compatibility

Clients actually tested by the project:

| Client | Transport | Version and test date | What was proven | Known limitations |
|---|---|---|---|---|
| Codex | stdio | codex-cli 0.164.0-alpha.9, 2026-12-26 | Recognized the `config.toml` configuration below (`codex mcp list`/`get`, server enabled) | No authenticated model session: a full conversation was not verified (see below) |
| Cursor | stdio | Cursor CLI 2026.12.23-045d656, 2026-12-26 | Started the server from the configuration below and listed the 20 tools (`cursor-agent mcp list-tools`), even without login | Full model conversation not verified |

The real query was checked on 2026-12-26 over the MCP protocol, with the
same command, arguments and variable as the configurations below and a
database generated from the real source: the server (version 0.9.0, via
`uvx`) listed the 20 tools and 3 prompts and answered `preco_atual` for
gasoline in Vitória/ES — median R$ 6.47 in the reference week of
2026-12-14, sample of 12 prices, with the `fonte` (source) block. That
proves the server and the configuration; it does not prove the conversation
inside a client, which depends on each client's authenticated session.

VS Code has a ready configuration below, following its official
documentation, but has **not been tested** yet — the headless CLI does not
start MCP servers without a Copilot session — so it is not in the table. If
you use a client outside the table, report the result in the issues: that
is how a client enters it, with a real version and date.

**Codex (stdio, tested).** In `~/.codex/config.toml`:

```toml
[mcp_servers.preco-na-bomba]
command = "uvx"
args = ["preco-na-bomba-mcp"]
env = { PRECO_NA_BOMBA_BASE = "/path/to/precos.db" }
```

**Cursor (stdio, tested).** In `~/.cursor/mcp.json` (all projects) or
`.cursor/mcp.json` (one project):

```json
{
  "mcpServers": {
    "preco-na-bomba": {
      "command": "uvx",
      "args": ["preco-na-bomba-mcp"],
      "env": { "PRECO_NA_BOMBA_BASE": "/path/to/precos.db" }
    }
  }
}
```

**VS Code (stdio, not tested).** Current VS Code reads the portable
`mcpServers` format from `~/.copilot/mcp-config.json` (all workspaces) or
`.mcp.json` at the project root (shareable with the team):

```json
{
  "mcpServers": {
    "preco-na-bomba": {
      "type": "stdio",
      "command": "uvx",
      "args": ["preco-na-bomba-mcp"],
      "env": { "PRECO_NA_BOMBA_BASE": "/path/to/precos.db" }
    }
  }
}
```

## Development

Requires Python 3.10 or newer.

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest
.venv/bin/preco-na-bomba-atualizar   # downloads from ANP, builds dados/precos.db
.venv/bin/preco-na-bomba-mcp         # MCP server over stdio
```

Tools: thirty-two (published in 0.22.0) — the six MVP tools, history
and combined tools
(`historico_preco`, `variacao_semana`, `dossie_posto`, `raio_x_cidade`,
`preco_governo_vs_bomba`, published in 0.2.0), the comparison tools
(`comparar_cidades`, `ranking_ufs_capitais`, `dispersao_local`,
`bandeira_vs_branca`, published in 0.3.0) and the monthly household basket
(`cesta_mensal`, published in 0.8.0), the detour check
(`vale_a_pena_desviar`, published in 0.12.0), the local price watch
(`criar_vigia`, `listar_vigias`, `apagar_vigia`, `conferir_vigias`,
published in 0.9.0) and city price alignment and the cross-state price
border (`alinhamento_de_precos_cidade`, `fronteira_de_preco`, published
in 0.14.0), the weekly shareable city card
(`cartao_semanal_cidade`, published in 0.15.0) and where the price fell
this week (`onde_caiu_o_preco`, published in 0.16.0) and the family
weekly summary (`resumo_semanal_da_familia`, published in 0.18.0) and
the local fuel diary (`registrar_abastecimento`,
`listar_abastecimentos`, `remover_abastecimento`,
`diario_do_meu_carro`, published in 0.19.0) and the family trip cost
(`custo_da_viagem_familia`, published in 0.21.0) and the household fuel
basket by litres plus canister (`cesta_combustiveis_da_casa`,
published in 0.22.0) — plus five
ready-made prompts. The weekly
card is a short text (up to 600 characters, a
tested limit) ready to paste into WhatsApp or social media: product,
city/state, collection week, median, cheapest surveyed price and retailer
with CNPJ, sample size, ANP source and the project link in the footer.
A small sample is declared inside the card itself, and a city outside the
sample gets no card — only the usual explanation, with no invented price.
It is the week's picture among surveyed stations, with no station or fuel
recommendation. The answer also carries `variacao_pareada`: the median
paired by CNPJ against the previous stored week (only retailers present
in both weeks), included in the textual card; with no previous week or no
retailer in common, the unavailability is declared with its reason, with
no estimate.

**Interactive visual panel (MCP App):** in clients that
support the MCP Apps extension (`io.modelcontextprotocol/ui`),
`cartao_semanal_cidade` and `onde_caiu_o_preco` declare
`_meta.ui.resourceUri` pointing to the
`ui://preco-na-bomba/cartao-semanal.html` resource
(`text/html;profile=mcp-app`, a single self-contained document with no
external resources). The panel shows, inside the conversation, product
and city/state selectors, the median, the cheapest surveyed price with
retailer and CNPJ, the paired change with word and sign (fall/rise,
never colour alone), sample size, collection week and dates and the ANP
source, a small-sample warning, an honest empty state for a city outside
the sample (no estimated price) and a button that copies the textual
card exactly as returned — product, city, week, sample, source and
links. The selectors call the server's own tools through the client
(`tools/call`) and the panel reads the same fields as the textual answer
(`structuredContent`), with no parallel calculation. Accessibility:
labelled fields, keyboard navigation, visible focus, contrast in light
and dark themes and screen-reader announcements. Without panel support
nothing changes: the textual answer stays complete. Honest limit: the
panel was tested offline (tool and resource registration, the document
and rendering over a synthetic database with a fall, a rise, a small
sample and a city outside the sample), but it has **not yet been tested
in a real MCP Apps client**; no client is declared tested for the panel.
See the [Portuguese README](README.md) for the full table.
`postos_mais_baratos` and `preco_atual` (the latter with a city) accept
`trecho_endereco` — a neighborhood, street or address fragment such as
`"Jardim Camburi"` or `"Av. Paulista"` — matched accent- and
case-insensitively against the collected address (street, number, complement
and neighborhood). The answer states how many surveyed stations the city has
and how many matched; with no match, it returns the sample's most frequent
neighborhoods and streets as suggestions. Example: "Cheapest gasoline
stations in Jardim Camburi, Vitória?" `cesta_mensal` adds vehicle and LPG
canister costs with explicit, editable assumptions — kilometres per month,
consumption for gasoline and ethanol (and for CNG or diesel when supplied)
and canisters per month. Defaults are declared in the answer: 1,000 km per
month, 12 km/l on gasoline, 8.4 km/l on ethanol (70% of the gasoline
consumption used, as a reference) and 1 canister per month; CNG and diesel
only enter with supplied consumption. Scenarios use same-week prices with
each product's sample, showing both the city-median cost and the cheapest
surveyed station or retailer cost — the total uses the median, or the
cheapest with `base_preco="mais_barato_pesquisado"`. The canister is shown
separately and in the total. It can compare another city in the same week
(`cidade_comparacao`) and show basket change against the previous week and
the same month a year earlier, when the database holds them. A product with
no sample leaves the scenario with a warning, with no price estimated from
another city or week, and the answer does not point to a fuel or station:
it presents the scenarios and ethanol-versus-gasoline parity with the 70%
rule caveats. Example: "How much does my household spend per month on fuel
and the canister in Vitória, driving 800 km?" For a direct monthly
amount, `cesta_combustiveis_da_casa` adds declared litres of gasoline or
ethanol (labelled default: 80 litres) and LPG canisters (default: 1) at
the city medians from the same ANP week, with week, collection and
sample per product, change against the previous week and previous month
when comparable history exists, and a shareable card of up to 600
characters. A product or city outside the sample is declared and that
part stays out of the total, with no estimated price; small samples are
flagged and there is no station or fuel recommendation. `vale_a_pena_desviar` takes
the cheapest surveyed stations in the city — the same candidates as
`postos_mais_baratos`, with optional `trecho_endereco` — and, from the
intended amount (litres, or m³ for CNG), the car's consumption (km/l, or
km/m³ for CNG) and, when supplied, the extra round-trip detour in
kilometres, returns per station the gross saving, the fuel cost of the
detour, the **net saving**, the **break-even distance** (how many extra
kilometres that station can absorb before the saving hits zero) and a
worth-it / not-worth-it / break-even verdict within a declared margin
(R$ 0.50 by default, editable). The reference price is declared and chosen
by whoever asks: city median (default), a usual station by CNPJ, or a
supplied price; a CNPJ reference with no price that week fails openly,
never silently falling back to the median. With no detour supplied there
is no closed verdict: each station's break-even distance is the limit to
compare against your own route. The distance is **always supplied by
whoever asks** — the source has no coordinates and the server never
computes or estimates a route — and the same supplied detour is applied
to each candidate as a scenario. The math is fuel only: time, traffic and
wear are out, declared in the answer. LPG is out, with an explained
refusal: the canister is usually delivered at home. Example: "Is a 6 km
detour worth it to buy 40 litres of gasoline in Vitória, at 12 km/l?"
The local price watch
(`criar_vigia` / `conferir_vigias`) stores a limit per product and city or
state — for example, gasoline below R$ 6.20 in Vitória — and reports the
crossing once, when asked. Example: "Let me know when gasoline in Vitória
falls below R$ 6.20." The family weekly summary
(`resumo_semanal_da_familia`) combines, in one
recurring card of up to 600 characters, the local watches checked in
the basket week (declared transition; "no sample" is never a crossing
nor silence), the city monthly basket with supplied or declared
default consumption, the change against the previous week **paired by
retailer** (only retailers present in both weeks, by CNPJ; each
product's paired median times the monthly quantity), the biggest
fall and rise among paired retailers in the city for the tracked
products (basket and watches), with sample and collection week, and
the estimated monthly difference between paying the median and paying
the cheapest surveyed price, with formula and limits (no detour or
time deducted, the cheapest price may not hold, small samples are
flagged). With no watch registered, the summary still answers with
the basket and explains how to create the first watch; a city outside
the sample gets no card and no estimated price. The
`cartao_compartilhavel` carries the week, the sample per product, the
ANP source and the showcase and project links, within the tested
limit. Checking is explicit and local, when the person asks every
week: **no automatic alert, no account, no sync and no data leaving
the machine, and the weekly collection is not real time**. No station
or fuel recommendation. Example: "How did my family's price look this
week in Vitória?" The local fuel diary
records fill-ups — date, fuel, litres (m³ for CNG), amount paid,
optional odometer and full-tank flag — in a JSON file on this machine,
and `diario_do_meu_carro` computes real consumption only from valid
full-tank pairs with odometer readings of the same fuel (denominator
declared; mixed or implausible pairs are discarded and declared), cost
per kilometre, monthly spend with an explicit period and ethanol ×
gasoline parity from your own measured yield, falling back to the
labelled 70% reference rule when there are not enough pairs. With a
city it crosses with the week's ANP medians (sample and source
declared) and builds a shareable monthly card of up to 600 characters
with the formula for the estimated difference per 1,000 km; a city
outside the sample is declared as such, with no estimated price and
the diary still answered. No account, sync, GPS, automatic receipt
reading or data leaving the machine; deleting the diary file deletes
every record, and the card carries the month's recorded spend — check
the text before sharing. No station or fuel indication: the scenarios
sit side by side. Example: "How much does my car really consume, and
what did I spend this month in Vitória?" In comparison
rankings, a slice with fewer prices than the declared minimum sample (5 by
default) stays out of the ranking, flagged and without a position. Every
tool also accepts `formato="markdown"` (a report with title, parameters,
source, partiality warning and section tables, ready to paste into a
document) or `formato="csv"` (raw numbers, comma separator, decimal point,
source and warning in `#` header lines and a `secao` column on combined
answers); partial exports are flagged in the `parcial` field and inside the
content itself. Run
`preco-na-bomba-atualizar --historico-meses 24` once to load the official
monthly files, and
`preco-na-bomba-atualizar --historico-semestre-desde 2004-S1` to extend
the series with the pre-2023 semester files (back to 2004): recent weeks
stay as station-level detail, older months as monthly aggregates with
their origin declared (`arquivo_mensal` or `arquivo_semestral`).
Honest limit: semester ingestion is covered by offline tests; checking
it against a real ANP semester file is still pending, and an unexpected
schema aborts the whole load, as with the monthly files.

## Running with Docker

Each release publishes an image to the GitHub Container Registry
(`ghcr.io/gersonfreire/preco-na-bomba-mcp`, amd64 and arm64), so no Python
install is needed. The image default is stdio: the container runs with
`-i` and no published port; protected HTTP is opt-in (section below).

The image **does not embed the price database** — the derived base is not
redistributed while its license is unconfirmed. Generate the database into
a volume once, then mount the same volume when starting the server:

```bash
# 1. Generate (and, in later weeks, update) the database in the volume
docker run --rm -v preco-na-bomba-dados:/dados \
  ghcr.io/gersonfreire/preco-na-bomba-mcp:latest \
  preco-na-bomba-atualizar --destino /dados/precos.db

# 2. MCP server over stdio, reading the database from the volume
docker run --rm -i -v preco-na-bomba-dados:/dados \
  ghcr.io/gersonfreire/preco-na-bomba-mcp:latest
```

The image already sets `PRECO_NA_BOMBA_BASE=/dados/precos.db` and
`PRECO_NA_BOMBA_VIGIAS=/dados/vigias.json` and
`PRECO_NA_BOMBA_DIARIO=/dados/diario-abastecimentos.json`, so price
watches and the fuel diary also live in the volume. To load a
longer series on the first run, add `--historico-meses 24` to the update
command. If you bind-mount a host folder instead of the named volume, make
sure the container user (uid 10001) can write to it. To build locally:
`docker build -t preco-na-bomba-mcp .`

## Protected HTTP mode (optional)

Stdio remains the default for local clients. To expose the connector to
other people — for example a custom connector speaking `streamable-http` —
run the same server over HTTP:

```bash
MCP_TRANSPORT=http preco-na-bomba-mcp
# equivalent: preco-na-bomba-mcp --transporte http
```

By default it listens only on `127.0.0.1:8000`, with the MCP endpoint at
`/mcp` and an open `GET /health` route (status, version and whether the
database is in place — never a path or a credential). All tools
answer exactly as over stdio, on the operator's local database.

**Protection.** Outside the local machine (`MCP_HOST` other than
`127.0.0.1`), the server **refuses to start** without one of these
protections, unless explicitly waived
(`MCP_PERMITIR_SEM_AUTENTICACAO=1`, for operators who already protect it
another way, such as authentication in a proxy or a private network):

- `MCP_TOKENS_POR_USUARIO`: one token per person, as
  `name=token,other=token`, required as `Authorization: Bearer <token>`.
  Each name identifies the caller inside the process: the price-watch
  and fuel-diary files are separate per person
  (`dados/vigias-<name>.json` and
  `dados/diario-abastecimentos-<name>.json`, next to the defaults) and
  revoking someone means removing their entry and
  restarting, without changing anyone else's token. At most 100 named
  tokens.
- `MCP_TOKEN`: one shared token, also as `Authorization: Bearer <token>`,
  for clients that allow custom headers. No identity: whoever shares the
  token also shares the operator's default price-watch and fuel-diary
  files.
- `MCP_SEGREDO_URL`: secret path; the endpoint becomes `/mcp/<secret>`,
  for clients that cannot send their own authentication header. Treat
  the full URL as a password. Also no per-person identity: price watches
  and the fuel diary live in the default files.
- **OAuth 2.1 with an external provider** (`MCP_OAUTH_ISSUER`): if you
  already run an identity provider (Keycloak, Auth0, Google, Microsoft
  Entra, etc.), the server validates each caller's JWT access token
  against the provider's public keys (JWKS), checking issuer, audience
  and expiry, and serves the protected-resource metadata (RFC 9728) so
  clients can discover the provider on their own. The token `sub`
  separates price watches and the fuel diary per person. Validation
  only: no built-in accounts, no login screen and no charging — local stdio stays free and
  complete, and over HTTP anyone authenticated uses the same
  tools. Minimal setup:

  ```bash
  MCP_TRANSPORT=http MCP_HOST=0.0.0.0 \
    MCP_OAUTH_ISSUER=https://provider.example.com \
    MCP_OAUTH_RESOURCE=https://mcp.example.com/mcp \
    preco-na-bomba-mcp
  ```

  `MCP_OAUTH_RESOURCE` is the public endpoint URL and doubles as the
  expected token audience (or set `MCP_OAUTH_AUDIENCE` to this service's
  identifier at the provider). Optional: `MCP_OAUTH_SCOPES` (required
  scopes), `MCP_OAUTH_JWKS_URL` and `MCP_OAUTH_ALGORITHMS` (default
  `RS256,ES256`; asymmetric algorithms only). Opaque tokens are not
  accepted, and validation has not been tested against a real provider
  or an OAuth-capable MCP client yet — details and limits in
  [docs/seguranca-http.md](docs/seguranca-http.md) (in Portuguese).

Token and secret path can be combined; then both are required. OAuth can
coexist with the static tokens (any valid credential gets in), but not
with the secret path. Each value
must be at least 16 characters, but for public use generate at least 32
random bytes —
`python -c "import secrets; print(secrets.token_urlsafe(32))"` — shorter
values warn at startup. With a secret path, the process access log is
turned off so the secret does not land in logs.

**Declared limits:** at most 1,000 HTTP sessions, 30 minutes of session
idle time, MCP request bodies up to 4 MiB and 100 named tokens. There is
no rate limit or per-person quota in protected HTTP mode, and no
built-in accounts: whoever exposes the server publicly terminates HTTPS
in a trusted proxy, applies rate limiting and alerts there, and sets
`MCP_ALLOWED_HOSTS` to the public domain (Host/Origin validation
against DNS rebinding). Details and the incident-response plan are in
[docs/seguranca-http.md](docs/seguranca-http.md) (in Portuguese).

**Hosted demo (0.20.0; prepared, not live).** `MCP_DEMO=1` over HTTP enables
demo mode: a public read-only endpoint with no key and no account,
serving only the 21 ANP database queries — local price watches, the
family summary and the fuel diary neither appear nor answer, and no
personal data is stored — with per-origin (30/min) and global
(300/min) rate limits, a monthly usage cap (100,000 requests; then 503
until the month turns) and a concurrency cap (8), all configurable
with no "unlimited" value. It does not combine with tokens, secret
paths or OAuth, and local stdio stays free and complete. **No demo is
hosted today**: the recorded decision is not to host without an
approved hard monthly cost cap and a chosen provider; the code is
ready for when that happens. Decision, limits and shutdown criteria in
[docs/demonstracao-hospedada.md](docs/demonstracao-hospedada.md) (in
Portuguese).

With Docker, HTTP is opt-in on the same image (the image default remains
stdio): publish the port, listen on `0.0.0.0` inside the container and set
the protection:

```bash
docker run -d -p 8000:8000 -v preco-na-bomba-dados:/dados \
  -e MCP_TRANSPORT=http -e MCP_HOST=0.0.0.0 \
  -e MCP_TOKENS_POR_USUARIO="ana=<long-random-token>" \
  ghcr.io/gersonfreire/preco-na-bomba-mcp:latest
curl http://127.0.0.1:8000/health
```

Environment variables for HTTP mode: `MCP_TRANSPORT` (`stdio` default, or
`http`), `MCP_HOST` (default `127.0.0.1`), `PORT` or `MCP_PORT` (default
8000), `MCP_HTTP_PATH` (default `/mcp`), `MCP_TOKENS_POR_USUARIO`,
`MCP_TOKEN`, `MCP_SEGREDO_URL`, `MCP_ALLOWED_HOSTS`,
`MCP_PERMITIR_SEM_AUTENTICACAO` and the demo-mode set `MCP_DEMO`,
`MCP_DEMO_LIMITE_POR_MINUTO`, `MCP_DEMO_LIMITE_GLOBAL_POR_MINUTO`,
`MCP_DEMO_TETO_REQUISICOES_MES`, `MCP_DEMO_MAX_SIMULTANEAS` and
`MCP_DEMO_CONFIAR_PROXY`.

## License

[MIT](LICENSE). Price data comes from ANP's public survey and is cited as the
source in every answer; this repository does not redistribute the raw base.
