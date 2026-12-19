# Contracts — Maomao API, MCP Tools & Cross-Agent Bridges

**Feature**: `084-agente-nutricao`  
**Base URL (Webapp)**: `/api/maomao` (autenticação de sessão padrão do `makima-web`)  
**MCP Domain**: `maomao` em `mcp_servers/makima/registry.py`

---

## 1. Webapp REST API (`webapp/backend/routers/nutrition.py`)

### Fatia 1 — Núcleo Diário

| Método | Endpoint | Payload / Query | Resposta |
|---|---|---|---|
| `GET` | `/api/maomao/day` | `?date=YYYY-MM-DD` (default hoje) | `{day, daily_state, violet_context, meals[], symptoms[], supplements[], hydration_total_ml}` |
| `PUT` | `/api/maomao/day/state` | `{date?, gut_state, sleep_quality?, stress_level?, fatigue_level?, notes?}` | `{daily_state}` |
| `GET` | `/api/maomao/week` | `?start=YYYY-MM-DD` | `{days: [{day, gut_state, blocks_nourished, meals[]}]}` |
| `POST` | `/api/maomao/meals` | `{day, block, status, title, portion_eaten?, emotion_chips?, notes?, recipe_ids?, photo_id?, vision_json?}` | `{meal}` |
| `PATCH` | `/api/maomao/meals/{id}` | Campos parciais (`status`, `portion_eaten`, `digestive_feedback`, `title`, `emotion_chips`, `notes`) | `{meal}` |
| `DELETE` | `/api/maomao/meals/{id}` | — | `{ok: true}` (soft delete) |
| `POST` | `/api/maomao/meals/analyze-photo` | `multipart/form-data` (`file`, `day?`, `block?`, `save_meal?`) | `{photo_id, vision: {foods[], texture_prep, nutrient_groups[], confidence, summary}, meal?}` |
| `GET` | `/api/maomao/photos/{photo_id}` | Sessão autenticada | Binário da imagem (`Content-Type` do magic byte, `Cache-Control: private, max-age=3600`) |
| `POST` | `/api/maomao/symptoms` | `{day?, recorded_at?, gases?, distensao?, dor?, frequencia?, consistencia?, notes?}` | `{symptom}` |
| `DELETE` | `/api/maomao/symptoms/{id}` | — | `{ok: true}` |
| `GET` | `/api/maomao/bottles` | — | `{bottles[]}` |
| `POST` | `/api/maomao/bottles` | `{name?, volume_ml}` | `{bottle}` |
| `PATCH` | `/api/maomao/bottles/{id}` | `{name?, volume_ml?, active?}` | `{bottle}` |
| `POST` | `/api/maomao/hydration` | `{day?, bottle_id?, quantity? (default 1), volume_ml? (se sem garrafa), kind?}` | `{log, day_total_ml, day_bottles}` |
| `DELETE` | `/api/maomao/hydration/{id}` | — | `{ok: true, day_total_ml, day_bottles}` |
| `POST` | `/api/maomao/weight` | `{day?, weight_kg, notes?}` | `{weight}` |
| `DELETE` | `/api/maomao/weight/{id}` | — | `{ok: true}` |
| `GET` | `/api/maomao/supplements` | — | `{supplements[]}` |
| `POST` | `/api/maomao/supplements` | `{name, dose_note?, suggested_block?, reminder_time?}` | `{supplement}` |
| `PATCH` | `/api/maomao/supplements/{id}` | Campos parciais (`active`, `reminder_time`, etc.) | `{supplement}` |
| `POST` | `/api/maomao/supplements/{id}/toggle` | `{day?}` | `{taken: bool, log?}` (alterna: marcar e desmarcar, ex.: toque errado) |

### Fatia 2 — Marmitas Modulares, Receitas e Nami

| Método | Endpoint | Payload / Query | Resposta |
|---|---|---|---|
| `GET` | `/api/maomao/recipes` | `?category=&digestibility=&safe_only=` | `{recipes[]}` |
| `POST` | `/api/maomao/recipes` | Campos de `maomao_recipes` | `{recipe}` |
| `POST` | `/api/maomao/recipes/import` | `{text_or_url}` | `{draft_recipe}` (estruturado via Gemini Flash) |
| `PATCH` | `/api/maomao/recipes/{id}` | Campos parciais (inclui `flavor_pref`, `texture_note`, `thaw_acceptance`) | `{recipe}` |
| `GET` | `/api/maomao/freezer` | — | `{items[], low_safe_alerts[]}` |
| `POST` | `/api/maomao/freezer` | `{recipe_id, portions_available, low_threshold?, prepared_at?}` | `{item}` |
| `PATCH` | `/api/maomao/freezer/{id}` | `{delta? | portions_available?}` | `{item}` |
| `POST` | `/api/maomao/shopping/preview` | `{start_date, end_date, include_lifesaver_kit?}` | `{items: [{name, qty, source_recipes[]}]}` |
| `POST` | `/api/maomao/shopping/send-nami` | `{items: [{name, qty}], list_name?}` | `{sent_count, list_name}` |

### Fatia 3 — Experimentos, Psicogastro e Padrões

