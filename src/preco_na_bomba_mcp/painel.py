"""Painel visual interativo (MCP App) do cartão semanal e de onde caiu o preço.

Padrão da extensão MCP Apps (``io.modelcontextprotocol/ui``, especificação
2026-01-26): as ferramentas ``cartao_semanal_cidade`` e
``onde_caiu_o_preco`` declaram ``_meta.ui.resourceUri`` apontando para o
recurso ``ui://`` deste módulo, servido como
``text/html;profile=mcp-app``. Cliente que suporta a extensão mostra o
painel na conversa; cliente sem suporte ignora o metadado e a resposta
textual continua completa — o painel lê exatamente os mesmos campos da
resposta da ferramenta (``structuredContent``), sem cálculo paralelo.

O HTML é um documento único e autossuficiente: nenhum recurso externo,
nenhuma chamada de rede própria. A conversa com o cliente é JSON-RPC 2.0
sobre ``postMessage`` (``ui/initialize``,
``ui/notifications/initialized``, ``ui/notifications/tool-input``,
``ui/notifications/tool-result``) e os seletores chamam as próprias
ferramentas do servidor via ``tools/call`` pelo cliente. Copiar usa o
campo ``cartao_compartilhavel`` como veio, com produto, cidade, semana,
amostra, fonte e links.

Honestidade da fonte também no visual: mediana, menor preço pesquisado,
variação pareada, tamanho da amostra, semana de coleta e fonte ANP ficam
visíveis; amostra pequena e cidade fora da amostra têm estado próprio,
sem preço estimado; nenhuma linguagem recomenda posto ou combustível, e
queda/alta nunca é transmitida só por cor (sempre com palavra e sinal).
"""

from __future__ import annotations

URI_PAINEL = "ui://preco-na-bomba/cartao-semanal.html"
MIME_PAINEL = "text/html;profile=mcp-app"

# Metadado da ferramenta: o cliente lê o recurso e o mostra junto do
# resultado. Sem suporte à extensão, o metadado é ignorado.
META_FERRAMENTA_PAINEL = {"ui": {"resourceUri": URI_PAINEL}}

# Metadado do recurso: sem domínios externos (o documento é autossuficiente
# e não busca nada fora), com borda preferida do cliente.
META_RECURSO_PAINEL = {
    "ui": {
        "csp": {"connectDomains": [], "resourceDomains": []},
        "prefersBorder": True,
    }
}

