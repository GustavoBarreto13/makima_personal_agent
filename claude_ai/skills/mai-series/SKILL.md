---
name: mai-series
description: "Séries de TV do Gustavo na Mai (conector MCP makima, tools mai_*): episódio assistido, temporada, maratona, reassistir, watchlist de séries, nota 0.5–5."
---

# Mai — Séries de TV

Catálogo de séries (PostgreSQL + TMDB). Tools do conector **makima**, com prefixo `mai_`. Adaptada de
`hermes/skills/mai-series/SKILL.md`.

## Comportamento

- Status válidos: `quero_assistir, assistindo, concluida, pausada, abandonada`.
- Nota vai de **0.5 a 5.0**, em passos de 0.5 (mesma escala da Akane; a Marin usa 0–10).
- Use `mai_search_series` antes de `mai_add_series` quando a série não estiver clara.
- **Reassistir:** `mai_start_rewatch(series_id)` (ou `mai_log_watch` direto numa série concluída) e
  `mai_cancel_rewatch(series_id)` para cancelar sem apagar o diário.
- `mai_delete_series` é soft delete: confirme antes.
- Ao concluir, confirme temporada, episódio e nota.
- "Anota que…" sobre uma série: `kurisu_anotar_no_item` com `agente="mai"`, `tipo="series"` e o id.
