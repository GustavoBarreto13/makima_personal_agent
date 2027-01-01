"""Toolset MCP da Futaba (`/mcp/futaba` — spec 083).

REGRA OBRIGATÓRIA (`tests/test_mcp_makima_robustez.py::test_nenhuma_tool_usa_kwargs`):
Nenhuma função em ``TOOLS`` pode usar ``*args`` ou ``**kwargs``.
"""

from __future__ import annotations

from typing import Callable

from agents.futaba.steam_sync import sync_steam
from agents.futaba.tools import (
    add_game,
    add_tag,
    add_vault_item,
    create_game_reminder,
    delete_game,
    get_game_detail,
    get_upcoming_releases,
    list_games,
    log_play,
    pick_backlog_game,
    rate_game,
    refresh_game_metadata,
    remove_tag,
    restore_game,
    search_game,
    set_game_100,
    set_game_like,
    set_game_notes,
    set_game_price,
    set_game_review,
    start_new_run,
    update_game_status,
)
from agents.futaba.tools_stats import get_game_stats
from agents.futaba.xbox_sync import sync_xbox

TOOLS: list[Callable] = [
    search_game,
    add_game,
    get_game_detail,
    list_games,
    pick_backlog_game,
    get_upcoming_releases,
    refresh_game_metadata,
    log_play,
    update_game_status,
    set_game_100,
    rate_game,
    set_game_like,
    set_game_price,
    set_game_notes,
    set_game_review,
    start_new_run,
    add_vault_item,
    add_tag,
    remove_tag,
    delete_game,
    restore_game,
    get_game_stats,
    sync_steam,
    sync_xbox,
    create_game_reminder,
]