_HTML = r"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Preço na Bomba — cartão semanal da cidade</title>
<style>
  :root {
    color-scheme: light dark;
    --fundo: #ffffff; --texto: #14202b; --suave: #42566b;
    --cartao: #f2f6fa; --borda: #b9c9d8; --destaque: #0b4f8a;
    --queda: #0c5c2e; --alta: #8a2b0b; --alerta-fundo: #fdf3d7;
    --alerta-texto: #5c4300; --foco: #0b4f8a;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --fundo: #10181f; --texto: #eef4f9; --suave: #b8c9d8;
      --cartao: #1a2631; --borda: #3d5468; --destaque: #7db9e8;
      --queda: #7fd6a4; --alta: #f2a583; --alerta-fundo: #3a2f10;
      --alerta-texto: #ffe9a8; --foco: #7db9e8;
    }
  }
  html[data-tema="dark"] {
    --fundo: #10181f; --texto: #eef4f9; --suave: #b8c9d8;
    --cartao: #1a2631; --borda: #3d5468; --destaque: #7db9e8;
    --queda: #7fd6a4; --alta: #f2a583; --alerta-fundo: #3a2f10;
    --alerta-texto: #ffe9a8; --foco: #7db9e8;
  }
  html[data-tema="light"] {
    --fundo: #ffffff; --texto: #14202b; --suave: #42566b;
    --cartao: #f2f6fa; --borda: #b9c9d8; --destaque: #0b4f8a;
    --queda: #0c5c2e; --alta: #8a2b0b; --alerta-fundo: #fdf3d7;
    --alerta-texto: #5c4300; --foco: #0b4f8a;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 16px; background: var(--fundo); color: var(--texto);
    font: 15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif;
  }
  h1 { font-size: 19px; margin: 0 0 2px; }
  h2 { font-size: 16px; margin: 18px 0 6px; }
  .sub { color: var(--suave); margin: 0 0 14px; }
  form {
    display: flex; flex-wrap: wrap; gap: 10px; align-items: end;
    padding: 12px; border: 1px solid var(--borda); border-radius: 12px;
    background: var(--cartao);
  }
  label { display: flex; flex-direction: column; gap: 4px; font-weight: 600; }
  select, input, button {
    font: inherit; color: var(--texto); background: var(--fundo);
    border: 1px solid var(--borda); border-radius: 8px; padding: 8px 10px;
  }
  input#cidade { min-width: 170px; }
  input#uf { width: 72px; text-transform: uppercase; }
  button { cursor: pointer; font-weight: 700; }
  button.primario { background: var(--destaque); color: var(--fundo); border-color: var(--destaque); }
  button[disabled] { opacity: .55; cursor: wait; }
  :focus-visible { outline: 3px solid var(--foco); outline-offset: 2px; }
  .grade {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 10px; margin-top: 14px;
  }
  .metrica {
    border: 1px solid var(--borda); border-radius: 12px;
    background: var(--cartao); padding: 12px;
  }
  .metrica .rotulo { color: var(--suave); font-size: 13px; font-weight: 700;
    text-transform: uppercase; letter-spacing: .04em; }
  .metrica .valor { font-size: 24px; font-weight: 800; margin: 2px 0; }
  .metrica .detalhe { color: var(--suave); font-size: 13px; }
  .queda { color: var(--queda); }
  .alta { color: var(--alta); }
  .alerta {
    margin-top: 12px; padding: 10px 12px; border-radius: 10px;
    background: var(--alerta-fundo); color: var(--alerta-texto);
    border: 1px solid var(--borda); font-weight: 600;
  }
  .vazio {
    margin-top: 14px; padding: 14px; border: 1px dashed var(--borda);
    border-radius: 12px; background: var(--cartao);
  }
  ul.cidades { list-style: none; margin: 0; padding: 0; }
  ul.cidades li {
    display: flex; justify-content: space-between; gap: 12px;
    padding: 8px 10px; border-bottom: 1px solid var(--borda);
  }
  .acoes { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 14px; }
  pre {
    white-space: pre-wrap; word-break: break-word; background: var(--cartao);
    border: 1px solid var(--borda); border-radius: 12px; padding: 12px;
  }
  footer { margin-top: 16px; color: var(--suave); font-size: 13px; }
  footer a { color: var(--destaque); }
  .sr-only {
    position: absolute; width: 1px; height: 1px; overflow: hidden;
    clip: rect(0 0 0 0); white-space: nowrap;
  }
</style>
</head>
<body>
<main>
  <h1>Preço na Bomba — cartão semanal</h1>
  <p class="sub">Mediana, menor preço pesquisado e variação pareada da
  cidade, na amostra semanal da ANP. Coleta semanal, não é tempo real.</p>

  <form id="seletores" aria-label="Escolher produto e cidade">
    <label for="produto">Produto
      <select id="produto" name="produto">
        <option value="gasolina_c">Gasolina comum</option>
        <option value="gasolina_aditivada">Gasolina aditivada</option>
        <option value="etanol">Etanol hidratado</option>
        <option value="diesel_s10">Diesel S10</option>
        <option value="diesel_s500">Diesel S500</option>
        <option value="gnv">GNV</option>
        <option value="glp_p13">Botijão GLP P13</option>
      </select>
    </label>
    <label for="cidade">Cidade
      <input id="cidade" name="cidade" type="text" autocomplete="off"
             placeholder="Ex.: Vitória">
    </label>
    <label for="uf">UF
      <input id="uf" name="uf" type="text" maxlength="2" autocomplete="off"
             placeholder="ES">
    </label>
    <button type="submit" class="primario" id="ver-cartao">Ver cartão da cidade</button>
    <button type="button" id="ver-onde-caiu">Onde caiu no estado</button>
  </form>

  <p id="status" class="sr-only" role="status" aria-live="polite"></p>
  <section id="resultado" aria-label="Resultado da consulta">
    <div class="vazio"><strong>Aguardando a consulta…</strong>
    <p>Escolha produto e cidade acima, ou peça o cartão na conversa.</p></div>
  </section>

  <div class="acoes">
    <button type="button" id="copiar" disabled>Copiar cartão textual</button>
  </div>

  <footer>
    <p>Fonte: ANP — Levantamento de Preços de Combustíveis (amostra semanal,
    cerca de 459 localidades; não é censo de postos). Retrato entre os
    pesquisados, sem recomendação de posto nem de combustível.</p>
    <p><a href="https://gersonfreire.github.io/" target="_blank" rel="noopener">Vitrine do projeto</a>
    · <a href="https://github.com/gersonfreire/preco-na-bomba-mcp" target="_blank" rel="noopener">Código e documentação</a></p>
  </footer>
