# AGENTS.md — notifications/

## O que é

Pacote compartilhado da **Central de Avisos** (spec 078): persiste e roteia tudo o que os agentes enviam ao usuário (digests, lembretes, alertas e newsletters da Lucy), servindo tanto o `scheduler/` (grava e decide canais) quanto o `webapp/` (leitura, arquivo, canais e remetentes).

---

## Arquivos

| Arquivo | Papel |
|---|---|
| `schema_pg.sql` | DDL das 3 tabelas (`notifications`, `notification_prefs`, `newsletter_senders`) |
| `schema.py` | `ensure_schema()` — cria/garante as tabelas sob demanda com lock consultivo |
| `kinds.py` | Catálogo `KINDS` (19 tipos: `kaguya_digest`, `kaguya_review_reminder`, `reminder`, `akane_em_cartaz`, `lucy_digest`, `newsletter`, `violet_weekly_review`, `violet_carta` (chegada da carta para o futuro, sem o texto), `nami_budget_alert`, `nami_recurring`, `nami_monthly_report`, `makima_semana`, `makima_pendencia`, `infra_alerta`, `nami_compra_detectada`, `kurisu_leitura`, `kurisu_rag_qualidade`, `kurisu_rag_desempenho`, `system` — os dois `kurisu_rag_*` são avisos do RAG local, spec 085, sem canal extra por padrão) + `VALID_CHANNELS` |
| `store.py` | CRUD puro sobre `agents.db`: `record()`, `list_()`, `get()`, `set_state()`, `bulk()`, `unread_count()`, `purge()`, `dedup_exists()`, `id_by_dedup()` |
| `prefs.py` | `channels_for(kind)`, `list_prefs()`, `set_channels()` — precedência: tabela `notification_prefs` > `channels` fixo do catálogo > envs (`NOTIFY_LONG_CHANNELS` / `NOTIFY_DEFAULT_CHANNELS`) |
| `sanitize.py` | `sanitize()` via `nh3` (`telegram_html` ou `html` rico de newsletter — imagens movidas para `data-src`, tracking pixels 0/1px removidos), `to_plain()` e `to_summary()` |
| `newsletter.py` | `parse_list_unsubscribe()`, `upsert_sender()`, `list_senders()`, `set_hidden()`, `unsubscribe()` (descadastro one-click RFC 8058 (`is_safe_https_url()` anti-SSRF; sem one-click devolve link para abrir no navegador)) |

---

## Armazenamento e retenção

O schema detalhado (colunas, tipos, índices) fica em [`docs/referencia/POSTGRES.md`](../docs/referencia/POSTGRES.md).

- **Política de limpeza (`store.py::purge`):** executada diariamente às 03:30 pelo job `notifications_purge` (`scheduler/`). Arquiva só **lembretes** (`reminder`, `kaguya_review_reminder`) **lidos** há mais de 7 dias e apaga **arquivados** há mais de 180 dias; digests e newsletters ficam até o usuário arquivar.

---

## Integrações

- **Scheduler (`scheduler/notify_channels.py`):** `send_notification(..., kind=..., dedup_key=...)` grava o aviso na central (`store.record()`, best-effort; `NOTIFY_INBOX=false` desativa) e resolve canais extras por `prefs.channels_for(kind)`.
- **Lucy (`agents/lucy/`):** newsletters detectadas recebem sub-tag `Knowledge/Newsletter`, registram remetente em `newsletter_senders` e entram com `kind="newsletter"`, `body_format="html"`.
- **Webapp (`webapp/`):** router `/api/notifications/*` (`webapp/backend/routers/notifications.py`) e UI `/avisos/*` (`webapp/frontend/src/pages/avisos/`).

## Tipos da spec 082 e `source_ref`

`makima_semana` (longo), `makima_pendencia`, `infra_alerta`, `nami_compra_detectada`, `kurisu_leitura` entram no catálogo
(`kinds.py`) e aparecem sozinhos na tela de Canais. `send_notification(..., source_ref=)` grava a origem do aviso (nome do
cron/rota do Hermes); é por ela que "Conversar sobre isso" acha a sessão do Hermes. `store.id_by_dedup(chave)` devolve o id
de um aviso já gravado. Quem escreve esses avisos é o Hermes, pela tool `enviar_aviso` (`agents/avisos/`).
