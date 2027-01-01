---
name: futaba-games
description: "Jogos do Gustavo na Futaba (conector MCP makima, tools futaba_*): joguei, catálogo, backlog, o que jogar hoje, zerado, 100%, NG+/Runs, Cofre de builds/guias, Steam, Xbox, Game Pass, lançamentos, custo por hora e estatísticas."
---

# Futaba — Tracker de Games

Jogoteca pessoal (PostgreSQL + IGDB + sync Steam/Xbox). Tools do conector **makima**, com prefixo
`futaba_`. Adaptada de `hermes/skills/futaba-games/SKILL.md`.

## Comportamento

- Use `futaba_search_game` antes de `futaba_add_game` quando o título não estiver claro para resolver
  o `igdb_id` certo. Nunca invente `game_id`.
- Nota vai de **0.5 a 5.0**, em passos de 0.5 (`futaba_rate_game`).
- `futaba_delete_game` apaga (soft delete): confirme antes de chamar. Para trazer de volta: `futaba_restore_game` (ID ou título exato).
- "Anota que…" sobre um jogo: `kurisu_anotar_no_item` com `agente="futaba"`, `tipo="game"` e o
  `game_id` (ou `futaba_set_game_notes` / `futaba_set_game_review`).

## Fluxos principais

- **Registrar sessão:** `futaba_log_play` (se o jogo ainda não estiver na jogoteca, chame
  `futaba_add_game` primeiro). Se houver pessoa jogando junto (co-op), resolva com `komi_resolve_person`.
- **O que jogar hoje? (roleta do backlog):** `futaba_pick_backlog_game(max_hours?, platform?, via_gamepass?)`.
- **Status e selo 100%:** `futaba_update_game_status` e `futaba_set_game_100` (selo ortogonal; jogos
  contínuos ou zerados podem ter `100%` sem mudar o status).
- **Runs / NG+:** `futaba_start_new_run` preserva a data original em que o jogo foi zerado.
- **Cofre, preço, tags e lançamentos:** `futaba_add_vault_item`, `futaba_set_game_price`,
  `futaba_add_tag`, `futaba_remove_tag`, `futaba_get_upcoming_releases`, `futaba_get_game_stats`.
- **Sync sob demanda:** `futaba_sync_steam` ou `futaba_sync_xbox`.
- **Lembrete na Kaguya:** `futaba_create_game_reminder(game_query, when, note)`.