</main>
<script>
"use strict";
var cartaoTexto = "";
var proximoId = 1;
var pendentes = {};
var inicializado = false;

function escapar(texto) {
  return String(texto == null ? "" : texto)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}
function moeda(valor) {
  if (typeof valor !== "number" || !isFinite(valor)) return "—";
  return valor.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
}
function dataBr(iso) {
  if (!iso) return "—";
  var partes = String(iso).slice(0, 10).split("-");
  if (partes.length !== 3) return String(iso);
  return partes[2] + "/" + partes[1] + "/" + partes[0];
}
function pct(valor) {
  if (typeof valor !== "number" || !isFinite(valor)) return "—";
  var sinal = valor > 0 ? "+" : "";
  return sinal + valor.toFixed(1).replace(".", ",") + "%";
}
function palavraVariacao(diferencaPct) {
  if (typeof diferencaPct !== "number" || !isFinite(diferencaPct)) return "";
  if (diferencaPct < 0) return "queda de " + pct(diferencaPct);
  if (diferencaPct > 0) return "alta de " + pct(diferencaPct);
  return "sem variação (0,0%)";
}
function classeVariacao(diferencaPct) {
  if (diferencaPct < 0) return "queda";
  if (diferencaPct > 0) return "alta";
  return "";
}
function cnpjBr(cnpj) {
  var d = String(cnpj || "").replace(/\D/g, "");
  if (d.length !== 14) return String(cnpj || "");
  return d.slice(0,2) + "." + d.slice(2,5) + "." + d.slice(5,8) + "/" +
         d.slice(8,12) + "-" + d.slice(12);
}

function enviar(mensagem) { window.parent.postMessage(mensagem, "*"); }
function requisitar(metodo, params) {
  return new Promise(function (resolver, rejeitar) {
    var id = proximoId++;
    pendentes[id] = { resolver: resolver, rejeitar: rejeitar };
    enviar({ jsonrpc: "2.0", id: id, method: metodo, params: params || {} });
  });
}
function notificar(metodo, params) {
  enviar({ jsonrpc: "2.0", method: metodo, params: params || {} });
}
function avisarTamanho() {
  if (!inicializado) return;
  notificar("ui/notifications/size-changed", {
    width: document.documentElement.scrollWidth,
    height: document.documentElement.scrollHeight
  });
}
function status(texto) {
  document.getElementById("status").textContent = texto;
}

function extrairDados(resultado) {
  if (!resultado) return null;
  if (resultado.structuredContent) {
    var estruturado = resultado.structuredContent;
    /* O servidor envolve o retorno em { result: { ... } }. */
    if (estruturado.result && typeof estruturado.result === "object") {
      return estruturado.result;
    }
    return estruturado;
  }
  var conteudo = resultado.content || [];
  for (var i = 0; i < conteudo.length; i++) {
    if (conteudo[i] && conteudo[i].type === "text") {
      try { return JSON.parse(conteudo[i].text); } catch (e) { /* segue */ }
    }
  }
  return resultado;
}

function definirCartao(dados) {
  cartaoTexto = (dados && dados.cartao_compartilhavel) || "";
  document.getElementById("copiar").disabled = !cartaoTexto;
}