| Método | Endpoint | Payload / Query | Resposta |
|---|---|---|---|
| `GET` | `/api/maomao/support/difficult-meal` | `?gut_state=&situacao=bloqueio\|comi_algo_que_fez_mal\|nao_consegui_comer` | `{breathing_steps[], three_bites_prompt, rescue_options[], recovery_24h?}` (`recovery_24h` = plano suave de hidratação/caldos/comida macia, só nas situações de mal-estar ou não ter comido) |
| `GET` | `/api/maomao/experiments` | — | `{active_experiment?, recent[]}` (via ponte Kaguya) |
| `POST` | `/api/maomao/experiments` | `{title, hypothesis, action, days?}` | `{experiment}` (cria na Kaguya vinculado ao projeto "Nutrição") |
| `POST` | `/api/maomao/experiments/{id}/log` | `{day?, outcome, note?}` | `{experiment}` |
| `GET` | `/api/maomao/stats` | `?days=30` | `{top_safe_foods[], gentle_thermometer, appetite_windows[], multifactor_timeline[], supplement_summary, hydration_daily_ml[], weight_series[]}` (`supplement_summary` = texto descritivo, sem percentual nem sequência) |
| `GET` | `/api/maomao/report` | `?days=30&format=markdown|json` | Relatório limpo de consulta para gastro/nutricionista |

---

## 2. MCP Tools para o Hermes (`agents/maomao/toolset.py`)

Todas as tools retornam dicionário/texto estruturado em português limpo (sem HTML/Markdown específico de canal):

### Fatia 1
- `maomao_get_today_summary(date: str = "")` — Estado do dia, 4 blocos, suplementos e sintomas registrados hoje.
- `maomao_set_daily_state(gut_state: str, sleep_quality: int | None = None, stress_level: int | None = None, fatigue_level: int | None = None, notes: str = "")` — Define `estavel`, `sensivel` ou `crise`.
- `maomao_log_meal(block: str, title: str, portion_eaten: str = "tudo", status: str = "consumido", emotion_chips: list[str] | None = None, notes: str = "", day: str = "")` — Registra refeição rapidamente.
- `maomao_log_meal_from_photo(image_path_or_base64: str, block: str = "", portion_eaten: str = "tudo", notes: str = "", day: str = "")` — Salva foto no GCS privado, analisa via Gemini Vision e registra a refeição.
- `maomao_set_meal_digestive_feedback(meal_id: int, feedback: str)` — Retorno posterior (`caiu_bem`, `desconforto_leve`, `dor`).
- `maomao_log_symptom(gases: int | None = None, distensao: int | None = None, dor: int | None = None, frequencia: int | None = None, consistencia: str | None = None, notes: str = "", day: str = "")` — Registra sintoma intestinal independente.
- `maomao_log_supplement(name: str, day: str = "")` — Marca suplemento como tomado por nome/prefixo.
- `maomao_log_hydration(bottle: str = "", quantity: float = 1, volume_ml: int | None = None, kind: str = "agua", day: str = "")` — Soma garrafas (por nome ou tamanho, ex.: "bebi 1 garrafa de 1L", "meia garrafa pequena") ou volume livre ao dia, sem meta.
- `maomao_set_bottle(name: str, volume_ml: int)` — Cadastra ou atualiza uma garrafa (ex.: "minha garrafa tem 600ml").
- `maomao_log_weight(weight_kg: float, notes: str = "", day: str = "")` — Registra peso avulso.
- `maomao_list_supplements()` — Lista suplementos ativos e status de hoje.
- `maomao_unlog_supplement(name: str, day: str = "")` — Desfaz a marcação de "tomei" (toque errado), sem registrar falha.

### Fatia 2 & 3
- `maomao_suggest_safe_meal(gut_state: str = "", from_freezer_only: bool = False)` — Sugere opções seguras ou do freezer.
- `maomao_update_freezer_stock(recipe_name: str, delta: int)` — Soma ou subtrai porções congeladas.
- `maomao_send_shopping_to_nami(items: list[str], list_name: str = "Mercado")` — Envia itens para a Nami.
- `maomao_difficult_meal_support(situacao: str = "bloqueio")` — Entrega apoio psicogastro (respiração 60s + 3 colheradas + 2 resgates) e, para `comi_algo_que_fez_mal`/`nao_consegui_comer`, o plano suave de 24h.
- `maomao_get_consultation_report(days: int = 30)` — Gera resumo de 30 dias para consulta.

---

## 3. Pontes Cross-Agent (`agents/maomao/bridges.py`)

| Agente | Direção | Função / Origem | Propósito |
|---|---|---|---|
| **Violet** (`agents/journal/`) | Read-only | Consulta de emoções/energia/sono do dia na base da Violet | Enriquecer análise multifatorial sem pedir duplo preenchimento |
| **Nami** (`agents/nami/tools_shopping.py`) | Write | `add_shopping_items(items, list_name="Mercado")` | Enviar lista semanal consolidada e reposição do Kit Salva-Vidas |
| **Kaguya** (`agents/kaguya/tools_experiments.py`) | Read/Write | `create_experiment`, `list_experiments`, `log_experiment`, `review_experiment` | Gerenciar experimentos alimentares semanais sem duplicar motor |
| **Scheduler** (`scheduler/jobs.py`) | Trigger | `maomao_supplement_reminders` + `scheduler/notify.py` | Enviar lembretes leves de suplementação pelo Hermes |
