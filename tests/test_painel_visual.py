"""Painel visual interativo (MCP App) do cartão semanal, issue #12.

Base sintética de duas semanas, sem internet: Vila Velha cai, Vitória
sobe, Serra tem amostra pequena e Cariacica está fora da amostra. O
painel lê exatamente os campos da resposta textual (mediana, mínimo,
variação pareada, amostra, semana, fonte, cartão copiável) — os testes
cobrem queda, alta, amostra pequena e fora da amostra nesse contrato, o
registro MCP Apps (``_meta.ui.resourceUri`` + recurso ``ui://``) e a
renderização do documento quando há Node disponível.
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from preco_na_bomba_mcp import consultas, painel, server
from preco_na_bomba_mcp.ingestao import COLUNAS_ESPERADAS, executar_ingestao


def cnpj_sintetico(base12: str) -> str:
    digitos = base12
    for tamanho in (12, 13):
        pesos = list(range(tamanho - 7, 1, -1)) + list(range(9, 1, -1))
        resto = sum(int(d) * p for d, p in zip(digitos, pesos)) % 11
        digitos += str(0 if resto < 2 else 11 - resto)
    return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"


CNPJS = [cnpj_sintetico(f"{400000000000 + i * 11111111111:012d}"[:12]) for i in range(20)]


def linha(indice: int, preco: str, municipio: str, coleta: str, **mudancas: str) -> str:
    campos = {
        "Regiao - Sigla": "SE",
        "Estado - Sigla": "ES",
        "Municipio": municipio,
        "Revenda": f"POSTO {indice} LTDA",
        "CNPJ da Revenda": CNPJS[indice],
        "Nome da Rua": "AVENIDA EXEMPLO",
        "Numero Rua": str(100 + indice),
        "Complemento": "",
        "Bairro": "CENTRO",
        "Cep": "29000-000",
        "Produto": "GASOLINA",
        "Data da Coleta": coleta,
        "Valor de Venda": preco,
        "Valor de Compra": "",
        "Unidade de Medida": "R$ / litro",
        "Bandeira": "BRANCA",
    }
    campos.update(mudancas)
    return ";".join(campos[coluna] for coluna in COLUNAS_ESPERADAS)


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = tmp_path_factory.mktemp("base-painel")
    linhas: list[str] = []
    # Vila Velha (0-5) cai: 6,60 -> 6,30. Vitória (6-11) sobe: 6,40 -> 6,50.
    # Serra (12-13): amostra pequena nas duas semanas, 6,50 -> 6,00.
    for i in range(6):
        linhas.append(linha(i, "6,60", "VILA VELHA", "08/12/2026"))
        linhas.append(linha(i, "6,30", "VILA VELHA", "15/12/2026"))
    for i in range(6, 12):
        linhas.append(linha(i, "6,40", "VITORIA", "08/12/2026"))
        linhas.append(linha(i, "6,50", "VITORIA", "15/12/2026"))
    for i in range(12, 14):
        linhas.append(linha(i, "6,50", "SERRA", "08/12/2026"))
        linhas.append(linha(i, "6,00", "SERRA", "15/12/2026"))
    # Posto só na semana atual em Vitória: fora da variação pareada.
    linhas.append(linha(14, "5,00", "VITORIA", "15/12/2026"))
    arquivo = pasta / "ultimas-4-semanas.csv"
    texto = "\r\n".join([";".join(COLUNAS_ESPERADAS), *linhas]) + "\r\n"
    arquivo.write_bytes(b"\xef\xbb\xbf" + texto.encode("utf-8"))
    destino = pasta / "dados" / "precos.db"
    executar_ingestao(destino=destino, arquivos_locais=[arquivo])
    return destino


def test_queda_variacao_pareada_no_cartao_e_na_resposta(base: Path) -> None:
    resposta = consultas.cartao_semanal_cidade(
        "gasolina", "Vila Velha", uf="ES", caminho_base=base
    )
    assert "erro" not in resposta
    assert resposta["mediana"] == 6.30
    assert resposta["minimo"] == 6.30
    variacao = resposta["variacao_pareada"]
    assert variacao["disponivel"] is True
    assert variacao["direcao"] == "queda"
    assert variacao["semana_comparada"] == "2026-12-07"
    assert variacao["intervalo_dias"] == 7
    assert variacao["amostra_pareada"] == 6
    assert variacao["amostra_pequena_pareada"] is False
    assert variacao["mediana_anterior_pareada"] == 6.60
    assert variacao["mediana_atual_pareada"] == 6.30
    assert variacao["diferenca_pct"] == pytest.approx(-4.55, abs=0.01)
    cartao = resposta["cartao_compartilhavel"]
    assert len(cartao) <= consultas.LIMITE_CARACTERES_CARTAO
    assert "Variação pareada: -4,5% contra a semana de 07/12/2026" in cartao
    assert "6 revenda(s) nas duas semanas" in cartao
    assert "Fonte: ANP" in cartao
    assert resposta["fonte"]["semana_referencia"] == "2026-12-14"
    assert resposta["fonte"]["amostra"] == 6


def test_alta_variacao_pareada_ignora_posto_sem_par(base: Path) -> None:
    resposta = consultas.cartao_semanal_cidade(
        "gasolina", "Vitória", uf="ES", caminho_base=base
    )
    variacao = resposta["variacao_pareada"]
    assert variacao["direcao"] == "alta"
    assert variacao["amostra_pareada"] == 6
    # O posto a R$ 5,00 só na semana atual não entra na mediana pareada,
    # embora seja o menor preço pesquisado da semana.
    assert variacao["mediana_atual_pareada"] == 6.50
    assert resposta["minimo"] == 5.00
    assert "Variação pareada: +1,6%" in resposta["cartao_compartilhavel"]


def test_amostra_pequena_declarada_no_cartao_e_na_variacao(base: Path) -> None:
    resposta = consultas.cartao_semanal_cidade(
        "gasolina", "Serra", uf="ES", caminho_base=base
    )
    assert resposta["amostra_postos"] == 2
    assert resposta["amostra_pequena"] is True
    assert resposta["variacao_pareada"]["amostra_pareada"] == 2
    assert resposta["variacao_pareada"]["amostra_pequena_pareada"] is True
    assert "Amostra pequena" in resposta["cartao_compartilhavel"]
    assert resposta["alertas"]


def test_cidade_fora_da_amostra_sem_preco_inventado(base: Path) -> None:
    resposta = consultas.cartao_semanal_cidade(
        "gasolina", "Cariacica", uf="ES", caminho_base=base
    )
    assert "erro" in resposta
    assert "não está na amostra" in resposta["erro"]
    assert "cartao_compartilhavel" not in resposta
    assert "mediana" not in resposta
    assert "variacao_pareada" not in resposta
    assert "fonte" in resposta


def test_sem_semana_anterior_variacao_indisponivel_declarada(base: Path) -> None:
    resposta = consultas.cartao_semanal_cidade(
        "gasolina", "Vila Velha", uf="ES", semana="2026-12-07",
        caminho_base=base,
    )
    variacao = resposta["variacao_pareada"]
    assert variacao["disponivel"] is False
    assert "semana anterior" in variacao["motivo"]
    assert (
        "Variação pareada: sem semana anterior comparável na base."
        in resposta["cartao_compartilhavel"]
    )


def test_registro_mcp_apps_nas_duas_ferramentas_e_no_recurso() -> None:
    ferramentas = {f.name: f for f in asyncio.run(server.mcp.list_tools())}
    for nome in ("cartao_semanal_cidade", "onde_caiu_o_preco"):
        assert ferramentas[nome].meta == {
            "ui": {"resourceUri": "ui://preco-na-bomba/cartao-semanal.html"}
        }
    # Só as duas ferramentas do painel declaram interface.
    com_painel = {nome for nome, f in ferramentas.items() if f.meta}
    assert com_painel == {"cartao_semanal_cidade", "onde_caiu_o_preco"}

    recursos = asyncio.run(server.mcp.list_resources())
    assert len(recursos) == 1
    recurso = recursos[0]
    assert str(recurso.uri) == painel.URI_PAINEL
    assert recurso.mime_type == "text/html;profile=mcp-app"
    assert recurso.meta == painel.META_RECURSO_PAINEL

    conteudos = asyncio.run(server.mcp.read_resource(painel.URI_PAINEL))
    assert len(conteudos) == 1
    assert conteudos[0].mime_type == "text/html;profile=mcp-app"
    assert conteudos[0].content.startswith("<!DOCTYPE html>")


def test_documento_do_painel_protocolo_seletores_e_acessibilidade() -> None:
    html = painel.html_painel("0.0.0-teste")
    # Protocolo MCP Apps: handshake, entrada, resultado e chamadas.
    for trecho in (
        '"ui/initialize"',
        '"ui/notifications/initialized"',
        '"ui/notifications/tool-input"',
        '"ui/notifications/tool-result"',
        '"tools/call"',
        '"cartao_semanal_cidade"',
        '"onde_caiu_o_preco"',
        "structuredContent",
        "cartao_compartilhavel",
        "variacao_pareada",
        "amostra_pequena",
        "cidades_da_uf_na_amostra",
    ):
        assert trecho in html
    # Seletores rotulados e operáveis por teclado, copiar e estado vazio.
    for trecho in (
        '<label for="produto">',
        '<label for="cidade">',
        '<label for="uf">',
        'id="copiar"',
        "Copiar cartão textual",
        "Sem dado nesta amostra",
        "Nenhum preço é estimado",
        'aria-live="polite"',
        ":focus-visible",
        "prefers-color-scheme: dark",
        # Queda/alta com palavra e sinal, nunca só por cor.
        '"queda de "',
        '"alta de "',
        "Fonte: ANP",
        "não é tempo real",
        "sem recomendação de posto nem de combustível",
    ):
        assert trecho in html
    # Documento autossuficiente: nenhum script/estilo/fonte externos.
    assert "<script src" not in html
    assert "<link" not in html
    assert "@import" not in html
    assert "url(" not in html
    texto = html.lower()
    for proibido in (
        "recomendamos", "recomendo", "vá ao", "abasteça", "melhor posto",
        "vale a pena", "imperdível", "aproveite",
    ):
        assert proibido not in texto


def test_fallback_textual_completo_e_exportacao_com_variacao(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRECO_NA_BOMBA_BASE", str(base))
    # Sem cliente MCP Apps, a ferramenta devolve tudo em texto/JSON.
    resposta = server.cartao_semanal_cidade("gasolina", "Vila Velha", uf="ES")
    for campo in (
        "mediana", "minimo", "variacao_pareada", "amostra_postos",
        "semana_referencia", "cartao_compartilhavel", "fonte",
    ):
        assert campo in resposta
    markdown = server.cartao_semanal_cidade(
        "gasolina", "Vila Velha", uf="ES", formato="markdown"
    )
    assert "Variação pareada" in markdown["conteudo"]
    assert "queda" in markdown["conteudo"]
    onde = server.onde_caiu_o_preco("gasolina", uf="ES")
    assert onde["cidades_maiores_quedas"][0]["municipio"] == "Vila Velha"
    assert onde["cidades_maiores_altas"][0]["municipio"] == "Vitória"
    assert onde["cartao_compartilhavel"]


@pytest.mark.skipif(shutil.which("node") is None, reason="sem Node no ambiente")
def test_renderizacao_do_painel_com_node(base: Path, tmp_path: Path) -> None:
    """Executa o script do painel com DOM mínimo: queda, alta, pequena, fora."""
    html = painel.html_painel("0.0.0-teste")
    script = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
    queda = consultas.cartao_semanal_cidade(
        "gasolina", "Vila Velha", uf="ES", caminho_base=base
    )
    alta = consultas.cartao_semanal_cidade(
        "gasolina", "Vitória", uf="ES", caminho_base=base
    )
    pequena = consultas.cartao_semanal_cidade(
        "gasolina", "Serra", uf="ES", caminho_base=base
    )
    fora = consultas.cartao_semanal_cidade(
        "gasolina", "Cariacica", uf="ES", caminho_base=base
    )
    onde = consultas.onde_caiu_o_preco("gasolina", uf="ES", caminho_base=base)
    dados = {
        "queda": queda, "alta": alta, "pequena": pequena,
        "fora": fora, "onde": onde,
    }
    driver = r"""
