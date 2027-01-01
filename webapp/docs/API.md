# Referência da API

Todos os endpoints retornam JSON. Todos os endpoints `/api/*` exigem o cookie `makima_session`
válido (obtido via `/auth/login`) — sem ele a resposta é **HTTP 401**.

**Contrato de erros:**
- `400` — dado inválido ou regra de negócio (corpo: `{"detail": "mensagem"}`)
- `401` — cookie ausente, expirado ou inválido
- `422` — validação Pydantic falhou (corpo com erros por campo)
- `404` — recurso não encontrado

**Campos dos corpos (POST/PATCH/PUT):** este documento lista rota, método e regra de negócio, **não** cada campo do
corpo. A fonte única dos campos, tipos e valores padrão são os modelos Pydantic (`class ...Body(BaseModel)`) no topo de
cada `webapp/backend/routers/<domínio>.py`; com o servidor no ar, o esquema completo sai em `/openapi.json`. Assim a
doc não fica defasada a cada campo novo.

---

## Autenticação (`/auth/*`)

Rotas públicas — não exigem cookie.

| Método | Caminho | Descrição |
|---|---|---|
| `GET` | `/auth/login` | Inicia o fluxo Google OIDC. Redireciona para a tela de login do Google. Aceita `?next=/caminho` (opcional): só caminhos internos começando com `/` são aceitos (`//host` e URLs absolutas viram `/`, contra open redirect); o destino fica na sessão e é consumido em `/auth/callback`. |
| `GET` | `/auth/callback` | Google redireciona aqui após login. Valida o token, emite o cookie `makima_session` e redireciona para o `next` sanitizado guardado no login (ou `/`). |
| `GET` | `/auth/logout` | Apaga o cookie e redireciona para `/`. |
| `GET` | `/auth/me` | Retorna `{"email": "...", "name": "..."}` do usuário logado (cookie **ou** `Authorization: Bearer`), ou `401`. |

### Login do Makima Desktop (`/auth/desktop/*`, spec 093)

O programa do Windows abre o navegador e recebe um código de uso único em `127.0.0.1`. Detalhes: `specs/093-makima-desktop/contracts/auth.md`.

| Método | Caminho | Descrição |
|---|---|---|
| `GET` | `/auth/desktop/start` | Query `challenge`, `state`, `port`, `device_name?`. Leva ao Google; o `/auth/callback` devolve ao programa `code` ou `error` (`cancelled`, `denied`, `expired`). `400` fora do formato. |
| `POST` | `/auth/desktop/token` | Corpo `{code, verifier}`. Mesma resposta de `/auth/mobile`. O código vale 60 s e uma tentativa. `401` · `403`. |
| `POST` | `/auth/desktop/session` | Com `Bearer` de um aparelho `windows`. Devolve `{cookie: {name, value, max_age}}`, que deixa de valer quando o aparelho é desconectado. `401` · `403`. |

Renovar e sair usam `/auth/mobile/refresh` e `/auth/mobile/logout`. `/auth/logout` com o cookie do programa também desconecta o aparelho.

### Login do app Android (`/auth/mobile*`)

Rotas públicas (a prova de identidade é o ID token do Google ou o refresh token). Desligadas
(`503`) enquanto `GOOGLE_MOBILE_CLIENT_IDS` estiver vazia. O site **não** usa estas rotas — continua no cookie.
Planejamento e porquês: `docs/planos/app_android/`.

| Método | Caminho | Descrição |
|---|---|---|
| `POST` | `/auth/mobile` | Corpo `{id_token, device_name?}`. Valida o ID token do Google (assinatura, `aud` ∈ `GOOGLE_MOBILE_CLIENT_IDS`, e-mail verificado e igual a `ALLOWED_EMAIL`), cria o aparelho e devolve `{access_token, refresh_token, token_type:"Bearer", expires_in, device_id, user}`. `401` token inválido · `403` e-mail não autorizado · `503` não configurado. |
| `POST` | `/auth/mobile/refresh` | Corpo `{refresh_token}`. Troca o refresh por um **par novo** (rotativo: cada refresh vale uma vez; reapresentar um antigo revoga o aparelho). Expira após 90 dias sem uso. `401` se inválido/expirado/revogado. |
| `POST` | `/auth/mobile/logout` | Corpo `{refresh_token}`. Revoga o aparelho. Idempotente (`{"status":"ok"}` sempre). |

O token de acesso (30 min) vai em `Authorization: Bearer <token>` em qualquer rota `/api/*`
(`require_user` aceita bearer **ou** cookie). Salt próprio (`makima-mobile`): o cookie do site nunca vale como bearer.

---

## Aparelhos do app Android (`/api/devices/*`)

Todas exigem login (cookie ou bearer). Tabelas `mobile_devices` e `push_devices` (ver `docs/referencia/POSTGRES.md` §12.5.1).

| Método | Caminho | Descrição |
|---|---|---|
| `GET` | `/api/devices` | Aparelhos conectados `{devices:[{id,name,platform,created_at,last_used_at,current,accepts_items,accepts_push}], only_active}` — `current` marca o que fez a chamada. |
| `PATCH` | `/api/devices/{id}` | `{name?, accepts_items?, accepts_push?}` → inclui `previous` (spec 103). |
| `PUT` | `/api/devices/only-active` | `{on}`: avisar só no aparelho em uso. Vale para a conta toda. |
| `POST` | `/api/devices/active` | Marca a hora do último uso. Só grava com a opção acima ligada. `204`. |
| `GET` · `PUT` | `/api/devices/resume` | Onde a pessoa parou numa nota ou conversa (`kind`, `ref`, `position`). Item privado: `204` sem gravar. Some com 60 dias. |
| `POST` | `/api/devices/{id}/unlock` | Outro aparelho libera este para criar um código novo da Makima, por 10 minutos (spec 100). O próprio aparelho recebe `403`. |
| `POST` | `/api/devices/me/unlock/use` | Gasta essa permissão. `404` se não há. |
| `DELETE` | `/api/devices/{id}` | Desconecta o aparelho (revoga o acesso em até ~1 min). `404` se não for do usuário. |
| `GET` | `/api/devices/handoff` | "Continuar em outro aparelho" (spec 093): `{incoming:[{id,from_name,path,title}], sent:[{id,to_name,title,status}]}`. No navegador comum vêm vazias. |
| `POST` | `/api/devices/handoff` | Corpo `{to_device, path, title?}`. Envia uma tela, válida por 24 h. `404` se o destino não está conectado; `422` se não é uma tela. Com `{to_device, inbox_id}` envia um item da caixa de entrada (spec 103); `409` se o destino não recebe conteúdo; item privado chega sem título. O Android recebe um push sem o nome da tela. |
| `POST` | `/api/devices/handoff/{id}/{accept\|refuse\|reopen\|cancel\|save\|unsave}` | `save` deixa o conteúdo na caixa de entrada. Só o destino aceita, recusa e desfaz a recusa; só quem enviou cancela. `409` se já respondido ou vencido. |
| `POST` | `/api/devices/push` | Corpo `{fcm_token, device_name?}`. Registra/atualiza o token de push (idempotente — pode chamar a cada abertura). `201` `{status, id}`. |
| `DELETE` | `/api/devices/push/{id}` | Remove o registro de push. `404` se não existir. |

### Botões da notificação push (`/api/push/*`)

| Método | Caminho | Descrição |
|---|---|---|
| `POST` | `/api/push/action` | **Sem login**: a credencial é o token assinado de UM item (`makima-push-action`, 36 h) que veio no push. Corpo `{token, action}`. As ações dependem do tipo do token (tabela abaixo). |

O token carrega `{kind, id}` e só age no próprio tipo; ação de outro tipo responde `403`. Token antigo, `{task_id}`, continua valendo para tarefa.

| `kind` do token | Ações | Sucesso (`200`) |
|---|---|---|
| `task` | `complete` · `focus` · `snooze_1h` · `tomorrow` | `{status, message, undo, undo_token, undo_action}`. Concluir de novo devolve ok, sem repetir. Adiar move o bloco de tempo (`start_at`), e a data junto se era o mesmo dia; sem bloco, move `due_date`/`due_time` |
| `nami_inbox` (spec 092) | `nami_accept` · `nami_ignore` | `{status, message, undo: true, undo_token}` |
| `task_undo` (o `undo_token` da tarefa, spec 093) | `task_undo` | `{status, message}`. `409` se a tarefa mudou depois ou se já foi desfeita |
| `focus_undo` (spec 100) | `focus_undo` | Encerra o foco começado pelo aviso |
| `notice` (spec 100) | `open` · `snooze_notice` | Lembra depois, uma vez só. `open` só abre a tela |
| `notice_undo` | `notice_undo` | Cancela o "Lembrar depois" |
| `nami_undo` (o `undo_token` acima) | `nami_undo` | `{status, message, undo: false, undo_token: null}` |

Erros (`detail` pronto para mostrar): `400` ação inválida · `401` token inválido ou vencido · `403` token de outro tipo · `404` item não existe ·
`409` decidir no app (tarefa com subtarefas abertas; compra que virou pergunta, "Confira no app."; Desfazer de uma ação que já não é a última) ·
`503` falha passageira na compra, pode repetir.

**Compra da Nami.** Repetir o toque não lança duas vezes. Se a compra já foi resolvida do outro jeito, a resposta é `200` com "Já estava lançado"
ou "Já estava ignorado" e o `undo_token` certo. O botão nunca força um lançamento: possível repetido, possível conta cadastrada, "não entendi" e
compra sem cartão nem conta só se resolvem na tela, e o push deles sai sem botões.

Dados do push com botões: `{kind: "task_actions", task_id, token, actions, link, title, body, channel_id, private}`; a compra traz também `inbox_id` e
`actions: "nami_accept,nami_ignore"`. O `kind` é o mesmo dos lembretes (o contrato previa `nami_inbox`) porque o app já instalado só desenha esse:
sem atualizar, ele mostra o aviso sem botões. Em compra, `task_id` é só o número da notificação (de 1 bilhão em diante).

### Widgets da tela inicial (`/api/widgets/*`)

Respostas mínimas para o código nativo dos widgets (Kotlin + `RemoteViews`, `webapp/frontend/android/.../widgets/`). O widget roda **fora do WebView**
e não tem a sessão do app, então usa um **token próprio** (`webapp/backend/widget_auth.py`, salt `makima-widget`, 120 dias, atrelado ao aparelho:
revogar o aparelho derruba os widgets). Esse token **só vale neste prefixo** — não abre o resto da API, e os outros tokens não valem aqui.
As escritas de tarefa e hábito aceitam `Idempotency-Key`: o reenvio da fila do widget nunca grava duas vezes.
Só `POST /token` usa a sessão normal (o app chama ao abrir e renova). Limites: 30 tarefas, 7 dias de agenda.

| Método | Caminho | Descrição |
|---|---|---|
| `POST` | `/api/widgets/token` | **Sessão do app** (bearer com aparelho). Devolve `{token}`. `400` no site (sem aparelho). |
| `GET` | `/api/widgets/sources` | Visões, listas, filtros salvos (+ built-ins GTD) e tags do widget de tarefas, já no formato `source`; e `agenda`: as fontes da agenda `[{id,name,group,color,on}]` como na barra lateral do Calendário da Kaguya — `group` "Makima" ou "Google" (um item por calendário do Google), `color` `#RRGGBB`, `on` = visível lá. |
| `GET` | `/api/widgets/tasks?source=&space=&limit=` | `source`: `view:myday\|today\|next7\|inbox` · `project:<id>` · `filter:<id>` · `builtin:<chave>` · `tag:<nome>`. `{title,total,late,items:[{id,title,due,time,priority,late}],updated_at}`, atrasadas primeiro. `400` fonte desconhecida. |
| `POST` | `/api/widgets/tasks/{id}/complete` | Concluir (idempotente). Corpo opcional `{day, at}`: dia e hora do toque, para o envio atrasado cair no dia certo (`400` no futuro ou com mais de 7 dias). `409` se há subtarefas abertas (abrir o app); `404` inexistente. |
| `POST` | `/api/widgets/tasks/{id}/reopen` | Desfazer a conclusão. |
| `GET` | `/api/widgets/agenda?days=&sources=` | `days` 1–180 (padrão 30). `sources` = `tasks`, ids do hub (`nami,komi,frieren,violet,akane,marin,mai`) e `gcal:<id>` de **cada calendário do Google** (só os escolhidos; a escolha vale mesmo se o calendário estiver oculto no Calendário da Kaguya); **vazio = o que o Calendário da Kaguya mostra** (fontes e calendários visíveis nas prefs). `gcal` sozinho = todos os visíveis. `kinds` é obsoleto e ignorado. `overdue` (padrão `true`): inclui `overdue:[{id,title,due,time,priority}]` — tarefas abertas vencidas **antes de hoje**, mais antigas primeiro (até 50), como a Kaguya mostra em Hoje; compromisso (`type=event`) nunca atrasa; some se `tasks` estiver desmarcado. `{days:[{date,items:[{kind,title,time,end,loc,color,source,id}]}],errors,updated_at}` — só dias com itens (e hoje); `color` = `#RRGGBB` do calendário (pref da Kaguya, senão a cor nativa do Google); `kind` ∈ `task·event·birthday·bill·session·reading·diary`; compromisso da Kaguya (`type=event`) conta como `event`; Google sem os alertas de "Kaguya — Hábitos". Falha de uma fonte vira `errors` (ex.: `gcal`). |
| `POST` | `/api/widgets/calendars/{id}` | Corpo `{color?: "#RRGGBB", visible?: bool}`. Grava as **mesmas prefs do Calendário da Kaguya** (`calendar_prefs`; mudar aqui muda lá). `id`: `tasks` (fonte de tarefas), id do hub ou `gcal:<id>`. `400` cor inválida. É POST porque o `HttpURLConnection` do Android não envia PATCH. |
| `GET` | `/api/widgets/habits` | `{items:[{id,name,icon,color,consistency,recent_done,recent_total,done_today,week[7]}],today_index}`; `week` domingo → sábado com `done·miss·off·pending·future` (`off` = fora da agenda, inferido de `habit_schedules`). |
| `POST` / `DELETE` | `/api/widgets/habits/{id}/checkin` | Marcar / desmarcar **hoje** (fuso de São Paulo) ou o dia do toque: corpo opcional `{day, at}` no `POST`, `?day=` no `DELETE` (mesmos limites de `complete`). |
| `GET` | `/api/widgets/day` | Meu dia: `{priorities (até 3), more (até 10), more_count, tomorrow, updated_at}`, com a mesma regra do Hoje. Sem contagem de atraso. |
| `GET` | `/api/widgets/care` | Maomao: `{blocks, water_ml, bottles, updated_at}`. Nunca devolve comida, sintoma, fase, suplemento, peso ou emoção. |
| `POST` | `/api/widgets/care/meal` · `/care/water` | `{block, portion, day, at}` · `{bottle_id, quantity (1 ou 0.5), day, at}` → `{status, undo}`. Refeição já planejada só é confirmada. |
| `GET` | `/api/widgets/now` · `/focus` | Até três sugestões `{task_id, title, first_step, minutes, list}` e o foco em andamento, ou `null`. O foco traz `ends_at` e `break_ends_at` (nulo sem pausa); pausado, as duas ficam como antes da pausa, e o que falta é `ends_at - paused_at`. |
| `POST` | `/api/widgets/focus/start` · `/focus/{id}/pause` · `/resume` · `/finish` · `/leave` | Mesmas regras de `/api/tasks/focus/*`; `id` 0 é o foco em andamento. `409` se já há um. `/leave` (spec 112, corpo `{at}`): saiu do app com a trava ligada; encerra como `cancelled` na hora da saída e devolve `undo`, ou conclui, sem `undo`, se o foco já tinha chegado ao fim. |
| `GET` | `/api/widgets/continue?agents=&pinned=` | Até 4 obras `{agent, ref, title, progress, cover, action}`. |
| `POST` | `/api/widgets/continue/{agent}/{ref}/advance` | `{from}` → `{undo}`; `409` se o progresso já mudou. |
| `POST` | `/api/widgets/capture/parse` · `/capture` | Prévia e gravação da janela da Captura. `text` e `fields` podem ir juntos: `fields` (lista e dia do widget) só vale no que o texto não diz. |
| `POST` | `/api/widgets/undo` | `{kind, ref, before}` → `200`, ou `409 {current}` se o item mudou depois. |

`GET /tasks` aceita também `when`, `list_id`, `tag`, `saved`, `priority` e `space`; `GET /agenda` aceita `month=AAAA-MM`. Todo item de
saúde sai com `private: true` e **sem o título**. Quando algo muda no servidor, o push silencioso `widgets_changed` (no máximo
um por minuto, sem nomes nem valores; `webapp/backend/widget_signal.py`) manda os widgets se atualizarem.

### Caixa de entrada (`/api/inbox/*`, spec 099)

O que chegou de fora (link, texto ou arquivo) e espera decisão. Lógica em `webapp/backend/inbox_store.py`. Item privado mostra "Item protegido" e só vai para nota da pasta Privado ou refeição.

| Método | Caminho | Descrição |
|---|---|---|
| `GET` | `/api/inbox?status=open&before=` | `{items, has_more}`, sem o texto. |
| `GET` | `/api/inbox/{id}` | O item inteiro. |
| `POST` | `/api/inbox` | Com `Idempotency-Key`. `201`, ou `200 {existing}` se já existe. |
| `PATCH` | `/api/inbox/{id}` | `{title?, project_id?, private?}` → inclui `previous`. |
| `POST` | `/api/inbox/{id}/send` | `{to, fields}` → `{ref, href}`. |
| `POST` | `/api/inbox/{id}/archive` · `/delete` · `/undo` | `undo` volta o último passo; `409 {current}` se o destino mudou. |

Leituras ligadas a ela, sem gravar: `POST /api/finances/receipt/parse` (texto de recibo), `POST /api/finances/transactions/similar` (gasto parecido já lançado) e `GET /api/books/by-isbn/{isbn}`. `POST /api/hub/capture/parse` devolve `items`, com até 5 pedidos da mesma frase. `POST /api/chat/stream` aceita `images` (ids de anexo).

### Cópia para usar sem internet (`/api/offline/*`, spec 102)

Só para a sessão do app Android. A lista do que é copiado é fechada, em `webapp/backend/offline_catalog.py`; tela nova que deva funcionar sem internet entra ali.

| Método | Caminho | Descrição |
|---|---|---|
| `GET` | `/api/offline/manifest` | Por agente, cada endereço com a sua versão, e os arquivos. Agente com erro vem `{error: true}` e o app mantém o que tem. |
| `POST` | `/api/offline/batch` | `{paths}` (até 100) → `{entries: [{path, data}], gone}`. Endereço fora da lista: `400`. |
| `GET` | `/api/offline/index` | Índice da busca sem internet. |
| `GET` | `/api/idempotency/{key}` | `{state: done\|running\|unknown, response?}`. Só para a conta que usou a chave. |

**Edição feita sem internet**: o cabeçalho `X-Offline-Base: 1` e o campo `base.fields` levam o valor de antes de cada campo. Quem mudou um campo diferente é juntado; se os dois lados mudaram o mesmo, `409` com `detail: {conflict, fields, mine, theirs, message}` e nada é gravado (`offline_edits.py`).

### Escrita offline (`Idempotency-Key`)

O app enfileira escritas sem internet e reenvia depois. Nas rotas da lista de `webapp/backend/idempotency.py`, o cabeçalho
opcional `Idempotency-Key` faz o servidor devolver a **mesma resposta** (cabeçalho `Idempotent-Replay: true`) se a chave já
terminou antes, em vez de gravar de novo; `503` se outra requisição com a mesma chave ainda está em andamento. Sem o
cabeçalho nada muda. Tabela `idempotency_keys`.

---

## Health check

| Método | Caminho | Descrição |
|---|---|---|
| `GET` | `/api/healthz` | Rota pública. Retorna `{"status": "ok"}` se o servidor está no ar. |

---

## Finanças (`/api/finances/*`)

Todos os endpoints de finanças exigem autenticação. A maior parte chama as tools da Nami
(`agents/nami/`); os marcados com ★ executam SQL direto no banco (webapp-only).

### Transações

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/finances/transactions` | Lista transações de um período; filtro opcional por categoria/tipo e paginação (spec 043). Cada transação traz `people: [{id, name}]` vinculada (spec 014/047). | `?start_date=&end_date=&categoria=&tipo=&limit=&offset=` |
| `POST` | `/api/finances/transactions` | Cria uma transação (devolve 201). `person_ids` vincula pessoas do diretório da Komi (spec 047), opcional. | Body: `CreateTransactionBody` |
| `PATCH` | `/api/finances/transactions/{tx_id}` | Atualiza uma transação existente — `card_id` (spec 043) troca a origem para cartão, mutuamente exclusivo com `conta`. | Body: `UpdateTransactionBody` |
| `DELETE` | `/api/finances/transactions/{tx_id}` | Soft-delete de uma transação. | — |
| `GET` | `/api/finances/transactions/export` | Exporta as transações filtradas como CSV (`;` + BOM UTF-8, compatível com Excel pt-BR) — spec 043. | `?start_date=&end_date=&categoria=&tipo=` |

> **Spec 071:** `GET /transactions` aceita também `q` (busca em nome e notas, em qualquer período), `account_id` e `card_id`, e cada
> transação devolve `transfer_id`. `GET /accounts/overview` traz o saldo real de cada conta.

### Transferências (spec 043, 071)

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `POST` | `/api/finances/transfers` | Registra transferência atômica (`tipo='Transferencia'`, origem negativa e destino positivo; excluída de receita/despesa nos relatórios). `to_card` em vez de `to_account` = pagar a fatura do cartão (spec 071). | Body: `CreateTransferBody` |
| `DELETE` | `/api/finances/transfers/{transfer_id}` | Apaga as DUAS pontas (transferência ou pagamento de fatura) — spec 071. | — |
| `POST` | `/api/finances/transfers/{transfer_id}/restore` | Desfaz a exclusão: volta com os lados que tinha. Repetir não muda nada. | — |

### Resumo e análises

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/finances/summary` ⚠ | Gasto agrupado por categoria, conta ou tipo. | `?period=YYYY-MM&group_by=categoria\|conta\|tipo` |
| `GET` | `/api/finances/trend` | Tendência mensal de receitas e despesas — card "Tendência de gastos" do Dashboard (spec 042). | `?months=N` |
| `GET` | `/api/finances/health` | Score de saúde financeira (0–100) — card "Saúde financeira" do Dashboard (spec 042). | `?month=YYYY-MM` |
| `GET` | `/api/finances/commitments/{month}` | Compromissos futuros (parcelas, assinaturas). | Path: `YYYY-MM` |
| `GET` | `/api/finances/plan` | **"Livre esta semana" e plano do mês**: renda (já abatendo empréstimo com desconto em folha), gasto, o que ainda vai sair (contas fixas pendentes, parcelas agendadas, parcelas de empréstimo/dívida com pessoa agendada, parte do mês do plano de dívidas e pendências da caixa), `livre`, `livre_por_dia`, `livre_semana`, `semanas_restantes`, `reservado_metas_semana`, `emprestimos_pendentes`, `desconto_folha`, `dividas_plano_mes`, `tem_divida_atrasada`, `tem_parcela_divida_mes`, `loans_fora_do_livre: false`, saldo das contas, `a_pagar` (contas, faturas fechadas, parcelas de empréstimo e dívidas com pessoa agendadas) e top categorias (specs 071 e 092). | `?month=YYYY-MM` (vazio = mês corrente) |
| `GET` | `/api/finances/stats` ★ | Retrospectiva no contrato `StatsPayload` do Design System: KPIs com delta contra o mesmo trecho do ano anterior, taxa de poupança, patrimônio líquido real, gasto/entrada por mês, mapa de calor, categorias e recordes (spec 071). | `?year=YYYY` (vazio = ano corrente), `&month=1-12` opcional |
| `GET` | `/api/finances/suggest` | Autocompletar um lançamento: categoria e conta/cartão de lançamentos parecidos (spec 071). | `?q=` (mín. 2 letras) |
| `GET` | `/api/finances/accounts/overview` | Saldo real (inicial + movimentos, só até hoje) de cada conta ativa e o total (spec 071). | — |
| `GET` | `/api/finances/categories` | Metadados fixos das categorias (ícone, cor, tipo). | — |

⚠ `/summary` **não tem consumidor na UI** (decisão da spec 042) — é redundante com `/stats`
(a retrospectiva da tela Resumo, que também traz o ranking de categorias). Existe só para o agente
responder no Telegram ("onde vai mais meu dinheiro?" → `get_spending_summary`).

### Pra conferir e começo rápido (spec 092)

Formato de base: `specs/092-nami-sem-esforco/contracts/api.md` (congelado). O que mudou depois da revisão está aqui, e **vale o que está aqui**.

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/api/finances/inbox` | Pendências vindas do banco (`?limit=`), mais antigas primeiro |
| `PATCH` | `/api/finances/inbox/{id}` | Corrige uma pendência |
| `POST` | `/api/finances/inbox/accept` · `/ignore` · `/restore` | Confirma, ignora ou desfaz (até 50 ids). No `accept`, `installment_refund_ids` `{pendência: grupo}` cancela as parcelas futuras de um estorno parcelado (`maybe_installment_refund`), e `loan_ids` `{pendência: empréstimo}` registra o débito automático como pagamento da parcela (`maybe_loan`, FR-051) sem contar como gasto solto nem em dobro. |
| `GET` | `/api/finances/categories/top` | Categorias mais usadas |
| `GET` · `POST` | `/api/finances/setup` | Situação e gravação do começo em 3 passos |
| `POST` | `/api/finances/setup/skip` · `/restart` · `/undo` | Pula, recomeça de hoje ou desfaz |
| `POST` | `/api/finances/subscriptions/{id}/pay/undo` | Desfaz um "Paguei" |

Regras que completam o contrato:

- Em compra parcelada, `valor` é o **total**; do "livre" sai só a parcela do mês. `parcela_inicial` maior que 1 é compra conhecida no meio: confirmar cria desta parcela em diante.
- Sem `card_id` nem `account_id`, o aceite volta em `failed`; a tela pede o cartão ou a conta e envia por `PATCH`.
- As respostas trazem `status: "ok"`. Erros: 400 ou 422 inválido, 404 não existe, 409 conflito, 503 sem banco.
- `PATCH` aceita `null` em `valor`, `merchant`, `account_id` e `card_id`, para desfazer uma edição reenviando os valores antigos.
- Aceitar item já ignorado vai para `failed`; ignorar item já aceito fica fora de `ignored`.
- `needs_setup` fica `false` depois de concluir o começo, mesmo sem renda nem contas.
- `nao_entendi`, com ou sem valor, **não** desconta do "livre" nem entra em `inbox_pendente` e `total_valor` até ser completado (`PATCH`
  com `kind`). Ele também não traz `maybe_recurrence` antes disso. Continua contando em `total` e `inbox_count`.
- "Vence amanhã", agendamento e rendimento não viram pendência, a não ser que o texto fale também de movimentação concluída.
- Possível repetido (`maybe_duplicate_of`) é **um para um**: um lançamento digitado explica no máximo uma pendência. Com lançamento,
  compara tipo, valor exato e data (até 2 dias). Entre pendências, exige também a mesma loja, ou loja desconhecida em uma delas.
- `PATCH` devolve também `antes`: só os campos que mudaram, com o valor antigo. Mandar `antes` em outro `PATCH` desfaz tudo, inclusive
  o cartão que some quando se escolhe uma conta. `data` vai de um ano atrás até amanhã; fora disso, 400.
- Segundo `POST /setup` com respostas diferentes **troca** o anterior, sem duplicar. Desfazer o segundo traz o primeiro de volta. Se algo
  do primeiro já foi usado num lançamento, responde 409, não muda nada e diz onde editar. O mesmo corpo em até 10 minutos devolve o mesmo token.
- Banco fora do ar: 503 com texto pronto, também em `/plan`, `/pay` e `/pay/undo`.

**Campos semanais de `GET /api/finances/plan` (spec 092, US 4 / FR-024..028):** no mês corrente (`is_current: true`), sem alterar os campos já existentes (`livre`, `livre_por_dia`, `estourou`, `barra`, `inbox_pendente`, etc.), a resposta traz também:

| Campo | Tipo | Regra no mês corrente | Fora do mês corrente |
|---|---|---|---|
| `semanas_restantes` | `int \| null` | `max(ceil(dias_restantes / 7), 1)` (ex.: 7 dias → `1`; 8 dias → `2`; último dia → `1`) | `null` |
| `reservado_metas_semana` | `number \| null` | `0.0` por enquanto (metas entram em outro bloco), já descontado na fórmula quando no azul | `null` |
| `livre_semana` | `number \| null` | Com `livre >= 0`: `max(livre × min(7, dias_restantes) / dias_restantes − reservado_metas_semana, 0)`, arredondado em 2 casas (fecha com `livre_por_dia` sem saltos entre dias; piso `0` evita negativo com `estourou: false`). **No mês estourado (`livre < 0`)**: **não** divide pelas semanas e devolve o próprio `livre` do mês inteiro (negativo). `livre` já desconta contas fixas pendentes, parcelas agendadas e pendências da caixa | `null` |

`livre_por_dia` fecha com `livre_semana` (`disponivel_semana / min(7, dias_restantes)`, `0.0` quando estourado, nunca negativo; `null` fora do mês corrente). `livre` é arredondado em 2 casas (sem `-0.0`) antes de calcular `estourou`. O backend devolve só números, sem texto de culpa.

**`undo_ids` é opaco.** Cada texto é o recibo de uma ação. A tela guarda e devolve em `POST /inbox/restore` sem ler, comparar nem montar.
Repetir o mesmo recibo não muda nada. Recibo de uma ação que já não é a última também não: responde 200, com o item fora de `restored`.
O id puro da pendência ainda funciona, só por compatibilidade.

**`maybe_recurrence`** (novo no `InboxItem`): a conta fixa, assinatura ou renda ativa e ainda não paga que a pendência parece pagar, ou
`null`. Cada recorrência aparece em uma pendência só. Há dois tipos de par, e a pergunta na tela é a mesma:

| Par | Quando | No "livre", até a resposta |
|---|---|---|
| Forte | o nome inteiro da recorrência aparece na loja, valor até 20% diferente **e** vencimento a até 5 dias | pesa uma vez só |
| Fraco | só o nome (nome comum exige também valor até 20% diferente ou vencimento a até 5 dias); **ou**, em entrada, Pix, boleto e débito em conta, valor até 5% diferente e vencimento a até 5 dias | os dois pesam |

Nome comum sozinho ("Aluguel", "Luz", "Salário") nunca faz par forte. Compra no cartão sem o nome da recorrência nunca pergunta.
Entre várias, ganha o par forte e depois o vencimento mais próximo. Para renda, os 5 dias da tabela são 7.

```json
{"id": "p1", "kind": "gasto", "valor": 1000.0, "merchant": "Imobiliária Sol", "maybe_duplicate_of": null,
 "maybe_recurrence": {"id": "r1", "name": "Aluguel", "valor": 1000.0, "due": "2026-12-23"}}