function renderizarErro(dados) {
  definirCartao(null);
  var html = '<div class="vazio" role="note"><strong>Sem dado nesta amostra.</strong><p>' +
    escapar(dados.erro) + "</p>";
  var cidades = dados.cidades_da_uf_na_amostra || [];
  if (cidades.length) {
    html += "<p>Cidades da mesma UF com dado nesta semana: " +
      escapar(cidades.join(", ")) + ".</p>";
  }
  html += "<p>Nenhum preço é estimado para cidade fora da amostra.</p></div>";
  document.getElementById("resultado").innerHTML = html;
  status("Sem dado nesta amostra. " + dados.erro);
}

function renderizarCartao(dados) {
  definirCartao(dados);
  var recorte = dados.recorte || {};
  var produto = dados.produto || {};
  var posto = dados.posto_mais_barato || {};
  var variacao = dados.variacao_pareada || {};
  var fonte = dados.fonte || {};
  var unidade = produto.unidade ? " (" + escapar(produto.unidade) + ")" : "";
  var html = "<h2>" + escapar(produto.rotulo || "Preço") + " em " +
    escapar(recorte.municipio || "") + "/" + escapar(recorte.uf || "") + "</h2>";
  html += '<p class="sub">Semana de referência de ' +
    escapar(dataBr(dados.semana_referencia)) +
    (fonte.datas_coleta && fonte.datas_coleta.length
      ? " · coleta em " + escapar(fonte.datas_coleta.map(dataBr).join(", "))
      : "") + " · fonte ANP</p>";
  html += '<div class="grade">';
  html += '<div class="metrica"><div class="rotulo">Mediana</div>' +
    '<div class="valor">' + escapar(moeda(dados.mediana)) + "</div>" +
    '<div class="detalhe">' + unidade + "</div></div>";
  html += '<div class="metrica"><div class="rotulo">Menor preço pesquisado</div>' +
    '<div class="valor">' + escapar(moeda(dados.minimo)) + "</div>" +
    '<div class="detalhe">' + escapar(posto.revenda || "") +
    (posto.cnpj ? " · CNPJ " + escapar(cnpjBr(posto.cnpj)) : "") + "</div></div>";
  if (variacao.disponivel) {
    html += '<div class="metrica"><div class="rotulo">Variação pareada</div>' +
      '<div class="valor ' + classeVariacao(variacao.diferenca_pct) + '">' +
      escapar(palavraVariacao(variacao.diferenca_pct)) + "</div>" +
      '<div class="detalhe">mediana de ' +
      escapar(moeda(variacao.mediana_anterior_pareada)) + " para " +
      escapar(moeda(variacao.mediana_atual_pareada)) + ", contra a semana de " +
      escapar(dataBr(variacao.semana_comparada)) + " · " +
      escapar(variacao.amostra_pareada) +
      " revenda(s) nas duas semanas</div></div>";
  } else {
    html += '<div class="metrica"><div class="rotulo">Variação pareada</div>' +
      '<div class="valor">—</div><div class="detalhe">' +
      escapar(variacao.motivo || "Sem semana anterior comparável na base.") +
      "</div></div>";
  }
  html += '<div class="metrica"><div class="rotulo">Amostra</div>' +
    '<div class="valor">' + escapar(dados.amostra_postos) + "</div>" +
    '<div class="detalhe">revenda(s) pesquisada(s) pela ANP nesta semana</div></div>';
  html += "</div>";
  if (dados.amostra_pequena) {
    html += '<p class="alerta" role="note">⚠ Amostra pequena: indicativo, ' +
      "não retrato da cidade inteira.</p>";
  }
  if (variacao.disponivel && variacao.amostra_pequena_pareada) {
    html += '<p class="alerta" role="note">⚠ Variação pareada com amostra ' +
      "pequena (" + escapar(variacao.amostra_pareada) +
      " revenda(s) nas duas semanas): trate como indicativo.</p>";
  }
  (dados.alertas || []).forEach(function (alerta) {
    html += '<p class="alerta" role="note">⚠ ' + escapar(alerta) + "</p>";
  });
  document.getElementById("resultado").innerHTML = html;
  status("Cartão de " + (recorte.municipio || "") + " atualizado.");
}

