FROM python:3.12-slim

LABEL org.opencontainers.image.title="preco-na-bomba-mcp" \
      org.opencontainers.image.description="Servidor MCP para o levantamento semanal de preços de combustíveis e GLP da ANP" \
      org.opencontainers.image.source="https://github.com/gersonfreire/preco-na-bomba-mcp" \
      org.opencontainers.image.licenses="MIT"

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir . \
 && useradd --create-home --uid 10001 appuser \
 && mkdir /dados \
 && chown appuser:appuser /dados
USER appuser

# Padrão stdio: rode com -i, sem -p. A imagem não embute a base de
# preços; gere a base num volume com preco-na-bomba-atualizar (veja o
# README) e monte o mesmo volume ao subir o servidor. Vigias e diário
# de abastecimento também ficam no volume (/dados/vigias.json e
# /dados/diario-abastecimentos.json e, no HTTP com token por usuário,
# os arquivos -<nome>.json correspondentes).
# HTTP protegido é opt-in na mesma imagem: -p 8000:8000
# -e MCP_TRANSPORT=http -e MCP_HOST=0.0.0.0 e a proteção
# (MCP_TOKENS_POR_USUARIO, MCP_TOKEN e/ou MCP_SEGREDO_URL); sem proteção
# o servidor se recusa a iniciar fora da máquina local. Veja o README.
ENV PRECO_NA_BOMBA_BASE=/dados/precos.db \
    PRECO_NA_BOMBA_VIGIAS=/dados/vigias.json \
    PRECO_NA_BOMBA_DIARIO=/dados/diario-abastecimentos.json
EXPOSE 8000
CMD ["preco-na-bomba-mcp"]
