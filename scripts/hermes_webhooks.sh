#!/usr/bin/env bash
# Cria/recria as rotas de webhook COM AGENTE do Hermes (spec 082, Fase 6).
#
# As 3 rotas `notify-*` (envio direto, sem agente) são do `scheduler/` e NÃO são mexidas aqui.
# Idempotente: remove a rota pelo nome (se existir) e cria de novo. O segredo de cada rota vem de
# uma variável de ambiente (ex.: HOOK_SECRET_INFRA_ALERTA) para nunca ficar no git.
#
# Uso (no host da VPS):  HOOK_SECRET_INFRA_ALERTA=... bash scripts/hermes_webhooks.sh
set -euo pipefail

CONTAINER="${HERMES_CONTAINER:-makima-hermes}"

# Recria uma rota pelo nome. Uso: recriar_rota <nome> [opções do `hermes webhook subscribe`...]
recriar_rota() {
  local nome="$1"; shift
  # `webhook list` imprime uma linha "◆ <nome>" por rota: se o nome aparece, remove antes.
  if docker exec "$CONTAINER" hermes webhook list 2>/dev/null | grep -qE "◆ ${nome}\$"; then
    echo ">> removendo a rota antiga '$nome'"
    docker exec "$CONTAINER" hermes webhook remove "$nome"
  fi
  echo ">> criando a rota '$nome'"
  docker exec "$CONTAINER" hermes webhook subscribe "$nome" "$@"
}

# As rotas entram aqui conforme a Fase 6: infra-alerta, banco, leitura, github.
echo ">> nenhuma rota com agente definida ainda (Fase 6 da spec 082)"