var elementos = {};
function elemento(id) {
  if (!elementos[id]) {
    elementos[id] = {
      id: id, innerHTML: "", textContent: "", value: "", disabled: false,
      style: {}, options: [{value:"gasolina_c"},{value:"etanol"}],
      addEventListener: function () {}, focus: function () {},
      select: function () {}, setAttribute: function () {}
    };
  }
  return elementos[id];
}
var document = {
  getElementById: elemento,
  createElement: function () { return elemento("criado" + Math.random()); },
  documentElement: { scrollWidth: 600, scrollHeight: 800,
                     setAttribute: function () {} },
  body: { appendChild: function () {}, removeChild: function () {} },
  execCommand: function () { return true; }
};
var mensagens = [];
var window = {
  parent: { postMessage: function (m) { mensagens.push(m); } },
  addEventListener: function () {}
};
var navigator = {};
"""
    driver += script
    driver += r"""
var DADOS = __DADOS__;
var saida = {};
["queda", "alta", "pequena", "fora", "onde"].forEach(function (chave) {
  renderizar(DADOS[chave]);
  saida[chave] = {
    html: elemento("resultado").innerHTML,
    copiarHabilitado: !elemento("copiar").disabled,
    cartao: cartaoTexto
  };
});
renderizar(extrairDados({ structuredContent: { result: DADOS.queda } }));
saida.estruturado = elemento("resultado").innerHTML;
saida.handshake = mensagens.length && mensagens[0].method;
console.log(JSON.stringify(saida));
"""
    driver = driver.replace("__DADOS__", json.dumps(dados, ensure_ascii=False))
    arquivo = tmp_path / "painel.js"
    arquivo.write_text(driver, encoding="utf-8")
    resultado = subprocess.run(
        ["node", str(arquivo)], capture_output=True, text=True, timeout=30
    )
    assert resultado.returncode == 0, resultado.stderr
    saida = json.loads(resultado.stdout)

    assert saida["handshake"] == "ui/initialize"
    # structuredContent vem envolvido em {result: {...}} pelo servidor.
    assert "queda de -4,5%" in saida["estruturado"]
    # Queda: mesmos números da resposta textual, com palavra e sinal.
    assert "Vila Velha/ES" in saida["queda"]["html"]
    assert "Mediana" in saida["queda"]["html"]
    assert "queda de -4,5%" in saida["queda"]["html"]
    assert "6 revenda(s) nas duas semanas" in saida["queda"]["html"]
    assert "fonte ANP" in saida["queda"]["html"]
    assert saida["queda"]["copiarHabilitado"] is True
    # Copiar usa o cartão textual exatamente como veio.
    assert saida["queda"]["cartao"] == queda["cartao_compartilhavel"]
    # Alta com palavra e sinal positivo.
    assert "alta de +1,6%" in saida["alta"]["html"]
    # Amostra pequena sinalizada no visual.
    assert "Amostra pequena" in saida["pequena"]["html"]
    assert "amostra pequena (2 revenda(s)" in saida["pequena"]["html"]
    # Fora da amostra: estado vazio honesto, sem preço e sem copiar.
    assert "Sem dado nesta amostra" in saida["fora"]["html"]
    assert "Nenhum preço é estimado" in saida["fora"]["html"]
    assert "R$" not in saida["fora"]["html"]
    assert saida["fora"]["copiarHabilitado"] is False
    assert saida["fora"]["cartao"] == ""
    # Onde caiu: listas de quedas e altas com amostra e fonte.
    assert "Maiores quedas por cidade" in saida["onde"]["html"]
    assert "Vila Velha/ES" in saida["onde"]["html"]
    assert "queda de -4,5%" in saida["onde"]["html"]
    assert "alta de +1,6%" in saida["onde"]["html"]
    assert saida["onde"]["cartao"] == onde["cartao_compartilhavel"]