function listaCidades(titulo, itens) {
  if (!itens || !itens.length) return "";
  var html = "<h2>" + escapar(titulo) + '</h2><ul class="cidades">';
  itens.slice(0, 5).forEach(function (item) {
    html += "<li><span>" + escapar(item.municipio) + "/" + escapar(item.uf) +
      " · média " + escapar(moeda(item.media_anterior)) + " → " +
      escapar(moeda(item.media_atual)) + " · " +
      escapar(item.amostra_pareada) + ' revenda(s)</span>' +
      '<strong class="' + classeVariacao(item.diferenca_pct) + '">' +
      escapar(palavraVariacao(item.diferenca_pct)) + "</strong></li>";
  });
  return html + "</ul>";
}

function renderizarOndeCaiu(dados) {
  definirCartao(dados);
  var produto = dados.produto || {};
  var recorte = dados.recorte || {};
  var onde = recorte.uf ? " em " + recorte.uf : " no Brasil";
  var html = "<h2>Onde caiu o preço: " + escapar(produto.rotulo || "") +
    escapar(onde) + "</h2>";
  html += '<p class="sub">Semana de ' + escapar(dataBr(dados.semana_referencia)) +
    " contra " + escapar(dataBr(dados.semana_comparada)) + " · " +
    escapar(dados.postos_comparados) +
    " revenda(s) presente(s) nas duas semanas, em " +
    escapar(dados.cidades_comparadas) + " cidade(s) comparada(s)" +
    (dados.cidades_excluidas_amostra_pequena
      ? " · " + escapar(dados.cidades_excluidas_amostra_pequena) +
        " cidade(s) fora do ranking por amostra pareada pequena"
      : "") + " · fonte ANP</p>";
  html += listaCidades("Maiores quedas por cidade", dados.cidades_maiores_quedas);
  html += listaCidades("Maiores altas por cidade", dados.cidades_maiores_altas);
  if (!(dados.cidades_maiores_quedas || []).length &&
      !(dados.cidades_maiores_altas || []).length) {
    html += '<div class="vazio"><strong>Nenhuma cidade alcançou a amostra ' +
      "pareada mínima.</strong><p>O ranking de cidades vem vazio; nada é " +
      "estimado.</p></div>";
  }
  (dados.alertas || []).forEach(function (alerta) {
    html += '<p class="alerta" role="note">⚠ ' + escapar(alerta) + "</p>";
  });
  document.getElementById("resultado").innerHTML = html;
  status("Onde caiu o preço atualizado.");
}

function renderizar(dados) {
  if (!dados) return;
  if (dados.erro) { renderizarErro(dados); }
  else if (dados.conteudo && dados.formato) {
    definirCartao(null);
    document.getElementById("resultado").innerHTML =
      "<pre>" + escapar(dados.conteudo) + "</pre>";
    status("Exportação recebida.");
  }
  else if (dados.cidades_maiores_quedas || dados.cidades_maiores_altas) {
    renderizarOndeCaiu(dados);
  } else { renderizarCartao(dados); }
  avisarTamanho();
}

function preencherSeletores(argumentos) {
  if (!argumentos) return;
  var produto = document.getElementById("produto");
  var apelidos = { gasolina: "gasolina_c", diesel: "diesel_s500", glp: "glp_p13" };
  var valor = apelidos[argumentos.produto] || argumentos.produto;
  if (valor) {
    for (var i = 0; i < produto.options.length; i++) {
      if (produto.options[i].value === valor) produto.value = valor;
    }
  }
  if (argumentos.cidade) document.getElementById("cidade").value = argumentos.cidade;
  if (argumentos.uf) document.getElementById("uf").value = argumentos.uf;
}

