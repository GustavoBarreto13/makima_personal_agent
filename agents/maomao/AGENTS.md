# Maomao — Nutrição e cuidado alimentar (spec 084)

**Maomao** (*Kusuriya no Hitorigoto*): olhar calmo de boticária sobre como o corpo reage ao que se come. Pensada para **Doença de Crohn e subalimentação**. Princípio: *nutrir com segurança, sem pressão* — qualquer porção conta, nunca há streak, culpa, meta, `--ds-danger` nem "alimento proibido". Requisito transversal: [`AGENTS.md` raiz § Acessibilidade cognitiva](../../AGENTS.md).

Spec, plano, contratos e tarefas: [`specs/084-agente-nutricao/`](../../specs/084-agente-nutricao/).

## Estado da implementação

| Fatia | Situação |
|---|---|
| 1 · Núcleo diário (US1–US4, US9) | **Pronta**: backend (tools, MCP, rotas, lembrete, testes) e frontend (`webapp/frontend/src/pages/maomao/`: Hoje e Diário, arte `herbario`, rota `/maomao`). Falta o card no Hub (T045). |
| 2 · Marmitas, receitas, Nami | Só as tabelas (`maomao_recipes`, `maomao_freezer_stock`); tools pendentes. |
| 3 · Experimentos, psicogastro, padrões | Pendente. |

## Arquivos

| Arquivo | Papel |
|---|---|
| `schema_pg.sql` / `schema.py` | Tabelas `maomao_*` (idempotente; `ensure_schema()` no 1º acesso). Migração: `python -m scripts.migrate_maomao`. |
| `models_pure.py` | Regras puras: validações, fase do intestino, bloco nutrido, anti-fobia (`is_confounded_day`), volume por garrafa, guarda de tom (`has_forbidden_copy`), janela do lembrete. |
| `tools.py` | Dia, refeições, sintomas, suplementos, garrafas, hidratação, peso e foto. Retornam `{"status": "ok"\|"error", ...}`. |
| `attachments.py` | Foto no GCS privado (`MAOMAO_ATTACHMENTS_BUCKET`, reserva `KURISU_ATTACHMENTS_BUCKET`), dedup SHA-256, só imagem. |
| `vision.py` | Gemini Vision (`MAOMAO_VISION_MODEL`, padrão `gemini-2.5-flash`) com `response_schema`. Falha da IA nunca bloqueia salvar. |
| `bridges.py` | Ponte **somente leitura** com a Violet (emoções do dia). Nami e Kaguya entram na Fatia 2/3. |
| `reminders.py` | Lembrete de suplemento (job `maomao_supplement_reminders`, a cada minuto, janela de 15 min, 1 por dia). |
| `toolset.py` | `TOOLS` do domínio MCP `maomao` (no agregado viram `maomao_*`). Sem `*args`/`**kwargs`. |

Rotas: `webapp/backend/routers/nutrition.py` → `/api/maomao/*` (todas com sessão; dado de saúde nunca é público).

## Tools MCP (Hermes)

`get_today_summary`, `set_daily_state`, `log_meal`, `log_meal_from_photo`, `set_meal_digestive_feedback`, `log_symptom`, `list_supplements`, `log_supplement`, `unlog_supplement`, `create_supplement`, `set_bottle`, `list_bottles`, `log_hydration`, `log_weight`.

## Regras que não se negociam

- Sintoma é **independente de refeição** e nunca culpa um alimento: `is_confounded_day` marca dia de crise/sensível, sono ruim, estresse ou cansaço altos.
- Hidratação (por garrafa × quantidade) e peso são **opcionais e sem meta**: sem percentual, barra, comparação com ideal ou lembrete de peso. O volume fica gravado no registro (editar a garrafa não muda o histórico).
- Suplemento: toggle de 1 toque; desmarcar não registra falha; lembrete fora da janela simplesmente não sai.
- Fuso: datas locais `America/Sao_Paulo` (`today_local`); nunca `CURRENT_DATE`/`date.today()`.
- Textos fixos passam por `has_forbidden_copy` nos testes (`tests/agents/test_maomao_pure.py`).

## Variáveis de ambiente

`GEMINI_API_KEY`, `MAOMAO_VISION_MODEL` (opcional), `MAOMAO_ATTACHMENTS_BUCKET` ou `KURISU_ATTACHMENTS_BUCKET`, `GCP_CREDENTIALS_JSON`/`GCP_PROJECT_ID` (as mesmas do Caderno).

## Testes

```bash
pytest tests/agents/test_maomao_pure.py            # sem banco
DATABASE_URL=postgresql://... pytest tests/agents/test_maomao_tools.py   # cria e apaga um banco temporário
```
