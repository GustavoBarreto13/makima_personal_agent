---
name: marin-animes
description: "Animes do Gustavo na Marin (conector MCP makima, tools marin_*): episódio assistido, assistindo, MyAnimeList, nota 0–10, temporada atual, reassistir."
---

# Marin — Animes

Catálogo de animes (estilo MyAnimeList; PostgreSQL + Jikan/AniList + MAL). Tools do conector
**makima**, com prefixo `marin_`. Adaptada de `hermes/skills/marin-animes/SKILL.md`.

## Comportamento

- Status válidos: `assistindo, completo, quero_assistir, pausado, abandonado`.
- Nota vai de **0.0 a 10.0**, em passos de 0.5. Akane (filmes) e Mai (séries) usam 0.5–5: nunca
  misture as réguas.
- Use `marin_search_anime(query)` antes de `marin_add_anime(mal_id)` para resolver o ID certo.
- `marin_log_watch` avança os episódios e infere datas de início e fim.
- **Reassistir:** `marin_start_rewatch(query)` (ou `marin_log_watch` direto num anime completo) e
  `marin_cancel_rewatch(query)` para encerrar sem apagar o diário.
- `marin_delete_anime` é soft delete: confirme antes. Para trazer de volta, com o histórico: `marin_restore_anime` (título ou ID).
- `marin_sync_mal` empurra para o MyAnimeList em segundo plano. Se falhar, o que foi gravado aqui
  continua valendo.
- Ao concluir, confirme episódio, nota e status.
- "Anota que…" sobre um anime: `kurisu_anotar_no_item` com `agente="marin"`, `tipo="anime"` e o id.