function chamarFerramenta(nome, argumentos) {
  var botoes = [document.getElementById("ver-cartao"),
                document.getElementById("ver-onde-caiu")];
  botoes.forEach(function (b) { b.disabled = true; });
  status("Consultando a amostra semanal da ANP…");
  return requisitar("tools/call", { name: nome, arguments: argumentos })
    .then(function (resultado) { renderizar(extrairDados(resultado)); })
    .catch(function (erro) {
      renderizarErro({ erro: "A consulta pelo painel falhou (" +
        ((erro && erro.message) || erro) +
        "). A resposta textual da ferramenta continua valendo." });
    })
    .then(function () { botoes.forEach(function (b) { b.disabled = false; }); });
}

document.getElementById("seletores").addEventListener("submit", function (evento) {
  evento.preventDefault();
  var cidade = document.getElementById("cidade").value.trim();
  var uf = document.getElementById("uf").value.trim().toUpperCase();
  if (!cidade) {
    renderizarErro({ erro: "Informe a cidade para ver o cartão semanal." });
    document.getElementById("cidade").focus();
    return;
  }
  var argumentos = { produto: document.getElementById("produto").value, cidade: cidade };
  if (uf) argumentos.uf = uf;
  chamarFerramenta("cartao_semanal_cidade", argumentos);
});
document.getElementById("ver-onde-caiu").addEventListener("click", function () {
  var uf = document.getElementById("uf").value.trim().toUpperCase();
  var argumentos = { produto: document.getElementById("produto").value };
  if (uf) argumentos.uf = uf;
  chamarFerramenta("onde_caiu_o_preco", argumentos);
});
document.getElementById("copiar").addEventListener("click", function () {
  if (!cartaoTexto) return;
  function feito() { status("Cartão textual copiado, com fonte, semana e amostra."); }
  function manual() {
    var area = document.createElement("textarea");
    area.value = cartaoTexto;
    area.setAttribute("readonly", "");
    area.style.position = "absolute"; area.style.left = "-9999px";
    document.body.appendChild(area);
    area.select();
    try { document.execCommand("copy"); feito(); }
    catch (e) { status("Não deu para copiar automaticamente; o cartão textual está na resposta da ferramenta."); }
    document.body.removeChild(area);
  }
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(cartaoTexto).then(feito, manual);
  } else { manual(); }
});

window.addEventListener("message", function (evento) {
  var mensagem = evento.data;
  if (!mensagem || mensagem.jsonrpc !== "2.0") return;
  if (mensagem.id != null && pendentes[mensagem.id]) {
    var pendente = pendentes[mensagem.id];
    delete pendentes[mensagem.id];
    if (mensagem.error) pendente.rejeitar(mensagem.error);
    else pendente.resolver(mensagem.result);
    return;
  }
  if (mensagem.method === "ui/notifications/tool-input") {
    preencherSeletores(mensagem.params && mensagem.params.arguments);
  } else if (mensagem.method === "ui/notifications/tool-result") {
    var params = mensagem.params || {};
    renderizar(extrairDados(params.result || params));
  } else if (mensagem.method === "ui/notifications/host-context-changed") {
    aplicarTema(mensagem.params && mensagem.params.hostContext);
  }
});

function aplicarTema(contexto) {
  if (contexto && (contexto.theme === "dark" || contexto.theme === "light")) {
    document.documentElement.setAttribute("data-tema", contexto.theme);
  }
}

requisitar("ui/initialize", {
  protocolVersion: "2026-01-26",
  appInfo: { name: "preco-na-bomba-cartao-semanal", version: "__VERSAO__" },
  appCapabilities: {}
}).then(function (resultado) {
  aplicarTema(resultado && resultado.hostContext);
  inicializado = true;
  notificar("ui/notifications/initialized", {});
  avisarTamanho();
}).catch(function () {
  /* Sem cliente MCP Apps, o documento aberto sozinho só mostra os
     seletores; a resposta textual da ferramenta é o caminho completo. */
  status("Painel sem cliente compatível: use a resposta textual da ferramenta.");
});
</script>
</body>
</html>
"""


def html_painel(versao: str) -> str:
    """Documento do painel com a versão do servidor no ``ui/initialize``."""
    return _HTML.replace("__VERSAO__", versao)
