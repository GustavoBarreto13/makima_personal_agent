# Tasks: Gmail completo no Hermes (Lucy)

**Spec**: `spec.md` · **Plano**: `plan.md` · Marcador `[P]` = pode andar em paralelo (arquivos diferentes). `[US#]` = história da spec.

## Fase 0 — Preparação

- [ ] T001 Conferir em `hermes_cli/tools_config.py` (dentro do container) se o `cron` aceita allowlist de MCP (`explicit_mcp_servers`); anotar o resultado em `plan.md`.
- [ ] T002 [P] Adicionar `pypdf` ao `requirements.txt` (comentado com a spec 085).
- [ ] T003 [P] Juntar fixtures de teste em `tests/agents/fixtures/lucy/`: `.ics` do Google (inline e anexo), do Outlook, cancelado, recorrente, dia inteiro, com `TZID`; PDF de texto; imagem; e-mail só HTML com `<script>`.

## Fase 1A — Ler a caixa inteira e os convites (P1)

- [ ] T010 [US3] `gmail_imap._connect(mailbox)` parametrizado; helper para abrir `[Gmail]/All Mail`.
- [ ] T011 [US3] Abrir/buscar por `X-GM-MSGID` (além do UID da inbox) em `get_email_full`; devolver sempre `msgid` e `uid`.
- [ ] T012 [US3] `search_emails(query, limit, desde, ate, so_nao_lidos, com_anexo, label)` montando `X-GM-RAW`; acentos em UTF-8; testes de montagem.
- [ ] T013 [US3] `emails_do_dia(data=None)` com "hoje" em America/Sao_Paulo.
- [ ] T014 [US3] Metadados ricos em `get_email`: `to`, `cc`, `message_id`, `in_reply_to`, `thread_id`, `labels`, `lido`.
- [ ] T015 [US3] Melhorar HTML→texto (remover `<script>/<style>`, `html.unescape`, preservar quebras/links); teste com texto oculto.
- [ ] T016 [US1] `agents/lucy/invites.py`: parser ICS em stdlib (unfold, `DTSTART/DTEND` com `TZID`/UTC/dia inteiro, `SUMMARY`, `LOCATION`, `ORGANIZER`, `ATTENDEE`+`PARTSTAT`, `METHOD`, `STATUS`, `RRULE`, link Meet/Zoom); datas em America/Sao_Paulo; doctests.
- [ ] T017 [US1] Detectar `text/calendar` inline **e** anexo `.ics` em `get_email` (campo `convite`).
- [ ] T018 [US1] Tool `listar_convites(dia=None)` com dedupe por `UID` do evento.
- [ ] T019 [US1] Registrar as tools novas em `agents/lucy/toolset.py`; reescrever a docstring do módulo.
- [ ] T020 `tests/agents/test_lucy_invites.py` e `test_lucy_search.py`.

## Fase 1B — Anexos, thread e classificação (P1/P2)

- [ ] T030 [US2] Listar anexos (`anexos`: índice, nome RFC2047, MIME, tamanho, inline?) ignorando assinaturas inline.
- [ ] T031 [US2] `agents/lucy/attachments.py`: leitura de texto/CSV/JSON/MD/`.ics`.
- [ ] T032 [US2] PDF com texto via `pypdf` (limite 30 páginas).
- [ ] T033 [US2] Imagem e PDF escaneado via Gemini multimodal (`Part.from_bytes`), reaproveitando `_gemini_json` e retry; erro amigável sem chave.
- [ ] T034 [US2] Limites e bloqueios: ≤ 10 MB, ≤ ~20 mil caracteres (`truncado`), executáveis/zip proibidos; paginação (`pagina=N`).
- [ ] T035 [US2] Cache `lucy_attachment_cache` por sha256 (TTL 30 dias) criado em `_ensure_tables`.
- [ ] T036 [US2] Tool `ler_anexo(uid, indice)`.
- [ ] T037 [US2] Tool `extrair_dados_anexo(uid, indice)` (Gemini JSON: tipo, valor, vencimento, beneficiário, linha digitável).
- [ ] T038 [US3] Tool `ler_conversa(uid)` (thread por `X-GM-THRID`).
- [ ] T039 Marcar `conteudo_externo: true` em todas as respostas com texto de e-mail/anexo.
- [ ] T040 [US7] `classify_emails`: enviar `tem_anexo`, nomes/tipos e resumo do convite; snippet de ~1500 caracteres só no payload do Gemini.
- [ ] T041 [US7] `lucy_emails`: colunas `has_attachment`, `attachments` (ALTER IF NOT EXISTS); `persist_classified` e `preparar_digest_lucy` passam a usá-las.
- [ ] T042 `tests/agents/test_lucy_attachments.py` (Gemini mockado) e extensão de `test_lucy_digest_hermes.py`.

## Fase 2A — Ações de baixo risco e rascunho (P2)