```

`POST /inbox/accept` ganhou `recurrence_ids` ("É esse"): `{id da pendência: id da recorrência}`. O id não precisa se repetir em `ids`.

```json
{"ids": ["p1"], "force_ids": [], "recurrence_ids": {"p1": "r1"}}
```

```json
{"status": "ok", "accepted": [{"id": "p1", "transaction_id": "t1"}], "needs_confirmation": [], "failed": [], "undo_ids": ["<recibo>"]}
```

O lançamento fica ligado à recorrência e o vencimento avança um ciclo. Se ele já está depois do ciclo pago (conta atrasada), fica onde
está, para não pular um mês. A mesma regra vale para `/pay`, `/skip` e o lançamento automático. `restore` devolve o vencimento exato de antes. O que o aceite faz:

| `force_ids` | `recurrence_ids` | Só repetido | Só recorrência | Os dois |
|---|---|---|---|---|
| não | não | pergunta | pergunta | pergunta |
| não | sim | pergunta | liga | pergunta (falta responder o repetido) |
| sim | não | lança separado | lança separado | lança separado dos dois |
| sim | sim | liga à recorrência enviada | liga | liga |

"Pergunta" quer dizer voltar em `needs_confirmation`. Com os dois campos, a tela pergunta **primeiro** pelo repetido.
Se a conta foi paga por "Paguei" com a pendência ainda na caixa, ela passa a trazer `maybe_duplicate_of` (o lançamento do "Paguei", mesmo com
valor um pouco diferente) no lugar de `maybe_recurrence`. Vale para a pendência com data entre 5 dias antes do vencimento quitado (renda, 7) e
5 dias depois do "Paguei", ou no mês desse vencimento. Exemplo: vence 28/11, o banco avisa em 5/12 e o "Paguei" é de 12/12. Cada lançamento
explica uma pendência só, e "É outro" continua lançando. Um "É esse" de tela desatualizada volta em `needs_confirmation`.
Se a recorrência já foi paga no ciclo, o item vai para `failed` com o motivo, e `force_ids` ainda permite lançar separado.

No par **forte**, confirmar "É essa" **não muda o "livre"**, nem para gasto nem para renda:

- `base: "mes"`: o par pesa o valor que o banco avisou, no lugar do cadastrado.
- `base: "estimativa"`: o par pesa só a parte proporcional do valor cadastrado. A diferença para o valor do banco não entra, antes nem depois.

`inbox_pendente` e `total_valor` trazem esse peso, e a conta sai de `pendente`. "É outra" passa a descontar o valor cheio à parte.
No par **fraco**, "É essa" solta a parte contada a mais. Exemplo: aluguel de 1000 e Pix de 1000 dão -2000 até a resposta e -1000 depois.
Entrada sem recorrência em aberto no mês só soma depois de confirmada.

**Mês do pagamento.** "Paguei", "É esse" e o lançamento automático guardam qual vencimento foi pago. O gasto conta no mês em que o dinheiro
saiu; `recurring-status` e `plan` usam o vencimento para saber que mês foi quitado. Pagar em 30/12 o que vence em 1/1 é gasto de dezembro e
deixa janeiro pago. Pagar em 2/1 o que venceu em 30/12 quita dezembro, e janeiro continua pendente. Lançamento antigo vale pela data.
Regra das contas mensais: se o vencimento deste mês já chegou e está em aberto, é ele. Se ainda não chegou e o do mês anterior também está em
aberto, vale o mais perto da data (empate: o anterior). O anterior só vale a até 31 dias; o seguinte, a até 7 e só se o deste mês não estiver em
aberto. Exemplos: vence 20/12 e pago em 2/1 quita dezembro, e janeiro segue pendente; pago em 15/1 quita janeiro.
Nunca volta mais de um mês. Os esquecidos ficam para trás: vence dia 5, com outubro em aberto, e pago em 2/12 quita dezembro; o próximo é janeiro.

**Renda cadastrada** é diferente só em `plan`: conta no mês do **vencimento**. O salário que vence em 5/1 e caiu em 30/12 não sobe o "livre" de
dezembro, e janeiro já o mostra em `renda_recebida`. Saldo das contas, extrato e relatórios continuam pela data.

### Contas

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/finances/accounts` | Lista contas. | `?status=ativo\|encerrado` |
| `POST` | `/api/finances/accounts` | Cria conta (devolve 201) e salva campos visuais (cor, ícone, abreviação). | Body: `CreateAccountBody` |
| `GET` | `/api/finances/accounts/{account_id}/balance` | Saldo atual da conta. | — |
| `PATCH` | `/api/finances/accounts/{account_id}` | Atualiza campos da conta (nome, instituição, saldo, campos visuais) — spec 043. Tipo não é editável. | Body: `UpdateAccountBody` |
| `DELETE` | `/api/finances/accounts/{account_id}` | Encerra a conta. | — |

### Cartões de crédito

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/finances/cards` | Lista cartões com resumo de fatura e campos visuais. | — |
| `POST` | `/api/finances/cards` | Registra cartão (devolve 201). | Body: `RegisterCreditCardBody` |
| `PATCH` | `/api/finances/cards/{card_id}` | Atualiza campos do cartão (limite, taxa, dias, campos visuais) — spec 043. Conta vinculada não é editável. | Body: `UpdateCardBody` |
| `POST` | `/api/finances/cards/{card_id}/payment` | Paga a fatura: **transferência** da conta vinculada (ou `from_account`) para o cartão — debita a conta e abate a dívida, sem virar receita/despesa (devolve 201, com `transfer_id`). | Body: `CardPaymentBody` (`valor`, `data`, `from_account`) |
| `GET` | `/api/finances/cards/{card_id}/invoices` | Faturas derivadas: atual, anteriores em aberto e próximas (total, pago, restante, vencimento, status, compras) — spec 071. `card.limite_disponivel` já desconta `card.parcelas_a_vencer`. Spec 092 (FR-053/054): faturas atrasadas trazem `dias_atraso` e `custo_atraso` (sempre marcado `estimativa: true`); faturas parceladas trazem `status: "parcelada"` e `parcelamento`. | `?months=0-12` (faturas futuras, padrão 3) |
| `POST` | `/api/finances/cards/{card_id}/invoices/{invoice_id}/installment-plan` | Registra parcelamento de fatura (devolve 201 + `undo_token`): tira a fatura do atraso sem debitar conta nem inflar o "livre" atual e espalha as parcelas nas faturas e no "livre" dos meses seguintes (FR-054). | Body: `InvoiceInstallmentPlanBody` (`num_parcelas`, `valor_parcela`, `taxa_juros_mensal?`, `first_due?`) |
| `DELETE` | `/api/finances/cards/{card_id}` | Encerra o cartão. | — |

### Empréstimos bancários / financiamentos unificados (spec 046)

Sistema único PRICE/SAC + 6 simuladores — antes só existia para o Telegram
(`agents/nami/tools_loans.py`); o antigo `financings` (webapp-only) foi migrado para cá
via `scripts/migrate_financings_to_loans.py` (idempotente, `financings` preservada intacta
como backup). Saldo devedor e parcelas sempre calculados no backend — o resultado é
idêntico ao do Telegram (SC-002).

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/finances/loans` | Lista empréstimos/financiamentos com saldo devedor calculado. | `?status=ativo\|quitado\|todos` |
| `POST` | `/api/finances/loans` | Registra empréstimo (devolve 201); aceita `desconto_folha` (FR-050). Quando `desconto_folha: true`, `conta` pode vir vazia. | Body: `RegisterLoanBody` |
| `GET` | `/api/finances/loans/{loan_id}/balance` | Saldo devedor do empréstimo (já abate `amortizacao_extra`). | — |
| `PATCH` | `/api/finances/loans/{loan_id}` | Edita nome/notas/status/parcelas_pagas/`desconto_folha`/`conta` e devolve `undo_token` (desfeito em `POST /api/finances/debts/undo`). Ao passar de folha (sem conta) para `desconto_folha: false`, `conta` é obrigatória (400 se ausente); com `desconto_folha: true`, aceita `conta: ""` (volta para `"Folha de pagamento"`). Ao sair da folha, as parcelas vencidas até hoje viram pagas (`parcelas_pagas`, devolvido na resposta, salvo se vier no corpo) e `folha_ate` guarda o dia da troca, para o `livre` do mês seguir descontando a parcela que já saiu do salário. O Desfazer volta só os campos mudados (o contador pela diferença, preservando parcela paga depois). | Body: `UpdateLoanBody` |
| `POST` | `/api/finances/loans/{loan_id}/payment` | Registra parcela paga — avança contador, recalcula saldo, lança despesa ligada (`loan_id`/`loan_due`), devolve `undo_token`, `quitou` e `celebracao` (devolve 201; delta R$ 0 no "livre"). | Body: `RegisterLoanPaymentBody` (`data?`, `valor?`) |
| `POST` | `/api/finances/loans/{loan_id}/payment/undo` | Desfaz um pagamento de parcela de empréstimo (idempotente — FR-077). | Body: `UndoLoanPaymentBody` (`undo_token` ou `transaction_id`) |
| `GET` | `/api/finances/loans/priority` | Prioridade de quitação — `mais_cara`/`avalanche` (padrão) ou `menor_primeiro`/`snowball` (empréstimos + cartões com dívida). | `?strategy=avalanche\|mais_cara\|snowball\|menor_primeiro` |
| `POST` | `/api/finances/loans/{loan_id}/simulate/payoff` | Simula quitação antecipada hoje. | — |
| `POST` | `/api/finances/loans/{loan_id}/simulate/amortization` | Simula amortização extraordinária. | Body: `SimulateAmortizationBody` |
| `POST` | `/api/finances/loans/{loan_id}/simulate/accelerated` | Simula parcela acelerada. | Body: `SimulateAcceleratedBody` |
| `DELETE` | `/api/finances/loans/{loan_id}` | Soft-delete do empréstimo. | — |

### Minhas dívidas e plano de quitação (spec 092, US 10)

Contrato completo para a tela "Minhas dívidas" (Bloco 3) e para o chat/MCP. Reaproveita `credit_cards`, `loans` e `personal_loans` sem duplicar cadastro.

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/finances/debts` | Visão única de todas as dívidas: `total_devido`, `total_por_mes` (sem somar fatura atrasada à vista quando não há plano), `total_por_mes_sem_folha`, `total_por_mes_recorrente`, `total_desconto_folha`, `total_atrasado_avista`, `pago_mes_total`, `parte_mes_restante_total`, `proximo_passo_mes` (`{id, tipo, acao_tipo, name, valor_restante, motivo} \| null` — nunca inclui parcela que só vence a partir do mês seguinte), `meses_ritmo_atual`, `data_termino_ritmo_atual`, `tem_atrasada`, `atrasadas_count`, `custo_atraso_mensal_estimado`, `proximo_marco`, `plano_ativo` (com `parte_mes`, `pago_mes`, `parte_mes_restante`, `mes_resolvido`, `proxima_divida.pago_mes`, `proxima_divida.valor_mes_restante` e `proximo_passo_mes`), listas `cartoes`, `emprestimos`, `pessoas`, `dividas` (cada item com `pago_mes`, `parte_mes_plano`, `parte_mes_restante` — só o que vence até o fim deste mês — e `mes_quitado`) e `defaults_config` (FR-052, SC-013). | — |
| `GET` | `/api/finances/debts/plan` | Simula o plano: `capacidade` (`renda − fixas − parcelas − gasto_dia_a_dia − folga`), `precisa_gasto_dia_a_dia` (true quando não há histórico — FR-067), `ritmos` (Leve 30% / Equilibrado 60% marcado / Rápido 90%; vazio quando `cabe_extra < 0` ou nenhum ritmo cobre juros — FR-068/070), `ritmos_bloqueados`, `minimo_para_cair`, `minimo_total_mes`, `aviso_minimo_para_cair`, `renegociar_recomendado`, `nao_cabe_no_orcamento`, `valor_possivel_oferecer`, `motivo_renegociacao`, `comparacao_ordens` (`mais_cara` × `menor_primeiro` com `economia_juros_mais_cara`), `quanto_ja_diminuiu` e `perguntar_origem` (FR-074). | `?ordem=mais_cara\|menor_primeiro&gasto_dia_a_dia=&folga=&renda=&contas_fixas=&extra_mensal=` |
| `POST` | `/api/finances/debts/plan` | Salva/atualiza o plano ativo, congela a dívida atual dos cartões (FR-071) e devolve `undo_token`. Rejeita (400) ritmo que não cubra os juros ou quando `cabe_extra < 0`. | Body: `SaveDebtPlanBody` (`ritmo`, `ordem`, `extra_mensal?`, `folga_mensal?`, `gasto_dia_a_dia?`, `origem_nota?`, `marcar_origem_perguntada?`) |
| `POST` | `/api/finances/debts/plan/month-mode` | Alterna um mês entre `"minimo"` ("Este mês só o mínimo" — cenário 13, recalcula previsão sem culpa/atraso) e `"normal"`; devolve `undo_token`. | Body: `DebtPlanMonthModeBody` (`modo`, `month?`) |
| `POST` | `/api/finances/debts/plan/pay` | Registra o pagamento da parte do mês (devolve 201 + `undo_token`, `quitou`, `valor_liberado_mensal`, `celebracao`, `proxima_divida` — FR-057/071/SC-016): `cartao` (transferência, mantém reserva no mês → delta R$ 0; ao quitar, `valor_liberado_mensal` é a **parte mensal combinada** do cartão no plano ativo — ou `0.0` sem plano — nunca o valor cheio do último pagamento), `emprestimo` (parcela mais antiga em aberto → Despesa, solta reserva → delta R$ 0), `emprestimo_extra` (amortização extra com `loan_due = NULL` → Despesa sem apagar a parcela normal do mês, solta reserva extra → delta R$ 0) ou `pessoa` (com ou sem Despesa → delta R$ 0). | Body: `PayDebtPlanBody` (`tipo`, `debt_id`, `valor?`, `data?`, `from_account?`, `lanca_despesa?`) |
| `POST` | `/api/finances/debts/renegotiation/compare` | Compara proposta de renegociação do banco (`Nx de R$ Y`) com o plano atual: total pago, juros, taxa implícita, se cabe no mês, `economia_juros`, `vale_a_pena` e `resumo` (FR-070). | Body: `CompareRenegotiationBody` (`proposta_parcelas`, `proposta_valor_parcela`, `debt_ids?`, `saldo_alvo?`, `taxa_atual_mensal?`) |
| `GET` | `/api/finances/debts/pay-first` | Mês apertado: ordena o que pagar primeiro pelo custo de atrasar (cartão atrasado > rotativo > empréstimo > pessoa sem juros), sem tom de culpa (FR-058). | `?valor_disponivel=` (opcional) |
| `POST` | `/api/finances/debts/undo` | Desfaz qualquer ação gravada em Minhas dívidas (plano, modo mínimo, pagamento de parte do mês, parcela ou edição de empréstimo, parcelamento de fatura, dívida com pessoa resolvida). Idempotente (FR-077). | Body: `DebtUndoBody` (`undo_token`) |
| `POST` | `/api/finances/personal-loans/{loan_id}/resolve` | Marca dívida com pessoa como perdoada ou acertada por fora, sem lançar gasto; devolve `undo_token`. | Body opcional: `ResolvePersonalLoanBody` (`motivo?`) |

Regras de dinheiro e contrato da US 10:

- **Parcela nunca conta duas vezes**: parcelas em aberto até o fim do mês corrente (inclusive atrasadas de meses anteriores) entram em `emprestimos_pendentes` (somado em `pendente`) e em `a_pagar` (`kind: "emprestimo"`); pagar quita sempre a parcela mais antiga em aberto (`loan_due`), solta a reserva e muda o `livre` em **R$ 0**. Amortização extra grava `loan_due = NULL` e nunca esconde a parcela normal do mês. Empréstimo com `desconto_folha=true` abate de `renda_total` (`desconto_folha`), não entra em `a_pagar` e pode ser cadastrado sem informar `conta`. Como não tem "Paguei", as parcelas vencidas até hoje contam como pagas (`parcelas_pagas` efetivo em `/debts` e `/loans`): saldo, término e próxima parcela andam pela data.
- **Débito automático (`maybe_loan`)**: pendência na caixa com valor ±2% e data ±5 dias do vencimento forma par forte (pesa uma vez só antes de confirmar); confirmar com `loan_ids` registra o pagamento da parcela e `restore` desfaz tudo. Valor diferente até ±20% pergunta com `valor_diferente: true`.
- **Saldo total nunca sai do `livre`**: só a parte combinada do mês (`dividas_plano_mes`, somada em `a_sair`). Com plano ativo, um cartão congelado aparece em `a_pagar` do Início só com a **parte restante do mês** (`plano_divida: true`), nunca com a fatura atrasada cheia; tanto pagar pelo plano quanto por `Cartões → Pagar fatura` abate o congelado (derivado das transferências vivas após o congelamento e limitado à dívida real), atualiza `pago_mes` e `parte_mes_restante` em `/debts` e mantém **delta R$ 0 no `livre`**. Compras feitas (ou lançadas) depois do congelamento formam faturas normais, fora do plano, que voltam a `a_pagar` como `kind: "fatura"` sem `plano_divida`; um pagamento fora do plano quita antes essas faturas já fechadas e só o que sobra abate o congelado (pagamento pelo plano abate sempre o congelado primeiro). Desfazer funciona em qualquer ordem (por recálculo/delta) sem perder pagamentos posteriores.
- **Dívidas com pessoas (`personal_loans`)**: `POST`/`PATCH /api/finances/personal-loans` aceitam `due_date`, `monthly_amount` e `clear_schedule`; com data ou valor mensal (`direction='borrowed'`), entram em `a_pagar` (`kind: "pessoa"`) e no `livre`; sem agenda, ficam só na lista (`entra_no_livre: false`). Extra do plano pago com `lanca_despesa=true` solta a reserva extra na mesma medida (**delta R$ 0**).
- **Padrões ainda pendentes de confirmação do dono** (fáceis de mudar em `agents/nami/debt_math.py`): folga padrão `10%` da renda; ritmos `30%` / `60%` / `90%` do que cabe, com `equilibrado` marcado; teto legal de juros do rotativo em `100%` do principal congelado (Lei 14.690/2023) e taxa média BCB `14,5% a.m.` quando o cartão não tem taxa cadastrada (sempre `estimativa: true`).

### Metas (spec 092, US 5)

Router `webapp/backend/routers/goals.py`. Corpo e resposta: docstring e modelos de cada rota.

| Método | Caminho | Descrição |
|---|---|---|
| `GET` | `/api/finances/goals` | Listar as metas com os dois livres e o que costuma sobrar. |
| `POST` | `/api/finances/goals` | Criar uma meta. |
| `POST` | `/api/finances/goals/simulate` | Simular uma meta sem gravar. |
| `POST` | `/api/finances/goals/undo` | Desfazer qualquer ação de metas. |
| `POST` | `/api/finances/goals/restore-purchase` | Desfazer o "Excluir" de uma compra feita com dinheiro de meta. |
| `GET` | `/api/finances/goals/{goal_id}` | Mostrar uma meta com os últimos movimentos. |
| `PATCH` | `/api/finances/goals/{goal_id}` | Editar só os campos enviados. |
| `POST` | `/api/finances/goals/{goal_id}/entries` | Registrar "Separei". |
| `POST` | `/api/finances/goals/{goal_id}/use` | Registrar "Usei o dinheiro da meta": gasto e retirada de uma vez. |
| `POST` | `/api/finances/goals/{goal_id}/take` | Tirar dinheiro da meta e devolver ao livre. |
| `POST` | `/api/finances/goals/{goal_id}/archive` | Arquivar ou trazer de volta. |
| `POST` | `/api/finances/goals/{goal_id}/celebrated` | Marcar que a comemoração já apareceu. |

### Boletos, conta que chegou e importação (spec 092, US 2, 9 e 11)

Router `webapp/backend/routers/nami_entradas.py`. Corpo e resposta: docstring e modelos de cada rota.

| Método | Caminho | Descrição |
|---|---|---|
| `GET` | `/api/finances/entradas` | Boletos esperando e contas que ganharam o valor deste mês. |
| `POST` | `/api/finances/entradas/undo` | Desfazer valor de conta, importação ou "ignorar as antigas"; repetir não muda nada. |
| `POST` | `/api/finances/boletos/undo` | Desfazer "Criar lembrete" ou "Ignorar"; repetir não muda nada. |
| `GET` | `/api/finances/boletos` | Boletos por situação; a tela usa os aceitos para abrir o PDF na hora de pagar. |
| `PATCH` | `/api/finances/boletos/{boleto_id}` | Completar ou corrigir um boleto antes de aceitar. |
| `POST` | `/api/finances/boletos/{boleto_id}/accept` | "Criar lembrete": guarda o PDF e lembra; se é conta fixa, só atualiza o valor do mês. |
| `POST` | `/api/finances/boletos/{boleto_id}/ignore` | Tirar o boleto da caixa. |
| `GET` | `/api/finances/boletos/{boleto_id}/pdf` | Baixar o PDF guardado na Makima. |
| `POST` | `/api/finances/importar` | Prévia ou importação de uma fatura ou extrato em Excel (.xlsx), PDF, CSV, OFX ou imagem (até 5 MB). `aviso` vem preenchido quando a leitura merece uma conferida; `pagamentos` resume os da fatura, que entram direto como transferência; `corrigidas` lista as compras vindas do e-mail que passam a ter o valor cobrado na fatura (`nome`, `antes`, `depois`). |
| `POST` | `/api/finances/inbox/ignore-old` | Ignorar de uma vez as pendências antigas. |

### Minhas regras e dicas (spec 092, US 12 e 13)

Router `webapp/backend/routers/nami_rules.py`. Corpo e resposta: docstring e modelos de cada rota.

| Método | Caminho | Descrição |
|---|---|---|
| `GET` | `/api/finances/rules` | Listar regras, gastos protegidos, instruções de conversa e as últimas mudanças. |
| `POST` | `/api/finances/rules` | Criar ou mudar uma regra (com Desfazer). |
| `POST` | `/api/finances/rules/undo` | Desfazer uma mudança em "Minhas regras". |
| `DELETE` | `/api/finances/rules/{instruction_id}` | Tirar uma instrução, ou voltar uma regra ao padrão (com Desfazer). |
| `GET` | `/api/finances/tips` | Listar as dicas, se a leitura está pausada e a sugestão desta semana. |
| `POST` | `/api/finances/tips/pause` | Pausar ou retomar a leitura semanal. |
| `POST` | `/api/finances/tips/suggestion/{suggestion_id}` | Aplicar ou dispensar a sugestão da semana. |
| `DELETE` | `/api/finances/tips/{tip_id}` | Tirar uma dica; ela não volta. |

### Aviso da semana e correção do "Paguei" (spec 092, US 7)

Router `webapp/backend/routers/nami_ritual.py`. Corpo e resposta: docstring e modelos de cada rota.

| Método | Caminho | Descrição |
|---|---|---|
| `GET` | `/api/finances/review` | Ler o dia e a hora do aviso semanal. |
| `PATCH` | `/api/finances/review` | Mudar o aviso semanal; devolve `undo_token`. |
| `GET` | `/api/finances/payments/{transaction_id}` | Ler um lançamento pelo id (404 se ele não existe mais). |
- Guia no app: `GET /api/finances/guide` (`{tour_visto}`) e `POST /api/finances/guide/tour-seen` (`routers/nami_guide.py`).
- Fora do `/api/finances`: `GET /api/widgets/nami[?discreet=true]` e `POST /api/widgets/bank-notifications` (token de widget; 30 por minuto, 32 KB), e as ações `nami_due` e `nami_due_undo` em `POST /api/push/action`.
- **`get_month_plan`:** a reserva das metas baixa o livre da semana e o do mês; tocar em "Separei" no valor sugerido não muda nenhum dos dois.

### Orçamentos

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/finances/budgets` | Status dos envelopes de orçamento. | `?month=YYYY-MM` |
| `POST` | `/api/finances/budgets` | Define limite de um envelope (devolve 201). | Body: `SetBudgetBody` |
| `DELETE` | `/api/finances/budgets/{month}/{categoria}` | Remove envelope de orçamento. | — |

### Assinaturas

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/finances/business-day?n=5` | Próxima data do n-ésimo dia útil (1 a 15), para a tela mostrar antes de salvar. | — |
| `GET` | `/api/finances/subscriptions` | Lista recorrências (assinaturas e/ou contas fixas) com campos visuais enriquecidos. `kind` filtra por tipo (spec 044) — vazio traz ambos. Doc corrigida: os valores de status têm gênero feminino (`ativa`/`pausada`/`cancelada`, não `ativo`/`pausado`/`cancelado`); `todas` (sem filtro de status) — bug corrigido: antes retornava lista vazia porque a tool comparava o literal `'todas'` com a coluna `status`. | `?status=ativa\|pausada\|cancelada\|todas&kind=assinatura\|conta_fixa` |
| `POST` | `/api/finances/subscriptions` | Cria assinatura ou conta fixa (devolve 201); `kind`/`auto_lancar` decidem o comportamento (spec 044). `dia_util: 5` = quinto dia útil: a data é calculada aqui. | Body: `CreateSubscriptionBody` |
| `PATCH` | `/api/finances/subscriptions/{sub_id}` | Atualiza recorrência (pausar, reativar, valor, campos visuais — spec 043; `kind`/`auto_lancar` — spec 044). `dia_util`: 5 = quinto dia útil, 0 = volta ao dia fixo. Categoria não é editável. | Body: `UpdateSubscriptionBody` |
| `DELETE` | `/api/finances/subscriptions/{sub_id}` | Soft-delete da recorrência. | — |

### Contas Fixas (spec 044)

Mesma tabela `subscriptions` (`kind='conta_fixa'`) — endpoints dedicados ao fluxo de
confirmação de valor real.

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/finances/recurring-status` | Status do ciclo corrente de cada recorrência (paga/pendente/atrasada/agendada) + custo fixo mensal total + contagem de pendências. | `?kind=assinatura\|conta_fixa` |
| `POST` | `/api/finances/subscriptions/{sub_id}/pay` | Confirma o pagamento com o valor real — cria a despesa vinculada e rola o próximo vencimento (atômico). | Body: `MarkSubscriptionPaidBody` |
| `POST` | `/api/finances/subscriptions/{sub_id}/skip` | Pula o ciclo corrente sem lançar despesa (ex.: mês sem fatura). | — |

### Lista de Compras (spec 045)

