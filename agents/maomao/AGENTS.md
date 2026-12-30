# Maomao — Nutrição e cuidado alimentar (spec 084)

**Maomao** (*Kusuriya no Hitorigoto*): olhar calmo de boticária sobre como o corpo reage ao que se come. Pensada para **Doença de Crohn e subalimentação**. Princípio: *nutrir com segurança, sem pressão* — qualquer porção conta, nunca há streak, culpa, meta, `--ds-danger` nem "alimento proibido". Requisito transversal: [`AGENTS.md` raiz § Acessibilidade cognitiva](../../AGENTS.md).

Spec, plano, contratos e tarefas: [`specs/084-agente-nutricao/`](../../specs/084-agente-nutricao/).

## Estado da implementação

| Fatia | Situação |
|---|---|
| 1 · Núcleo diário (US1–US4, US9) | **Pronta**: backend (tools, MCP, rotas, lembrete, testes) e frontend (`webapp/frontend/src/pages/maomao/`: Hoje e Diário, arte `herbario`, rota `/maomao`). Card no Hub pronto (Fatia 3). |
| 2 · Marmitas, receitas, Nami (US5, US6) | **Pronta**: receitas sensoriais/digestivas, freezer com baixa automática, sugestão segura, importação por texto (Gemini Flash), base da nutri (`--seed`), lista de compras → Nami. Frontend: aba **Receitas** (Freezer + catálogo, Modo Cozinha, montador do freezer em 2 toques, banner suave de reposição). |
| 3 · Experimentos, psicogastro, padrões (US7, US8) | **Pronta**: experimentos semanais via Kaguya, apoio "Tá difícil comer agora" (`difficult_meal_support`), estatísticas gentis, relatório de consulta de 30 dias e card no Hub. Frontend: aba **Padrões**, modais de apoio/experimento/relatório e card de experimento em Hoje. Skill claude.ai: `claude_ai/skills/maomao-nutricao`. |

