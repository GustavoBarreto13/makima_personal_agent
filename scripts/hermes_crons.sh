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
  # Fixa o modelo do job: sem isso o Hermes recusa rodar quando o modelo global muda ("Skipped to prevent unintended spend").
  # Troque CRON_PROVIDER/CRON_MODEL de propósito se quiser que os crons sigam outro modelo (e gastem nele).
  docker exec "$CONTAINER" hermes cron create --name "$nome" --deliver local \
    --provider "${CRON_PROVIDER:-openai-codex}" --model "${CRON_MODEL:-gpt-6.1-terra}" "$@" "$agenda" "$prompt"
}

sincronizar_scripts
[ "${1:-}" = "--so-scripts" ] && exit 0

# Copia a skill das regras comuns dos crons para o volume (os jobs a anexam com --skill).
docker cp "$RAIZ/hermes/skills/rotinas-makima" "$CONTAINER:/opt/data/skills/"
docker exec "$CONTAINER" chown -R hermes:hermes /opt/data/skills/rotinas-makima
# Skill nova da spec 092 (conversa sobre dívidas). A `nami-financas` não é copiada: a do volume pode ter ajustes feitos lá.
docker cp "$RAIZ/hermes/skills/plano-dividas" "$CONTAINER:/opt/data/skills/"
docker exec "$CONTAINER" chown -R hermes:hermes /opt/data/skills/plano-dividas

# Opções comuns da Fase 3: só entrega local (o aviso sai por enviar_aviso), skill de regras e memória só leitura.
COMUNS=(--skill rotinas-makima --script memoria_leitura.py)

# Fase 3 — crons novos. Horários em America/Sao_Paulo (o Hermes lê `timezone` do config.yaml).
# Dicas de dinheiro da base (spec 092, US 13): uma hora antes do fechamento, que pode citar o resultado. Não manda aviso.
recriar_job dicas-nami "0 17 * * 5" \
  "Execute o job dicas-nami seguindo a skill rotinas-makima. Este job não envia aviso." "${COMUNS[@]}"
recriar_job fechamento-sexta "0 18 * * 5" \
  "Execute o job fechamento-sexta (tipo de aviso: makima_semana) seguindo a skill rotinas-makima." "${COMUNS[@]}"
recriar_job auditoria-domingo "0 19 * * 0" \
  "Execute o job auditoria-domingo (tipo de aviso: makima_semana) seguindo a skill rotinas-makima." "${COMUNS[@]}"
# `caca-pendencias` NÃO existe de propósito: o aviso de e-mail é UM só, o digest abaixo (junta tudo).

# Fase 5 — digest de e-mail com a inteligência e a memória do Hermes. Roda 15 min depois do script do scheduler
# (8h), que classifica, etiqueta e grava em lucy_emails; este cron só lê e escreve o aviso. Controlado por
# a chave de motor `lucy_digest` é fixa em `hermes` (agents/motor.py): o envio antigo em Python foi removido.
docker cp "$RAIZ/hermes/skills/digest-lucy" "$CONTAINER:/opt/data/skills/"
docker exec "$CONTAINER" chown -R hermes:hermes /opt/data/skills/digest-lucy
recriar_job digest-lucy "15 8 * * *" \
  "Execute o job digest-lucy (tipo de aviso: lucy_digest, job: lucy_digest) seguindo as skills rotinas-makima e digest-lucy." \
  "${COMUNS[@]}" --skill digest-lucy

# Fase 4 — migração em modo sombra (MOTOR_BUDGET_ALERT / MOTOR_MONTHLY_REPORT; padrão `shadow` no compose).
# O `enviar_aviso` leva `job=` na skill: em `python` ele é ignorado, em `shadow` sai "(beta)", em `hermes` é o aviso oficial.
# TODO: trocar o agente diário do nami-orcamento por `--monitor-script` (checagem barata que só chama o LLM
# quando algo muda); hoje roda o agente todo dia e fica em silêncio quando está tudo dentro do limite.
recriar_job nami-orcamento "0 9 * * *" \
  "Execute o job nami-orcamento (tipo de aviso: nami_budget_alert, job: budget_alert) seguindo a skill rotinas-makima." "${COMUNS[@]}"
recriar_job fechamento-mes "20 8 1 * *" \
  "Execute o job fechamento-mes (tipo de aviso: nami_monthly_report, job: monthly_report) seguindo a skill rotinas-makima." "${COMUNS[@]}"
# weekly_review_reminder NÃO ganha job: é absorvido pela auditoria-domingo (MOTOR_WEEKLY_REVIEW_REMINDER=hermes desliga o antigo).

# Fase 5 (resto) — digest da Kaguya e revisão da Violet. As tools salvar_* é que gravam e avisam (respeitando
# MOTOR_KAGUYA_DIGEST / MOTOR_VIOLET_WEEKLY_REVIEW), por isso o prompt manda NÃO chamar enviar_aviso.
recriar_job digest-dia "15 7 * * *" \
  "Execute o job digest-dia (tool de gravação: salvar_digest_dia) seguindo a skill rotinas-makima." "${COMUNS[@]}"
recriar_job revisao-violet "45 20 * * 0" \
  "Execute o job revisao-violet (tool de gravação: salvar_revisao_semanal) seguindo a skill rotinas-makima." "${COMUNS[@]}"
