# Quickstart: Hermes pensante (082)

Preenchido a cada fase, à medida que as peças existem (comandos de deploy, aplicar migração, criar crons e rotas, testar).

## Conferências rápidas
```bash
docker exec makima-hermes hermes cron list            # jobs pensantes (Fase 3+)
docker exec makima-hermes hermes webhook list         # rotas (Fase 6)
docker exec makima-hermes hermes mcp test avisos      # domínio novo (Fase 1)
docker exec makima-hermes python3 /opt/data/scripts/memoria_leitura.py   # memória só leitura
```
Mudou `hermes/config.yaml` ou `SOUL.md`? Só vale depois de recriar o container (ver "Deploy" em `hermes/AGENTS.md`).
