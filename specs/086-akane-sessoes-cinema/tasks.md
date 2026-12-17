# Tasks: Akane — Sessões de Cinema (spec 086)

Espelhado na Kaguya: tarefa **#960**, subtarefas **#961–#968**. `[P]` = pode rodar em paralelo.

## F0 — Reconhecimento ✅ (#961)
- [x] T001 Testar `/v0/states`, `/v0/theaters/city/1`, `/v0/sessions/city/1/theater/{id}?date=`
- [x] T002 Salvar `tests/agents/akane/fixtures/ingresso_sessions.json`
- [x] T003 Documentar pegadinhas (madrugada/`realDate`, `enabled`, `date` obrigatório)

## F0b — Specs (#962)
- [x] T004 `spec.md`, `plan.md`, `tasks.md`

## F1 — Motor puro (#963)
- [x] T005 [P] `models.py` (dataclass `Sessao`)
- [x] T006 [P] `text.py::normalizar` + doctest
- [x] T007 `filters.py` + testes (parcial/acento, hora mínima, passadas hoje, cinemas, ordenação, fuso SP após 21h)

## F2 — Fonte Ingresso (#964)
- [x] T008 `ingresso.py` parser contra a fixture (inclui madrugada e `enabled=false`)
- [x] T009 HTTP com retry/timeout (mockado nos testes)
- [x] T010 [P] `cache.py` TTL + teste
- [x] T011 [P] `sources.py` Protocol + stub SerpApi

## F3 — Banco e serviço (#965)
- [x] T012 `akane_cinemas` em `schema_pg.sql` (idempotente)
- [x] T013 `cinemas.py` CRUD + ponte `movie_watch_locations`
- [x] T014 `service.buscar_sessoes` (paralelo, falha isolada, `sessao_ref`)

## F4 — Exposição (#966)
- [x] T015 Tools MCP em `toolset.py` (contrato 081)
- [x] T016 [P] Rota `GET /api/movies/sessoes`
- [x] T017 [P] CLI `scripts/akane_sessoes.py`
- [x] T018 [P] Skills Hermes e claude.ai

## F5 — Integração (#967)
- [x] T019 `em_cartaz_da_watchlist`
- [x] T020 `akane_showtime_alerts` + `alerts.py` + kind + job `akane_em_cartaz`
- [x] T021 `agendar_sessao` (Kaguya)

## F4b — Proximidade (US6, adicionada em 15/12)
- [x] T025 `geo.py` (haversine, texto→ponto, saneamento de coordenadas) + doctests
- [x] T026 `ingresso.listar_cinemas` com endereço/coordenadas + cache de 1 dia; `cinemas.perto`
- [x] T027 `perto_de`/`latitude`/`longitude`/`raio_km` em service, tool, rota e CLI

## F6 — Docs e deploy (#968)
- [x] T022 `agents/akane/AGENTS.md`, `POSTGRES.md`, `API.md`, `ROADMAP.md` (linha 086), `AGENTS.md` raiz, `CHANGELOG.md`
- [x] T023 Deploy de `makima-mcp`, `makima-web` e scheduler com três favoritos no VPS (#968, 15/12/2026)
- [ ] T024 Verificação ponta a ponta (ver `plan.md`). CLI e duas execuções do job registradas na #968. A busca via MCP retornou 12 sessões em 16/12. Falta conferir a rota HTTP, o claude.ai, o Hermes e o envio real de alerta (#960).