- [ ] T050 [US4] `agents/lucy/acoes.py`: `marcar_lido/nao_lido`, `estrelar`, `rotular` (lista fechada), `arquivar`; sem excluir.
- [ ] T051 [US4] `lucy_acoes_log` (criação sob demanda) e registro de cada ação (sem corpo do e-mail).
- [ ] T052 [US5] `criar_rascunho(para, assunto, corpo, em_resposta_a)` via IMAP `APPEND` em `[Gmail]/Drafts`, com `In-Reply-To`/`References`.
- [ ] T053 [US4] `agents/lucy/toolset_acoes.py` e `DOMAINS["lucy_acoes"]` em `mcp_servers/makima/registry.py`.
- [ ] T054 [US4] Bloco `mcp_servers.lucy_acoes` em `hermes/config.yaml` (conferir com `hermes config get`, sem imprimir token); garantir que cron e webhook não o usam.
- [ ] T055 [US4] Tools de escrita recusam chamadas de origem cron.
- [ ] T056 `tests/agents/test_lucy_acoes_guard.py` (lista fechada, recusa de excluir, recusa por origem).

## Fase 3A — Integrações via skills (P2)

- [ ] T060 [US1] Skill `lucy-email`: fluxo "convite de hoje" (`listar_convites` + `list_events_today` do Calendar; oferecer `create_event` com confirmação).
- [ ] T061 [US6] Skill: e-mail com ação "responder/agir" → propor `create_task` (Kaguya) com prazo e `msgid` na descrição.
- [ ] T062 [US6] Skill: boleto/fatura → `extrair_dados_anexo` → `create_expense_reminder`; nunca lança despesa.
- [ ] T063 [US6] `agents/lucy/komi_provider.py` (`LINK_TYPES`, `entity_type="email_thread"`) e uso de `link_people` com a regra 0/1/2+.
- [ ] T064 Reescrever o "Comportamento" da skill `lucy-email` (hoje diz "só 3 tools… recuse escrita") e a `digest-lucy`; copiar para o volume do Hermes (`docker cp` + `chown`).
- [ ] T065 `hermes/SOUL.md`: linha da Lucy na tabela de domínios.

## Fase 2B — Envio e RSVP com confirmação (P2, maior risco, por último)

- [ ] T070 [US5] `agents/lucy/smtp_gmail.py` (SMTP SSL `smtp.gmail.com:465`, mesma senha de app).
- [ ] T071 [US5] Tabela `lucy_envios_pendentes` e `preparar_envio(...)` → prévia + token (expira em 15 min).
- [ ] T072 [US5] `confirmar_envio(token)`: token único, não expirado, não usado; limites (≤ 10/dia, ≤ 5 destinatários, sem `bcc`); confirmação extra para destinatário novo; log.
- [ ] T073 [US5] Skill: obrigar mostrar a prévia e esperar "sim" na mensagem seguinte.
- [ ] T074 [US5] `responder_convite(uid, resposta)` por iMIP (`METHOD:REPLY`) com o mesmo fluxo; testar com convite real; fallback via Calendar se o Google não aceitar.
- [ ] T075 `tests/agents/test_lucy_acoes_guard.py`: token ausente/expirado/reutilizado, limite diário, `bcc`, destinatário novo.

## Fase 3B — Inteligência extra (P3)

- [ ] T080 [US7] `emails_sem_resposta(dias=3)` (varre `[Gmail]/Sent Mail`) + sugestão de tarefa "aguardando" (`waiting_person_id`).
- [ ] T081 [US7] Skill: "guarda isso" → `criar_nota` (Kurisu) na pasta `E-mails` com resumo e anexos extraídos.
- [ ] T082 [US7] `digest-lucy`: destacar convites do dia, prazos de anexos e e-mails com anexo importante (continua só leitura).

## Fase 4 — Robustez, docs e deploy

- [ ] T090 Timeouts e erros amigáveis em `ler_anexo`; nenhuma tool levanta exceção.
- [ ] T091 Job de purge (cache de anexos > 30 dias, envios pendentes expirados) em `scheduler/registry.py`, junto de `notifications_purge`.
- [ ] T092 Docs: `agents/lucy/AGENTS.md` (reescrever "Garantia de somente-leitura", tools, escopo), `mcp_servers/makima/AGENTS.md`, `hermes/AGENTS.md`, `docs/referencia/POSTGRES.md`, árvore do `AGENTS.md` raiz, `ROADMAP.md` (spec 085), `CHANGELOG.md` `[Unreleased]`.
- [ ] T093 Deploy: rebuild `makima-mcp` (+ scheduler), `hermes mcp test lucy` e `lucy_acoes`, recriar o Hermes (config nova), copiar skills para o volume.
- [ ] T094 Roteiro manual ponta a ponta (ver `plan.md` → Verificação), incluindo "o `digest-lucy` não enxerga `lucy_acoes`".
- [ ] T095 Rodar `tests/agents/test_lucy_*.py` inteiro e confirmar zero regressão.