Duas tabelas novas: `shopping_lists` (nomeada, ativa/arquivada) e `shopping_list_items`
(nome, quantidade/unidade texto livre, preço estimado, checked, ordem). Uso duplo — webapp
(mobile-first) e Telegram, mesma fonte de dados.

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/finances/shopping-lists` | Lista listas de compras. | `?status=ativa\|arquivada\|todas` |
| `POST` | `/api/finances/shopping-lists` | Cria uma lista nomeada nova (devolve 201). | Body: `CreateShoppingListBody` |
| `GET` | `/api/finances/shopping-lists/frequent` | Itens mais recorrentes nas listas já arquivadas. | `?limit=10` |
| `GET` | `/api/finances/shopping-lists/{list_id}` | Detalhe: itens, contadores (pendentes/no carrinho) e total estimado. | — |
| `PATCH` | `/api/finances/shopping-lists/{list_id}` | Renomeia e/ou muda status (ativa/arquivada) — bloqueia reabrir lista já finalizada. | Body: `UpdateShoppingListBody` |
| `DELETE` | `/api/finances/shopping-lists/{list_id}` | Remove a lista e seus itens — bloqueia lista já finalizada (histórico de compra). | — |
| `POST` | `/api/finances/shopping-lists/{list_id}/items` | Adiciona um ou mais itens numa frase só (devolve 201); não duplica item já pendente. | Body: `AddShoppingItemsBody` |
| `POST` | `/api/finances/shopping-lists/{list_id}/finish` | Finaliza a compra — lança a despesa (Supermercado) + arquiva a lista + abre a próxima lista ativa (atômico, devolve 201). | Body: `FinishShoppingBody` |
| `PATCH` | `/api/finances/shopping-items/{item_id}` | Edita nome/quantidade/unidade/preço e/ou marca/desmarca no carrinho. | Body: `UpdateShoppingItemBody` |
| `DELETE` | `/api/finances/shopping-items/{item_id}` | Remove um item (exclusão real). | — |

### Parcelamentos

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/finances/installments` | Lista grupos de parcelamento. | `?status=ativo\|quitado` |
| `GET` | `/api/finances/installments/{group_id}` | Detalhe do grupo — cabeçalho + linha do tempo das parcelas (spec 041). | — |
| `POST` | `/api/finances/installments` | Cria compra parcelada (devolve 201; gera N transações). Aceita `conta` **ou** `card_id` (spec 041), mutuamente exclusivos. | Body: `CreateInstallmentBody` |
| `PATCH` | `/api/finances/installments/{group_id}` | Edita nome/notas do grupo — valores financeiros são imutáveis. | Body: `UpdateInstallmentBody` |
| `POST` | `/api/finances/installments/{group_id}/cancel` | Cancela as parcelas futuras (mantém as já pagas) — spec 041. | — |
| `DELETE` | `/api/finances/installments/{group_id}` | Remove todo o grupo de parcelamento (passadas + futuras). | — |
| `GET` | `/api/finances/cards/{card_id}/installments` | Parcelamentos ativos de um cartão + comprometimento mensal (spec 041). | — |

### Upload de ícone

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `POST` | `/api/finances/uploads/icon` | Faz upload de ícone (PNG/JPEG/WebP/GIF, máx 1 MB). Retorna `{"url": "/uploads/icons/<nome>"}`. | Multipart: campo `file` |

### Empréstimos pessoa-a-pessoa (spec 046)

