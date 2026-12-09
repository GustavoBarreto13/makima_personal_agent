#!/usr/bin/env bash
# Sincroniza scripts e cria/recria os crons "pensantes" do Hermes (spec 082).
#
# Por que existe: os jobs do `hermes cron` e os scripts que eles usam vivem no VOLUME
# (hermes_data), não no git. Se o volume for perdido ou recriado, este arquivo é a
# receita para refazer tudo. É idempotente: pode rodar quantas vezes quiser.
#
# Uso (no host da VPS, na raiz do repositório):
#   bash scripts/hermes_crons.sh            # copia os scripts e (re)cria os jobs
#   bash scripts/hermes_crons.sh --so-scripts   # só copia os scripts (sem mexer nos jobs)
set -euo pipefail

# Nome do container do Hermes (muda só se o compose for recriado com outro nome).
CONTAINER="${HERMES_CONTAINER:-makima-hermes}"
# Pasta do repositório, para achar hermes/scripts mesmo rodando de outro diretório.
RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Copia hermes/scripts/* para /opt/data/scripts (a pasta que o `--script` do cron enxerga)
# e devolve a posse ao usuário `hermes`, senão o cron não consegue ler.
sincronizar_scripts() {
  echo ">> copiando scripts para o volume do Hermes"
  docker exec "$CONTAINER" mkdir -p /opt/data/scripts
  docker cp "$RAIZ/hermes/scripts/." "$CONTAINER:/opt/data/scripts/"
  docker exec "$CONTAINER" chown -R hermes:hermes /opt/data/scripts
}

# Descobre o id de um job pelo nome (o `hermes cron remove` só aceita id).
# TODO: confirmar o formato da saída de `hermes cron list --all` com o primeiro job real (Fase 3 da spec 082);
# hoje não há nenhum job para observar. Enquanto isso, devolve vazio e o job é só criado.
id_do_job() {
  local nome="$1"
  docker exec "$CONTAINER" hermes cron list --all 2>/dev/null \
    | grep -F -B1 -- "$nome" | grep -oE '[0-9a-f]{8,}' | head -n1 || true
}

# Recria um job pelo nome: apaga o antigo (se existir) e cria de novo com os mesmos argumentos.
# Uso: recriar_job <nome> <agenda> <prompt> [opções extras do `hermes cron create`...]
recriar_job() {
  local nome="$1" agenda="$2" prompt="$3"; shift 3
  local antigo; antigo="$(id_do_job "$nome")"
  if [ -n "$antigo" ]; then
    echo ">> removendo o job antigo '$nome' ($antigo)"
    docker exec "$CONTAINER" hermes cron remove "$antigo"
  fi
  echo ">> criando o job '$nome' ($agenda)"
  docker exec "$CONTAINER" hermes cron create --name "$nome" --deliver local "$@" "$agenda" "$prompt"
}

sincronizar_scripts
[ "${1:-}" = "--so-scripts" ] && exit 0

# Os jobs entram aqui, um `recriar_job` por linha, conforme as fases da spec 082:
#   Fase 3: fechamento-sexta, auditoria-domingo, caca-pendencias
#   Fase 4: nami-orcamento, fechamento-mes
#   Fase 5: digest-dia, revisao-violet, digest-lucy
echo ">> nenhum job pensante definido ainda (Fases 3 a 5 da spec 082)"
