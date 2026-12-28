# AGENTS.md — notifications/

## O que é

Pacote compartilhado da **Central de Avisos** (spec 078): persiste e roteia tudo o que os agentes enviam ao usuário (digests, lembretes, alertas e newsletters da Lucy), servindo tanto o `scheduler/` (grava e decide canais) quanto o `webapp/` (leitura, arquivo, canais e remetentes).

---

## Arquivos

| Arquivo | Papel |
|---|---|
| `schema_pg.sql` | DDL das 5 tabelas (`notifications`, `notification_deliveries`, `notification_prefs`, `notification_device_prefs`, `newsletter_senders`) |
| `schema.py` | `ensure_schema()` — cria/garante as tabelas sob demanda com lock consultivo |
| `kinds.py` | Catálogo `KINDS` (20 tipos: `kaguya_digest`, `kaguya_review_reminder`, `reminder`, `akane_em_cartaz`, `lucy_digest`, `newsletter`, `violet_weekly_review`, `violet_carta` (chegada da carta para o futuro, sem o texto), `nami_budget_alert`, `nami_recurring`, `nami_monthly_report`, `makima_semana`, `makima_pendencia`, `infra_alerta`, `nami_compra_detectada`, `nami_weekly_review`, `kurisu_leitura`, `kurisu_rag_qualidade`, `kurisu_rag_desempenho`, `system` — os dois `kurisu_rag_*` são avisos do RAG local, spec 085, sem canal extra por padrão) + `VALID_CHANNELS` |
| `store.py` | CRUD puro sobre `agents.db`: `record()`, `list_()`, `get()`, `set_state()`, `bulk()`, `unread_count()`, `purge()`, `dedup_exists()`, `id_by_dedup()` |
| `prefs.py` | `channels_for(kind)`, `list_prefs()`, `set_channels()` — precedência: tabela `notification_prefs` > `channels` fixo do catálogo > envs (`NOTIFY_LONG_CHANNELS` / `NOTIFY_DEFAULT_CHANNELS`) |
| `withdraw.py` | `withdraw(subject)`: tira dos celulares o aviso de um item já resolvido. Vai só o número do item (spec 100) |
| `desktop.py` | `claim(device_id)`: avisos novos para um computador, uma vez cada, com botões (spec 093) |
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

`makima_semana` (longo), `makima_pendencia`, `infra_alerta`, `nami_compra_detectada`, `nami_weekly_review`, `kurisu_leitura` entram no catálogo
(`kinds.py`) e aparecem sozinhos na tela de Canais. `send_notification(..., source_ref=)` grava a origem do aviso (nome do
cron/rota do Hermes); é por ela que "Conversar sobre isso" acha a sessão do Hermes. `store.id_by_dedup(chave)` devolve o id
de um aviso já gravado. Quem escreve esses avisos é o Hermes, pela tool `enviar_aviso` (`agents/avisos/`), menos `nami_compra_detectada`:
esse é da própria Nami (`agents/nami/inbox_push.py`, spec 092) e está fora da lista do Hermes.

**Aviso com botões** (`push_data` + `push_data_only=True`): o app desenha. O envelope é sempre `kind: "task_actions"`, para o app antigo também mostrar.

**Privacidade na tela bloqueada:** o push dos agentes `nami`, `violet` e `lucy` sai como privado (`_PRIVATE_CHANNELS` em
`scheduler/notify_channels.py`), e o app mantém isso ao redesenhar. O Android esconde título e texto se o aparelho estiver ajustado para
ocultar conteúdo sensível na tela bloqueada; com o ajuste em "mostrar tudo", ele mostra.

## Um aviso por assunto e por aparelho (specs 100 e 103)

- **Assunto:** passe `subject` (`task:42`) quando o aviso é de um item. Resolver o item em qualquer lugar chama `withdraw(subject)` e o aviso some dos outros aparelhos. Falha conhecida: conta paga pelo site ainda não retira o aviso `nami_due`.
- **Lembrar depois:** repete uma vez só. Depois disso o aviso fica na Central, sem insistir.
- **Por aparelho:** `prefs.muted_devices` junta o tipo desligado, o silêncio até uma hora e "Receber avisos" desligado. Nenhum aviso vai para outro canal no lugar.
- **Só no aparelho em uso:** o celular espera 5 minutos quando o computador foi usado há menos de 2 (`store.hold`), e o contrário também. Lembrete com hora marcada nunca espera. Sem computador ativo, tudo chega ao celular.