**Rework UX/UI (#1021, aprovado por Lupa e Prisma):** contrato da API ajustado — `GET /api/maomao/week?start=&days=` (1–30, padrão 7), `hydration.logs[]` em `GET /day`, `photo_id` + `vision_json` (UTF-8/JSONB validados) em `POST /meals` e `PATCH /meals/{id}` que distingue campo omitido de `''` (limpa título/notas). Telas: `WeekStrip.tsx`, `TodayView`, `DiaryView`, `RecipesFreezerView`, `StatsView`.

## Arquivos

| Arquivo | Papel |
|---|---|
| `schema_pg.sql` / `schema.py` | Tabelas `maomao_*` (idempotente; `ensure_schema()` no 1º acesso). Migração: `python -m scripts.migrate_maomao`. |
| `models_pure.py` | Fatia 3: `build_difficult_meal_support`, `compute_top_safe_foods`, `compute_gentle_thermometer`, `compute_appetite_windows`, `build_multifactor_timeline`, `format_supplement_summary`, `render_consultation_report_markdown`. Regras puras: validações, fase do intestino, bloco nutrido, anti-fobia (`is_confounded_day`), volume por garrafa, guarda de tom (`has_forbidden_copy`), janela do lembrete. Fatia 2: tags (`segura_crise`, `macia`, `alta_densidade`, `dias_estaveis`), `recipe_matches_gut_state`, escala do Modo Cozinha (`validate_cook_scale`: 0,5x/1x/2x/4x), `consolidate_shopping`, `shopping_line`, `low_safe_alerts`, `apply_freezer_delta`. |
| `tools.py` | Dia, refeições, sintomas, suplementos, garrafas, hidratação, peso e foto. Retornam `{"status": "ok"\|"error", ...}`. `log_meal`/`update_meal` aceitam `recipe_ids` e dão baixa no freezer (só ao nascer consumido/resgate ou na transição planejado → consumido/resgate; nunca duas vezes). Re-exporta `tools_recipes` (`T.*`). A refeição e a baixa gravam na **mesma transação**; só dá baixa se `is_nourished` (`nao_consegui` não baixa) e `freezer_decremented` ainda é falso (a coluna impede baixa dupla ao voltar para planejado). |
| `tools_recipes.py` | Fatia 2: CRUD de receitas, `import_recipe`, `seed_nutritionist_recipes`, freezer (`list_freezer`, `add_freezer_stock`, `update_freezer_stock_by_id`, `update_freezer_stock`), `decrement_freezer_for_recipes` (FIFO por `prepared_at`/`id`, piso 0, nunca bloqueia), `suggest_safe_meal`, `preview_shopping_list`, `send_shopping_to_nami`. |
| `recipe_import.py` | Importa receita **colada em texto** (Gemini Flash + `response_schema`, `MAOMAO_IMPORT_MODEL`). Recusa URLs (sem SSRF) e deixa sabor/textura/digestibilidade vazios para revisão humana. |
| `seed_data.py` | Base modular da nutricionista (carboidratos, proteínas, legumes + 5 opções de Resgate de Apetite Zero). Carga idempotente por nome: `python -m scripts.migrate_maomao --seed` ou botão "Carregar base da nutri". |
| `attachments.py` | Foto no GCS privado (`MAOMAO_ATTACHMENTS_BUCKET`, reserva `KURISU_ATTACHMENTS_BUCKET`), dedup SHA-256, só imagem. |
| `vision.py` | Gemini Vision (`MAOMAO_VISION_MODEL`, padrão `gemini-2.5-flash`) com `response_schema`. Falha da IA nunca bloqueia salvar. |
| `bridges.py` | Violet (somente leitura: emoções do dia) e Nami (`send_shopping_to_nami`: só pelas tools públicas dela; acha a lista por nome **exato** e cria "Mercado" se não existir; mescla o mesmo ingrediente em unidades diferentes numa linha só). Violet também em intervalo (`get_violet_range_context`, uma consulta só, falha silenciosa). **Kaguya** (experimentos semanais): `list_/create_/log_/review_nutrition_experiment`, só pelas tools públicas dela; os experimentos da Nutrição são os que têm a tarefa de check-in na lista "Nutrição" (criada sob demanda), um ativo por vez, ids de fora da Nutrição são recusados e a saída omite `adherence_pct`/atraso. Sem as tabelas da Kaguya a lista vem vazia. A lista "Nutrição" é achada por nome **exato** (não por prefixo), a criação usa `pg_advisory_xact_lock` e falha fechado, `/stats` e `/report` leem só com SELECT (`read_only=True`, janela do período) e `gcal_sync` nunca espelha tarefas dessa lista no Google Calendar (privacidade, FR-015). |
| `tools_stats.py` | Fatia 3: `get_stats(days)` (Top Safe Foods, Termômetro Gentil, janelas de apetite, linha do tempo multifatorial, suplementação, hidratação, peso, fases) e `get_consultation_report(days, fmt)` (Markdown ou JSON, 1–90 dias). `tools.py` ganhou `difficult_meal_support` e re-exporta stats e experimentos. |
| `habit_provider.py` | Fonte `maomao_day` do hábito "Fechar o dia" da Kaguya: refeição registrada + estresse ou cansaço respondido. Só sai a data, nenhum dado de saúde. |
| `reminders.py` | Lembrete de suplemento (job `maomao_supplement_reminders`, a cada minuto, janela de 15 min, 1 por dia). |
| `toolset.py` | `TOOLS` do domínio MCP `maomao` (no agregado viram `maomao_*`). Sem `*args`/`**kwargs`. |

Rotas: `webapp/backend/routers/nutrition.py` → `/api/maomao/*` (todas com sessão; dado de saúde nunca é público).

## Tools MCP (Hermes)

`get_today_summary`, `set_daily_state`, `log_meal`, `log_meal_from_photo`, `set_meal_digestive_feedback`, `log_symptom`, `list_supplements`, `log_supplement`, `unlog_supplement`, `create_supplement`, `set_bottle`, `list_bottles`, `log_hydration`, `log_weight`, e da Fatia 2: `suggest_safe_meal` (somente leitura), `update_freezer_stock`, `send_shopping_to_nami`; da Fatia 3: `difficult_meal_support` e `get_consultation_report` (ambas somente leitura). Os experimentos semanais pelo chat usam as tools da Kaguya (`kaguya_*_experiment`) na lista "Nutrição".

## Regras que não se negociam

- Sintoma é **independente de refeição** e nunca culpa um alimento: `is_confounded_day` marca dia de crise/sensível, sono ruim, estresse ou cansaço altos.
- Hidratação (por garrafa × quantidade) e peso são **opcionais e sem meta**: sem percentual, barra, comparação com ideal ou lembrete de peso. O volume fica gravado no registro (editar a garrafa não muda o histórico).
- Suplemento: toggle de 1 toque; desmarcar não registra falha; lembrete fora da janela simplesmente não sai.
- Fuso: datas locais `America/Sao_Paulo` (`today_local`); nunca `CURRENT_DATE`/`date.today()`.
- Freezer: a baixa automática **nunca bloqueia** o registro da refeição (sem estoque cadastrado = não faz nada) e nunca passa de zero. Aviso de Comida Segura acabando é convite gentil ("Quando der, vale repor"), sem `--ds-danger`.
- Compras: `preview_shopping_list` soma ingredientes sem duplicar (mesmo nome+unidade somam); refeições planejadas contam as porções que usam, receitas avulsas e o Kit Salva-Vidas contam uma receita inteira.
- Fatia 3: nada de sequência, percentual punitivo, meta de suplemento/água, "alimento proibido" ou sintoma atribuído a alimento isolado (`build_multifactor_timeline` marca `confounded`; o relatório diz que não atribui causa). Relatório e textos passam por `has_forbidden_copy`.
- Textos fixos passam por `has_forbidden_copy` nos testes (`tests/agents/test_maomao_pure.py`).

## Variáveis de ambiente

`GEMINI_API_KEY`, `MAOMAO_VISION_MODEL` e `MAOMAO_IMPORT_MODEL` (opcionais), `MAOMAO_ATTACHMENTS_BUCKET` ou `KURISU_ATTACHMENTS_BUCKET`, `GCP_CREDENTIALS_JSON`/`GCP_PROJECT_ID` (as mesmas do Caderno).

## Testes

```bash
pytest tests/agents/test_maomao_pure.py            # sem banco (inclui a Fatia 3 pura)
DATABASE_URL=postgresql://... pytest tests/agents/test_maomao_tools.py   # cria e apaga um banco temporário
```