Domínio separado dos empréstimos bancários (sem juros, direção emprestei/peguei). Os
endpoints agora chamam `agents/nami/tools_personal_loans.py` em vez de SQL direto (FR-006
— mesma camada de lógica usada pelo Telegram).

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/finances/personal-loans` | Lista empréstimos pessoais. | `?direction=lent\|borrowed` |
| `POST` | `/api/finances/personal-loans` | Registra empréstimo pessoal (devolve 201). | Body: `CreatePersonalLoanBody` |
| `PATCH` | `/api/finances/personal-loans/{loan_id}` | Edita campos (só os informados). | Body: `UpdatePersonalLoanBody` |
| `POST` | `/api/finances/personal-loans/{loan_id}/payment` | Registra parcela paga — só avança o contador, sem lançar despesa (devolve 201). | — |
| `DELETE` | `/api/finances/personal-loans/{loan_id}` | Soft-delete. | — |

> **Removido (spec 046, FR-007)**: as rotas antigas `GET/POST/DELETE /financings` foram
> desativadas — o sistema migrou para `/loans` acima. A tabela `financings` permanece no
> banco como backup, sem rota HTTP.

---

## Livros (`/api/books/*`)

Todos os endpoints exigem autenticação. Chamam as tools da Frieren (`agents/frieren/tools.py`).

> **Atenção especial:** As tools da Frieren retornam **strings HTML** (não dicts de status) quando
> há um erro. O router em `books.py` usa `_books_check()` que analisa o HTML procurando padrões de
> erro conhecidos e converte em HTTP 400 com mensagem legível.

> **Ordem das rotas:** rotas com caminho fixo (ex.: `/stats`, `/search-google`) são declaradas
> **antes** da rota variável `/{book_id}` para evitar que um `book_id` com valor `"stats"` seja
> capturado erroneamente.

### Coleção

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/books` | Lista todos os livros com a posição atual de leitura (`current_page`, na unidade do livro) e `format`/`progress_unit` (inclui `created_at`, usado na ordenação "Adicionado recentemente"). | — |
| `POST` | `/api/books` | Adiciona livro à biblioteca (enriquece metadados pelo Google Books). `format` (`fisico`/`ebook`/`audiobook`/`quadrinho`) e `progress_unit` (`pages`/`chapters`/`volumes`) são opcionais: sem unidade vale a sugerida pelo formato; fora de `pages`, `total_pages` é o total nessa unidade e o `pageCount` do Google é descartado. | Body: `AddBookBody` |
| `GET` | `/api/books/stats` | Estatísticas de leitura do ano. | `?year=YYYY` |
| `GET` | `/api/books/heatmap` | Páginas lidas por dia (para o heatmap) — só livros contados em páginas. | `?year=YYYY` |
| `GET` | `/api/books/activity` | Feed global de atividade de leitura (cada sessão traz `unit`: a unidade do livro). | `?limit=N` |
| `GET` | `/api/books/search-google` | Busca livros na API do Google Books. | `?q=termo` (obrigatório) |

### Detalhe e ações por livro

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/books/{book_id}` | Detalhe do livro, página atual e estantes. | — |
| `GET` | `/api/books/{book_id}/history` | Histórico de sessões de leitura. | — |
| `POST` | `/api/books/{book_id}/log` | Registra sessão de leitura (devolve 201). | Body: `LogReadingBody` |
| `POST` | `/api/books/{book_id}/finish` | Marca livro como lido. | Body: `FinishBookBody` |
| `PATCH` | `/api/books/{book_id}/status` | Atualiza status do livro. | Body: `UpdateStatusBody` |
| `POST` | `/api/books/{book_id}/undo` | Desfaz uma ou mais gravações, todas ou nenhuma: devolve situação, datas, nota, releitura, dados editados e sessões criadas ou corrigidas. `409` se o livro mudou depois. | `{steps: [undo, …]}`, na ordem das gravações. Devolvem `undo`: `log`, `finish`, `status`, `reread` (iniciar e cancelar), `metadata` e a edição de sessão |
| `POST` | `/api/books/{book_id}/reread` | Inicia uma releitura de um livro lido (`is_rereading`, nova rodada `current_cycle`). | — |
| `DELETE` | `/api/books/{book_id}/reread` | Cancela a releitura em andamento sem apagar as sessões. | — |
| `POST` | `/api/books/sync-mal` | Sincroniza os mangás com a lista do MyAnimeList (pull; o push sai sozinho das tools). Devolve o resumo (`created`/`updated`/`skipped`/`errors`); **502** se o MAL não responder. | Body: `{full: bool}` |
| `PATCH` | `/api/books/{book_id}/metadata` | Atualiza metadados (título, autor, capa, nota, datas, resenha, preço, `format`, `progress_unit`, `first_unit` (capítulo/volume inicial)…). Trocar `progress_unit` de um livro que já tem sessões devolve **400** ("já tem sessões") a menos que o body traga `allow_unit_change: true` (o modal Editar livro envia). | Body: `UpdateBookMetadataBody` |
| `PATCH` | `/api/books/{book_id}/pages` | Atualiza o total do livro, na unidade dele (páginas, capítulos ou volumes). | Body: `UpdatePagesBody` |
| `DELETE` | `/api/books/{book_id}` | Soft-delete do livro. | — |
| `DELETE` | `/api/books/{book_id}/logs/{log_id}` | Remove uma sessão de leitura. | — |
| `PATCH` | `/api/books/{book_id}/logs/{log_id}` | Edita uma sessão de leitura (só os campos enviados: página, anotação, data); com `current_page` recalcula `pages_read = current_page − page_start`. | Body: `UpdateLogBody` |
| `POST` | `/api/books/{book_id}/logs/restore` | Desfaz a exclusão de uma sessão, regravando-a com os mesmos valores (201). | Body: `RestoreLogBody` |
| `POST` | `/api/books/{book_id}/restore` | Desfaz a exclusão (soft delete) de um livro. | — |
| `PATCH` | `/api/books/{book_id}/like` | Marca/desmarca o coração ("Curti") do livro. | Body: `{liked: bool}` |
| `GET` | `/api/books/home` | Blocos da tela Início: favoritos, lendo agora, ritmo, sequência, histograma (spec 073). | — |
| `GET` | `/api/books/favorites` | Vitrine de favoritos (até 4 livros, na ordem escolhida). | — |
| `PUT` | `/api/books/favorites` | Substitui a vitrine inteira (máx. 4; lista vazia esvazia). | Body: `FavoritesBody` |

### Estantes

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/books/shelves` | Lista estantes do usuário. | — |
| `POST` | `/api/books/shelves` | Cria estante (devolve 201). | Body: `CreateShelfBody` |
| `PATCH` | `/api/books/shelves/{shelf_id}` | Atualiza estante. | Body: `UpdateShelfBody` |
| `DELETE` | `/api/books/shelves/{shelf_id}` | Remove estante. | — |
| `POST` | `/api/books/shelves/{shelf_id}/books/{book_id}` | Adiciona livro à estante (devolve 201). | — |
| `DELETE` | `/api/books/shelves/{shelf_id}/books/{book_id}` | Remove livro da estante. | — |

### Marcações coloridas (book_bullets)

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/books/{book_id}/bullets` | Lista as marcações do livro (ordenadas por posição). | — |
| `POST` | `/api/books/{book_id}/bullets` | Cria marcação colorida (devolve 201). `position` só no Desfazer da exclusão. | Body: `CreateBulletBody` `{content, color, page_number?, position?}` |
| `PATCH` | `/api/books/bullets/{bullet_id}` | Edita marcação (só campos enviados). `page_number: null` tira a página. | Body: `UpdateBulletBody` |
| `DELETE` | `/api/books/bullets/{bullet_id}` | Remove marcação. | — |

> `color` ∈ `rosa` \| `amarelo` \| `verde` \| `azul` \| `laranja`.

---

## Diário (`/api/journal/*`)

Todos os endpoints exigem autenticação. Chamam `agents/journal/*` (diário) e `agents/kurisu/*` (IA da Violet:
Tutor, Conselho, revisão semanal, leitura emocional) — `routers/journal.py` é o único ponto que conhece os dois.
Spec 076 (Violet no Design System) reescreveu o router.

> **Validação:** várias tools devolvem lista/dict sem `"status"` — `_check_result` não é usado nelas.
> `GET /page` **não cria** a página (dia vazio volta com `page.id = null`); o front chama `POST /page` no
> primeiro registro.

### Dia (página, bullets, sonho, fonte)

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/journal/page` | Lê o dia **sem criar**; cada bullet traz `tutor` (composto no router). | `?date=YYYY-MM-DD&type_id=1` |
| `POST` | `/api/journal/page` | Cria (se preciso) a página do dia — chamado no primeiro registro. | `{date, type_id?}` |
| `PUT` | `/api/journal/page/font` | Fonte do dia (`normal`/`roteiro`/`cursiva`/null = padrão); cria a página se preciso. | `{date, font, type_id?}` |
| `PUT` | `/api/journal/page/dream` | Define ou limpa o sonho. | `{page_id, dream}` |
| `POST` | `/api/journal/bullets` | Upsert por `page_id`+`position`; **texto vazio apaga**. Sincroniza menções, `journal_refs` e vínculos da Komi. | `{page_id, position, content, kind, person_ids?}` ou, só para escrita offline, `{date, content, kind?, person_ids?}` (sem `page_id`/`position`: cria a página do dia se preciso e acrescenta o bullet no fim) |
| `DELETE` | `/api/journal/bullets/{id}` | Apaga (e desvincula da Komi); devolve o bullet apagado para o Desfazer. | — |
| `PATCH` | `/api/journal/bullets/{id}/favorite` | Favorito (estado-alvo). | `{favorite}` |

### Arquivo, busca, pessoas e referências

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/journal/entries` | Dias **com conteúdo**: `num` estável, excerpt, contadores, `font`, flags. | `?q=&limit=&before=` |
| `GET` | `/api/journal/search` | Full-text nos bullets, agrupado por dia. | `?q=` |
| `GET` | `/api/journal/mentions` | Menções distintas `{value, person_id, count, last_date}` (pessoas agrupadas pelo id da Komi). | `?kind=person\|tag` |
| `GET` | `/api/journal/filter` | Bullets que citam uma pessoa (por `person_id` ou nome) ou tag. | `?kind=&value=&person_id=` |
| `GET` | `/api/journal/filter/ref` | Bullets que citam um item de outro agente. | `?agent=&entity_type=&entity_id=` |
| `GET` | `/api/journal/refs/providers` | Agentes citáveis com `/` (aliases). | — |
| `GET` | `/api/journal/refs/search` | Busca no agente (biblioteca local) com o `token` pronto. | `?agent=&q=&limit=` |
| `GET` | `/api/journal/refs` | Itens citados no diário com contagem. | `?agent=&since=&until=` |
| `GET` | `/api/journal/people/suggest` | Autocomplete de `@` (Komi `suggest_people`). | `?q=&limit=` |
| `GET` | `/api/journal/heatmap` · `/favorite-days` · `/years` | Palavras por dia · dias com favorito · anos. | `?year=` |

### Coleções, Insights, força e Refletir

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/journal/collection/{kind}` | Bullets de um tipo (não vazios), com `font` e `entry_num` estável. | `highlight\|dream\|idea\|wisdom\|note` |
| `GET` | `/api/journal/dreams` | Dias com sonho preenchido. | — |
| `GET` | `/api/journal/stats` | Insights no contrato `StatsPayload` + `strength` e `emotions`. | `?year=&month=&weekly_target=` |
| `GET` | `/api/journal/strength` | Força da escrita (motor dos hábitos da Kaguya) + série. | `?weekly_target=&days=` |
| `GET` | `/api/journal/reflect` | Todas as seções do Refletir (+ revisão semanal mais recente). | `?date=&pins=tag:x,person:id&prompt=&gem=&idea=&memory=` |

### Registro emocional

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET`/`POST` | `/api/journal/emotions` | Vocabulário / emoção custom. | `{name}` |
| `GET` | `/api/journal/emotion-logs` | Registros de um dia. | `?page_id=` |
| `GET` | `/api/journal/emotion-logs/all` | Todos os registros (com `date`), filtráveis. | `?emotion_id=&min_intensity=&q=&since=&until=&limit=&before=&ids=` |
| `GET` | `/api/journal/emotion-logs/{id}` | Um registro. | — |
| `POST` | `/api/journal/emotion-logs` | Cria; com pensamento automático, classifica as distorções em segundo plano. | `CreateEmotionLogBody` |
| `PATCH`/`DELETE` | `/api/journal/emotion-logs/{id}` | Atualiza (reclassifica se mudou o pensamento) / apaga. | — |
| `GET` | `/api/journal/emotion-stats` | Agregados do ano ou do intervalo. | `?year=` ou `?since=&until=` |
| `GET` | `/api/journal/emotion-patterns` | Camada 1: `summary` + `findings` com evidência (sem IA). | `?since=&until=` |
| `GET`/`POST` | `/api/journal/emotion-analysis` | Camada 2: leitura da Violet já gerada / gerar (chamada longa). | `?since=&until=` / `{since, until}` |

### Cartas

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/journal/letters` | Cartas de um dia. | `?page_id=` |
| `GET` | `/api/journal/letters/all` | Todas as cartas (com `date`, `font`, pessoas). | `?status=&person_id=&q=&limit=&before=` |
| `GET` | `/api/journal/letters/{id}` | Uma carta. | — |
| `POST` | `/api/journal/letters` | Cria (rascunho ou lacrada) com fonte e pessoas. `deliver_on` (depois de hoje) faz dela uma carta para o futuro. | `{page_id, recipient, body, title?, status?, person_ids?, font?, deliver_on?}` |
| `PATCH` | `/api/journal/letters/{id}` | Atualiza rascunho (`person_ids` regrava vínculos). | campos opcionais + `font`, `deliver_on` (`null` tira a data; omitido mantém) |
| `POST` | `/api/journal/letters/{id}/seal` · `DELETE /letters/{id}` | Lacra (400 se a data de entrega já passou) · rasga (reversível). | — |
| `POST` | `/api/journal/letters/{id}/open` | Abre uma carta lacrada antes da data (não tem volta). | — |
| `POST` | `/api/journal/letters/{id}/unseal` | Desfaz o lacre: só carta com data, até 10 minutos depois; volta a rascunho. | — |
| `POST` | `/api/journal/letters/{id}/restore` | Desfaz o apagar. | — |

As cartas trazem `deliver_on`, `opened_at` e `hidden`. Com `hidden: true` (lacrada, data no futuro, não aberta) o `body` vem vazio em todas as leituras e a busca `q` ignora o corpo.

### Não ditos

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/journal/unsaid` | Não ditos de um dia. | `?page_id=` |
| `GET` | `/api/journal/unsaid/all` | Todos (com `date` e pessoas). | `?status=&reason=&person_id=&q=&limit=&before=` |
| `GET` | `/api/journal/unsaid/{id}` | Um não dito. | — |
| `POST` | `/api/journal/unsaid` | Registra (aceita `Idempotency-Key`, entra na fila offline do app). | `{page_id \| date, recipient, body, reason, why?, person_ids?}` |
| `PATCH` | `/api/journal/unsaid/{id}` | Edita (`person_ids` regrava vínculos). | campos opcionais |
| `POST` | `/api/journal/unsaid/{id}/resolve` | Desfecho: `said` · `let_go` · `kept` (reabre). | `{status, outcome_note?}` |
| `DELETE` | `/api/journal/unsaid/{id}` | Apaga (e os vínculos com a Komi). | — |

### Avaliação dos Valores

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/journal/values/domains` | O roteiro: `intro`, `domains` (12 áreas; além de `about` e `questions`, a ajuda `not_about`, `start`, `stem`, `examples`, `action_hint`, `small_action` e, quando há, `neighbor` e `care`), `scores` (6 notas, com `low`/`high` = o que são 1 e 10), `tips` (dicas por etapa: `describe`, `score`, `diagnosis`, `narrative`, `commit`) e `key_question`. | — |
| `GET` | `/api/journal/values/current` | Rascunho em andamento ou a última concluída (com diagnóstico). | — |
| `POST` | `/api/journal/values` · `DELETE /values/draft` | Começa/retoma (refazer parte da anterior) · descarta o rascunho. | — |
| `PATCH` | `/api/journal/values/{id}/areas/{key}` | Autosave de uma área (texto, narrativa, pular, notas 1–10). | `ValuesAreaBody` |
| `POST` | `/api/journal/values/{id}/complete` | Conclui e grava o resumo. | — |
| `GET` | `/api/journal/values/history` | Versões concluídas + evolução por área. | — |
| `POST`/`PATCH`/`DELETE` | `/api/journal/values/{id}/commitments` · `/values/commitments/{cid}` | Ações compromissadas (`task_id` quando vira tarefa). | `{domain_key, text}` / `{text?, task_id?}` |
| `POST`/`GET` | `/api/journal/values/checkin` · `/values/checkins` | Check-in semanal de uma área / últimas semanas. | `{domain_key, action, satisfaction}` / `?weeks=` |

### Tutor de Idiomas (spec 031 — persona Kurisu)

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `POST`/`GET` | `/api/journal/bullets/{id}/tutor` | Analisa a escrita do bullet / última análise. | `{language}` |
| `GET` | `/api/journal/tutor/progress` · `/tutor/analyses` · `/tutor/concepts` | Progresso, histórico e conceitos. | `?language=en` |
| `GET`/`PUT`/`DELETE` | `/api/journal/tutor/guide` | Guia de estudo ativo. | `SaveTutorGuideBody` |

### Conselho do Dia e Revisão semanal (persona Violet, lógica na Kurisu)

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `POST` | `/api/journal/counsel` | Gera/regera o conselho **pedindo ao Hermes** (spec 088; ele grava `model='hermes'`); se não gravar ou estiver fora do ar, cai no Gemini (RAG amplo, 3 passos). Resposta traz `counsel.via` (`hermes`/`gemini`); até ~3 min. | `{date, type_id?}` |
| `GET` | `/api/journal/counsel` | Conselho já gerado (`essay_md`, `sources`, `digest`, `actions`; ou o formato antigo `toolkit`) + `messages` (a conversa do dia: `[{id, role: user\|violet\|marker, content_md, sources, created_at}]`). `POST /counsel` e `PATCH /counsel/actions` também devolvem `messages`. | `?date=` |
| `POST` | `/api/journal/counsel/messages` | Responde ao conselho: grava a mensagem e a resposta da Violet (mesmo tom e contexto do conselho, RAG curto, citações validadas). Devolve `{status, messages: [sua, da_violet]}`; falha de IA → 400 sem gravar nada. ~10–20s. | `{date, message (≤4000), type_id?}` |
| `GET` | `/api/journal/counsel/history` | Trajetória: humor e princípios por dia. | `?limit=` |
| `PATCH` | `/api/journal/counsel/actions` | Registra que uma ação virou tarefa. | `{page_id, action_index, task_id}` |
| `GET`/`POST` | `/api/journal/weekly-review` | Revisão de uma semana (qualquer data dela) / gerar. | `?week=` / `{week?}` |
| `GET` | `/api/journal/weekly-review/history` | Revisões anteriores. | `?limit=` |
| `PATCH` | `/api/journal/weekly-review/actions` | Compromisso da revisão virou tarefa. | `{week_start, action_index, task_id}` |

---

## Tarefas (`/api/tasks/*`)

Todos os endpoints exigem autenticação. Chamam a camada de lógica da Kaguya
(`agents/kaguya/tools_tasks.py`, `tools_projects.py`, `calendar_hub.py`, `gcal.py`, etc.).
É o maior router do webapp (~180 rotas), então as tabelas abaixo são compactas
(método | rota | o que faz) e organizadas por sub-recurso. Payloads campo a campo
estão nos contratos das specs: `specs/011-tasks-mvp/contracts/`,
`specs/012-tasks-recurrence/contracts/`, `specs/016-tasks-meudia/contracts/`,
`specs/019-tasks-calendar-hub/contracts/`, `specs/020-tasks-projetos/contracts/`,
`specs/024-kanban-rework/contracts/`, `specs/025-task-list-rework/contracts/`,
`specs/029-tasks-tiny-experiments/contracts/` e `specs/030-tasks-metas/contracts/`.

> **Ordem das rotas:** o `GET /api/tasks/{task_id}` genérico fica declarado no **final** do
> arquivo, depois de todos os caminhos literais (`/tags`, `/filters`, `/habits`, `/goals`,
> `/my-day`, etc.). Como `task_id` é `int`, o conversor de tipo rejeita esses nomes e não há
> ambiguidade de rota.

### Sidebar, listas, grupos e colunas (Kanban)

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/api/tasks/sidebar` | Payload único da sidebar (grupos + listas com contagem e flag de board). |
| `POST` | `/api/tasks/projects` | Cria uma lista (`context` opcional — `personal` padrão ou `work`, spec 038). |
| `PATCH` | `/api/tasks/projects/{project_id}` | Edita uma lista (renomear, mover de grupo, cor/ícone, reordenar, `context` — Inbox recusa `work`). |
| `DELETE` | `/api/tasks/projects/{project_id}` | Exclui uma lista; `?mode=move_to_inbox\|delete_tasks` decide o destino das tarefas (Inbox → 400). |
| `GET` | `/api/tasks/projects/archived` | Lista as listas arquivadas, com data de arquivamento e contagem de tarefas (spec 039). |
| `POST` | `/api/tasks/projects/{project_id}/archive` | Arquiva uma lista sem mover/apagar tarefas nem colunas (spec 039). Inbox → 400. |
| `POST` | `/api/tasks/projects/{project_id}/restore` | Restaura uma lista arquivada (spec 039). |
| `POST` | `/api/tasks/groups` | Cria um grupo de listas. |
| `PATCH` | `/api/tasks/groups/{group_id}` | Renomeia/reordena um grupo. |
| `DELETE` | `/api/tasks/groups/{group_id}` | Exclui um grupo (as listas dele ficam sem grupo). |
| `POST` | `/api/tasks/groups/{group_id}/context` | Define o contexto (`personal`\|`work`) de todas as listas do grupo de uma vez (spec 038, FR-003). |
| `GET` | `/api/tasks/projects/{project_id}/columns` | Lista as colunas do board de uma lista. |
| `POST` | `/api/tasks/columns` | Cria uma coluna (a primeira ativa o Kanban). |
| `PATCH` | `/api/tasks/columns/{column_id}` | Renomeia/reordena/marca "done" uma coluna; `kind` (`backlog`/`blocked`/`todo`/`doing`/`review`, ou `auto` = pelo nome) define o tipo — ver `agents/kaguya/CLAUDE.md` § Estados que não cobram. |
| `PUT` | `/api/tasks/projects/{project_id}/columns/order` | Reordena as colunas de uma lista de uma vez: body `{ids: [...]}` com TODAS as colunas na ordem final (atômico; ids diferentes das colunas da lista → 400). |
| `DELETE` | `/api/tasks/columns/{column_id}` | Exclui uma coluna (as tarefas dela ficam sem coluna). |
| `POST` | `/api/tasks/projects/{project_id}/copy-columns` | Copia a estrutura de colunas de outro board (sem tarefas; só se o destino ainda não tiver board). |

### Tarefas e subtarefas

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/api/tasks` | Lista as tarefas de uma lista, com subtarefas aninhadas (`?project_id=&include_completed=`). |
| `GET` | `/api/tasks/today` | Tarefas de hoje + vencidas (`{overdue, today}`). |
| `GET` | `/api/tasks/eisenhower` | Tarefas-pai abertas para a view Eisenhower (classificação derivada no front). |
| `POST` | `/api/tasks/filter-ids` | Regras avançadas do painel de Filtros (Lista, Quadro, Matriz e Calendário): body `{rules, space}` (mesma DSL das smart-lists, inclui `type` e várias listas/grupos) → `{ids}` das tarefas que casam (`ids: null` = sem filtro); regra inválida = 400. A tela cruza os ids com o que já carregou. |
| `GET` | `/api/tasks/search` | Busca tarefas abertas por texto (`?q=`). Única view que também traz tarefas de listas arquivadas — cada item ganha `archived: bool` (spec 039, FR-003). |
| `GET` | `/api/tasks/trash` | Lista a lixeira (soft delete), opcionalmente por lista. |
| `GET` | `/api/tasks/{task_id}` | Busca uma tarefa pelo id (com subtarefas, recorrência, tags e responsáveis). |
| `POST` | `/api/tasks` | Cria uma tarefa ou subtarefa (o webapp permite título vazio para edição inline). Campos da spec 088: `effort` (1 rápida · 2 média · 3 alta energia; `null` = sem), `executor` (`me`/`ai`/`ai_me`) e `deadline_time` (hora do prazo, informativa); o `PATCH /api/tasks/{id}` aceita os mesmos. |
| `PATCH` | `/api/tasks/{task_id}` | Edita uma tarefa (mover de lista aplica a regra da coluna). Aceita `deadline` (prazo/data fim; `null` limpa; 400 se antes de `due_date`). Mudar `due_date` leva o bloco de horário para o dia novo; `null` tira o bloco (spec 109). |
| `GET` | `/api/tasks/{task_id}/experiment` | `{experiment, available}`: o experimento de que a tarefa é o check-in, ou os experimentos sem tarefa para anexar; alimenta a seção "Experimento" do painel. |
| `POST` | `/api/tasks/{task_id}/complete` | Completa a tarefa; `needs_cascade` volta como 200 pedindo confirmação (repetir com `cascade=true`). |
| `POST` | `/api/tasks/{task_id}/reopen` | Reabre uma tarefa concluída (bloqueado se o pai está concluído). |
| `POST` | `/api/tasks/{task_id}/position` | Reordena uma tarefa entre dois vizinhos (posição esparsa). |
| `POST` | `/api/tasks/{task_id}/move` | Re-parenteia por DnD 3 zonas (before/child/after); `new_parent_id=null` promove a raiz. |
| `DELETE` | `/api/tasks/{task_id}` | Soft delete (lixeira); `?scope=this\|series` controla recorrentes. |
| `POST` | `/api/tasks/{task_id}/restore` | Restaura uma tarefa da lixeira. |
| `POST` | `/api/tasks/{task_id}/recurrence` | Anexa/substitui a regra de recorrência (exige `due_date`). |
| `DELETE` | `/api/tasks/{task_id}/recurrence` | Remove a recorrência (a tarefa volta a ser simples). |

> **spec 034**: `PATCH /api/tasks/{task_id}` ganhou os campos `gtd_status`
> (`next_action`\|`waiting`\|`someday`\|`null`), `waiting_note` e `context_id` — ver
> "Processamento do inbox" e "Contextos" abaixo.

### Processamento do inbox (GTD clarify) — spec 034

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/api/tasks/inbox/queue` | Itens do Inbox ainda não processados (`{items, total}`), ordenados por captura. |
| `POST` | `/api/tasks/inbox/{task_id}/process` | Aplica uma decisão (`next_action`\|`waiting`\|`someday`\|`schedule`\|`done`\|`trash`). |

### Views fixas de mercado (Todas/Hoje/Amanhã/Próximos 7 Dias/Inbox) — spec 034

Bloco fixo no topo da sidebar (FR-006) — não editável pelo usuário, sem linha em banco.

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/api/tasks/views/counts` | Contadores das 5 views, para os badges da sidebar. |
| `GET` | `/api/tasks/views/all` | Todas as tarefas abertas, independente de lista ou data. |
| `GET` | `/api/tasks/views/today` | Vencem hoje + atrasadas (mesma regra de "Hoje + Vencidas"). |
| `GET` | `/api/tasks/views/tomorrow` | Vencem amanhã. |
| `GET` | `/api/tasks/views/next7` | Vencem nos próximos 7 dias corridos (inclui hoje). |
| `GET` | `/api/tasks/views/inbox` | Tarefas-pai abertas do Inbox. |

### Contextos de execução — spec 034

Campo dedicado (não tag) — no máximo um contexto por tarefa.

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/api/tasks/contexts` | Lista os contextos (ordem da sidebar). |
| `POST` | `/api/tasks/contexts` | Cria um contexto (400 se já existir com o mesmo nome, ignorando caixa). |
| `PATCH` | `/api/tasks/contexts/{context_id}` | Renomeia/reordena/reicona um contexto. |
| `DELETE` | `/api/tasks/contexts/{context_id}` | Exclui um contexto (as tarefas ficam sem contexto, nunca são apagadas). |

### Tags

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/api/tasks/tags` | Lista todas as tags (ordem alfabética). |
| `POST` | `/api/tasks/tags` | Cria uma tag (400 se já existir com o mesmo nome, ignorando caixa). |
| `PATCH` | `/api/tasks/tags/{tag_id}` | Renomeia/recolore uma tag. |
| `DELETE` | `/api/tasks/tags/{tag_id}` | Exclui uma tag (os vínculos somem; as tarefas permanecem). |
| `GET` | `/api/tasks/by-tag` | Tarefas abertas com uma determinada tag (`?name=` com ou sem `#`). |

### Smart-lists (filtros salvos)

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/api/tasks/filters` | Lista as smart-lists salvas (ordem da sidebar). |
| `GET` | `/api/tasks/filters/today-overdue` | Smart-list built-in "Hoje + Vencidas" (não persistida). |
| `GET` | `/api/tasks/filters/builtins` | Built-ins GTD adicionais (Próximas Ações, Aguardando, Algum dia, Rápidas, Alta energia). |
| `GET` | `/api/tasks/filters/builtin/{key}/tasks` | Tarefas que casam com um built-in GTD (lista plana). |
| `POST` | `/api/tasks/filters` | Cria uma smart-list (rejeita regra sem condição com 400). |
| `PATCH` | `/api/tasks/filters/{filter_id}` | Edita uma smart-list (nome, regras, ícone, view padrão, posição). |
| `DELETE` | `/api/tasks/filters/{filter_id}` | Exclui uma smart-list (nenhuma tarefa é afetada). |
| `GET` | `/api/tasks/filters/{filter_id}/tasks` | Abre uma smart-list: `{tasks, orphans}` (referências órfãs sinalizadas). |

### Kanban views (spec 024) e board de grupo (spec 025)

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/api/tasks/kanban-views` | Lista as views de Kanban (sempre inclui a built-in "Completa"). |
| `POST` | `/api/tasks/kanban-views` | Cria uma view customizada (valida display/slots). A view cuida só da aparência: filtro é smart-list (spec 110). |
| `PATCH` | `/api/tasks/kanban-views/{view_id}` | Edita uma view; a built-in "Completa" é imutável (400). |
| `DELETE` | `/api/tasks/kanban-views/{view_id}` | Exclui uma view customizada (a built-in não pode). |
| `GET` | `/api/tasks/kanban-views/{view_id}/board` | Tarefas do board de uma lista com o filtro da view aplicado (`?project_id=`). |
| `GET` | `/api/tasks/groups/{group_id}/board` | Board agregado do grupo: colunas de mesmo nome mescladas entre as listas. |
| `POST` | `/api/tasks/kanban-board` | Tarefas do board de uma lista filtradas por regras avulsas (mesmo DSL das smart-lists; inclui concluídas). Body: `KanbanBoardBody`. |
| `POST` | `/api/tasks/groups/{group_id}/board-filter` | Ids das tarefas do grupo que cumprem as regras (`ids: null` = sem filtro). Body: `GroupBoardFilterBody`. |

### Calendário e Calendar Hub (fatia 019)

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/api/tasks/calendar` | Tarefas datadas + ocorrências virtuais das recorrentes na janela (`?start=&end=&project_id=`). Cada uma traz `tags` e `assignees` (as virtuais herdam os da série). |
| `GET` | `/api/tasks/calendar/sources` | Fontes de calendário do hub (kaguya, nami, frieren, violet, akane, marin, mai, komi + calendários Google), com prefs. Os 7 calendários-espelho da spec 069 (`Nami — Finanças` … `Komi — Pessoas`) são **omitidos** — a fonte do hub já os representa; ver o parágrafo abaixo. |
| `GET` | `/api/tasks/calendar/aggregate` | Agrega eventos de todos os provedores num feed único (`?start=&end=&sources=`). |
| `GET` | `/api/tasks/calendar/prefs` | Preferências de exibição (cor/visibilidade) de todos os calendários. |
| `PATCH` | `/api/tasks/calendar/prefs/{calendar_id}` | Atualiza as preferências de um calendário (upsert parcial); `context` (`personal`\|`work`, spec 038) decide contra qual capacity do Meu Dia os eventos contam. |
| `GET` | `/api/tasks/calendar/calendars` | Lista os calendários Google da conta (com `is_main`/`is_kaguya`). |
| `GET` | `/api/tasks/calendar/events` | Eventos Google no intervalo. Exclui `gcal._DEFAULT_EXCLUDE` ("Kaguya — Tarefas", "TickTick" e os 7 espelhos da spec 069) — mas **não** "Kaguya — Hábitos": os alertas de hábito (spec 067) precisam chegar ao grid. Falha vira lista vazia. |
| `GET` | `/api/tasks/calendar/gcal-status` | Verifica se o Google Calendar está autenticado (`{connected, reason}`). |
| `POST` | `/api/tasks/calendar/events` | Cria evento no calendário principal (GOOGLE_CALENDAR_MAIN_CALENDAR_ID). |
| `PATCH` | `/api/tasks/calendar/events/{event_id}` | Atualiza campos de um evento Google (parcial). |
| `DELETE` | `/api/tasks/calendar/events/{event_id}` | Remove um evento Google (irreversível; `?calendar_id=` para secundários). |

Cada item de `/calendar/sources` traz `id`, `account` (`"makima"` para a suíte de agentes,
`"Google"` para calendários externos), `kind` (`"base"` p/ fonte gerenciada, `"integration"`
p/ calendário Google de terceiros), `name`, `color` (OKLCH ou hex), `visible`, `position`,
`writable` e `context` (`personal`\|`work`, só nas `integration`). Dois casos especiais no
endpoint (`calendar_sources_route`):

- **Espelhos da spec 069** — `_SKIP_NAMES` (= `gcal.MIRRORED_SOURCES.values()` + `"TickTick"`)
  filtra os 7 calendários-espelho da injeção de fontes Google; a fonte do hub (`nami`,
  `frieren`, …) já os cobre na seção "Makima". Sem isso cada agente apareceria em dobro.
- **"Kaguya — Hábitos"** (spec 067) — não é fonte do hub (os alertas são eventos recorrentes
  reais do Google, servidos por `/calendar/events` e filtrados client-side por
  `gcal:<calendar_id>`). O endpoint reformata essa entrada para viver na seção "Makima":
  `account:"makima"`, `kind:"base"`, `name:"Kaguya · Hábitos"`, inserida logo após a fonte
  `kaguya` — mas o `id` **continua** `gcal:<id>` (senão os alertas somem do grid).

### Hábitos (fatia 014 de tasks)

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/api/tasks/habits` | Lista os hábitos ativos, com força, aderência e estado de hoje. |
| `POST` | `/api/tasks/habits` | Cria um hábito (400 se a frequência for inválida). |
| `GET` | `/api/tasks/habits/{habit_id}` | Detalhe de um hábito (com força/aderência). |
| `PATCH` | `/api/tasks/habits/{habit_id}` | Edita um hábito (nome, frequência, meta, ícone, cor). |
| `DELETE` | `/api/tasks/habits/{habit_id}` | Arquiva um hábito (soft delete — histórico preservado). |
| `GET` | `/api/tasks/habits/{habit_id}/history` | Check-ins de um ano (esparso) para o heatmap anual (`?year=`). |
| `POST` | `/api/tasks/habits/{habit_id}/checkin` | Registra/atualiza o check-in de um dia (um por dia). |
| `DELETE` | `/api/tasks/habits/{habit_id}/checkin` | Remove o check-in de um dia (`?date=`; vazio = hoje). |
| `GET` | `/api/tasks/habits/source-providers` | Lista as fontes automáticas de check-in registradas (spec 036 — ex.: diário da Violet, leitura da Frieren). |
| `POST` | `/api/tasks/habits/{habit_id}/my-day` | Adiciona o hábito ao Meu Dia de uma data (spec 067; body opcional `{date}`, ausente = hoje). |
| `DELETE` | `/api/tasks/habits/{habit_id}/my-day` | Tira o hábito do Meu Dia (spec 067), sem arquivá-lo. |

`POST`/`PATCH /api/tasks/habits/*` ganharam `schedules` (`[{weekday: "MO".."SU", time: "HH:MM"|null}]`
— alertas semanais no Google Calendar, calendário dedicado "Kaguya — Hábitos", separado de
"Kaguya — Tarefas"), `reminder_lead_min` (antecedência do popup, em min) e `duration_min`
(duração do bloco no evento; o `PATCH` também aceita `clear_duration`) — spec 067. Em `PATCH`,
`schedules` ausente preserva o conjunto atual; enviar uma lista (mesmo vazia) **substitui** o
conjunto inteiro. Independentes de `freq_num`/`freq_den` — não entram no cálculo do score.
`GET /api/tasks/habits/*` ecoam os mesmos campos de volta, mais `in_my_day` (selecionado para o
Meu Dia de hoje). `GET /api/tasks/my-day` ganhou a chave `habitos` (spec 067) — hábitos
selecionados via as duas rotas acima; sua `duration_min` já entra somada em `capacity`/
`capacity_personal` (nunca `capacity_work` — hábitos não têm contexto) e não é afetada pelo modo
férias.
`GET /api/tasks/my-day` também traz `atrasadas`/`atrasadas_work`/`atrasadas_personal` (vencidas
antes de hoje, fora do Meu Dia, nunca evento) e, em `eventos`, os eventos criados na Kaguya
(`calendar_id: "kaguya"`, com `task_id` para abrir a tarefa).

### Tiny Experiments (spec 029)

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/api/tasks/experiments` | Lista os experimentos (`?include_completed=` para incluir concluídos). |
| `GET` | `/api/tasks/experiments/due-today` | Experimentos cuja cadência cai hoje e ainda sem check-in (para o Meu Dia). |
| `POST` | `/api/tasks/experiments` | Cria um experimento (400 se `end_date < start_date` ou cadência inválida). Com `create_task: true` (+ `task_title`, `due_time`, `project_id` opcionais) cria junto a tarefa recorrente do check-in. |
| `GET` | `/api/tasks/experiments/{experiment_id}` | Detalhe (com `logs` e métricas derivadas). |
| `PATCH` | `/api/tasks/experiments/{experiment_id}` | Edita (fórmula, why/hipótese, cadência, datas). |
| `DELETE` | `/api/tasks/experiments/{experiment_id}` | Exclui (hard delete — check-ins vão junto por CASCADE). O Desfazer da criação pede também a tarefa criada junto. |
| `POST` | `/api/tasks/experiments/{experiment_id}/log` | Registra/atualiza o check-in de um período (upsert; permite backfill). |
| `DELETE` | `/api/tasks/experiments/{experiment_id}/log` | Remove o check-in de um período (`?period_date=`). |
| `POST` | `/api/tasks/experiments/{experiment_id}/pause` | Pausa um experimento ativo. |
| `POST` | `/api/tasks/experiments/{experiment_id}/resume` | Retoma um experimento pausado. |
| `GET` | `/api/tasks/experiments/to-review` | Terminados e ainda não vistos (o convite do Meu Dia). |
| `POST` | `/api/tasks/experiments/{experiment_id}/review` | Encerra só com a escolha (`persist`/`pivot`/`pause`); aprendizado, surpresa e comparação são opcionais. A série da tarefa do check-in acaba. |
| `POST` | `/api/tasks/experiments/{experiment_id}/reopen` | Desfaz o encerramento, com a tarefa. |
| `POST` | `/api/tasks/experiments/{experiment_id}/invite` | Dispensa o convite, ou o traz de volta. |
| `POST` / `DELETE` | `/api/tasks/experiments/{experiment_id}/reading` | Pede a leitura da IA (nunca em saúde) ou a tira. |
| `POST` | `/api/tasks/experiments/{experiment_id}/task` | Usa uma tarefa existente (`{task_id}`) como o check-in: a repetição dela vira a do experimento. 400 se já houver tarefa. |
| `DELETE` | `/api/tasks/experiments/{experiment_id}/task` | Desvincula a tarefa (ela e a repetição continuam; o check-in volta a ser manual). |

### Metas (spec 030)

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/api/tasks/goals` | Lista as metas (`?include_completed=` inclui encerradas; `?include_drafts=`, rascunhos). |
| `GET` | `/api/tasks/goals/value-areas` | As áreas da Avaliação dos Valores com a própria frase. Fora da cópia sem internet. |
| `POST` | `/api/tasks/goals/compare-value` | Compara a meta com o valor escolhido, por IA. Só a pedido; saúde não é enviada. |
| `POST` | `/api/tasks/goals/experiment-ideas` | Até 3 ideias de teste por IA. Não grava nada. |
| `GET` | `/api/tasks/goals/areas` | Contagem de metas ativas por área da vida. |
| `GET` | `/api/tasks/goals/linkable` | Itens vinculáveis a uma meta (`?item_type=experiment\|task\|habit`). |
| `POST` | `/api/tasks/goals` | Cria uma meta (400 se o prazo for inválido). |
| `GET` | `/api/tasks/goals/{goal_id}` | Detalhe (com `milestones`, `movements` e progresso). |
| `PATCH` | `/api/tasks/goals/{goal_id}` | Edita uma meta (título, métrica, prazo, área, `metric_current`, etc.). |
| `DELETE` | `/api/tasks/goals/{goal_id}` | Manda para a lixeira. |
| `POST` | `/api/tasks/goals/{goal_id}/restore` | Traz da lixeira com tudo. |
| `POST` / `DELETE` | `/api/tasks/goals/{goal_id}/log` | Registra o dia (`normal` ou `minimum`) ou tira o registro; devolve o que havia antes. |
| `PUT` | `/api/tasks/goals/{goal_id}/weeks/{week_start}` | Marca a semana como difícil ou anota o que atrapalhou. |
| `POST` | `/api/tasks/goals/{goal_id}/milestones` | Adiciona um marco. |
| `PATCH` | `/api/tasks/goals/{goal_id}/milestones/{milestone_id}` | Edita um marco (renomear, concluir/reabrir). |
| `DELETE` | `/api/tasks/goals/{goal_id}/milestones/{milestone_id}` | Remove um marco. |
| `POST` | `/api/tasks/goals/{goal_id}/link` | Vincula um item (experimento/tarefa/hábito) à meta. |
| `POST` | `/api/tasks/goals/{goal_id}/unlink` | Desvincula um item (ele permanece na sua seção). |
| `POST` | `/api/tasks/goals/{goal_id}/review` | Responde à pergunta leve: `continue`, `change`, `let_go` ou nada (dispensar). |
| `DELETE` | `/api/tasks/goals/{goal_id}/reviews/{review_id}` | Desfaz a última resposta. |

### Spec 075 — espaço, agenda, edição em massa, histórico e planejamento

Parâmetros novos em rotas existentes: `?space=work|personal` (omitido = tudo) em `/views/*`, `/views/counts`, `/today`,
`/eisenhower`, `/calendar`, `/search`, `/filters/*/tasks`, `/filters/builtin/*/tasks` e `/stats`; `?include_deferred=true`
em `GET /api/tasks` (por padrão as tarefas adiadas e as de projeto sequencial que não são a próxima ação ficam de fora).
`PATCH /api/tasks/{id}` aceita `start_date` (adiar), `follow_up_date`, `waiting_person_id`, `duration_min` e `column_id`
com `null` (limpa). `POST`/`PATCH /api/tasks` aceitam `reminder_lead_min` (minutos antes do horário em que o **app avisa por push**:
omitido/`null` = padrão de 10 · `0` = na hora · `-1` = sem aviso; só vale para tarefa com horário). `POST /api/tasks/groups` aceita `context`; `PATCH /projects/{id}` aceita `review_interval_days` e `sequential`.
Para vários avisos por tarefa, envie `reminder_leads_min` no POST ou PATCH, por exemplo `[1440, 30, 0]`. Aceita minutos inteiros distintos de 0 a 10080. A lista vazia desativa os avisos. O primeiro valor também fica em `reminder_lead_min`. Alterar apenas o campo antigo substitui a lista. Omitir ambos no PATCH mantém a configuração.

| Método | Rota | O que faz |
|---|---|---|
| `GET` / `PATCH` | `/api/tasks/schedule` | Agenda de trabalho (dias, expediente, almoço, acordar/dormir). Base dos dois tempos livres. |
| `GET` | `/api/tasks/schedule/overrides` | Exceções por dia (sábado trabalhado, folga). |
| `PUT` / `DELETE` | `/api/tasks/schedule/overrides/{day}` | Cria/atualiza ou remove a exceção de um dia (`AAAA-MM-DD`). |
| `GET` / `POST` | `/api/tasks/{id}/dependencies` | Lista (`blocked_by`, `blocking`, `is_blocked`) ou adiciona "depende de" (ciclo → 400). |
| `DELETE` | `/api/tasks/{id}/dependencies/{blocked_by_id}` | Remove a dependência. |
| `POST` | `/api/tasks/bulk` | Ação em massa em uma transação (`complete`, `reopen`, `delete`, `set_project`, `set_priority`, `set_due_date`, `set_start_date`, `add_tag`, `remove_tag`, `add_to_my_day`, `remove_from_my_day`, `postpone`, `move_to_day`). `move_to_day` recebe `value: {day, from}`, muda o dia e leva junto o bloco de horário, com a mesma hora; se a tarefa já não está em `from`, recusa (spec 109). `set_due_date` também leva o bloco, e sem data tira o bloco; `postpone` leva o bloco que estava antes do dia escolhido. `postpone` leva a tarefa para o dia de `value`: o início muda, o vencimento só se for antes, e o prazo final nunca. `complete` com `value: "ask"` devolve `needs_cascade` sem gravar quando há subtarefas abertas. Devolve `undo` (snapshot). |
| `POST` | `/api/tasks/bulk/undo` | Desfaz uma ação em massa a partir do `undo` devolvido. |
| `GET` | `/api/tasks/completed` | Logbook: concluídas por dia local (`?start=&end=&space=&project_id=&q=&limit=&offset=`), com a contagem por dia. |
| `GET` | `/api/tasks/{id}/activity` | Histórico de eventos da tarefa (`task_activity`). |
| `GET` | `/api/tasks/trash/detailed` | Lixeira com origem, data e nº de subtarefas. |
| `POST` | `/api/tasks/trash/restore` · `/trash/purge` · `/trash/empty` | Restaura, exclui de vez ou esvazia (a UI confirma antes). |
| `POST` | `/api/tasks/{id}/duplicate` · `/projects/{id}/duplicate` | Duplica a tarefa (com subtarefas) ou a lista. |
| `GET` / `DELETE` | `/api/tasks/templates` · `/templates/{id}` | Lista / remove templates. |
| `POST` | `/api/tasks/templates/task/{id}` · `/templates/project/{id}` | Salva a tarefa/lista como template. |
| `POST` | `/api/tasks/templates/{id}/apply` | Aplica o template (datas relativas a hoje). |
| `GET` | `/api/tasks/stats` | `StatsPayload` do DS (`?year=&month=&space=`) + bloco `planning` (planejado × feito, empurradas, estimativas, sobrecarga, idade, horas produtivas e `insights` com ação sugerida). |
| `GET` | `/api/tasks/tags/counts` | Etiquetas com contagem de abertas/total. |
| `POST` | `/api/tasks/tags/{id}/merge` | Mescla uma etiqueta em outra. |
| `GET` | `/api/tasks/projects/deleted` · `POST /projects/{id}/restore-deleted` | Listas excluídas (Lixeira) e restauração. |
| `GET` | `/api/tasks/projects/due-review` | Listas vencidas pela cadência de revisão (`review_interval_days`). |
| `GET` | `/api/tasks/habits/archived` · `POST /habits/{id}/restore` | Hábitos arquivados e restauração (o histórico volta intacto). |

### Metas e Hábitos cross-agent (spec 036)

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/api/tasks/goals/link-providers` | Lista os provedores de vínculo de meta registrados (ex.: livros da Frieren). |
| `GET` | `/api/tasks/goals/link-providers/{provider_id}/search` | Busca itens vinculáveis num provedor (`?q=`; lista vazia se o provedor falhar). |
| `POST` | `/api/tasks/goals/{goal_id}/links` | Vincula um item de outro agente à meta (`{provider_id, entity_id}`). |
| `DELETE` | `/api/tasks/goals/{goal_id}/links/{provider_id}/{entity_id}` | Desvincula (o item de origem nunca é tocado). |
| `PATCH` | `/api/tasks/goals/{goal_id}/metric-mode` | Alterna a métrica entre `manual` e `auto` (`{mode}`). |

`GET /api/tasks/goals/{goal_id}` ganha `metric_mode` na meta e `movements.external` (grupos por
`provider_id`, cada um com `provider_name`, `unavailable` e `items`). `GET /api/tasks/habits/*`
ganham `source_provider_id`/`done_today_source` no hábito e `source` em cada dia do histórico
(`manual`/`auto`/`both`). Ver `specs/036-goal-habit-links/contracts/rest-api.md`.

### Meu Dia e time-blocking (fatia 016)

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/api/tasks/my-day` | Ritual do Meu Dia: plano, pendências de ontem, sugestões e capacity (`?date=`; vazio = hoje). Inclui também `plano_work`/`plano_personal`, `pendencias_ontem_work`/`_personal`, `sugestoes_work`/`_personal` e `capacity_work`/`capacity_personal` (spec 038) — os campos sem sufixo continuam sendo a união (visão única). Os eventos em `eventos`/`eventos_work`/`eventos_personal` trazem `location` (spec 039, pode ser `""`). Ganhou `habitos` (spec 067) — hábitos selecionados via `POST /api/tasks/habits/{id}/my-day`; sua duração já está somada em `capacity`/`capacity_personal`. |
| `POST` | `/api/tasks/{task_id}/my-day` | Marca a tarefa no Meu Dia de uma data (body opcional; ausente = hoje). |
| `GET` | `/api/tasks/my-day/prefs` | Preferência do modo férias (`hide_work`, spec 065). |
| `PATCH` | `/api/tasks/my-day/prefs` | Liga/desliga o modo férias: esconde o contexto Trabalho no Meu Dia e no digest. Body: `{hide_work}`. |
| `DELETE` | `/api/tasks/{task_id}/my-day` | Tira a tarefa do Meu Dia (não a apaga). |
| `POST` | `/api/tasks/{task_id}/reschedule` | Atalho do ritual de pendências: hoje, amanhã ou fora do Meu Dia. |
| `POST` | `/api/tasks/{task_id}/time-block` | Grava o bloco de tempo (`end_at` é derivado se ausente). |
| `DELETE` | `/api/tasks/{task_id}/time-block` | Remove o bloco de tempo (mantém a tarefa no plano). |

### Revisão semanal guiada (spec 035)

Passos individuais reusam rotas já existentes (`/inbox/queue`, `/inbox/{id}/process`,
`/filters/builtin/{key}/tasks`, `/projects`, `/calendar/aggregate`) — as rotas abaixo cobrem só
o **estado da revisão em si**.

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/api/tasks/reviews/current` | Revisão aberta (ou `null`) — leitura pura. |
| `POST` | `/api/tasks/reviews/start` | Inicia uma revisão nova, ou retoma a aberta (`resumed: bool` na resposta). |
| `PATCH` | `/api/tasks/reviews/{review_id}/step` | Marca um dos 6 passos como visto (idempotente). |
| `POST` | `/api/tasks/reviews/{review_id}/complete` | Conclui a revisão (`note` opcional). Passos faltando → 200 com `{"error": "steps_pending", "missing": [...]}`. |
| `GET` | `/api/tasks/reviews/last` | Revisão concluída mais recente (indicador do painel), ou `null`. |
| `GET` | `/api/tasks/reviews/history` | Histórico de revisões concluídas, mais recente primeiro. |
| `GET` | `/api/tasks/reviews/waiting-ordered` | Itens "aguardando" ordenados pelos mais antigos primeiro (passo 3). |
| `POST` | `/api/tasks/projects/{project_id}/mark-reviewed` | Marca a lista como revisada agora (passo 4). |

O lembrete de domingo (US3) não tem rota REST — é enviado direto ao Telegram pelo job agendado
`weekly_review_reminder` (ver `scheduler/CLAUDE.md`).

### Foco gameficado (spec 037 + spec 062)

Tempo restante nunca é contado só no cliente — `/focus/active` traz `started_at`/duração e o
widget deriva o countdown localmente entre buscas. `/focus/active` também encerra
sozinho, antes de responder, a sessão cujo foco e pausa já passaram: chegou ao fim, `completed` com o tempo planejado e o
check-in do hábito; pausada e esquecida antes do fim, `abandoned` (spec 112). Streak, espécie da árvore e conquistas são sempre calculados na leitura
— nenhuma delas tem coluna própria no banco.

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/api/tasks/focus/prefs` | Preferência atual de duração (foco/pausa), lembrada entre sessões. |
| `GET` | `/api/tasks/focus/active` | Sessão ativa (com `phase`/`remaining_sec`/`growth`), ou `null`. |
| `POST` | `/api/tasks/focus/start` | Inicia uma sessão (`task_id?`, `habit_id?`, `focus_min`, `break_min`, `force?`, `remember?`); 409 se já existe uma ativa e `force` é falso. `remember: false` não muda a duração de costume. `count_up: true` liga o cronômetro: ignora as durações, e a resposta traz `elapsed_sec`. `activity: {kind: "free", ref: "texto"}` dá um nome livre. |
| `GET` | `/api/tasks/focus/timed` | Até 3 coisas cronometradas por último: `[{name, minutes, times}]`, com `minutes` = mediana. Só entram as concluídas, com nome e de 1 minuto ou mais. |
| `DELETE` | `/api/tasks/focus/{id}` | Descarta a sessão ativa, como se não tivesse começado (Desfazer do "Começar 15 min"). |
| `POST` | `/api/tasks/focus/{id}/pause` · `/resume` | Pausa ou retoma em todos os aparelhos; devolve a sessão com `paused_at` (spec 093). |
| `POST` | `/api/tasks/focus/{id}/reopen` | Desfaz a conclusão ou a desistência de até 10 min: o foco volta de onde parou. `{check_in_before?}` = o que `finish` devolveu, para restaurar o check-in do hábito. |
| `POST` | `/api/tasks/focus/{id}/finish` | Conclui a sessão ativa (`note?` opcional); registra `outcome='completed'` e, se houver `habit_id`, faz o check-in do hábito na mesma transação (`habit_checked_in` na resposta). |
| `POST` | `/api/tasks/focus/{id}/cancel` | Cancela a sessão ativa (`reason?` opcional, texto livre) — `outcome='cancelled'`. |
| `GET` | `/api/tasks/focus/today` | Resumo do dia local: tempo total focado + número de sessões. |
| `GET` | `/api/tasks/focus/week` | Série dos últimos 7 dias locais (hoje incluso). |
| `GET` | `/api/tasks/focus/history` | Sessões **encerradas** de um dia local (`?date=`; vazio = hoje) — inclui canceladas/abandonadas, com `outcome`/`cancel_reason`. |
| `GET` | `/api/tasks/focus/stats?start=&end=` | Payload único do overview: totais, série por dia/hora, desfechos, streak, rankings e sessões cruas do período (spec 062). |
| `GET` | `/api/tasks/focus/heatmap?year=` | Heatmap anual de minutos focados por dia. |
| `GET` | `/api/tasks/focus/achievements` | Catálogo inteiro de conquistas, avaliado contra o histórico completo. |
| `GET` | `/api/tasks/{task_id}/focus-summary` | Tempo acumulado de foco numa tarefa (cabeçalho do `TaskModal`). |

### Meu Dia — contexto Trabalho/Pessoal (spec 038)

O contexto é propriedade da **lista** (`context` em `/projects`) e do **calendário**
(`context` em `/calendar/prefs`) — nunca da tarefa (herdado por JOIN, nunca copiado). O motor
de capacity não muda: `/my-day` só passa a chamar a mesma função 3× (total, trabalho,
pessoal). Ver as rotas já listadas acima (`/projects`, `/groups/{id}/context`,
`/calendar/prefs/{id}`, `/my-day`) — nenhuma rota nova exclusiva desta spec além de
`/groups/{id}/context`.

### Arquivar listas + localização nos eventos (spec 039)

Arquivar reusa `task_projects.archived_at` (já existia, gravado internamente por
`delete_project`) — `archive_project`/`restore_project` não tocam tarefas/colunas, diferente
da exclusão. Todas as views operacionais (`/my-day`, `/calendar`, `/eisenhower`,
`/filters/*`, `/views/*`, `/tags/{name}`) excluem listas arquivadas; `/search` é a única
exceção (sinaliza com `archived: bool`). `/my-day` também passa a trazer `location` em cada
evento (antes só chegava na agenda/popover do Calendar Hub).

### Lembrete de pagamento cross-agent (spec 047, US4)

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `POST` | `/api/tasks/reminders` | Cria lembrete de pagamento na lista "Finanças" a partir de um vencimento da Nami (Dashboard). Chama `create_expense_reminder` (cross-agent já existente); protege contra duplicata — mesmo título + mesma `due_date` numa tarefa aberta não cria de novo, devolve a existente com `duplicate: true`. | Body: `CreateReminderBody` |

---

## Filmes (`/api/movies/*`)

Todos os endpoints exigem autenticação. Chamam as tools da Akane (`agents/akane/`), com
metadados do TMDB e sincronização opcional com o Letterboxd (RSS). Contrato detalhado:
`specs/015-akane-filmes/contracts/movies-api.md`.

### Busca, catálogo e telas agregadas

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/movies/sessoes` | Sessões de cinema nos cinemas favoritos (spec 086). Devolve `{ok, data, total, sessoes[], na_watchlist[], avisos[]}`; `422` com `detail` para data/hora/cinema inválidos. | `?filme=&data=AAAA-MM-DD&hora_minima=HH:MM&cinemas=eldorado,paulista` ou por proximidade `&perto_de=região da Paulista` / `&lat=&lng=` + `&raio_km=3` |
| `GET` | `/api/movies/tmdb/search` | Busca filmes no TMDB por título (não grava nada). Cada resultado inclui `local_id`/`in_catalog` (spec 049) e `local_status` (`watchlist`, `watched` ou `null`) — permite logar reassistida de um filme já catalogado em vez de recriar. | `?q=termo` (obrigatório) |
| `GET` | `/api/movies` | Lista o catálogo com filtros e ordenação. | `?status=&sort=&genre=&tag=&filter=` |
| `POST` | `/api/movies` | Adiciona filme ao catálogo (metadados do TMDB se houver `tmdb_id`). | Body: `AddMovieBody` |
| `GET` | `/api/movies/watchlist` | Filmes na watchlist (`status='watchlist'`). | — |
| `GET` | `/api/movies/diary` | Diário de sessões em ordem cronológica decrescente. | `?limit=N` |
| `GET` | `/api/movies/watch-locations` | Sugestões incrementais de locais, ordenadas por uso e nome. | `?q=texto` |
| `POST` | `/api/movies/watch-locations` | Cria ou reutiliza local normalizado; `kind` é `cinema` ou `streaming`. | Body: `{name, kind}` |
| `DELETE` | `/api/movies/watch-locations/{location_id}` | Desfaz o cadastro de um local. `409` se alguma sessão já o usa. | — |
| `GET` | `/api/movies/home` | Todos os blocos da tela Início numa única chamada. | — |
| `GET` | `/api/movies/stats` | Estatísticas + Rewind no contrato `StatsPayload` (spec 072): `kpis` com `prev` do mesmo trecho do ano anterior, `daily`/`monthly` (sessões), `distribution` (notas por filme distinto), `rankings` (gêneros, diretores, décadas, países, idiomas, companhia — contam filmes distintos), `records`, `moments`; a extensão `first_year` limita o seletor de ano. Substituiu o antigo `/stats` e o `/rewind`. | `?year=YYYY&month=1-12` |
| `GET` | `/api/movies/heatmap` | Sessões por dia do ano (para o heatmap). | `?year=YYYY` |
| `GET` | `/api/movies/people` | Pessoas mais frequentes no catálogo (direção + elenco). | `?limit=N` |
| `GET` | `/api/movies/tags` | Nuvem de etiquetas com contagem e flag de pessoa. | — |
| `POST` | `/api/movies/sync-letterboxd` | Sincroniza o RSS do Letterboxd com o catálogo (idempotente; devolve 202). | — |

### Favoritos e listas

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/movies/favorites` | Vitrine de favoritos em ordem de posição. | — |
| `PUT` | `/api/movies/favorites` | Substitui a vitrine (máx. 4 filmes vistos; transação atômica). | Body: `FavoritesBody` |
| `GET` | `/api/movies/lists` | Todas as listas com contagem de filmes. | — |
| `POST` | `/api/movies/lists` | Cria uma lista/coleção (devolve 201). | Body: `CreateListBody` |
| `GET` | `/api/movies/lists/{list_id}` | Detalhe de uma lista com seus filmes. | — |
| `PATCH` | `/api/movies/lists/{list_id}` | Atualiza campos da lista (todos opcionais). | Body: `UpdateListBody` |
| `DELETE` | `/api/movies/lists/{list_id}` | Remove a lista e seus itens (CASCADE). Devolve a cópia em `kept`. | — |
| `POST` | `/api/movies/lists/{list_id}/restore` | Desfaz a exclusão: a lista volta com o mesmo ID, cor, data e ordem. | Body: o `kept` da exclusão |
| `POST` | `/api/movies/lists/{list_id}/items` | Adiciona um filme à lista (devolve 201). `already: true` se ele já estava nela (a posição fica). | Body: `AddToListBody` |
| `DELETE` | `/api/movies/lists/{list_id}/items/{movie_id}` | Remove um filme da lista. | — |

### Detalhe e ações por filme

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/movies/{movie_id}` | Detalhe completo: metadados + people + Cofre + diário (aceita fuzzy match). | — |
| `POST` | `/api/movies/{movie_id}/watch` | Registra uma sessão de visualização (devolve 201), com `companion_ids` e `watch_location_id` opcionais. | Body: `LogWatchBody` |
| `POST` | `/api/movies/{movie_id}/refresh-metadata` | "Buscar Dados" (spec 050) — rebusca metadados no TMDB e sobrescreve os campos de catálogo; nunca toca em dado pessoal. `tmdb_id` opcional aplica um candidato específico (troca de match). Devolve `previous`. | Body: `RefreshMetadataBody` |
| `PATCH` | `/api/movies/{movie_id}/catalog` | Edita manualmente os campos de catálogo (título, ano, diretor, gêneros, duração, sinopse) — spec 050. Devolve `previous`. | Body: `UpdateMovieCatalogBody` |
| `PATCH` | `/api/movies/{movie_id}/rating` | Define a nota atual do filme. | Body: `RatingBody` |
| `PATCH` | `/api/movies/{movie_id}/like` | Marca/desmarca o coração (curtir). | Body: `LikeBody` |
| `PATCH` | `/api/movies/{movie_id}/status` | Atualiza o status (watchlist ↔ watched). Devolve `previous`. | Body: `StatusBody` |
| `POST` | `/api/movies/{movie_id}/undo` | Desfaz mudança de situação, edição de dados ou troca pelo TMDB. `409` se o filme mudou de novo depois. | Body: `{previous}` |
| `POST` | `/api/movies/{movie_id}/restore` | Desfaz a exclusão: volta com diário, listas, Cofre e vitrine. `409` se o mesmo filme foi adicionado de novo. | — |
| `PATCH` | `/api/movies/{movie_id}/notes` | Atualiza as anotações soltas do filme. | Body: `NotesBody` |
| `DELETE` | `/api/movies/{movie_id}` | Soft delete (preserva o diário). | — |
| `GET` | `/api/movies/{movie_id}/vault` | Itens do Cofre do filme. | — |
| `POST` | `/api/movies/{movie_id}/vault` | Adiciona um item ao Cofre (devolve 201). | Body: `AddVaultItemBody` |
| `DELETE` | `/api/movies/vault/{vault_id}` | Remove um item do Cofre. Devolve a cópia em `kept`. | — |
| `POST` | `/api/movies/vault/{vault_id}/restore` | Desfaz a remoção: o item volta com o mesmo ID e lugar. | Body: o `kept` da remoção |
| `PATCH` | `/api/movies/diary/reorder` | Reordena sessões de um mesmo dia (spec 050) — registrada antes de `/diary/{diary_id}` para não colidir com o path param. | Body: `ReorderDiaryBody` |
| `PATCH` | `/api/movies/diary/{diary_id}` | Edita sessão e contexto: campo omitido preserva; `companion_ids: []` remove acompanhantes e `watch_location_id: null` remove local. | Body: `UpdateDiaryEntryBody` |
| `DELETE` | `/api/movies/diary/{diary_id}` | Remove uma sessão do diário e recalcula contadores. | — |
| `POST` | `/api/movies/diary/{diary_id}/restore` | Desfaz a exclusão: a sessão volta com a mesma origem, pessoas e ordem do dia. | — |
| `POST` | `/api/movies/diary/{diary_id}/undo` | Desfaz um registro: tira a sessão e devolve estado, nota, coração e datas do filme. | Body: `{previous}`, como veio em `POST /{movie_id}/watch` |
| `POST` | `/api/movies/diary/{diary_id}/undo-edit` | Desfaz a edição de uma sessão (pessoas, local, data e "visto por último"). `409` se ela mudou de novo depois. | Body: `{previous}`, como veio em `PATCH /diary/{diary_id}` |

---

## Animes (`/api/animes/*`)

Todos os endpoints exigem autenticação. Chamam as tools da Marin (`agents/marin/`), com
metadados de Jikan (MAL) + AniList e sincronização com a lista do MyAnimeList (OAuth).
Contrato detalhado: `specs/021-marin-animes/contracts/api-anime.md`.

### Busca, catálogo e telas agregadas

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/animes/search` | Busca animes no Jikan (MAL) por título (não grava nada). | `?q=termo&limit=N` |
| `GET` | `/api/animes` | Lista o catálogo com filtros opcionais. | `?status=&sort=&genre=` |
| `POST` | `/api/animes` | Adiciona um anime via `mal_id` (metadados Jikan + AniList; devolve 201). Se ele tinha sido removido, volta com o histórico e a resposta traz `restored: true`. | Body: `AddAnimeBody` |
| `GET` | `/api/animes/watchlist` | Animes com status `quero_assistir` (fila de espera). | — |
| `GET` | `/api/animes/currently-watching` | ⚠ Animes com status `assistindo`. Sem consumidor na UI — o `HomeScreen` usa `get_home()`. Existe como endpoint de integração/agente (o `marin_agent` no Telegram chama a mesma função Python como ADK tool). | — |
| `GET` | `/api/animes/diary` | Histórico de sessões em ordem cronológica decrescente. | `?limit=N` |
| `GET` | `/api/animes/stats` | Estatísticas no contrato `StatsPayload` do DS (spec 074): episódios reais, animes distintos, horas, completos e dropados **do período**, nota média em estrelas, rankings (estúdios, gêneros, temporada de lançamento, formato) por anime distinto, recordes e animes com coração. Une o antigo Stats e o Rewind. Extensão: `first_year`. | `?year=YYYY&month=M` |
| `GET` | `/api/animes/schedule` | Episódios futuros dos animes em progresso. | `?days=N` |
| `GET` | `/api/animes/home` | Todos os blocos do Início numa única chamada (inclui `favorites`, a vitrine de até 4). | — |
| `GET` | `/api/animes/favorites` | Vitrine de favoritos (até 4, na ordem escolhida; spec 074). | — |
| `PUT` | `/api/animes/favorites` | Substitui a vitrine inteira (atômico; máx. 4, sem repetir). | Body: `{ids: string[]}` |
| `POST` | `/api/animes/sync` | Sincroniza com o MyAnimeList (delta ou full; idempotente; devolve 202). `ok: false` = o MyAnimeList parou de responder; o próximo sync pega o que faltou. | Body: `{"full": bool}` |

### Listas personalizadas (spec 054)

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/animes/lists` | Todas as listas com contagem de animes. | — |
| `POST` | `/api/animes/lists` | Cria uma lista/coleção. | Body: `CreateListBody` |
| `GET` | `/api/animes/lists/{list_id}` | Detalhe de uma lista + animes que a compõem. | — |
| `PATCH` | `/api/animes/lists/{list_id}` | Atualiza campos (só os informados). | Body: `UpdateListBody` |
| `DELETE` | `/api/animes/lists/{list_id}` | Remove a lista (cascade nos itens). Devolve a lista inteira em `previous`. | — |
| `POST` | `/api/animes/lists/restore` | Desfaz a exclusão: a lista volta com o mesmo ID, cor, data e posições (201). `409` se ela já voltou. | Body: o `previous` da exclusão |
| `POST` | `/api/animes/lists/{list_id}/items` | Adiciona um anime à lista (idempotente por posição). `created: false` se ele já estava nela (a posição só muda se for enviada). | Body: `AddToListBody` |
| `DELETE` | `/api/animes/lists/{list_id}/items/{anime_id}` | Remove um anime da lista. | — |

### Etiquetas (spec 054)

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/animes/tags` | Nuvem de etiquetas com contagem de animes. | — |
| `POST` | `/api/animes/{anime_id}/tags` | Adiciona uma etiqueta (normalizada — minúsculas, sem acento). | Body: `TagBody` |
| `DELETE` | `/api/animes/{anime_id}/tags/{tag}` | Remove uma etiqueta do anime. | — |

### Detalhe e ações por anime

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/animes/{anime_id}` | Detalhes completos (aceita UUID, `mal_id` ou título fuzzy). | — |
| `GET` | `/api/animes/{anime_id}/episodes` | Episódios paginados (12 por página). | `?page=N` |
| `POST` | `/api/animes/{anime_id}/log` | Registra uma sessão de episódios assistidos (devolve 201). A resposta traz `previous`, usado para desfazer. | Body: `LogWatchBody` |
| `POST` | `/api/animes/{anime_id}/undo` | Desfaz uma gravação: registrar ou apagar sessão, situação, nota, etiqueta, iniciar ou cancelar rewatch. `409` se o anime mudou depois. | `{previous, log_id?}`: o `previous` que a gravação devolveu; `log_id` só ao desfazer um registro |
| `PATCH` | `/api/animes/{anime_id}/status` | Atualiza o status do anime na lista. | Body: `StatusBody` |
| `PATCH` | `/api/animes/{anime_id}/score` | Define a nota pessoal (escala MAL: 0–10, passo 0.5; 0 remove). O front mostra em estrelas e converte (meia estrela = 1 ponto). | Body: `ScoreBody` |
| `PATCH` | `/api/animes/{anime_id}/notes` | Salva o Caderno da Marin — anotações soltas (spec 054). Texto vazio limpa. | Body: `NotesBody` |
| `POST` | `/api/animes/{anime_id}/refresh-metadata` | Rebusca metadados (Jikan+AniList+ARM+TMDB) — preenche campos faltantes sem tocar em nota/status/progresso/etiquetas/listas. Erro se o anime não tiver `mal_id` ou se nenhuma API responder. | — |
| `DELETE` | `/api/animes/{anime_id}` | Soft delete (histórico preservado; remove também os vínculos de lista, spec 054 FR-006). | — |
| `DELETE` | `/api/animes/logs/{log_id}` | Remove uma sessão do diário e recalcula `episodes_watched`. | — |
| `POST` | `/api/animes/logs/restore` | Desfazer a exclusão de uma sessão: regrava-a com o mesmo ID e recalcula o progresso (spec 074; devolve 201). | Body: `RestoreLogBody` |
| `PATCH` | `/api/animes/{anime_id}/like` | Marca/desmarca o coração (spec 074). | Body: `{liked: bool}` |
| `POST` | `/api/animes/{anime_id}/restore` | Desfazer a exclusão de um anime (volta do soft delete; spec 074), com os lugares nas listas, e reenvia o estado ao MyAnimeList. | — |
| `POST` | `/api/animes/{anime_id}/rewatch` | Inicia uma nova rodada de rewatch de um anime concluído (o status segue `completed`). | — |
| `DELETE` | `/api/animes/{anime_id}/rewatch` | Cancela o rewatch em andamento sem apagar as sessões do diário. | — |

---

## Séries de TV (`/api/series/*`)

Todos os endpoints exigem autenticação. Chamam as tools da Mai (`agents/mai/`), com
metadados do TMDB (API v4 Bearer). Contrato detalhado: `specs/022-mai-series/contracts/api-series.md`.

### Busca, catálogo e telas agregadas

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/series/search` | Busca séries no TMDB por título (não grava; retorna flag `in_catalog`). | `?q=termo` (obrigatório) |
| `GET` | `/api/series` | Lista o catálogo com filtros opcionais. | `?status=&genre=&limit=N` |
| `POST` | `/api/series` | Adiciona uma série (metadados TMDB; dedupe por `tmdb_id`; devolve 201). Removida antes: volta com o histórico e `restored: true`. Já no catálogo: `already_exists: true`. Nos dois casos o `status` pedido é ignorado. | Body: `AddSeriesBody` |
| `GET` | `/api/series/watchlist` | Séries com status `quero_assistir`. | — |
| `GET` | `/api/series/diary` | Diário de sessões em ordem cronológica decrescente. | `?limit=N` |
| `GET` | `/api/series/upcoming` | Episódios de hoje em diante das séries `assistindo`, ainda não vistos. Em toda a API, `airing_status` é calculado pela data de estreia. | — |
| `GET` | `/api/series/stats` | `StatsPayload` da página de Estatísticas + `first_year`. | `?year=YYYY&month=M` |
| `GET` / `PUT` | `/api/series/favorites` | Até 4 favoritas, na ordem. O `PUT` devolve `previous` (ids de antes). | `{ids: []}` |
| `PATCH` / `DELETE` | `/api/series/logs/{log_id}` | Corrige / apaga uma sessão e recalcula o progresso. | `PATCH`: todos os campos da sessão (`null` apaga) |

### Detalhe, episódios e ações por série

Toda gravação abaixo (e a das sessões) devolve `previous` e `updated_at`. Para desfazer, mande os dois em
`POST /{series_id}/undo`; se a série mudou depois, a resposta é **409**. `DELETE /{series_id}` se desfaz com `/restore`.

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/series/{series_id}` | Detalhe completo: metadados + temporadas + próximo episódio + sessões. | — |
| `POST` | `/api/series/{series_id}/log` | Registra uma sessão de episódios assistidos (devolve 201). | Body: `LogWatchBody` |
| `PATCH` | `/api/series/{series_id}/status` | Altera o status da série. | Body: `UpdateStatusBody` |
| `POST` | `/api/series/{series_id}/rewatch` | Inicia uma nova rodada de rewatch de uma série concluída (marcações vão para `series_episode_watches`, sem tocar na 1ª assistida). | — |
| `DELETE` | `/api/series/{series_id}/rewatch` | Cancela o rewatch em andamento sem apagar sessões do diário. | — |
| `PATCH` | `/api/series/{series_id}/rating` | Define ou remove a nota da série. | Body: `RateSeriesBody` |
| `PATCH` | `/api/series/{series_id}/notes` | Salva anotações livres. | Body: `SetNotesBody` |
| `POST` | `/api/series/{series_id}/sync-metadata` | Re-sincroniza metadados TMDB (upsert incremental; devolve 202). | — |
| `DELETE` | `/api/series/{series_id}` | Soft delete (preserva o diário). | — |
| `POST` | `/api/series/{series_id}/restore` | Traz de volta a série removida. | — |
| `POST` | `/api/series/{series_id}/undo` | Desfaz a última gravação. | `{previous, expected_updated_at}` |
| `PATCH` | `/api/series/{series_id}/episodes/{season_number}/{episode_number}` | Marca/desmarca um episódio como assistido. | Body: `ToggleEpisodeBody` |
| `PATCH` | `/api/series/{series_id}/seasons/{season_number}/watched` | Marca/desmarca a temporada inteira como assistida. | Body: `ToggleSeasonBody` |
| `GET` | `/api/series/{series_id}/seasons/{season_number}/episodes` | Episódios da temporada (sincroniza via TMDB se não houver cache local). | — |

---

## Pessoas (`/api/people/*`)

Todos os endpoints exigem autenticação. Chamam as tools da Komi (`agents/komi/*`) — identidade canônica de pessoas
(três nomes, espaço pessoal/trabalho/ambos, aniversário e datas com lembrete, Memória com backlinks de todos os
agentes, anotações, interações, relações e grupos). Spec: `specs/077-komi-ds/spec.md`.

**Ordem no router:** as rotas fixas (`/overview`, `/search`, `/suggest`, `/stats`, `/duplicates`, `/merge…`,
`/categories…`, `/relation-kinds`, `/groups…`, `/interactions/{id}…`, `/notes/{id}…`, `/uploads/avatar`) vêm **antes**
de `/{person_id}`. `PATCH` usa `exclude_unset`: não enviar o campo não mexe; enviar `null` limpa. Erros de negócio
voltam como `400` com `detail` em pt-BR (ex.: `'Bia' já é o nome ou apelido de Beatriz…`).

### Pessoas, nomes e busca

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/people/` | Pessoas vivas com `link_count`. | `?space=personal\|work` (quem é "ambos" entra nos dois) |
| `GET` | `/api/people/overview` | Início/coleções: nomes, espaço, cidade, aniversário, `aliases`, `groups`, `dates`, `finance_net` (Nami), `last_interaction`. | — |
| `GET` | `/api/people/search` | Smart-match por Nome, Apelido, Nome completo ou outras formas (0/1/N). | `?q=` |
| `GET` | `/api/people/suggest` | Autocomplete do `@` (Violet): prefixo no nome/apelido, com `avatar_url`; vazio = as mais vinculadas. | `?q=&limit=&space=` |
| `POST` | `/api/people/` | Cadastra (201). Devolve `{status, id}`. | `CreatePersonBody` (`name`, `nickname`, `full_name`, `category`, `context`, `birth_day/month/year`, `birthday_remind_days`…) |
| `GET` | `/api/people/{id}` | Perfil: `perfil` (todos os campos), `aliases[{id, alias}]`, `datas[{id, label, date, recurring, remind_days_before}]`. | — |
| `GET` | `/api/people/{id}/summary` | Resumo por blocos dos agentes (compat. com Hub/Hermes). | — |
| `PATCH` | `/api/people/{id}` | Edita campos. | `UpdatePersonBody` |
| `DELETE` | `/api/people/{id}` | Lixeira (204). Vínculos preservados. | — |
| `POST` | `/api/people/{id}/restore` | Tira da lixeira (o "Desfazer"). | — |
| `POST` / `DELETE` | `/api/people/{id}/aliases` · `/aliases/{alias_id}` | Outras formas de chamar. | `{alias}` |
| `POST` | `/api/people/uploads/avatar` | Foto (PNG/JPEG/WebP/GIF, máx 1 MB) → `{url}`. | Multipart `file` |

### Datas (o aniversário é campo da pessoa; aqui ficam as outras)

| Método | Caminho | Descrição | Body |
|---|---|---|---|
| `POST` | `/api/people/{id}/dates` | Nova data importante (201). `remind_days_before`: `0` = no dia, `-1` = sem lembrete. | `{label, date, recurring, remind_days_before}` |
| `PATCH` / `DELETE` | `/api/people/{id}/dates/{date_id}` | Edita / remove (204). | parcial |

### Memória, resumo de IA e briefing

| Método | Caminho | Descrição |
|---|---|---|
| `GET` | `/api/people/{id}/memory?context=` | Linha do tempo de todos os agentes: `items[{entity_type, entity_id, agent, label, icon, title, snippet, date, deep_link, context}]`, `counts`, `by_context`, `unavailable[]` (agentes que não responderam). |
| `GET` | `/api/people/{id}/memory/summary?context=` | Resumo **guardado** (sem chamar IA): `{summary, stale, generated_at}`. |
| `POST` | `/api/people/{id}/memory/summary` | Gera/atualiza (Kurisu). Body `{context: all\|personal\|work, force}`. Também cria **sugestões** de anotação (`status='sugerida'`). `400` se a IA falhar — nada é gravado. |
| `GET` | `/api/people/{id}/briefing` | Resumo para o topo do perfil: aniversário, datas, anotações ativas, pendências (Nami/Kaguya), último contato, relações, grupos. |
| `DELETE` | `/api/people/{id}/links/{entity_type}/{entity_id}` | Desvincula (tira também a menção do texto do diário). `{removed, undoable}`. |
| `POST` | `/api/people/{id}/links` | Revincula (o "Desfazer"). `{entity_type, entity_id}`. |

### Anotações e interações

| Método | Caminho | Descrição | Body |
|---|---|---|---|
| `GET` / `POST` | `/api/people/{id}/notes` | Lista (`?context=&status=`; padrão = ativas e sugeridas) / cria. | `{text, kind: presente\|gosta\|nao_gosta\|nota, context?}` |
| `PATCH` / `DELETE` | `/api/people/notes/{note_id}` | Edita / apaga (204). | parcial |
| `POST` | `/api/people/notes/{note_id}/restore` · `/accept` · `/dismiss` | Desfaz a exclusão · aceita a sugestão (opcionalmente editada) · descarta (não volta a ser sugerida). | `accept`: `{text?, kind?}` |
| `GET` / `POST` | `/api/people/{id}/interactions` | Lista (`?context=&limit=`) / registra. | `{kind: mensagem\|ligacao\|encontro\|video\|outro, happened_at?, note?, context?}` |
| `PATCH` / `DELETE` | `/api/people/interactions/{interaction_id}` | Edita / apaga (204). | parcial |
| `POST` | `/api/people/interactions/{interaction_id}/restore` | Desfaz a exclusão. | — |

### Relacionamentos, relações e grupos

| Método | Caminho | Descrição | Body |
|---|---|---|---|
| `GET` | `/api/people/categories` | Relacionamentos (`?include_archived=true`): `{slug, label, icon, position, archived, people_count}`. | — |
| `POST` | `/api/people/categories` | Cria (201). | `{label, icon, slug?}` |
| `PATCH` | `/api/people/categories/{slug}` | Renomeia / troca o ícone. | `{label?, icon?}` |
| `POST` | `/api/people/categories/reorder` | Reordena. | `{slugs: []}` |
| `POST` | `/api/people/categories/{slug}/archive` · `/unarchive` | Arquiva movendo as pessoas (`409` com `people_count` se faltar `move_to`) · restaura. | `{move_to?}` |
| `GET` | `/api/people/relation-kinds` | Tipos de relação, com `inverse_slug`. | — |
| `GET` / `POST` | `/api/people/{id}/relations` | Lista / liga a outra pessoa (o lado de lá é automático). | `{other_id, kind}` |
| `DELETE` | `/api/people/{id}/relations/{other_id}?kind=` | Remove a ligação (204). | — |
| `GET` / `POST` | `/api/people/groups` | Grupos com `member_count` / cria (201). | `{name}` |
| `PATCH` / `DELETE` | `/api/people/groups/{group_id}` | Renomeia / apaga (204). | `{name}` |
| `POST` / `DELETE` | `/api/people/groups/{group_id}/members` · `/members/{person_id}` | Entra / sai do grupo. | `{person_id}` |
| `GET` | `/api/people/{id}/groups` | Grupos da pessoa. | — |

### Duplicadas, mesclar e estatísticas

| Método | Caminho | Descrição | Body |
|---|---|---|---|
| `GET` | `/api/people/duplicates` | Pares que podem ser a mesma pessoa: `[{a, b, reasons, score}]`. | `?limit=` |
| `POST` | `/api/people/merge/preview` | Mostra o que a mescla moveria, **sem mudar nada**. | `{keep_id, drop_id}` |
| `POST` | `/api/people/merge` | Mescla `drop_id` em `keep_id`. **Sem desfazer.** | `{keep_id, drop_id}` |
| `GET` | `/api/people/stats` | `StatsPayload` do Design System: contatos por mês e por dia, pessoas contatadas, aniversários, sem contato há +30 dias, tipos de contato, mais contatadas, menções cruzadas por agente; `first_year`. | `?year=&month=` |

---

## Viagens (`/api/travel/*`)

Todos os endpoints exigem autenticação. Chamam as tools do Yato (`agents/yato/tools.py` +
`tools_mobility.py` + `comfort_matrix.py`). Rotas fixas (`/apps`, `/comfort`,
`/dossiers/{uf}/{city}/...`) registradas antes de `/trips/{trip_id}` (padrão `series.py`).
Gravações de viagem, roteiro, checklist e orçamento devolvem `previous`: mande-o de volta em `POST /trips/{id}/undo`.

### Viagens e roteiro

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/travel/trips` | Lista viagens com filtro e ordenação. | `?status=&sort=&limit=N` |
| `POST` | `/api/travel/trips` | Cria uma viagem (status inicial `planejando`; devolve 201). | Body: `CreateTripBody` |
| `GET` | `/api/travel/trips/{trip_id}` | Detalhe de uma viagem. | — |
| `PATCH` | `/api/travel/trips/{trip_id}` | Atualiza campos. Se as novas datas deixam itens de fora, `orphan_action` diz o que fazer: `move` (último dia), `unschedule` (sem dia) ou `remove`. Sem ele, responde `{"status": "orphans_pending", ...}` e nada muda. | Body: `UpdateTripBody` |
| `POST` | `/api/travel/trips/{trip_id}/undo` | Repõe o que uma gravação mudou. `409` se algo mudou depois. | `{previous}` |
| `DELETE` | `/api/travel/trips/{trip_id}` | Manda a viagem para a lixeira, com tudo dentro. | — |
| `POST` | `/api/travel/trips/{trip_id}/restore` | Devolve a viagem. | — |
| `GET` | `/api/travel/stats` | `StatsPayload` do Design System, com `first_year`. | `?year=&month=` |
| `POST` | `/api/travel/trips/{trip_id}/resolve-orphans` | Aplica mover/remover sobre os itens órfãos. | Body: `ResolveOrphansBody` |
| `GET` | `/api/travel/trips/{trip_id}/itinerary` | Roteiro: `days` (por dia, manhã→tarde→noite→posição) e `unscheduled` (lugares sem dia). | — |
| `POST` | `/api/travel/trips/{trip_id}/itinerary` | Adiciona lugar: só `title` é obrigatório (recusa data fora do intervalo; devolve 201). | Body: `AddItineraryItemBody` |
| `PATCH` | `/api/travel/itinerary/{item_id}` | Atualiza campos. `null` esvazia dia, horário, endereço, transporte, custo ou notas. | Body: `UpdateItineraryItemBody` |
| `DELETE` | `/api/travel/itinerary/{item_id}` | Manda o item para a lixeira (30 dias). | — |
| `POST` | `/api/travel/itinerary/{item_id}/restore` | Devolve o item. | — |

### Dossiê de mobilidade e apps regionais

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/travel/dossiers/{uf}/{city}` | Busca ou cria o dossiê da cidade — nunca pula pro veredito. | — |
| `PUT` | `/api/travel/dossiers/{uf}/{city}/checks/{check_key}` | Registra o veredito de UM passo do protocolo. Devolve `check` e `previous`. | Body: `UpsertCheckBody` |
| `POST` | `/api/travel/dossiers/{uf}/{city}/checks/{check_key}/undo` | Desfaz o último registro do passo. `409` se mudou depois. | `{previous, expected_checked_at}` |
| `GET` | `/api/travel/dossiers/{uf}/{city}/strategy` | Estratégia de mobilidade consolidada a partir dos 7 checks. | — |
| `GET` | `/api/travel/apps` | Apps de mobilidade candidatos — sempre "cobertura declarada — confirmar in-app". | `?uf=&city=` |

### Checklist pré-viagem

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/travel/trips/{trip_id}/checklist` | Lista o checklist, opcionalmente filtrado por concluído. | `?done=true\|false` |
| `POST` | `/api/travel/trips/{trip_id}/checklist` | Adiciona item manual (devolve 201). | Body: `AddChecklistItemBody` |
| `PATCH` | `/api/travel/checklist/{item_id}` | Marca/desmarca e/ou renomeia um item. | Body: `UpdateChecklistItemBody` |
| `DELETE` | `/api/travel/checklist/{item_id}` | Manda o item para a lixeira (30 dias). | — |
| `POST` | `/api/travel/checklist/{item_id}/restore` | Devolve o item. | — |
| `POST` | `/api/travel/trips/{trip_id}/checklist/regenerate` | Gera itens a partir dos vereditos do dossiê (sem duplicar, sem contradizer). | — |

### Matriz de conforto, orçamento e gastos (cross-agent Nami)

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/travel/comfort` | Recomendação de classe rodoviária ANTT — motor puro, sem persistência. | `?hours=&night=&profile=&has_ride_app=` |
| `GET` | `/api/travel/trips/{trip_id}/budget` | Estimado, realizado e saldo por categoria + total. | — |
| `PUT` | `/api/travel/trips/{trip_id}/budget` | Define/atualiza o estimado de uma ou mais categorias (upsert). | Body: `SetBudgetBody` |
| `GET` | `/api/travel/trips/{trip_id}/expenses` | Lista os gastos já lançados (lê a Nami pelos `nami_transaction_ids`). | — |
| `POST` | `/api/travel/trips/{trip_id}/expenses` | Registra um gasto e lança na Nami **na mesma transação** (devolve 201). | Body: `LogExpenseBody` |
| `DELETE` | `/api/travel/trips/{trip_id}/expenses/{nami_transaction_id}` | Remove o gasto e reverte a transação na Nami **na mesma transação** (simétrico ao registro). | — |
| `POST` | `/api/travel/trips/{trip_id}/expenses/restore` | Devolve o gasto à viagem e à Nami, juntos. | `{nami_transaction_id, category}` |
| `GET` | `/api/travel/trips/{trip_id}/readiness` | Atalho para a tela Início: checklist + dossiê + orçamento. | — |

---

## Central de Avisos (`/api/notifications/*`) — spec 078

Tudo o que os agentes enviam (digests, lembretes, alertas, newsletters), gravado por `scheduler/notify_channels.send_notification(kind=…)`.
Todas as rotas exigem login. O corpo (`body`) sempre chega **já sanitizado** (`notifications/sanitize.py`, nh3).

| Método | Caminho | Descrição |
|---|---|---|
| `GET` | `/api/notifications` | Lista sem corpo, do mais novo ao mais antigo. Query: `view` (`notifications` = tudo que não é newsletter, `newsletters`, `archived`; `unread` e `all` seguem aceitas por compatibilidade; padrão `notifications`), `read` (`false` = só não lidas, `true` = só lidas; omitido = sem filtro), `agent`, `kind`, `limit` (1–100, padrão 40), `cursor` (id). Com `group=subject`, um por assunto, com `more`. Devolve `{items, next_cursor}`; cada item traz `kind_label`, `read`, `archived`, `sender_id`. 422 para `view` inválida. |
| `POST` | `/api/notifications/desktop` | Só para o Makima Desktop (spec 093): entrega os avisos novos deste computador, uma vez cada. Itens com `{id, agent, title, text, link, token, actions:[{id, label}]}`. Respeita o canal `push`; durante o foco, só lembretes. `400` sem aparelho na sessão. |
| `GET` · `PUT` | `/api/notifications/device-prefs` | O que ESTE aparelho mostra (spec 100): `{kinds, quiet_until}`. `400` no navegador comum. |
| `GET` | `/api/notifications/unread-count` | `{total, by_agent, newsletters}` (fora do arquivo): `total`/`by_agent` contam só notificações (é o número do sino); `newsletters` são as edições não lidas. Nunca 500: sem banco devolve zero. |
| `GET` | `/api/notifications/{id}` | Um aviso inteiro (com `body`). 404 se não existe. |
| `PATCH` | `/api/notifications/{id}` | Corpo `{read?, archived?}`: marca lida/não lida, arquiva/desarquiva. 404 se não existe. |
| `POST` | `/api/notifications/bulk` | Corpo `{action, ids?, view?, agent?}`; `action` = `read`, `unread`, `archive`, `unarchive` ou `archive_read`. Devolve `{ids, count}` — os que **mudaram** (base do "Desfazer"). |
| `GET` | `/api/notifications/prefs` | `{kinds: [{kind, agent, label, description, long, channels, customized}], channels}` — tela de Canais. |
| `PUT` | `/api/notifications/prefs/{kind}` | Corpo `{channels}` (de `push`, `whatsapp`, `discord`, `telegram`; lista vazia = só a central). 400 para tipo ou canal inválido. |
| `GET` | `/api/notifications/newsletters` | Remetentes: `{senders: [{id, from_addr, from_name, can_unsubscribe, state, editions, last_seen_at}]}`; `state` = `active`, `hidden` ou `unsubscribed`. |
| `POST` | `/api/notifications/newsletters/{id}/hide` e `/unhide` | Para/volta a mostrar as edições do remetente (só na Makima). 404 se não existe. |
| `POST` | `/api/notifications/newsletters/{id}/unsubscribe` | Descadastra: `{action: "done" \| "open" \| "none", url?, message}`. `done` = POST one-click (RFC 8058; só https público, sem redirect) já feito; `open` = o front abre `url` (https ou `mailto:`). Em todos os casos o remetente fica oculto. |

## RAG local (`/api/rag/*` e `/api/kurisu/rag/*`) — spec 085

| Método | Rota | Notas |
|---|---|---|
| `POST` | `/api/rag/search` | Bearer `RAG_API_TOKENS` (sem token configurado = 404). Corpo `{query, tema?, tag?, top_k}`. Só o recorte de `RAG_EXTERNAL_CORPORA` (padrão: biblioteca); 60 buscas/min por token |
| `GET` | `/api/rag/healthz` | Pública: `{status: "ok" \| "degradado"}` (banco com pedaços + `makima-embed` de pé) |
| `GET` | `/api/kurisu/rag/status` | Sessão. Backend, modelo, saúde do embed, totais por domínio, últimos ciclos |
| `POST` | `/api/kurisu/rag/sync?full=` | Sessão. Dispara um ciclo em segundo plano (202) |
| `POST` | `/api/kurisu/rag/inspect` | Sessão. Raio‑X: busca sem piso, com `scores{cosseno,bm25,rrf}` |
| `GET` | `/api/kurisu/rag/performance?dias=` | Sessão. Série diária por consumidor + avaliações das perguntas‑ouro |
| `POST` | `/api/kurisu/rag/eval` | Sessão. Roda as perguntas‑ouro em segundo plano (202) |

## Flashcards da Kurisu (`/api/kurisu/cards/*`) — spec 089

Router `webapp/backend/routers/kurisu_cards.py`, todo protegido por `Depends(require_user)`.

| Método e rota | O que faz |
|---|---|
| `GET/POST /decks`, `GET/PATCH/DELETE /decks/{deck_id}`, `POST /decks/{deck_id}/override`, `POST /decks/undo` | CRUD de decks e limite "só hoje". O `GET /decks` traz `today_count` no topo (total) e em cada baralho (com os filhos): o que dá para estudar hoje, dentro dos limites. Ver "Presets e baralhos". |
| `GET/POST /presets`, `GET/PATCH/DELETE /presets/{preset_id}`, `POST /presets/undo` | CRUD de presets FSRS-6. Ver "Presets e baralhos". |
| `POST /presets/{preset_id}/optimize`, `…/optimize/apply`, `…/simulate` | Calibração FSRS-6 e simulador de carga. Ver "Otimizador e simulador". |
| `GET/PATCH /config` | Configuração global (ex.: virada do dia). |
| `GET /queue` | Fila de estudo. Cada item vem enriquecido com `notetype`, `card`, `buttons_4`/`buttons_2`, `deck_name`, `autoplay_audio`, `sound_fx_enabled` e `low_energy_batch_size`. |
| `GET /recovery-options` | Opções de retomada acolhedora. |
| `POST /review` | Registra uma revisão (idempotente por `client_rev_id`). Corpo: `card_id` (int), `rating` (1–4) **ou** `answer` (`errei`\|`lembrei`), `client_rev_id?` (UUID), `duration_ms?` (int, padrão 0), `expected_reps?` (int ≥ 0: o `card.reps` recebido na fila). Se o card já foi respondido em outra aba/aparelho: **409** `Este card já foi respondido em outro lugar. Atualize a fila.` e nada é gravado. Reenviar o mesmo `client_rev_id` continua 200. Sem `expected_reps` não há essa checagem. |
| `POST /review/undo` | Desfaz uma revisão. Corpo, tudo opcional: `card_id` (int), `revlog_id` (int ≥ 1), `client_rev_id` (UUID); os dois últimos são os devolvidos por `POST /review`. **Com identificador:** só desfaz se ela for a última revisão não desfeita do card; senão **409** e nada muda (também 409 se não for do `card_id` enviado ou se os dois identificadores divergirem; **404** se não existir; **400** se o UUID for inválido). Repetir o mesmo desfazer (rede caiu) responde 200 com `duplicate: true` sem desfazer outra; se o card foi respondido de novo depois, 409. **Sem identificador:** desfaz a última do `card_id`, ou a última de todas; repetir desfaz a anterior. Em qualquer caso, 409 se o card mudou depois da revisão. Campo desconhecido: **422**. Resposta 200: `{status, duplicate, revlog_id, client_rev_id, card}`. |
| `POST /import/preview` | Passo 1 da importação (`multipart`, campo `file`: `.apkg`, `.colpkg`, CSV ou TSV): resumo + `import_token` (vale 30 min). Nada é gravado; **413** acima do tamanho máximo. |
| `POST /import/commit` | Passo 2, token de uso único. Corpo: `import_token`, `reset_scheduling?` (bool, `true`), `duplicate_policy?` (`skip` padrão\|`update`); para CSV/TSV também `notetype_id`, `deck_id`, `field_map` (`{campo: índice da coluna}`), `tags_column?` (int ≥ 0), `has_header?` (`true`). |
| `GET/POST /notetypes`, `GET/PATCH/DELETE /notetypes/{id}`, `POST /notetypes/undo` | CRUD de modelos, campos, templates e CSS. Ver "Modelos". |
| `POST /backlog/smooth` | Espalha revisões acumuladas. Sem `approved: true` (`StrictBool`, padrão `false`) só devolve o plano e não grava nada. |
| `GET /cards/{card_id}` | Detalhe de um card. |
| `POST /cards/{card_id}/bury`, `/suspend`, `/flag` | Enterra, suspende ou marca o card. |
| `POST /notes/{note_id}/bury`, `/suspend` | Enterra ou suspende a nota inteira. `/suspend` devolve `affected_card_ids` (só os que mudaram). Card enterrado que é suspenso e reativado (`suspended: false`) **volta enterrado** (`user_buried`/`sched_buried`), se o prazo não venceu. Enquanto suspenso, o `prev_queue` dele tem o formato `tipo_de_enterro:fila` (ex.: `sched_buried:review`). Para desfazer uma suspensão de nota, reative só os `affected_card_ids` (um a um, em `/cards/{id}/suspend`): reativar a nota inteira solta também o que já estava suspenso antes. |
| `POST /notes` | Cria uma nota e os cards. Corpo: `notetype_id` (int; opcional com `occlusion`, ver "Oclusão de imagem"), `deck_id` (int), `fields` (`{nome: texto}`), `tags?` (lista), `kurisu_notes?` (texto), `client_op_id?` (UUID gerado pelo cliente, um por nota). Resposta: `{status, duplicate, note, revision_id}`; `note` traz `cards[]` e `version` (texto opaco). Número de lacuna acima de 500: **400**. Texto com NUL ou surrogate solto (qualquer rota com corpo): **422**. Repetir o mesmo `client_op_id` (rede caiu) devolve a mesma nota e o mesmo `revision_id` com `duplicate: true` (`note: null` se ela já foi apagada ou a criação desfeita); o mesmo identificador com outro conteúdo, tipo ou baralho: **409**. Sem card possível (frente vazia, cloze sem lacuna) ou campo inexistente: **400**; tipo ou baralho inexistente: **404**. |
| `GET /notes/{note_id}` | `{status, note}` com os cards. Nota apagada: **404**. |
| `PATCH /notes/{note_id}` | Tudo opcional: `fields` (só os que mudam), `tags` (lista completa), `kurisu_notes`, `deck_id` (move todos os cards da nota), `base_version` (a `note.version` que a tela tinha: se a nota mudou desde então, **409** e nada é gravado; **envie sempre**, sem ela não há checagem) e `client_op_id` (UUID, um por salvamento). O tipo de nota não muda (**422**). Resposta `{status, duplicate, note, revision_id, avisos}`; `revision_id: null` quando nada mudou. Só nascem os cards que a edição **passou** a pedir; card removido por um Desfazer volta (mesmo `id` e histórico, no baralho atual da nota); card apagado pela pessoa (com a nota ou o baralho) nunca volta, e `avisos` (lista de textos) conta isso. Repetir o mesmo `client_op_id` devolve o mesmo `revision_id` com `duplicate: true` e a nota como está agora, sem gravar de novo; o mesmo identificador em outro pedido: **409**. Esvaziar a frente de um card existente (ou a última lacuna) e lacuna acima de 500: **400**. |
| `DELETE /notes/{note_id}` | Exclusão recuperável. Resposta `{status, duplicate, note_id, cards, revision_id}`. Repetir o DELETE enquanto a exclusão for a última ação da nota: 200 com `duplicate: true` e o mesmo `revision_id`; senão **404**. |
| `POST /notes/undo` | Desfaz exatamente uma criação, edição ou exclusão. Corpo: `revision_id` (int ≥ 1). Resposta `{status, duplicate, revision_id, note_id, action: create\|update\|delete, note}` (`note: null` se ela fica apagada). **409** se a nota mudou depois, se há ação mais nova sobre ela (desfaça da mais nova para a mais velha), se um card que sumiria ou voltaria mudou (ex.: foi estudado) ou se o baralho/tipo foi apagado. Repetir o mesmo pedido: 200 com `duplicate: true`, sem alterar nada. **404** se não existir. `guid`, cards e histórico nunca são apagados de verdade. |
| `POST /notes/duplicates` | Aviso antes de salvar. Corpo: `notetype_id`, `fields`, `exclude_note_id?` (a própria nota, na edição). Resposta `{status, duplicates: [{note_id, sort_field, deck_ids, deck_names}]}` (até 5; mesmo tipo e mesmo campo de ordenação, sem HTML). Não bloqueia o salvar. |
| `PATCH /notetypes/{notetype_id}/sticky` | Pino do editor. Corpo: `field` (nome), `sticky` (bool), `client_op_id?` (UUID). Resposta `{status, duplicate, notetype, previous}`; para desfazer, envie `sticky: previous` (com outro `client_op_id`). Repetir o mesmo `client_op_id` devolve o `previous` original; o mesmo identificador em outro pedido: **409**. |
| `GET /media/{filename}` | Serve a mídia. |
| `POST /media/upload` | Envia mídia (valida tipo, nome e tamanho). |
| `POST /media/tts` | Gera áudio neural (edge-tts). |

### Modelos (NoteTypes) — T033

`NoteType`: `id`, `anki_mid` (negativo = nativo), `name`, `kind` (`standard`\|`cloze`\|`image_occlusion`), `lang`, `fields[]` = `{ord, name, sticky, rtl}`, `templates[]` = `{ord, name, qfmt, afmt}`, `css`, `sort_field_idx`, `updated_at`, `note_count`, `version` (texto opaco).

| Método e rota | Corpo → resposta |
|---|---|
| `GET /notetypes` · `GET /notetypes/{id}` | `{status, notetypes[]}` · `{status, notetype}` (**404** se apagado) |
| `POST /notetypes` | `name`, `fields` (lista de nomes ou `{name, sticky?, rtl?}`), `templates` (`{name?, qfmt, afmt?}`), `kind?`, `css?`, `lang?`, `sort_field_idx?`, `client_op_id?` → `{status, duplicate, notetype, revision_id}` |
| `PATCH /notetypes/{id}` | Tudo opcional: `name`, `fields` (lista completa), `templates` (lista completa; **envie o `ord` de cada um**), `css`, `lang` (`null` limpa), `sort_field_idx`, `base_version` (**envie sempre**; velho = **409**), `client_op_id` → `{status, duplicate, notetype, revision_id (null = nada mudou), cards_criados, cards_removidos, avisos[]}` |
| `DELETE /notetypes/{id}` | `{status, duplicate, revision_id}`. **400** se há notas ou se é nativo |
| `POST /notetypes/undo` | **409** também se uma exclusão de nota/baralho ainda aplicada depende do que sumiria (desfaça a exclusão antes). `{revision_id}` → `{status, duplicate, revision_id, action: create\|update\|delete, notetype_id, notetype (null = apagado)}`. **409** se o modelo mudou depois, há ação mais nova, há notas usando (desfazer criação) ou um card criado já foi estudado; **404** se não for ação de modelo |

Regras do `PATCH`:
- **Campos:** só acrescentar, reordenar ou renomear (remover: **400**). Renomear migra o conteúdo das notas, as referências `{{...}}` dos templates e o histórico do Desfazer. Reordenar não troca conteúdo. Renomear e reordenar no mesmo pedido pode ser recusado (**400**).
- **Template novo** cria na hora os cards nas notas antigas. Nota sem nenhum card vivo não ganha nada; card apagado pela pessoa não volta (`avisos`). Editar uma nota também cria o card de um template que ela nunca teve.
- **Remover template:** com notas existentes, só os do fim, e nenhuma nota pode ficar sem card. Os cards somem de forma recuperável (`cards_removidos`); avise na tela e ofereça Desfazer.
- **Template novo no lugar de um removido:** nasce card novo, sem agendamento; o Desfazer devolve o antigo com o que tinha.
- **Filtro (400):** o mesmo da melhoria. Não dá para acrescentar `<script>`, moldura, evento `on*`, `javascript:`, `@import` nem endereço remoto em `url()`, `src`, `srcset` ou `poster` (no CSS, nenhum endereço remoto entre aspas; `<a href>` é permitido), nem citar campo inexistente, deixar a frente em branco ou usar mais de 10 campos em seções `{{#}}`. O que o modelo já tinha continua aceito.

### Oclusão de imagem — T032

Usa as rotas de nota (`POST /notes`, `PATCH /notes/{note_id}`, `DELETE`, `POST /notes/undo`). Envie a imagem antes por `POST /media/upload`.

```json
{"deck_id": 1,
 "occlusion": {"mode": "hide_all", "image": "mapa.png", "masks": [
   {"shape": "rect", "ord": 1, "left": 0.1, "top": 0.2, "width": 0.3, "height": 0.1},
   {"shape": "ellipse", "ord": 1, "left": 0.5, "top": 0.5, "rx": 0.1, "ry": 0.05, "extra": {"angle": "15"}},
   {"shape": "polygon", "points": [[0.1, 0.1], [0.2, 0.1], [0.2, 0.3]]},
   {"shape": "text", "left": 0.4, "top": 0.4, "text": "rótulo", "extra": {"scale": "1", "fs": ".05"}}
 ]},
 "fields": {"Header": "Mapa", "Back Extra": "", "Comments": ""}}
```

| Chave | Regra |
|---|---|
| `mode` | `hide_all` (Hide All, Guess One: todas cobertas, pergunta uma) ou `hide_one` (Hide One, Guess One: só a perguntada coberta). Vale para a nota inteira. |
| `image` | Nome de uma imagem já enviada. Obrigatório ao criar (ou `<img>` no campo `Image` em `fields`); no `PATCH`, omitir mantém a atual. |
| `masks[].shape` | `rect` (`left`, `top`, `width`, `height`), `ellipse` (`left`, `top`, `rx`, `ry`; `left`/`top` é o canto da caixa), `polygon` (`points`: 3 a 200 pares `[x, y]`), `text` (`left`, `top`, `text`; rótulo, sem card). |
| Coordenadas | Frações da imagem (0 = esquerda/topo, 1 = direita/base). Posições aceitam -1 a 2; tamanhos, acima de 0 até 2; 4 casas. |
| `ord` | Número do card (1–500); `template_ord` do card = `ord - 1`. Mesmo `ord` = **grupo** (um card só). **Máscara nova vai sem `ord`** (o servidor numera); máscara existente volta com o `ord` que veio. `text` é sempre `ord: 0`. |
| `extra` | Propriedades do Anki (`angle`, `fill`, `scale`, `fs`, `occludeInactive`…): devolva como recebeu (texto). Nomes só com letras (maiúsculas ou minúsculas). |

- `notetype_id` é opcional quando há `occlusion`: o servidor usa (e cria no primeiro uso) o tipo `Image Occlusion (Kurisu)`, com campos `Occlusion`, `Image`, `Header`, `Back Extra`, `Comments`. Um tipo importado do Anki (`kind: image_occlusion`) também serve.
- `PATCH` com `occlusion` troca **a lista completa** de máscaras. Máscara removida apaga o card dela de forma recuperável (o `revlog` fica); o `POST /notes/undo` devolve o mesmo card, com agendamento. Número de card apagado não é reaproveitado (**409**).
- Leitura: `note` (em `GET /notes/{id}` e nas respostas de escrita), `card` (`GET /cards/{id}`) e os itens de `GET /queue` trazem `occlusion`: `{mode, image, field, image_field, masks}` (cada máscara com `ord`, `shape`, coordenadas e `extra`). Na fila, `null` para outros tipos; nas outras respostas, a chave não existe. O card da vez é `ord = template_ord + 1`.
- **Textos** (`text` e `extra`): aceitam qualquer caractere, até 2000; no campo, `& < > { } \` vão como entidades HTML e voltam decodificados.
- **Máscara ilegível** (número inválido, forma desconhecida, `ord` fora de 1–500) não aparece em `masks`, mas o `PATCH` a preserva no campo, com o card. Para removê-la, edite o campo de máscaras em `fields`.
- Tipo de oclusão sem segundo campo (importado): leitura com `image: null`; escrita com `occlusion` dá **400**. Nome de imagem com `%XX` vai como `%25XX` no `<img>` (quem desenha o campo precisa decodificar; `occlusion.image` já vem decodificado).
- Armazenado como no Anki, no campo de máscaras: `{{c1::image-occlusion:rect:left=.1:top=.2:width=.3:height=.1:oi=1}}<br>` (`oi=1` = `hide_all`).
- Erros: **400** (máscara/modo/imagem inválidos, nenhuma máscara com card, tipo que não é de oclusão, mesmo campo em `fields` e `occlusion`), **409** (número apagado ou `base_version` velha), **422** (chave ou `shape` desconhecidos).

### Presets e baralhos — T034

`PATCH /presets/{id}` cobre todas as opções: `name`, `new_per_day`, `reviews_per_day`, `learning_steps_sec`, `relearning_steps_sec`, `desired_retention` (0,70–0,99), `fsrs_weights` (21), `max_interval_days`, `easy_days` (7 pesos 0–1, segunda a domingo), `bury_new_siblings`, `bury_review_siblings`, `bury_interday_learning_siblings`, `leech_threshold`, `leech_action` (`tag_only`\|`suspend`), `review_sort_order` (`due_asc`\|`retrievability_desc`\|`retrievability_asc`\|`difficulty_asc`\|`interval_asc`\|`random`), `new_mix_mode` (`before`\|`mix`\|`after`), `autoplay_audio`.

| Método e rota | Resposta / Desfazer |
|---|---|
| `PATCH /presets/{id}` | `{status, duplicate, preset, revision_id (null = nada mudou)}`; repetir o mesmo pedido devolve o `revision_id` original com `duplicate: true` |
| `DELETE /presets/{id}` | `{status, duplicate, revision_id}` |
| `PATCH /decks/{id}` · `POST /decks/{id}/override` | `{status, duplicate, deck, revision_id (null = nada mudou)}`; repetição como no preset |
| `DELETE /decks/{id}` | `{status, duplicate, decks, cards, revision_id}` (repetição: sem `decks`/`cards`) |
| `POST /presets/undo` | `{revision_id}` → `{status, duplicate, revision_id, action: update\|delete, preset}` |
| `POST /decks/undo` | `{revision_id}` → `{status, duplicate, revision_id, action: update\|delete, deck}` |

Desfazer: **409** se o item mudou depois, há ação mais nova sobre ele, o nome antigo foi reusado ou (baralho apagado) uma nota dele foi apagada depois ou o pai foi apagado; **409** também se o resultado deixaria card ou baralho vivo sob um baralho apagado. **404** se o `revision_id` não for daquele recurso. Criar preset ou baralho não devolve `revision_id`: o desfazer é o `DELETE`.

#### Otimizador e simulador (T053)

| Rota | Corpo → resposta 200 |
|---|---|
| `POST /presets/{preset_id}/optimize` | sem corpo → `{status, preset_id, reviews, required: 400, ready}`; com `ready: true` também `{improved, weights[21], current_weights[21], loss_before, loss_after}`. **Não grava nada.** |
| `POST /presets/{preset_id}/optimize/apply` | `{weights: number[21], aprovado: true}` → `{status, duplicate, preset, revision_id}`; preenche `fsrs_optimized_at`. Desfazer: `POST /presets/undo`. |
| `POST /presets/{preset_id}/simulate` | `{retentions?: number[] (1–8, 0,70–0,99; padrão 0,80/0,85/0,90/0,95), days?: 30–365 (90), weights?: number[21]}` → `{status, preset_id, days, cards, new_cards, seconds_per_review, current_retention, recommended_retention: number\|null, results: [{retention, total_reviews, avg_reviews_per_day, avg_minutes_per_day, memorized, minutes_per_memorized: number\|null, daily: int[days]}]}`. Teto de 10 s de cálculo: estourou, **400** com mensagem (reduzir `days` ou `retentions`); volume previsto alto (intervalo máximo curto) é calculado por amostra e extrapolado. Número `NaN`/infinito: **422** |

Erros: **400** pesos inválidos ou `aprovado: false`; **404** preset inexistente; **409** outro cálculo em andamento; **422** corpo fora do formato. A calibração pode levar até ~20 s (mostrar carregando). `improved: false` = os pesos atuais já são os melhores (não oferecer "aplicar"). `daily` conta cards por dia (os minutos já somam o reaprendizado dos erros).

### Propostas de melhoria da Kurisu (T035)

As propostas nascem pelas tools MCP; a tela só lê, aprova, desfaz, recusa e reabre. Os `POST` não têm corpo.

| Método e rota | O que faz |
|---|---|
| `GET /proposals?status=&limit=` | `status` opcional: `proposed`\|`applied`\|`reverted`\|`rejected` (outro valor: **422**); `limit` 1–100 (padrão 50). Resposta `{status, proposals: [Proposta sem itens]}`, da mais nova para a mais velha. |
| `GET /proposals/{batch_id}` | `{status, proposal}` com `itens`. UUID inválido: **422**; inexistente: **404**. |
| `POST /proposals/{batch_id}/apply` | Aprova e aplica tudo ou nada. **409** se alguma nota/tipo mudou depois da proposta, ou se ela está rejeitada/desfeita. |
| `POST /proposals/{batch_id}/undo` | Desfaz o lote aplicado, byte a byte (sem tocar em `guid` nem no histórico de estudo). **409** se algo mudou depois, se um card criado pela melhoria já foi estudado, se ele foi apagado depois com o baralho ou um template (desfaça essa exclusão antes) ou se o lote não está aplicado. |
| `POST /proposals/{batch_id}/reject` | Recusa uma proposta pendente (**409** nos outros estados). |
| `POST /proposals/{batch_id}/reopen` | Desfaz a recusa (ou o desfazer): volta a `proposed`. **409** se está aplicada. |

As quatro ações respondem `{status, duplicate, proposal}`; repetir a mesma ação devolve `duplicate: true` sem gravar.

`Proposta`: `batch_id` (UUID), `tipo` (`card`\|`deck`\|`template`), `status`, `motivo` (texto), `deck_id` (int\|null), `criada_em`, `aplicada_em`, `desfeita_em` (ISO\|null), `total_itens` (int), `avisos` (lista de textos, ex.: áudio que falhou ou card apagado que continua apagado; podem surgir só ao aplicar) e, no detalhe, `itens[]`: `revision_id` (int), `note_id` (int\|null), `notetype_id` (int\|null), `titulo` (texto), `mudancas[]` = `{campo, tipo, antes, depois}`. `tipo` da mudança: `campo`, `kurisu_notes`, `template`, `css` (antes/depois são texto) ou `tags` (listas). O texto pode conter HTML de deck importado: mostrar como texto, nunca injetar.

### Navegador de cards (spec 089, T041/T042)

| Rota | Contrato |
|---|---|
| `GET /browser?q=&mode=&sort=&order=&limit=&offset=&ids_only=` | `q` ≤ 1000 caracteres; `mode` `cards`\|`notes`; `sort` `sort_field`\|`created` (padrão)\|`updated`\|`deck`\|`due`\|`interval`\|`lapses`\|`reps`\|`difficulty`\|`stability`\|`card_type`\|`notetype`\|`retrievability` (os três últimos só em `mode=cards`; em `notes`, **400**). `sort_field` ordena números como números (1, 2, 10) antes dos textos; `due` desempata os novos pela posição na fila; `order` `asc`\|`desc`; `limit` 1–1000 (padrão 100). Resposta `{status, mode, total, rows}`; com `ids_only=true`, `{status, mode, total, ids}` (até 50 mil, ignora `limit`). Busca mal escrita: **400**. |
| `GET /browser/facets?q=` | Árvore de filtros do escopo inteiro: `{status, total, today[], flags[], states[], decks[], notetypes[{name, query, count, cards[]}], tags[], untagged}`. Cada item traz a `query` pronta (usar como `(escopo) query`) e a contagem de **cards**; só vêm os maiores que 0. Busca mal escrita: **400**. |
| `GET /browser/duplicates?field=&q=` | `{status, groups: [{value, notetype_id, note_ids}], truncated}`. Sem `field`: campo de ordenação, dentro do mesmo tipo (`notetype_id` int); com `field`: entre tipos (`notetype_id` null). Só leitura. |
| `POST /browser/bulk` | `{action, card_ids` **ou** `note_ids` (1–50.000), `approved, client_op_id?, ...parâmetros}`. |
| `POST /browser/bulk/undo` | `{revision_id}` → `{status, duplicate, revision_id, action}`, mais `deck_removed` se a ação criou um subbaralho (`false`: os cards voltaram, mas o baralho ficou porque tem outra coisa ou outra ação desfazível o cita). **409** se algo da seleção mudou depois (nada é alterado); **404** se não existe. |

Linha em `mode=cards`: `card_id, note_id, template_ord, deck_id, orig_deck_id, deck_name, queue, due_at, interval_days, stability, difficulty` (1–10), `reps, lapses, flag, created_at, last_review_at, sort_field, tags, notetype_id, notetype_name`, e ainda `front`, `back` (texto simples, até 300 caracteres; só mídia vira `(imagem)`/`(áudio)`), `card_type`, `kind` (`new`\|`learn`\|`day_learn`\|`review`, a fila real mesmo suspenso ou enterrado), `due_order` (o N de "Novo #N"), `retrievability` (0–1 ou null) e `updated_at` (do card). Em `mode=notes`: `note_id, sort_field, tags, notetype_id, notetype_name, created_at, card_count, card_ids, deck_names` (`card_*` e `deck_names` contam só os cards que bateram).

Busca: texto (`*` e `_` coringas, `\\` anula), `"aspas"`, `deck:` (inclui subbaralhos; `deck:filtered`), `did:<id>` (um baralho exato e os filhos dele), `tag:` (hierárquica; `tag:none`), `is:new|learn|review|due|suspended|buried`, `flag:0..7`, `prop:ivl|d|s|r|lapses|reps` com `<= >= != = < >` (`d` e `r` de 0 a 1), `added:N`, `rated:N[:1..4]`, `note:<tipo de nota>` e `card:<tipo de card>` (aceitam `*` e `_`), `card:2` (posição do card na nota); `card` e `note` são palavras reservadas, então um campo com esses nomes não é buscável por `Campo:valor`, `NomeDoCampo:valor` (campo inteiro), `-` (negação), `or`, `and` implícito e parênteses. Filtro desconhecido: **400**.

| `action` | Parâmetros | Alvo |
|---|---|---|
| `move_deck` | `deck_id` (não filtrado) **ou** `new_deck_name` (sem `::`, até 300) + `parent_id`: cria o subbaralho e move na mesma transação, com preset, idioma e `rag_indexed` do pai; a resposta traz `created_deck: {id, name}`. Nome em uso ou já usado por baralho apagado (a sobra do próprio Desfazer é reaproveitada), pai inválido ou filtrado, ou seleção que sumiu: **400**, nada é criado | cards |
| `tags` | `add?: string[]`, `remove?: string[]` | notas |
| `set_flag` | `flag` inteiro 0–7 (0 = sem bandeira) | cards |
| `delete` | — (apaga a nota inteira, recuperável; com `card_ids`, entram todos os cards vivos das notas deles; o histórico fica) | notas |
| `suspend` | `suspended?: bool` (padrão `true`) | cards |
| `forget` | — (o histórico de revisões fica; suspenso continua suspenso) | cards |
| `reschedule` | `days` 0–36500 (0 = hoje) | cards |
| `change_notetype` | `notetype_id`, `field_map: {campo_antigo: campo_novo\|null}` (notas de um tipo só) | notas |
| `find_replace` | `find`, `replace`, `field?`, `match_case?` (texto literal, sem regex) | notas |

`approved=false` (padrão) não grava: `{status, preview: true, action, cards, notes, ignored}`. Com `approved=true`: `{status, preview: false, duplicate, action, revision_id` (null = nada mudou)`, changed_cards, changed_notes, created_cards, removed_cards, ignored, avisos[]}`. `ignored` = ids apagados ou inexistentes. Cards apagados nunca voltam. Parâmetro que não é da ação: **400**; campo desconhecido no corpo: **422**; `client_op_id` reaproveitado em outro pedido: **409**.

### Baralhos filtrados e estudo personalizado (spec 089, T044)

Um filtrado **pega cards emprestados** (`deck_id` = filtrado, `orig_deck_id` = origem). Nenhuma ação dele apaga card nem mexe em histórico.

| Rota | Contrato |
|---|---|
| `POST /decks/filtered` | `{name` (sem `::`)`, query?` **ou** `shortcut?: forgotten\|tag\|extra_new, deck_id?, tag?, days?=7` (1–365)`, limit?=100` (1–9999)`, reschedule?=true, client_op_id?}` → `{status, duplicate, deck, cards, revision_id}`. `query` usa a sintaxe do navegador (`""` = tudo). Suspensos, enterrados e já emprestados ficam de fora. **400** nome em uso, busca mal escrita ou query+atalho; **422** campo desconhecido. |
| `POST /decks/{id}/rebuild` | `{query?, limit?, reschedule?}` (o que faltar fica como está) → `{status, duplicate, deck, cards, returned, revision_id}`. |
| `POST /decks/{id}/empty` | → `{status, duplicate, deck, returned, revision_id` (null = já estava vazio)`}`. |
| `DELETE /decks/{id}` (filtrado) | `{status, duplicate, decks: 1, cards: 0, returned, revision_id}` (na repetição, só `status, duplicate, revision_id`): os cards voltam para casa. |

**Desfazer** as quatro ações: `POST /decks/undo {revision_id}` (`action` = `filtered_create\|filtered_rebuild\|filtered_empty\|filtered_delete`). Só volta o card que continua onde a ação deixou; o respondido, movido ou apagado depois fica como está. Ação mais nova sobre o mesmo baralho: **409**.

- `GET /decks` já traz `is_filtered, filter_query, filter_limit, filter_reschedule`.
- `GET /queue?deck_id=<filtrado>` ignora limites diários e data de revisão; na fila geral (sem `deck_id`) valem as regras normais. Cada item traz `reschedule: bool`; com `false`, esconder os intervalos dos botões.
- Revisão com `reschedule=true`: o card volta para casa quando gradua para revisão. Com `false`: o agendamento e o `reps` não mudam, a revisão é gravada como `filtered`, "errei" mantém no filtrado e as outras notas devolvem. `undo` da revisão leva o card de volta ao filtrado, se ele ainda existir.
- Filtrado não aceita `::` no nome (**400**). O nome de um filtrado apagado fica livre para outro baralho; desfazer a exclusão com o nome ocupado dá **409**. Desfazer uma ação em massa que apontaria um card para origem apagada também dá **409**.
- Apagar o baralho de origem apaga também os cards emprestados dele (o Desfazer os devolve à origem, fora do filtrado). Mover ou trocar o baralho de um card emprestado o tira do filtrado.

### Exportar (spec 089, T045)

| Rota | Resposta |
|------|----------|
| `GET /export/{deck_id}.apkg?scheduling=true` | Baralho e filhos (`collection.anki21`, mídia, NoteTypes, notas e agendamento + histórico). `scheduling=false`: tudo como novo, sem histórico. |
| `GET /export/collection.colpkg?scheduling=true` | A coleção inteira. |
| `GET /export/{deck_id}.csv` | Uma linha por nota: `guid, tipo, baralho, <campos>, Kurisu Notes, etiquetas` (`#separator:comma`, `#html:true`; célula que começaria fórmula ganha um espaço). |
| `GET /export/{deck_id}.json` | `{version, media[], decks[], notetypes[], notes[], cards[], revlog[]}` (arquivos de mídia não vão junto). |

Arquivo como anexo (`Content-Disposition`); cabeçalho `X-Export-Warnings` = quantas mídias citadas não foram encontradas (o CORS expõe os dois cabeçalhos às origens permitidas). **404** baralho inexistente; **400** mídias acima do limite do pacote ou falha ao montar. Só leitura.

### Check Database e Check Media (spec 089, T046)

| Rota | Corpo → resposta |
|------|------------------|
| `GET /maintenance/database` | `{status, issues: [{code, message, count, ids}]}`. `code`: `card_in_deleted_deck`, `lent_inconsistent`, `card_of_deleted_note`, `card_without_due`, `note_without_cards`, `stale_search`. |
| `POST /maintenance/database/fix` | `{approved?: bool, client_op_id?: uuid}` → `{status, fixed, issues, revision_id, duplicate}`; sem `approved: true` só relata (`approval_required: true`, sem `duplicate`). Repetir o `client_op_id` devolve a mesma resposta com `duplicate: true` e não reaplica (nem depois do Desfazer, nem quando o pedido original não mudou nada — nesse caso `revision_id` é `null`). **400** UUID inválido; **409** UUID usado em outro pedido. Nada é apagado de verdade; cards sem casa vão para «Recuperados». |
| `GET /maintenance/media` | `{status, orphans: [{filename, size_bytes, kind}], missing: [{filename}]}`. Órfã = nome ausente de notas (inclusive apagadas), modelos, descrições e histórico de Desfazer, e fora da carência de 24 h (uploads/TTS recentes de rascunhos não entram); `_*` nunca é órfã. |
| `POST /maintenance/media/cleanup` | `{approved?: bool, filenames?: string[], client_op_id?: uuid}` → `{status, removed, orphans, revision_id, duplicate}`; sem `approved` só relata. `client_op_id` como na correção do banco (inclusive quando nada foi removido; **409** também se `filenames` mudar). Sai do catálogo; o arquivo fica no bucket. **400** nome em uso ou na carência. |
| `POST /maintenance/undo` | `{revision_id}` → `{status, duplicate, kept}` (`kept` = itens mudados depois, preservados). **404** ação inexistente; **409** nome de mídia reocupado. |

### Sync offline (T050)

`POST /sync/push` — corpo `{reviews: [{client_rev_id (UUID), card_id (int), rating (1–4), reviewed_at (ISO **com fuso**), duration_ms? (int)}]}`, até 500 itens; campo desconhecido, nota fora de 1–4 ou data sem fuso: **422**. Resposta 200: `{status, results: [{client_rev_id, card_id, status, revlog_id, message}], cards: [...]}`, `results` na ordem enviada e `cards` com o estado final.

| `results[].status` | Significado | O que o cliente faz |
|---|---|---|
| `applied` | Gravada e refletida no agendamento (se preciso, o histórico do card foi refeito na ordem de `reviewed_at`; suspensão/enterro feitos à mão continuam). | Tirar do outbox. |
| `logged` | Só no histórico: card apagado, ou resposta anterior ao último Esquecer/Reagendar. Nunca reagenda; conta na retenção real se o card estava em revisão quando foi respondido. | Tirar do outbox. |
| `retry` | O mesmo `client_rev_id` estava sendo gravado por outro envio. | **Manter** no outbox e reenviar. |
| `duplicate` | `client_rev_id` já gravado (reenviar é seguro). | Tirar do outbox. |
| `conflict` | UUID já usado em outro card ou com outra nota. | Tirar e avisar. |
| `rejected` | Card não existe. | Tirar e avisar. |

Desfazer uma revisão enviada: `POST /review/undo` com o `client_rev_id` (a última do card primeiro). Data no futuro é trazida para a hora do servidor.

`POST /sync/pull` — corpo `{since?: string, page?: next_page, limit?: 1–2000 (padrão 500)}`; `{}` baixa tudo. Resposta 200: `{status, server_time, next_page: {since, until, note_id, card_id} | null, config, presets[], decks[], notetypes[], notes[], cards[]}`. Enquanto `next_page` não for `null`, reenvie-o em `page`; ao terminar, guarde `server_time` como o próximo `since`. `config`/`presets`/`decks`/`notetypes` vêm só na primeira página e **completos** (substituem o que há no aparelho; `config` é `null` nas demais). `notes`/`cards` são o delta (upsert por `id`; `deleted_at` preenchido = remover). `notes[].media` lista os nomes para `GET /media/{filename}`.

> **503 + `Retry-After`:** se `ensure_schema` falhar por `lock_timeout`, `/stats`, `/sync/push`, `/sync/pull` (e demais rotas de cards) respondem **503** com o cabeçalho `Retry-After` em segundos, em vez de 500.

### Estatísticas (T055)

`GET /stats?deck_id=` (opcional; inclui os filhos; baralho filtrado mostra os cards emprestados a ele e as respostas dadas nele; **404** se não existe). Resposta 200:

- `true_retention.{today|week|month|year}.{young|mature|all}` = `{total, passed, rate|null}` (só revisões; primeira resposta do card no dia de estudo; maduro = intervalo ≥ 21 dias)
- `desired_retention` (float)
- `future_due` = `{daily: int[90] (posição 0 = hoje, já com o acumulado), next_7, next_30, next_90}`
- `maturity` = `{new, learning, young, mature, suspended}`
- `distributions` = `{stability: [{label, count}], difficulty: [{label "1".."10", count}]}`
- `hours` = `{by_hour: [{hour 0–23, total, rate|null}], best_hour: int|null}` (relógio de São Paulo; `best_hour` exige 20+ respostas)
- `calendar` = `[{date, count}]`, só dias com estudo nos últimos 365. Não há sequência nem dias perdidos.

### Pontes: Caderno → cards e Tutor → card (T057/T058)

| Rota | Corpo | Resposta |
|---|---|---|
| `POST /bridges/note/{note_id}/suggest` | `{limite?: 1..10 = 5}` | `{status, note_id, note_title, sugestoes: [{frente, verso}]}` — **não grava** |
| `POST /bridges/note/{note_id}/cards` | `{deck_id, cards: [{frente, verso}] (1..10, texto puro), client_op_id?: uuid}` | `{status, duplicate, lote_id, note_ids, revision_ids}` |
| `POST /bridges/tutor` | `{bullet_id, deck_id?}` (sem `deck_id`: `Inglês::Tutor`) | `{status, duplicate, note_id, lote_id, deck_revision_id, avisos}` |
| `POST /bridges/undo` | `{lote_id: uuid, deck_revision_id?}` | `{status, duplicate, lote_id, desfeitas, baralho_removido}` |

Erros: `404` nota ou correção não encontrada, `400` regra de negócio ou IA indisponível, `409` card mudou depois (Desfazer recusado), `422` corpo inválido. `/bridges/undo` responde `400`, sem desfazer nada, se `deck_revision_id` não for do mesmo `lote_id`. Repetir `/bridges/tutor` (`duplicate: true`) devolve o mesmo `deck_revision_id` da criação.

## Caderno da Kurisu (`/api/kurisu/*`) — spec 080

Notas em Markdown no PostgreSQL. Todas as rotas exigem login. **Espaço (fatia 7a):** `notes`, `tree`, `home`, `stats`, `graph`, `search`, `quick` e `ask` aceitam `?space=all\|personal\|work` (padrão `all`; 422 fora disso). O espaço da nota é o da sua pasta (herdado até a raiz = Pessoal); `tree` devolve em cada pasta `space` (explícito ou `null`) e `effective_space`, e com `space` filtra contagens, pastas e tags. No `graph` a nota central sempre entra, e arestas só ligam notas do espaço. Tools devolvem `status`: `error` vira HTTP 400 (mensagem em português);
`conflict` passa como **200** (a cópia de conflito já foi gravada). **Desfazer (spec 090):** toda rota que organiza o Caderno (criar, renomear, mover, fixar, lixeira, pastas, ordem, espaço, linkar, aceitar IA, restaurar versão, ligar a item) devolve também `undo_id` (`null` = nada mudou); contrato completo em `docs/planos/090-entrega/desfazer.md`. `POST /notes` e `PATCH /notes/{id}` aceitam `Idempotency-Key`.

| Método | Caminho | Descrição |
|---|---|---|
| `GET` | `/api/kurisu/home` | `{recent, pinned, counts{notes, trash}}` |
| `GET` | `/api/kurisu/today` | Palavras escritas hoje (dia local America/Sao_Paulo): `{status, day, words}`. Soma, por nota, `max(0, fim − início)` do dia em `kurisu_word_log`; só gravações da pessoa (web, Hermes, IA aceita). O `PATCH /notes/{id}` com texto também devolve `today_words` |
| `GET` | `/api/kurisu/stats` | `StatsPayload` do Design System. Query: `year` (0 = ano corrente em America/Sao_Paulo), `month` (1–12, opcional; 422 fora disso). KPIs `notes_created`/`words` (comparados com o mesmo trecho do ano anterior), `notes_total`, `orphans`; `daily` = notas criadas ou editadas por dia; rankings `linked`, `stale_orphans`, `tags`, `folders`; `first_year`. Notas vindas do espelho Git (`last_source='git'`) e a lixeira não contam |
| `GET` | `/api/kurisu/graph` | `mode=notes` (padrão), `tags` ou `all`. O filtro `folder` inclui descendentes antes do corte e preserva notas isoladas no grafo global. `folder=` seleciona só a raiz. Aceita `space`, `depth` (1–3) e um centro opcional, `note_id` ou `tag` (sem #, exige tags ou all; inclui as subtags, como em `GET /notes?tag=`). Retorna `scope`, `nodes` (id, kind note/tag, title, folder, degree, center), `edges` (source, target, kind link/tag) e `truncated` para cortes acima de 400 notas ou 150 tags. Grau anterior ao corte. Citação vai da origem à nota citada, associação vai da nota a `tag:<nome>`. Centro incompatível ou nota inexistente retorna 400. |
| `GET` | `/api/kurisu/undo` | Ações que ainda dá para desfazer (30 dias), da mais nova para a mais antiga. Query `limit` (1–100, padrão 20). `{items: [{id, kind, label, redo, created_at}]}`, sem texto de nota |
| `POST` | `/api/kurisu/undo` | Desfaz `{ids: [undo_id…]}` (1–50), tudo ou nada; com os `redo_ids` da resposta, refaz. `{status: "ok", message, duplicate, redo_ids, notes, adjusted, skipped}` ou `{status: "conflict", message, blocked_by}` (200, nada mudou). Repetir é seguro. 400 se a ação venceu. Se a Kaguya falhar no meio (ações com tarefas aceitas da IA), vem `conflict` com `blocked_by: []`: o Caderno não muda, as tarefas voltam como estavam (a `message` cita as que não voltaram) e basta repetir o pedido. `redo_ids` só traz ações que mudam algo ao refazer |
| `PUT` | `/api/kurisu/tree/order` | Ordem manual na barra lateral. Body `{kind: "folder"\|"tag", parent: "", ordered: [caminhos das irmãs na nova ordem]}`; grava a lista inteira (posições 0..n-1). 400 se um caminho não é irmão de `parent`. Pastas ou tags de fora da lista voltam à ordem alfabética |
| `PUT` | `/api/kurisu/folders/space` | Espaço de uma pasta. Body `{path, space: "personal"\|"work"\|null}` (`null` = herdar da pasta-mãe). `{status, path, space, effective_space}`; 400 se a pasta não existe |
| `GET` | `/api/kurisu/tree` | `{folders, tags, counts{all, root, untagged, trash}}` — árvores com contagem (`count` da pasta inclui subpastas; `direct` é só o que está direto nela, igual à lista de `GET /notes?folder=`, que **não** desce às subpastas; `root` = notas soltas na raiz). Com `include_files=true` (padrão `false`, sem ele nada muda) soma `files: [{id, folder, path, title, pinned, kind}]` (`kind`: `"text"`, `"code"` ou `"drawing"`, o editor que abre o arquivo: desenho = linha `tipo: desenho` no frontmatter, sem aspas, ou a marca `excalidraw-plugin` do plugin do Obsidian (exceto vazia, `false` ou `0`), e vence código; código = `tipo: codigo`; o resto é texto): **todos** os arquivos ativos do espaço, sem teto, em ordem de caminho, sem texto nem prévia; `files.length == counts.all` e raiz = `folder: ""` |
| `GET` | `/api/kurisu/notes` | Lista (fixadas primeiro, depois mais recentes). Query: `folder`, `root` (booleano — apenas notas na raiz, `folder = ''`), `tag`, `q`, `untagged`, `pinned`, `limit` (1–500, padrão 200), `offset`. `{items, has_more}` |
| `POST` | `/api/kurisu/notes` | Cria (201). Corpo `{title?, folder?, body?, template?}`; caminho colidido ganha ` (2)` |
| `GET` | `/api/kurisu/notes/{id}` | Nota completa: texto, `content_hash`, tags, frontmatter, sumário |
| `PATCH` | `/api/kurisu/notes/{id}` | `{body_md?, base_hash?, title?, pinned?, source?, properties?}`. **Texto exige `base_hash`** (422 sem ele); hash divergente → `{status:"conflict", copy, note, message}`. `source` ∈ `web`/`ai`/`hermes`/`agent` (`git`/`restore` são internos). `properties: true` = o texto traz uma edição do painel de Propriedades: ela entra no Desfazer (`undo_id`), sem o que foi digitado junto |
| `GET` | `/api/kurisu/notes/suggest` | `q`, `limit` (1–30, padrão 8): notas para o autocomplete do `[[` — prefixo antes de trecho; `insert` já vem com o caminho quando o nome repete. `{items: [{id, title, path, insert?}]}` |
| `GET` | `/api/kurisu/notes/{id}/backlinks` | Quem aponta para a nota: `{items: [{note, links: [{kind, heading, context}]}]}` |
| `GET` | `/api/kurisu/notes/{id}/unlinked` | Trechos de outras notas que citam esta sem linkar: `{items: [{note{…, content_hash}, mentions: [{start, end, text, context}]}]}` |
| `POST` | `/api/kurisu/notes/{id}/link-mention` | `{source_id, base_hash, start?, end?, all?}`: transforma a menção (ou todas as da nota `source_id`) em `[[link]]`. `422` sem `start`+`end` nem `all`. `{linked}` |
| `POST` | `/api/kurisu/notes/{id}/sync-name` | O arquivo passa a seguir o `# Título` (só se `follow_title` estiver ligado e o nome mudar). Reescreve os links das outras notas. `{renamed, note, rewritten_links, rewritten_notes}` |
| `POST` | `/api/kurisu/notes/{id}/move` | `{folder?, title?}`: mover e/ou renomear o arquivo. Reescreve, na mesma transação, os `[[links]]` das outras notas (fora de código; mantém `#título`, `\|apelido` e `!`). Devolve `rewritten_links` e `rewritten_notes` |
| `GET` | `/api/kurisu/resolve` | `target`, `from` (id da nota de origem, opcional): a que nota `[[target]]` se refere; `{note: null}` se não existe |
| `GET` | `/api/kurisu/templates` | Modelos (notas da pasta `Modelos/`); a primeira chamada semeia Reunião, Estudo e os técnicos |
| `GET` | `/api/kurisu/templates/{id}/render` | `title?`: texto do modelo com `{{title}}`, `{{date}}`, `{{time}}` (e `{{date:DD/MM/YYYY}}`) trocados, para inserir no cursor |
| `POST` | `/api/kurisu/templates` | `{note_id, name?}`: guarda uma cópia da nota como modelo (201) |

**Notas de item de agente (fatia 3).** O texto de resenhas/sessões/marcações vive numa nota; estas rotas leem e gravam uma *seção* dela e espelham no agente (`agents/kurisu/notes/entities.py`). `agent`/`type`/`id` hoje: `frieren`/`book`/`<id do livro>`.

| Método | Caminho | Descrição |
|---|---|---|
| `GET` | `/api/kurisu/notes/{id}/entity` | O item de agente a que a nota pertence: `{entity: {agent, type, id, title, exists, last_sync} \| null}` (alimenta a `EntityBar`) |
| `POST` | `/api/kurisu/notes/{id}/entity` | `{agent, entity_type, entity_id}`: liga uma nota criada à mão a um item (livro, filme, anime, série ou pessoa) sem duplicar a nota nem sobrescrever texto existente; devolve `{note, entity}` |
| `GET` | `/api/kurisu/items/{agent}/{type}/{id}/mentions` | Notas do Caderno que citam o item (por `/ref` ou `[[link]]`), fora a própria nota do item: `{items: [{id, path, folder, title, preview, context, updated_at}]}` (alimenta o painel "Citado em") |
| `GET` | `/api/kurisu/items/{agent}/{type}/{id}/note` | A nota do item ou `{note: null}` (não cria) |
| `POST` | `/api/kurisu/items/{agent}/{type}/{id}/note` | Garante a nota (cria `Livros/<Título>.md` a partir do que o agente guarda) — o "Abrir no Caderno" |
| `GET` | `/api/kurisu/items/{agent}/{type}/{id}/text` | `section` ∈ `resenha`/`sessao`/`anotacoes`, `date` (só `sessao`): `{note_id, text, hash}`. Sem nota ainda, devolve o texto que o agente já guarda (não cria nada) |
| `PUT` | `/api/kurisu/items/{agent}/{type}/{id}/section` | `{section, date?, text, base_hash?}`: grava a seção (cria a nota se preciso) e reflete no agente. `base_hash` velho → `200 {status:"conflict", text, hash, copy}` e o texto enviado vira cópia de conflito; reenviar o mesmo texto não é conflito. Texto vazio limpa o campo no agente (pedido explícito) |

`GET /api/books/{id}`, `GET /api/movies/{id}`, `GET /api/animes/{id}` e `GET /api/series/{id}` ganharam `note_id` (nota do item ou `null`; sempre o id real do item, mesmo que a URL use título/`mal_id`).

As rotas `@` (pessoas) e `/` (itens de outros agentes) do editor reaproveitam `GET /api/journal/people/suggest` e `GET /api/journal/refs/providers|search`.

**Anexos (fatia 4).** Imagem ou PDF colado no editor. O tipo vem dos primeiros bytes (SVG é recusado). Sem `KURISU_ATTACHMENTS_BUCKET` o upload responde 400 "Os anexos ainda não estão configurados".

| Método | Caminho | Descrição |
|---|---|---|
| `POST` | `/api/kurisu/attachments` | Multipart `file` (até 20 MB; PNG/JPG/GIF/WebP/AVIF/PDF). `?private=true` deixa o arquivo fora do espelho Git. 201 `{id, path, mime, size, sha256, created_at}`; mesmo conteúdo devolve o anexo existente. 400 com a mensagem para vazio, grande demais ou tipo não aceito |
| `GET` | `/api/kurisu/attachments/by-path` | `path` (`anexos/foto.png`, sem diferenciar maiúsculas): os bytes, com `Cache-Control: private, immutable` e `nosniff`. 404 se não existe; 503 se o bucket falhou |
| `GET` | `/api/kurisu/attachments/{id}` | Os bytes pelo id |

**Espelho Git (fatia 5).** Notas ↔ arquivos `.md` de um repositório GitHub (guia: `docs/referencia/KURISU_OBSIDIAN_GIT.md`). O token e o repositório vêm de variáveis de ambiente do servidor e nunca aparecem nas respostas.

| Método | Caminho | Descrição |
|---|---|---|
| `GET` | `/api/kurisu/sync` | `{configured, missing[], enabled, repo, branch, root, running, pending, synced_at, last_error, last_error_at, stats{pushed, updated, imported, moved, deleted_remote, deleted_local, conflicts[], attachments_pushed, attachments_pulled, skipped[]}}`. `pending` = notas que esperam o próximo ciclo. Fatia 5b acrescenta `include[]`/`readonly[]` (escopo de pastas), `pending_items[{note_id, path, state: new\|changed\|moved\|trashed}]` e `history[]` (últimos 20 ciclos). `GET /api/kurisu/notes` traz `sync: "synced"\|"pending"\|null` em cada nota |
| `GET` | `/api/kurisu/sync/preview` | Prévia **somente leitura** (2 chamadas ao GitHub): `{enabled, first_sync, behind, counts{estado: n}, total, items[{path, state, note_id?}] (até 200; `truncated`), remote_notes, local_notes, attachments{push, pull}}` do que o próximo ciclo faria nos dois sentidos; 400 se não configurado |
| `POST` | `/api/kurisu/sync/merges/{merge_id}/restore` | Volta a nota a uma das versões de antes da mescla por IA. Body `{side: "ours"\|"theirs"}` (`ours` = Caderno, `theirs` = Obsidian); o próximo ciclo envia o resultado ao repositório. 400 se a mescla não existe mais (60 dias) ou a nota foi para a lixeira. `GET /sync` traz também `merges[]` (`{id, note_id, title, path, restored, at}`, até 15) e `ai_merge` (bool) |
| `POST` | `/api/kurisu/sync/connect` | `{enabled?: true}`: liga (confere o acesso e devolve `remote_notes`, `local_notes`, `message`) ou desliga (`false`). 400 com a causa se falta configuração, o token foi recusado ou o repositório está vazio |
| `POST` | `/api/kurisu/sync/run` | "Sincronizar agora": 202 `{status: "started"}` e roda em segundo plano (acompanhe por `GET /sync`); `{status: "busy"}` se já há um ciclo; 400 se não configurado ou desligado |

IA da Kurisu (fatia 6). A IA só **propõe**: nada é gravado até o aceite, e o servidor revalida tudo no aceite. Falha do Gemini = 400 com a mensagem; nada é gravado.

| Método | Caminho | Descrição |
|---|---|---|
| `POST` | `/api/kurisu/ask` | Body `{question}` (3–600 caracteres). Responde **só com o que está nas notas**: `{status, found, answer, sources[{n, note_id, title, path}]}`, com citações `[1]`, `[2, 3]` no texto que abrem a nota de origem. Sem nota que responda, ou sem citação válida, `found: false` e a frase "Não encontrei nas suas notas…" (nunca inventa). Busca por texto sempre; soma a busca semântica (Vertex RAG) só se `VERTEX_RAG_CORPUS` estiver definido |
| `POST` | `/api/kurisu/notes/{id}/ai/{action}` | `action` = `summary` \| `links` \| `tags` \| `tasks` (outra → 422). Devolve a proposta `{status, action, note_id, base_hash, empty, summary \| links[{note_id, title, path, reason}] \| tags[] \| tasks[{title, due}]}`; `base_hash` é o hash da nota que a IA leu. 400 se a nota tem menos de 40 caracteres |
| `POST` | `/api/kurisu/notes/{id}/ai/{action}/accept` | Aplica o que foi aceito. Body `{base_hash?, text?, items?}`: `summary` → `text`; `links` → `items` = ids de notas (os inexistentes e a própria nota são descartados); `tags` → `items` = tags (validadas pelo reconhecedor do editor); `tasks` → `items` = `[{title, due}]`, criadas na Kaguya (`{status, created[], failed[]}`). Escrita acrescenta ao **fim** da nota com origem `ai` no histórico de versões. Hash velho = `200 {status: "conflict", message}` sem gravar e **sem** criar cópia de conflito |

Rotas de nota (continuação):

| Método | Caminho | Descrição |
|---|---|---|
| `DELETE` | `/api/kurisu/notes/{id}` | Manda para a lixeira |
| `POST` | `/api/kurisu/notes/{id}/restore` | Tira da lixeira |
| `DELETE` | `/api/kurisu/notes/{id}/purge` | Exclui de vez (só quem está na lixeira) |
| `GET` | `/api/kurisu/notes/{id}/versions` | Histórico `{items: [{id, source, created_at, words, title}]}` |
| `GET` | `/api/kurisu/notes/{id}/versions/{vid}` | Texto de uma versão antiga |
| `POST` | `/api/kurisu/notes/{id}/versions/{vid}/restore` | `{base_hash}`: o texto atual vira versão e a antiga volta |
| `GET` | `/api/kurisu/trash` | Notas na lixeira |
| `POST` / `PATCH` / `DELETE` | `/api/kurisu/folders` | Criar `{path}`; renomear `{path, new_path}` (reescreve os caminhos das notas); apagar `{path, confirm}` — com notas dentro exige `confirm` e manda as notas para a lixeira |
| `GET` | `/api/kurisu/search` | `q` (1–200), `limit`: busca de texto sem acento, `{items: [{note, snippet}]}` |
| `GET` | `/api/kurisu/quick` | `q`, `limit`: seletor rápido (Ctrl+O) por título, `{items: [{id, title, path}]}` |

## Hub (`/api/hub/*`)

Endpoint agregador da tela inicial (Makima · Hub, spec 023 — `specs/023-makima-hub/`).
Exige autenticação. Só **lê** dados: SQL direto via `run_select` ou tools já existentes.

| Método | Caminho | Descrição | Body / Query |
|---|---|---|---|
| `GET` | `/api/hub/summary` | Agrega 2 stats reais por agente para os domínios do Hub (Nami, Frieren, Komi, Violet, Kaguya, Mai, Marin, Akane, Yato, Futaba, Maomao). Cada agente é calculado em try/except isolado — falha vira `null` naquela chave, resposta sempre 200. Valores já vêm formatados como string. Card da Nami (spec 092, FR-027): no azul, `stat` = livre esta semana (`"R$ X"`, rótulo `"livre esta semana"`), `stat2` = livre no mês (`"livre no mês"`); no mês estourado (`livre < 0`), ambos mostram o total do mês sem sinal (`"R$ X"`) com o mesmo rótulo do Início (`"passou do que entra"`, ou `"já saiu ou vai sair"` quando `renda_total == 0`); no fallback sem semanal, mostra `livre` com rótulo `"livre no mês"`. Tudo vem de `get_month_plan("")` (ou `"—"` se indisponível), sem o score 0–100 (a tool `get_financial_health_score` e `GET /api/finances/health` continuam disponíveis). Card do Yato: stat = próxima viagem (Cidade/UF · DD/MM), stat2 = prontidão do dossiê (`get_trip_readiness`, spec 066). | — |
| `GET` | `/api/hub/today` | Painel "Hoje" da home (specs 087 e 097). `?light=1` é a Baixa energia (uma ação pequena e uma alternativa). `first_steps[]` (até 3 candidatos ao destaque: `{task_id, title, first_step, minutes, reason, href}`), `priorities[]` (até 3, ou 2 na Baixa energia, contando o destaque e o foco ativo), `more[]` (até 10 das recolhidas) e `more_count` (total delas), calculados em `webapp/backend/hub_focus.py`; `now` (`focus` = sessão de foco ativa da Kaguya, com `task_id`, `next` = próximo compromisso de hoje ainda por vir, tirado da agenda; tarefa com horário não conta), `attention[]` (tarefas de outros dias para rever, sem contagem, contas/faturas a pagar da Nami, aniversários da Komi; só agentes visíveis no Calendar Hub e só até hoje + 6 dias; vencidos primeiro, depois por `day`; cada item com `tone`, `label`, `action`, `href`, `day?`), `events[]` (agenda de hoje + 6 dias em America/Sao_Paulo, deduplicada: Calendar Hub, tarefas e hábitos da Kaguya, viagens/roteiro da Yato, digest da Lucy, registro do dia da Violet; cada item `{id, agent, title, href, day, time?, overdue?, task?, habit?, target?, unit?}` — `task`/`habit` presentes = ações rápidas permitidas; `payment` = só abre a Nami; `value` = quanto do hábito já foi feito hoje; conta de saúde aparece como "Uma conta" e tarefa privada não aparece), `resume[]` (até 6 itens em andamento, com foco e viagem em curso; cada um com `action` `{type: episode\|pages\|open\|focus, label, payload}`; `open` quando não daria para desfazer com exatidão), `errors[]` (fontes indisponíveis; as demais seguem) e `numbers{}` (`nami_livre` usa exatamente o mesmo stat principal do card da Nami em `/summary`: `"livre esta semana"`, `"passou do que entra"`, `"já saiu ou vai sair"` sem renda ou fallback `"livre no mês"`, spec 092 FR-027; `kaguya_hoje`, `habitos`, `futaba_jogando`, `violet_dias`; valores já formatados). Cada bloco roda em try/except isolado — falha vira `null`/`[]`, resposta sempre 200. "Hoje" em America/Sao_Paulo (`agents.kaguya.tz`). | — Item que parece saúde vem com `private: true` em `events[]` e nas listas de tarefas: o widget da área de trabalho esconde o título. Tarefas trazem também `list` (`{id, name, color}`), `priority`, `space` e `tags[]`; em `events[]`, `ref` é a tarefa por trás do item e `appointment` marca compromisso. |
| `GET` | `/api/hub/widget/tasks` | Tarefas abertas do widget, com filtros que se somam: `when` (`hoje`, `amanha`, `semana`, `sem-data`, `todas`), `list_id`, `tag`, `priority` (`3,2`), `space`, `saved` (filtro salvo). Devolve `{date, items[], total}`, itens no formato de `events[]`, até 100. Compromisso, adiada e privada ficam de fora. | — |
| `GET` | `/api/hub/widget/filters` | O que os filtros oferecem: `lists[]`, `tags[]` (em uso) e `saved[]`, cada um `{id, name, private}`. | — |
| `GET` | `/api/hub/widget/habits` | Todos os hábitos ativos com o estado de hoje: formato de `events[]` mais `icon`, `color`, `times`, `every`, `my_day`, `done` e `auto`. | — |
| `GET` | `/api/hub/leisure?minutes=30\|60\|120` | Modo Lazer (spec 101): até três itens do próprio catálogo que cabem no tempo, os já começados primeiro. `light=1` tira os temas pesados; `skip` (`agente:id,…`) são os já mostrados. `{items[{agent, ref, title, cover, reason, href}], errors[]}`. Regra pura em `webapp/backend/leisure_pick.py`; nada vai para fora. | — |
| `GET` | `/api/hub/project/{list_id}` | Modo Trabalho: até 5 tarefas e 3 notas do projeto. `{found, id, name, tasks[], total, notes[], errors[]}`; `found: false` = foi apagado. Item privado não entra. Lógica: `webapp/backend/hub_modes.py`. | — |
| `GET` | `/api/hub/study?folder=` · `/api/hub/notebooks` | Modo Estudos: notas recentes de um caderno (ou de todos) e os cadernos para escolher. Saúde e diário ficam de fora. | — |
| `POST` | `/api/hub/capture/parse` | Registro rápido (spec 097): lê uma linha (`{text}`) e devolve a **prévia sem gravar**. `kind`: `task`, `expense`, `income`, `note`, `open` (ação de outro agente, com destinos em `choices`) ou `chat` (pedido livre; o aparelho só envia com toque). Traz `fields` (com `account_id`/`card_id` da frase, do histórico ou da última conta usada), `missing`, `choices` (até 3), `options.accounts`, `people` e `warnings`. `action` (spec 093: `/diario`, `/foco`, `/buscar`, `/abrir`, leitura, jogo, filme e "o que tenho hoje?") traz `fields.do` e opções `do`, que o aparelho executa no agente. `rest` = segundo pedido da linha; `contacts` = pessoas sugeridas, ligadas só com toque. **Assunto de saúde nunca vira `chat`**: aponta para a Maomao. `@Nome` segue a regra 0/1/2+ da Komi. Motor puro: `webapp/backend/universal_capture.py`. | — |
| `POST` | `/api/hub/capture/commit` | Grava o que a prévia mostrou (`{kind, fields, person_ids}`) na Nami, na Kaguya ou no Caderno (`note`), uma única vez por `Idempotency-Key`, e guarda no histórico. Devolve `{status, summary, undo:{kind,id}, capture_id, href}`. Lógica: `webapp/backend/capture_store.py`. | — |
| `GET` | `/api/hub/capture/history` | Registros dos últimos 30 dias, do mais novo para o mais antigo: `{items, has_more}`. | `?limit=20&before=<created_at>` |
| `GET` | `/api/hub/capture/{id}` | Um registro, ou `404`. Serve para conferir se uma resposta perdida chegou a gravar. | — |
| `PATCH` | `/api/hub/capture/{id}` | Corrige (`{fields, force?}`) tarefa, gasto ou receita; devolve `previous` para o Desfazer. Nota responde `400` e abre no Caderno. | — |
| `POST` | `/api/hub/capture/{id}/undo` · `/redo` | Desfaz (lixeira) ou refaz (traz de volta). Repetir não muda nada; `found:false` = nunca chegou ao servidor. **`409`** (`detail.message`) se o item mudou no agente depois; `{force:true}` segue após a revisão. | — |
| `POST` | `/api/hub/capture/undo` | Formato antigo (`{kind, id}`), mantido para apps já instalados. | — |
| `GET` | `/api/hub/search?q=` | Busca global (spec 097, `webapp/backend/hub_search.py`), a partir de 2 letras e sem ligar para acento: tarefas, listas, pessoas, livros, filmes, animes, séries, jogos, viagens, notas, cadernos, baralhos, contas e lançamentos. Notas também por significado. Devolve `{q, results[{id, kind, ref_id, group, agent, label, context, icon, href, date, pinnable}], errors[], private}`; cada fonte é isolada, e `errors` traz os nomes das que falharam. **Diário e saúde não entram** em resultado nem em contagem; `private: true` avisa que o texto parece de saúde, e o aparelho não o guarda nas recentes. | `agent`, `kind`, `since` (`AAAA-MM-DD`), `limit` |
| `GET` · `POST` | `/api/hub/pins` | Itens fixados no Hoje e em Apps (`webapp/backend/hub_pins.py`), na ordem escolhida, com o nome atual lido no agente dono. Item apagado volta marcado como ausente. `POST {kind, ref_id}` fixa; item privado é recusado. `kind: "action"` fixa um formulário do Registrar (ids em `quick/catalog.ts`). | — |
| `PUT` | `/api/hub/pins/order` | Grava a ordem (`{ids}`). | — |
| `DELETE` · `POST` | `/api/hub/pins/{id}` · `/api/hub/pins/{id}/restore` | Retira dos fixados e desfaz a retirada, no mesmo lugar. O item em si não muda. | — |


### Modos do Hoje (spec 101)

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/api/hub/leisure?minutes=&light=&skip=` | Até 3 sugestões do próprio catálogo. |
| `GET` | `/api/hub/project/{list_id}` | Tarefas e notas de uma lista. `404` se ela não existe mais. |
| `GET` | `/api/hub/study?folder=` · `/api/hub/notebooks` | Um caderno num bloco só, e a lista de cadernos. |

Foco com atividade (spec 100): `GET /api/tasks/focus/activities` lista o que dá para focar e `POST /api/tasks/focus/{id}/extend` soma 5 minutos.
`POST /api/tasks/focus/{id}/duration` (`{focus_min}`, 1 a 1440) troca a duração total do foco em andamento, pausado ou não. Menos do que já passou vira o próximo
minuto cheio. O Desfazer manda a duração anterior.

## Chat com o Hermes (`/api/chat/*`)

Chat da aba **Conversar** da home. O backend chama o Hermes por servidor (`HERMES_API_URL`, API compatível com
OpenAI, `stream: true`); ver `hermes/CLAUDE.md` § "Chat do app". Conversa **própria do app** (tabela
`app_chat_messages`); a memória de longo prazo do Hermes é a mesma do WhatsApp/Telegram.

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/api/chat/status` | `{enabled}` — `false` quando `HERMES_API_URL` está vazia (a aba mostra "chat ainda não está ligado"). |
| `GET` | `/api/chat/history?limit=&before=&thread_id=` | Histórico (mais antigas primeiro): `{messages:[{id, role, content, actions, created_at}], session}`. `before` pagina para trás (ids menores). `thread_id` = `aviso-<id>` ou sessão pessoal `s-<hex>`; a sessão é validada antes de ler (404 se não for do usuário) e volta em `session` com o `seed`. |
| `GET` | `/api/chat/sessions` | Sessões pessoais (spec 087): `{sessions:[{id, title, archived}]}`, mais novas primeiro. |
| `POST` | `/api/chat/sessions` | `{title, message_id?}` → 201 `{id}`. Com `message_id`, a mensagem vira contexto inicial (`seed`); 404 se a mensagem não for do usuário. |
| `PATCH` | `/api/chat/sessions/{id}` | `{title?, archived?}` → renomeia, arquiva ou restaura. 404 se não for do usuário. |
| `DELETE` | `/api/chat/sessions/{id}` | Exclui a sessão e só as mensagens dela. 404 se não for do usuário. |
| `DELETE` | `/api/chat/history` | Limpa o histórico do app (não apaga a memória do Hermes). |
| `GET` | `/api/chat/threads/{notification_id}` | `{thread_id, exists}` — já existe conversa sobre o aviso? (a tela do aviso mostra "Continuar conversa"; spec 082). |
| `POST` | `/api/chat/threads` | `{notification_id}` → abre (ou reabre, idempotente) a conversa sobre um aviso, fazendo fork da sessão do Hermes que o escreveu. |
| `POST` | `/api/chat/stream` | `{message, thread_id?}` → **SSE**: `event: delta {text}`, `event: action {agent, tool, label, call_id, state?}` (progresso e depois resultado da mesma chamada; `state: confirmed` só com resultado estruturado de sucesso — o pagamento conjunto Kaguya+Nami exige `tx_id` —, `failed` em erro/reversão; sem `state` = sem comprovante), `event: error {message}`, `event: done {id, user_id}`. Stream que termina sem `[DONE]`/`finish_reason` vira erro "Resposta interrompida. Confira antes de repetir." e a evidência parcial fica salva; nada é reenviado sozinho. Sessão pessoal arquivada → 409. 1ª mensagem do dia no chat principal leva as últimas 8 mensagens como referência (sem repetir ações). 503 se o chat estiver desligado; Hermes fora do ar vira `event: error`, nunca stack trace. |


## Webhooks agênticos (`/api/hooks/*`) — spec 082, Fase 6

Entrada pública (SEM login do app) para o celular, scripts e o GitHub. A rota `banco` é lida pela própria **Nami** e vira pendência em
"Pra conferir" (spec 092); o texto não vai ao Hermes. `leitura` e `github` são validadas aqui e repassadas ao Hermes pela rede interna; a porta
8644 dele nunca fica exposta. Resposta aceita é sempre `202 {"status":"accepted"}`; o resultado vira um aviso na Central de Avisos. Falha fechada: rota sem credencial configurada no `.env` responde 404 (finge que não existe).
Código: `webapp/backend/routers/hooks.py`; contratos e `curl` em `hermes/AGENTS.md` § "Webhooks agênticos".

| Método | Rota | Credencial | Corpo | Limite |
|---|---|---|---|---|
| `POST` | `/api/hooks/banco` | cabeçalho `X-Hook-Token` (`HOOK_TOKENS`) | `{app, titulo, texto, quando?}` (`quando`: hora do aviso, em ISO ou em segundos/milissegundos; sem ele vale a hora da chegada) | 32 KB |
| `POST` | `/api/hooks/leitura` | cabeçalho `X-Hook-Token` (`HOOK_TOKENS`) | `{titulo, url, texto}` | 32 KB |
| `POST` | `/api/hooks/github` | assinatura `X-Hub-Signature-256` (HMAC-SHA256 do corpo com `HOOK_SECRET_GITHUB`) | evento `workflow_run` do GitHub | 256 KB |

Erros: 401 token/assinatura errados · 404 rota ou segredo não configurado · 400 corpo não é JSON · 413 corpo grande ·
429 mais de 30 chamadas/min na rota · 502 Hermes fora do ar (`leitura` e `github`) · 503 banco de dados fora do ar (só `banco`; tentar de novo). A rota `infra-alerta` (Uptime Kuma) **não** passa por aqui:
o Kuma fala direto com o Hermes na rede interna.

## Nutrição (`/api/maomao`) — Maomao (spec 084, Fatias 1 a 3)

Todas as rotas exigem `require_user` (dado de saúde, nada público). Dia e refeições: `GET /day?date=` (estado, contexto da Violet, refeições, sintomas, suplementos e hidratação, que traz `hydration.logs[]` com `id, bottle_id, quantity, volume_ml, kind, recorded_at` para desfazer via `DELETE /hydration/{id}`), `PUT /day/state`, `GET /week?start=&days=` (`days` 1–30, padrão 7; sem `start` termina hoje), `POST /meals` (aceita `photo_id` de uma foto já enviada e `vision_json`), `PATCH|DELETE /meals/{id}`, `POST /meals/analyze-photo` (multipart; guarda no GCS privado, lê com o Gemini Vision e, com `save_meal`, registra) e `GET /photos/{id}` (só com sessão). Sintomas avulsos: `GET /symptoms?days=`, `POST /symptoms`, `DELETE /symptoms/{id}`. Suplementos: `GET|POST /supplements`, `PATCH /supplements/{id}`, `POST /supplements/{id}/toggle` (marca e desmarca, sem contar falha). Água e peso, sem meta: `GET|POST /bottles`, `PATCH /bottles/{id}`, `POST /hydration` (`bottle_id` × `quantity`, ou `volume_ml`), `DELETE /hydration/{id}`, `POST /weight`, `DELETE /weight/{id}`. Erros de validação voltam como 400 com mensagem em português. Contrato completo: `specs/084-agente-nutricao/contracts/api-maomao.md`.

**Fatia 2 — receitas, freezer e compras** (também com `require_user`; erro de validação = 400 em português): `POST /meals` e `PATCH /meals/{id}` aceitam `recipe_ids` (dão baixa de 1 porção por receita no freezer, na mesma transação, quando algo desceu — `nao_consegui` não baixa — e só uma vez por refeição; sem estoque nunca bloqueia). Receitas: `GET /recipes?category=&digestibility=&safe_only=&gut_state=` (cada receita traz `freezer_portions`), `POST /recipes`, `POST /recipes/import` (`{text_or_url}`: só texto colado — links `http(s)://` são recusados; devolve `{draft_recipe}` sem salvar), `POST /recipes/seed` (base da nutricionista, idempotente), `PATCH /recipes/{id}` (só os campos enviados) e `DELETE /recipes/{id}` (arquiva). Freezer: `GET /freezer` (`{items[], low_safe_alerts[]}`), `POST /freezer` (`{recipe_id, portions_available, low_threshold?, prepared_at?}`), `PATCH /freezer/{id}` (`{delta?|portions_available?, low_threshold?}`, piso 0; enviar `delta` e `portions_available` juntos dá 400). Compras: `POST /shopping/preview` (`{start_date?, end_date?, include_lifesaver_kit?, recipe_ids?, have_at_home?, include_planned?}` → `{items:[{name, qty, unit, source_recipes[], line}]}`, sem duplicatas) e `POST /shopping/send-nami` (`{items:[{name, qty?, unit?}], list_name?="Mercado"}` → `{sent_count, list_name}`; cria a lista "Mercado" na Nami se houver outra ativa e ela não existir).

**Fatia 3 — experimentos, apoio e padrões** (também com `require_user`; erro = 400 em português): `GET /support/difficult-meal?gut_state=&situacao=bloqueio|comi_algo_que_fez_mal|nao_consegui_comer` (`{breathing_steps[], breathing_total_seconds, three_bites_prompt, rescue_options[≤2], welcome_message?, recovery_24h?}`; os dois últimos só em `comi_algo_que_fez_mal`/`nao_consegui_comer`; nada é gravado). Experimentos (delegados à Kaguya, lista "Nutrição"; sem percentual de adesão nem atraso): `GET /experiments` (`{active_experiment, recent[]}`; lista vazia se a Kaguya não responde), `POST /experiments` (`{title, hypothesis?, action?, days?=7}`; 400 se já houver um ativo), `POST /experiments/{id}/log` (`{outcome: fiz|nao_fiz|…, day?, note?}`) e `POST /experiments/{id}/review` (`{verdict: persist|pause|pivot|manter|pausar|adaptar, review?}`); ids de fora da Nutrição dão 400. `GET /stats?days=30` (1–90; `{top_safe_foods, gentle_thermometer, appetite_windows, multifactor_timeline, supplement_summary, hydration_daily_ml, weight_series, gut_phases, symptom_summary}`; sem sequência nem percentual) e `GET /report?days=30&format=markdown|json` (`{format, days, markdown}` ou `{format, days, data}`). Hub: `/api/hub/summary` inclui `maomao` (`stat` = blocos cuidados hoje, `stat2` = blocos nos últimos 7 dias; sem fase clínica no resumo geral).

## Jogos (`/api/games`) — Futaba (spec 083)

Todas as rotas exigem `require_user`. Principais: `GET /api/games?limit&offset` (devolve `total`), `POST /api/games`, `PATCH /api/games/{id}` (transacional; `recommender_person_ids|names`), `POST /api/games/logs` (`person_ids|person_names`), `PATCH|DELETE /api/games/logs/{id}` + `/restore` (somam ou tiram só a diferença de `manual_minutes`), runs, cofre (`DELETE /api/games/vault/{id}` é reversível por `POST /api/games/vault/{id}/restore`), favoritos, listas (`PUT /lists/{id}/order` com `{game_ids}`), `GET /api/games/stats?year&month` (`StatsPayload`; `month` 1–12), `GET /api/games/sync/status` e `POST /api/games/sync/{steam|xbox}` (sincronização manual). Hub: jogos em andamento em `/api/hub/summary`, fonte "Jogos" em `/api/hub/search`.

Edição da ficha: `POST /api/games/{id}/match` (`{igdb_id}` — "Trocar jogo"; 400 se outro jogo já usa esse IGDB), `POST|DELETE /api/games/{id}/image/{cover|backdrop}` (multipart `file`; JPEG/PNG/WebP ≤ 2 MB, tipo validado pelo conteúdo; guarda em `game_images` e aponta `cover_url`/`backdrop_url` para `/media/games/{id}/{kind}?v=…`) e `GET /media/games/{id}/{cover|backdrop}` (**pública**, só imagem, cache imutável — o `<img>` do app não manda token). `PATCH` aceita `date_started`/`date_finished` (vazio limpa).

Desfazer: as gravações devolvem `undo: {path, changes, mark}` (só a diferença, com valor antigo e novo) e o app manda de volta `{steps: [undo, …]}`, na ordem, todos ou nenhum. Rotas: `POST /api/games/{id}/undo` (ficha, sessão, run, foto, pessoas; responde `gone: true` se o jogo tinha acabado de entrar e saiu), `POST /api/games/lists/{id}/undo` (inclusive lista excluída) e `POST /api/games/favorites/undo`. `409` se algo mudou depois. Jogo que já existia não devolve `undo`.

