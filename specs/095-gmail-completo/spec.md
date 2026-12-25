# Feature Specification: Gmail completo no Hermes (Lucy)

Renumerada de 085 para 095 em 25/12/2026 (085 já era do RAG local).

**Feature Branch**: `095-gmail-completo` (escrita no branch `docs/spec-085-gmail-completo`)

**Created**: 2026-12-11

**Status**: Planejada (nada implementado; plano em `plan.md`, tarefas em `tasks.md`; tarefa-mãe na Kaguya: #858, lista "Makima Project")

**Input**: "O Hermes tem conector com Gmail?" → hoje ele só chega ao e-mail pela Lucy (`/mcp/lucy`, IMAP + senha de app, somente leitura). O usuário quer poder dizer *"lê meus e-mails e vê o que tem no convite de hoje"*, ler anexos e, no fim, agir na caixa de entrada, tudo com segurança.

## Contexto (o que existe hoje, confirmado no código em 11/12/2026)

- `agents/lucy/toolset.py` expõe 4 tools: `fetch_recent_emails`, `search_emails`, `get_email`, `preparar_digest_lucy`.
- `gmail_imap._extract_body` e `_extract_html` **ignoram anexos** (`Content-Disposition: attachment`). O Hermes nem sabe que existe anexo.
- Convites do Google Calendar trazem os dados em `text/calendar` (.ics); hoje só o texto solto do HTML aparece.
- `_connect()` faz `select("inbox")`: e-mail arquivado ou em Junk não abre por UID.
- `search_emails` só filtra por `FROM`/`SUBJECT` (sem corpo, data, anexo, não lido, label; acentos frágeis).
- Não há nenhuma tool de escrita (rotular, arquivar, rascunho, enviar, responder convite). A skill `lucy-email` e o `agents/lucy/AGENTS.md` tratam isso como regra estrutural.
- Nada liga o e-mail a Kaguya (tarefa), Calendar (evento), Komi (pessoa), Nami/Kaguya (fatura) ou Kurisu (nota).
- A classificação do digest usa só 500 caracteres de snippet e não sabe se há anexo.

## User Scenarios & Testing

### User Story 1 - "Vê o convite de hoje" (Priority: P1)

Pergunto ao Hermes *"lê meus e-mails e vê o que tem no convite de hoje"* e ele responde com título, data e hora (UTC-3), local, link da videochamada, organizador e participantes do convite, dizendo também se já está no meu Google Calendar.

**Why this priority**: é o pedido que motivou a spec e o menor caminho até valor.

**Independent Test**: com um convite real do Google e outro do Outlook na caixa, `listar_convites()` devolve os dois com horário correto em America/Sao_Paulo; um convite cancelado (`METHOD:CANCEL`) vem marcado como cancelado.

**Acceptance Scenarios**:
1. **Given** um convite do Google Calendar recebido hoje, **When** peço o convite de hoje, **Then** vejo título, início/fim, local, link do Meet, organizador e `PARTSTAT` dos participantes.
2. **Given** um convite que já está no Calendar, **When** o Hermes cruza com `list_events_today`, **Then** ele diz que já está na agenda e não oferece criar de novo.
3. **Given** um convite que não está no Calendar, **When** o Hermes apresenta, **Then** oferece criar o evento e só cria depois do meu "sim".
4. **Given** um convite de evento com fuso diferente (`TZID`), **When** é lido, **Then** o horário sai convertido para America/Sao_Paulo.

### User Story 2 - Ler anexos (Priority: P1)

Peço *"o que diz o PDF desse e-mail?"* e o Hermes lista os anexos de cada e-mail e lê o conteúdo de PDF, imagem, texto e `.ics`.

**Independent Test**: um e-mail com PDF de texto, outro com PDF escaneado e outro com imagem retornam texto extraído; um `.exe` e um arquivo de 30 MB são recusados com mensagem clara.

**Acceptance Scenarios**:
1. **Given** um e-mail com 2 anexos, **When** abro o e-mail, **Then** vejo a lista (índice, nome, tipo, tamanho) mesmo sem ler o conteúdo.
2. **Given** um PDF com texto, **When** peço `ler_anexo`, **Then** recebo o texto extraído, truncado em ~20 mil caracteres com `truncado: true`.
3. **Given** um PDF escaneado ou uma foto de boleto, **When** peço a leitura, **Then** o Gemini extrai o texto e os valores.
4. **Given** um boleto/fatura em anexo, **When** peço `extrair_dados_anexo`, **Then** recebo `{tipo, valor, vencimento, beneficiario, linha_digitavel}`.
5. **Given** o mesmo anexo lido duas vezes, **When** a segunda leitura roda, **Then** vem do cache (sem nova chamada ao Gemini).

### User Story 3 - Achar qualquer e-mail (Priority: P1)

Busco por palavra no corpo, remetente, data, "não lidos", "com anexo" ou label, incluindo e-mails já arquivados.

**Independent Test**: `search_emails("fatura", com_anexo=True, desde="2026-12-01")` acha um e-mail arquivado (fora da inbox); busca com acento ("cobrança") funciona.

**Acceptance Scenarios**:
1. **Given** um e-mail arquivado, **When** busco por ele, **Then** aparece e abre por `msgid` estável.
2. **Given** "e-mails de hoje", **When** o Hermes usa `emails_do_dia()`, **Then** "hoje" é a data local de America/Sao_Paulo, não UTC.
3. **Given** uma conversa com várias mensagens, **When** peço `ler_conversa`, **Then** vejo a thread inteira em ordem.

### User Story 4 - Arrumar a caixa sem risco (Priority: P2)

Peço *"arquiva esse e rotula como Finance"* ou *"marca como lido"* e o Hermes faz, sem nunca apagar nada.

**Independent Test**: após o comando, o Gmail mostra a label e o e-mail fora da inbox, ainda em "Todos os e-mails".

**Acceptance Scenarios**:
1. **Given** um e-mail, **When** peço para rotular, **Then** só labels da lista fechada (10 categorias + `Knowledge/Newsletter`) são aceitas.
2. **Given** qualquer pedido, **When** envolve excluir ou esvaziar a lixeira, **Then** o Hermes recusa: não existe tool para isso.
3. **Given** um cron (`digest-lucy`) ou webhook, **When** tenta chamar uma tool de escrita, **Then** o servidor `lucy_acoes` nem está disponível para ele.

### User Story 5 - Responder e enviar com confirmação (Priority: P2)

Peço *"responde dizendo que confirmo presença"*. O Hermes cria um rascunho ou mostra a prévia completa e só envia depois de eu confirmar.

**Independent Test**: `preparar_envio` devolve prévia + token; `confirmar_envio` com token inexistente ou expirado (15 min) não envia; o 11º envio do dia é recusado.

**Acceptance Scenarios**:
1. **Given** um pedido de resposta, **When** o Hermes prepara, **Then** nada é enviado e eu vejo destinatários, assunto e corpo.
2. **Given** a prévia, **When** respondo "sim" na mensagem seguinte, **Then** o envio acontece uma vez e fica registrado em `lucy_acoes_log`.
3. **Given** destinatário que nunca recebeu e-mail meu, **When** preparo o envio, **Then** o Hermes pede uma segunda confirmação.
4. **Given** um convite, **When** peço para aceitar/recusar, **Then** o RSVP segue o mesmo fluxo de confirmação.

### User Story 6 - E-mail vira ação nos outros agentes (Priority: P2)

Do e-mail saem tarefa, evento, lembrete de fatura, vínculo com a pessoa e nota, sempre propostos antes de gravar.

**Acceptance Scenarios**:
1. **Given** um e-mail com ação "responder/agir", **When** peço, **Then** o Hermes propõe uma tarefa na Kaguya com prazo e o `msgid` do e-mail na descrição.
2. **Given** um boleto em PDF, **When** peço, **Then** o Hermes cria o lembrete de pagamento (`create_expense_reminder`) com valor e vencimento e **não** lança despesa.
3. **Given** um remetente conhecido, **When** confirmo, **Then** o e-mail vincula à pessoa na Komi (regra 0/1/2+) e aparece na Memória dela.

### User Story 7 - Acompanhamento e digest melhores (Priority: P3)

O digest da manhã destaca convites do dia, prazos tirados de anexos e e-mails com anexo importante. Posso perguntar "o que enviei e ninguém respondeu?".

**Acceptance Scenarios**:
1. **Given** um convite para hoje, **When** o `digest-lucy` roda, **Then** ele aparece na seção de ação imediata.
2. **Given** um e-mail meu enviado há 3+ dias sem resposta, **When** peço `emails_sem_resposta`, **Then** ele aparece com sugestão de tarefa "aguardando".

### Edge Cases

- Convite recorrente (`RRULE`) e convite de dia inteiro (`DTSTART;VALUE=DATE`).
- E-mail só com HTML, HTML com `<script>/<style>` e texto oculto (prompt injection).
- Anexo com nome em RFC2047 / UTF-8, anexo sem nome, anexo inline (imagem de assinatura) que não deve poluir a lista.
- PDF protegido por senha ou corrompido; anexo acima do limite; tipo proibido (executável, zip).
- Gemini indisponível ou sem `GEMINI_API_KEY`: o PDF com texto ainda funciona, o escaneado devolve erro amigável.
- Conexão IMAP caindo no meio (reaproveitar `_with_retry`).
- Pessoa com 2+ matches na Komi: pedir desambiguação, nunca vincular sozinho.

## Requirements

### Functional Requirements

- **FR-001**: Buscas e aberturas devem enxergar toda a conta (inclui arquivados), com identificador estável (`X-GM-MSGID`); UID da inbox continua aceito.
- **FR-002**: `search_emails` aceita texto livre (corpo, assunto, remetente), `desde`, `ate`, `so_nao_lidos`, `com_anexo` e `label`, com suporte a acentos.
- **FR-003**: `get_email` devolve também `to`, `cc`, `message_id`, `in_reply_to`, `thread_id`, `labels`, `lido`, `anexos` e `convite`.
- **FR-004**: Convites `.ics` são interpretados (título, início/fim em America/Sao_Paulo, local, organizador, participantes e `PARTSTAT`, `METHOD`, `STATUS`, `RRULE`, link de videochamada), inline ou como anexo.
- **FR-005**: `listar_convites(dia)` lista os convites de um dia, deduplicados pelo `UID` do evento.
- **FR-006**: `ler_anexo` extrai texto de texto puro, `.ics`, PDF (texto) e imagem/PDF escaneado (Gemini multimodal), com limites de tamanho/páginas/caracteres e tipos proibidos.
- **FR-007**: `extrair_dados_anexo` devolve campos estruturados de boleto/fatura/nota.
- **FR-008**: Resultado de anexo é cacheado por sha256 (TTL 30 dias).
- **FR-009**: `ler_conversa` devolve a thread inteira em ordem cronológica.
- **FR-010**: A classificação do digest recebe a existência/tipo dos anexos e um snippet maior; `lucy_emails` ganha `has_attachment` e `attachments`.
- **FR-011**: Ações de baixo risco (marcar lido/não lido, estrelar, rotular com lista fechada, arquivar) ficam num domínio MCP separado, `lucy_acoes`, **inacessível a cron e webhook**.
- **FR-012**: Nenhuma tool exclui, esvazia lixeira ou encaminha automaticamente.
- **FR-013**: `criar_rascunho` grava em `[Gmail]/Drafts` sem enviar.
- **FR-014**: Envio exige dois passos no servidor (`preparar_envio` → token de 15 min → `confirmar_envio`), com limite diário, limite de destinatários, sem `bcc`, confirmação extra para destinatário novo, e log em `lucy_acoes_log`.
- **FR-015**: RSVP de convite segue o mesmo fluxo de confirmação do envio.
- **FR-016**: Todo texto vindo de e-mail/anexo volta marcado como `conteudo_externo: true`; a skill manda tratá-lo como dado.
- **FR-017**: Integrações propostas (não automáticas): convite→Calendar (`create_event`), e-mail→tarefa (`create_task`), fatura→lembrete (`create_expense_reminder`), remetente→Komi (`link_people`, `komi_provider.py`, `entity_type="email_thread"`), e-mail→nota (`criar_nota`).
- **FR-018**: `digest-lucy` destaca convites do dia e prazos de anexos; continua só leitura.
- **FR-019**: Toda tool nova nunca levanta exceção: devolve `{"status":"error","message":...}`.

### Key Entities

- **Mensagem**: `msgid` (X-GM-MSGID), `uid` (da inbox, opcional), `thread_id`, remetente, destinatários, assunto, data, labels, lido, anexos, convite.
- **Anexo**: índice, nome, tipo MIME, tamanho, inline?, sha256, texto extraído (cache).
- **Convite**: `uid_evento`, título, início, fim, dia_inteiro, local, organizador, participantes, método, status, recorrência, link de videochamada.
- **Envio pendente** (`lucy_envios_pendentes`): token, destinatários, assunto, corpo, anexos, expira_em.
- **Log de ação** (`lucy_acoes_log`): quando, ação, alvo, resultado (sem corpo do e-mail).
- **Cache de anexo** (`lucy_attachment_cache`): sha256, texto, criado_em.

## Success Criteria

- **SC-001**: A frase "lê meus e-mails e vê o que tem no convite de hoje" retorna o convite correto (data/hora/local/link) numa única conversa, com um convite real do Google.
- **SC-002**: PDF de texto, PDF escaneado e imagem retornam conteúdo útil; anexo proibido ou grande é recusado com mensagem clara.
- **SC-003**: Um e-mail arquivado é encontrado e aberto.
- **SC-004**: Nenhum e-mail sai sem passar por `preparar_envio` + confirmação; testes provam token ausente/expirado/limite.
- **SC-005**: O cron `digest-lucy` não enxerga `lucy_acoes` (verificado com `hermes mcp test` e teste manual).
- **SC-006**: Zero regressão nos testes `tests/agents/test_lucy_*.py` existentes.

## Fora de escopo

- OAuth/Gmail API (decisão: continuar com IMAP + senha de app).
- Excluir e-mail, esvaziar lixeira, encaminhar sozinho, regras/filtros do Gmail.
- Tela do webapp para a Lucy (não existe hoje; fica para spec própria).
- Ler anexos Word/Excel na primeira onda (opcional, segunda onda: `python-docx`/`openpyxl`).

## Decisões em aberto (resolver na implementação, padrão entre parênteses)

- RSVP por e-mail iMIP (SMTP) ou pelo Google Calendar? (iMIP primeiro.)
- Limite diário de envios (10).
- DOCX/XLSX já na primeira onda? (não.)
