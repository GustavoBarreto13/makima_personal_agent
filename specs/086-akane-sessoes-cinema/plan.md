# Implementation Plan: Akane — Sessões de Cinema (spec 086)

Plano completo de arquitetura também em `/root/.claude/plans/` (sessão de 15/12/2026). Resumo executável:

## Estrutura

```
agents/akane/showtimes/
├── models.py     # dataclass Sessao
├── text.py       # PURO: normalizar() — sem acento, minúsculo
├── filters.py    # PURO: filtrar(sessoes, filme, hora_minima, cinemas, agora)
├── ingresso.py   # IngressoSource: HTTP + parser defensivo (usa realDate)
├── sources.py    # Protocol ShowtimeSource + registro + SerpApiSource (stub)
├── cache.py      # TTL em memória
├── cinemas.py    # CRUD akane_cinemas + ponte com movie_watch_locations
├── service.py    # buscar_sessoes / em_cartaz_da_watchlist / agendar_sessao
└── alerts.py     # akane_showtime_alerts + lógica do job
scripts/akane_sessoes.py            # CLI
scheduler/jobs.py + registry.py     # job akane_em_cartaz
notifications/kinds.py              # kind akane_em_cartaz
webapp/backend/routers/movies.py    # GET /api/movies/sessoes
agents/akane/toolset.py             # tools MCP
tests/agents/akane/                        # test_showtimes_*.py + fixtures/ingresso_sessions.json
```

## Reuso (não reinventar)

- Cliente HTTP com retry/backoff: padrão de `_tmdb_get` em `agents/akane/tools.py`.
- "Hoje" em SP: `_today()` da Akane / `agents/kaguya/tz.py`.
- Lembrete na Kaguya: padrão cross-agent de `create_movie_reminder` (import lazy).
- Locais de exibição: `create_watch_location` / `movie_watch_locations`.
- Avisos: `notifications.store.record` + kind em `notifications/kinds.py`.
- Auth da rota: `require_user` (`webapp/backend/deps.py`).

## Decisões técnicas

1. Sempre enviar `date=` à Ingresso (sem ele a resposta tem ~1 MB).
2. Horário real vem de `realDate.localDate`, não de `time`/`date` (sessões de madrugada).
3. `sessao_ref` = hash curto de `(fonte, cinema_id, data_real, horario, sala)`; resolvido pelo cache.
4. Consulta aos cinemas em `ThreadPoolExecutor` (máx. 6), falha isolada por cinema.
5. Sem n8n: tudo exposto via MCP (`/mcp/akane`), rota do webapp e CLI.

## Fases

F0 ✅ reconhecimento · F0b specs · F1 motor puro · F2 fonte Ingresso · F3 banco + serviço · F4 exposição · F5 integração · F6 docs/deploy. Detalhe em `tasks.md`.

## Verificação

`pytest tests/agents/akane -q` · CLI ao vivo (`--descobrir`, `--filme`) · `curl` na rota · tool no claude.ai · pergunta ao Hermes · job rodado 2× (`python -m scheduler.main --run akane_em_cartaz`).
