#!/usr/bin/env bash
# Sobe (ou derruba) o servidor de teste do Caderno com um banco DESCARTÁVEL.
# Uso: servidor.sh subir | semear | derrubar
# Portas: banco 55493, API 8097, tela 5197 (diferentes das de outros agentes).
set -euo pipefail
# Raiz do repositório: quatro pastas acima deste script.
RAIZ="$(cd "$(dirname "$0")/../../../.." && pwd)"
# Onde ficam os logs e os números dos processos (PID) que este script iniciou.
export ESTADO="${ESTADO:-/tmp/caderno090}"
BANCO=caderno090-testdb
export SESSION_SECRET=teste-090 ALLOWED_EMAIL=teste@example.com
export DATABASE_URL="postgresql://postgres:teste@127.0.0.1:55493/postgres"
export GCAL_SYNC_ENABLED=false UPLOADS_DIR="$ESTADO/uploads"
export PATH="$HOME/.local/bin:$PATH"

case "${1:-}" in
  subir)
    mkdir -p "$ESTADO"
    # --rm: o contêiner e os dados somem quando ele parar.
    docker run -d --rm --name "$BANCO" -e POSTGRES_PASSWORD=teste -p 127.0.0.1:55493:5432 pgvector/pgvector:pg15 >/dev/null
    until docker exec "$BANCO" pg_isready -U postgres -q; do sleep 1; done
    cd "$RAIZ"
    nohup .venv/bin/python -m uvicorn webapp.backend.main:app --host 127.0.0.1 --port 8097 >"$ESTADO/api.log" 2>&1 &
    echo $! >"$ESTADO/api.pid"
    cd "$RAIZ/webapp/frontend"
    nohup node "$RAIZ/docs/planos/090-entrega/fixture/tela.mjs" >"$ESTADO/tela.log" 2>&1 &
    echo $! >"$ESTADO/tela.pid"
    for i in $(seq 90); do curl -s -o /dev/null http://127.0.0.1:5197/ && curl -s -o /dev/null http://127.0.0.1:8097/ && break; [ "$i" = 90 ] && { echo "Não subiu; veja os logs em $ESTADO"; exit 1; }; sleep 1; done
    echo "Tela: http://127.0.0.1:5197/kurisu"
    ;;
  semear) "$RAIZ/.venv/bin/python" "$RAIZ/docs/planos/090-entrega/fixture/semear.py" http://127.0.0.1:8097 ;;
  derrubar)
    # Para só os processos que este script iniciou.
    for p in api tela; do [ -f "$ESTADO/$p.pid" ] && kill "$(cat "$ESTADO/$p.pid")" 2>/dev/null || true; done
    docker stop "$BANCO" >/dev/null 2>&1 || true
    ;;
  *) echo "uso: $0 subir|semear|derrubar"; exit 2 ;;
esac
