# MCP Tools Contract: Futaba (`/mcp/futaba`)

Todas as funções vivem em `agents/futaba/tools.py` / `tools_stats.py` / `steam_sync.py` / `xbox_sync.py` e são expostas em `agents/futaba/toolset.py` (`TOOLS: list[Callable]`), registradas em `mcp_servers/makima/registry.py::DOMAINS["futaba"]`.

**Regra obrigatória de robustez (`tests/test_mcp_makima_robustez.py::test_nenhuma_tool_usa_kwargs`)**:  
Nenhuma função em `TOOLS` pode usar `*args` ou `**kwargs`. Todos os parâmetros são explícitos, tipados e com docstrings claras em pt-BR. Retornos seguem `{"status": "ok", ...}` ou `{"status": "error", "message": ..., "hint": ...}`.

---

## Catálogo & Consulta

| Tool | Parâmetros explícitos | Descrição |
|---|---|---|
| `search_game` | `query: str, limit: int = 5` | Busca no IGDB sem gravar, marcando `in_catalog` / `local_id` |
| `add_game` | `title: str \| None = None, igdb_id: int \| None = None, status: str = "backlog", platform_played: str = "pc", via_gamepass: bool = False, price_paid: float \| None = None, rating: float \| None = None, completed_100: bool = False, release_date: str \| None = None, enrich_metadata: bool = True` | Adiciona jogo com dedup multi-loja e enriquecimento IGDB + HLTB |
| `get_game_detail` | `query: str` | Detalhe do jogo (por UUID, título ou ID externo) com horas, HLTB, conquistas, R$/h, Runs e Cofre |
| `list_games` | `status: str \| None = None, platform: str \| None = None, tag: str \| None = None, via_gamepass: bool \| None = None, limit: int = 30` | Lista jogos filtrados |
| `pick_backlog_game` | `max_hours: float \| None = None, platform: str \| None = None, via_gamepass: bool \| None = None` | Sorteia uma sugestão do Backlog respeitando filtros de duração HLTB / plataforma |
| `get_upcoming_releases` | `days: int = 90` | Lista lançamentos próximos da `wishlist` |
| `refresh_game_metadata` | `query: str, igdb_id: int \| None = None` | Rebusca metadados IGDB/HLTB sem tocar em dados pessoais |

## Sessões, Status, Runs & Cofre

| Tool | Parâmetros explícitos | Descrição |
|---|---|---|
| `log_play` | `game_query: str, duration_minutes: int = 0, played_date: str \| None = None, platform: str \| None = None, milestone: str \| None = None, rating: float \| None = None, notes: str \| None = None, person_names: list[str] \| None = None` | Registra sessão na Run ativa, atualiza `manual_minutes` e aplica marco (`started`/`beaten`/`100_percent`/`abandoned`) + vínculo Komi + push para Caderno |
| `update_game_status` | `query: str, status: str, abandon_reason: str \| None = None` | Altera status gerenciando `date_started`, `date_finished` e `date_abandoned` |
| `set_game_100` | `query: str, completed_100: bool = True, achieved_date: str \| None = None` | Marca/desmarca selo `100% / 1000G` |
| `rate_game` | `query: str, rating: float` | Define nota `0.5–5.0` (0 remove nota) |
| `set_game_like` | `query: str, liked: bool = True` | Marca/desmarca coração |
| `set_game_price` | `query: str, price_paid: float \| None = None, via_gamepass: bool = False` | Atualiza valor pago ou flag Game Pass |
| `set_game_notes` | `query: str, notes: str` | Atualiza anotações de builds/dicas (espelha no Caderno da Kurisu) |
| `set_game_review` | `query: str, review: str` | Atualiza resenha do jogo (espelha no Caderno da Kurisu) |
| `start_new_run` | `query: str, label: str \| None = None, build_notes: str \| None = None` | Inicia nova Run / NG+ preservando `date_finished` original |
| `add_vault_item` | `query: str, kind: str, title: str, url: str, notes: str \| None = None` | Salva link de build/guia/wiki/vídeo/mod no Cofre |
| `add_tag` / `remove_tag` | `query: str, tag: str` | Adiciona/remove tag normalizada |
| `delete_game` | `query: str, confirm: bool = False` | Soft delete seguro (exige `confirm=True`) |

## Estatísticas, Sync & Cross-Agent

| Tool | Parâmetros explícitos | Descrição |
|---|---|---|
| `get_game_stats` | `year: int \| None = None` | Resumo anual de horas, zerados, 100%, plataformas e `R$/h` para o chat |
| `sync_steam` | `full: bool = False` | Executa sync da Steam sob demanda |
| `sync_xbox` | `full: bool = False` | Executa sync da Xbox Network sob demanda |
| `create_game_reminder` | `game_query: str, when: str, note: str \| None = None` | Cross-agent: cria tarefa de lembrete de lançamento/jogatina na Kaguya |

**Extensão em `agents/kurisu/item_note_tools.py`**:  
`anotar_no_item` ganha suporte a `agent="futaba"` (seções `"resenha"`, `"anotacoes"`, `"sessao"`).
