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

# Servidor stdio: rode com -i, sem -p. A imagem não embute a base de
# preços; gere a base num volume com preco-na-bomba-atualizar (veja o
# README) e monte o mesmo volume ao subir o servidor.
ENV PRECO_NA_BOMBA_BASE=/dados/precos.db
CMD ["preco-na-bomba-mcp"]
