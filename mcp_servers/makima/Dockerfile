FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# ─── Usuário sem privilégios (não-root) ──────────────────────────────────────
# Por segurança, o programa NÃO roda como "root" (administrador total). Se alguém
# explorasse uma falha, só teria as permissões de um usuário comum dentro do container.
# O uid 10000 é o mesmo dono dos arquivos do volume hermes_data (necessário para o
# backup ler o volume). PYTHONDONTWRITEBYTECODE evita gravar .pyc na pasta do código.
ENV PYTHONDONTWRITEBYTECODE=1
RUN groupadd --gid 10000 appuser \
    && useradd --uid 10000 --gid 10000 --create-home --shell /usr/sbin/nologin appuser
USER appuser

EXPOSE 8090

# --proxy-headers/--forwarded-allow-ips: o domínio público da Kaguya passa pelo Traefik
# do Dokploy — sem isso, o redirect 307 de /mcp/kaguya -> /mcp/kaguya/ (streamable_http_path)
# saía com Location: http://... em vez de https://..., e alguns clientes MCP recusam o
# downgrade de esquema no redirect.
CMD ["uvicorn", "mcp_servers.makima.app:app", "--host", "0.0.0.0", "--port", "8090", "--proxy-headers", "--forwarded-allow-ips", "*"]
