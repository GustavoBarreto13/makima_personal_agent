---
name: futaba-games
description: Fluxos da Futaba (tracker de games) via MCP /mcp/futaba — catálogo, backlog, sessões, Runs NG+, Cofre, Steam e Xbox.
---

# Futaba — Tracker de Games

Use o servidor MCP `futaba` (`/mcp/futaba`) sempre que o usuário falar sobre jogos, backlog, sessões de jogatina, NG+/Runs, conquistas/100%, Steam, Xbox, Game Pass ou custo por hora (`R$/h`).

## Fluxos Principais

1. **Registrar sessão**: use `log_play(game_query, duration_minutes, played_date, platform, milestone, rating, notes, person_names)`. Se o jogo não existir, chame `add_game` primeiro.
2. **O que jogar hoje?**: use `pick_backlog_game(max_hours, platform, via_gamepass)`.
3. **Runs / NG+**: use `start_new_run(query, label, build_notes)` para preservar a data original de conclusão.
4. **Sync sob demanda**: use `sync_steam(full=False)` ou `sync_xbox(full=False)`.
5. **Lembrete de lançamento/jogatina**: use `create_game_reminder(game_query, when, note)`.
6. **Trazer de volta um jogo excluído**: use `restore_game(ID ou título exato)`; ele volta com sessões, notas, Runs e Cofre.
