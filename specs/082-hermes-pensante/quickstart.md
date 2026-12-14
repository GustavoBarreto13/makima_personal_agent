# Quickstart: Hermes pensante (082)

Como ligar, conferir, testar e desligar. O detalhe do código está em `hermes/AGENTS.md` (§ "Hermes pensante" e "Webhooks agênticos").

## Ligar (nesta ordem)
1. **Deploy** (push na `master`; o Dokploy reimplanta `mcp`, `web`, `scheduler` e, se `hermes/` mudou, o Hermes, que reinicia na hora).
2. **Ambiente do `makima-web`** (Dokploy, só os nomes aqui): `HOOK_TOKENS=banco=<token>,leitura=<token>`, `HOOK_SECRET_BANCO`, `HOOK_SECRET_LEITURA`, `HOOK_SECRET_GITHUB` (a `github` autentica pela assinatura do GitHub, não por token). Sem isso `/api/hooks/*` dá 404 (de propósito).
3. **Crons:** `bash scripts/hermes_crons.sh` (copia skills e scripts para o volume e recria os 7 jobs; idempotente).
4. **Rotas de webhook:** `HOOK_SECRET_INFRA_ALERTA=… HOOK_SECRET_BANCO=… HOOK_SECRET_LEITURA=… HOOK_SECRET_GITHUB=… bash scripts/hermes_webhooks.sh` (os três últimos precisam ser iguais aos do passo 2).
5. **Chaves de motor:** já vêm `shadow` no `docker-compose.yml` (mcp e scheduler).
6. **Uptime Kuma:** notificação Webhook para `http://makima-hermes:8644/webhooks/infra-alerta` com o cabeçalho `X-Gitlab-Token` (tarefa #764) e os 5 monitores de `hermes/AGENTS.md`; botão Test deve gerar o aviso "teste do Kuma".
7. **GitHub:** webhook do repositório (evento `workflow_run`) para `https://<app>/api/hooks/github` com o segredo `HOOK_SECRET_GITHUB` (comando em `hermes/AGENTS.md`).

## Conferências rápidas
```bash
docker exec makima-hermes hermes cron list --all       # 7 jobs
docker exec makima-hermes hermes webhook list          # notify-* + infra-alerta, banco, leitura, github
docker exec makima-hermes hermes mcp test avisos       # tool enviar_aviso
docker exec makima-hermes python3 /opt/data/scripts/memoria_leitura.py   # memória só leitura
docker exec makima-web printenv | grep -c '^HOOK_'     # 3 = proxy aberto; 0 = fechado
```

## Testar
- **Cron à mão:** `docker exec makima-hermes hermes cron run <id>` e olhar a Central de Avisos (em `shadow` o título leva "(beta)"; o aviso aparece depois de 30 a 90 s).
- **Webhook por dentro da rede:** POST em `http://localhost:8644/webhooks/<rota>` com `X-Gitlab-Token`. **Pelo proxy público:** `POST https://<app>/api/hooks/{banco|leitura}` com `X-Hook-Token` (token errado 401, rota fora da lista 404, corpo > 32 KB 413).
- **Conversar sobre um aviso:** `chat_threads.open_thread(store.get(<id>))` no `makima-web` deve devolver `mode: fork` (depois `existing`).
- **Banco real:** subir `postgres:15` com `--memory=512m` no loopback, aplicar os schemas na ordem do CI (`.github/workflows`) e rodar `pytest` com `DATABASE_URL`.
- **Frontend (Node 18 no host):** `docker run --rm --memory=3g --cpus=2 -v $PWD/webapp/frontend:/app -w /app node:22-slim npx vitest run src/pages/makima src/pages/avisos`.

## Cortar a sombra / desligar
- **Cortar:** `MOTOR_<JOB>=hermes` no compose (mcp e scheduler), push e redeploy (tarefas #763 e #765).
- **Voltar:** `MOTOR_<JOB>=python`. **Remover um job/rota:** `hermes cron remove <id>` / `hermes webhook remove <nome>`.
- Mudou `hermes/config.yaml` ou `SOUL.md`? Só vale depois de recriar o container (ver "Deploy" em `hermes/AGENTS.md`).
