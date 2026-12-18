# Plano — Digest organizador da Kaguya (Spec 088)

> Status: **planejado** (nenhum código escrito). Criado em 17/dez/2026 a partir de uma conversa de planejamento.
> Requisito transversal: [`AGENTS.md` § Acessibilidade cognitiva](../../AGENTS.md) — o usuário tem TDAH e depressão.

## 0. Plano de implementação

> Complementa [`spec.md`](spec.md) (o quê e por quê). As seções seguintes (1–10, 5A–6D) são o **anexo de decisões e medições** e continuam valendo.

### Resumo técnico
Os campos e as ferramentas ficam no **Postgres e no `agents/kaguya/`**; o **código calcula** (janelas, capacidade, candidatos, histórico) e o **Hermes decide e escreve** (skill `digest-dia`). Nada de modelo novo; o aviso continua saindo pelo cron `digest-dia` do Hermes com a chave `MOTOR_KAGUYA_DIGEST`.

**Contexto técnico:** Python 3.12 (Docker, container `makima-web`) · PostgreSQL (migrações `ALTER TABLE … IF NOT EXISTS` em `agents/kaguya/schema_tasks_pg.sql`) · FastAPI (`webapp/backend/routers/tasks.py`, `journal.py`) · React/TS (Design System, `webapp/frontend/src/pages/kaguya/`) · Hermes (`hermes/skills/*`, memória `USER.md`/`MEMORY.md`) · APScheduler (`scheduler/`). Fuso: `America/Sao_Paulo` (AGENTS.md § 1).

### Modelo de dados
```sql
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS effort SMALLINT CHECK (effort BETWEEN 1 AND 3);  -- 1 rápida, 2 média, 3 alta energia, NULL = não avaliado
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS executor TEXT NOT NULL DEFAULT 'me' CHECK (executor IN ('me','ai','ai_me'));
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS deadline_time TIME;                               -- só informativa; não dispara alarme
CREATE TABLE IF NOT EXISTS kaguya_digest_itens (
  id BIGSERIAL PRIMARY KEY, digest_id BIGINT REFERENCES kaguya_digests(id) ON DELETE CASCADE,
  task_id INT REFERENCES tasks(id) ON DELETE SET NULL, kind TEXT NOT NULL,   -- encaixar | reagendar | ajustar | dividir
  reason TEXT, suggested_for DATE NOT NULL, response TEXT,                    -- aceitou | ajustou | ignorou | NULL
  outcome TEXT, outcome_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
```
Contextos @ (`casa`, `escritório`, `celular`) criados por `tools_contexts.py` (hoje a tabela está vazia). Documentar em `docs/referencia/POSTGRES.md`.

### Mapa de arquivos por fase

| Fase | O que muda | Arquivos principais |
|---|---|---|
| **0a. Campos** | colunas, `create/update/bulk_update` aceitam `effort`/`executor`, smart-lists por esforço (+ "Média"), tools no Hermes, 3 contextos @ | `agents/kaguya/schema_tasks_pg.sql`, `tools_tasks.py`, `tools_bulk.py`, `tools_filters.py`, `tools_contexts.py`, `webapp/backend/routers/tasks.py`, `docs/referencia/POSTGRES.md` |
| **0b. Preenchimento** | o Hermes classifica as 243 abertas em lotes de 30, com aprovação e `undo_bulk_update`; mede o acerto | skill `kaguya-tarefas`, `scripts/` (script de lote, rodar no `makima-web`) |
| **0c. Modal** | layout decidido, Data inicial/fim, bloco GTD com "Delegar", sem Duração em tarefa; criar e editar iguais | `NewTaskModal.tsx`, `TaskDetailPanel.tsx`, `QuickAddBar.tsx`, `taskParser`, `KaguyaShell.test.tsx`, `src/design/conformance.json` (fluxo Design System + impeccable) |
| **1. Motor de agenda** | janelas de trabalho/livres, capacidade por esforço, ordenação e encaixe dos candidatos; só código, testável sem modelo | `agents/kaguya/capacity.py` (estender), novo `agenda_engine.py`, `digest.py` |
| **2. Memória de sugestões** | tabela `kaguya_digest_itens`, gravação em `salvar_digest_dia`, job noturno de desfecho (lê `task_activity`), resumo por tarefa | `digest_hermes.py`, `scheduler/jobs.py` + `registry.py` (job `digest_outcomes`, 03:50), `task_state.py` |
| **3. Digest do Hermes** | `preparar_digest_dia` entrega janelas, candidatos, histórico, `ontem`, `conselho_ontem`, `espaco`, `contexto_local`, `esforco`, `executor`; dia vazio manda agenda; skill `digest-dia` reescrita; comparação de 7 dias; só então `MOTOR_KAGUYA_DIGEST=hermes` | `digest_hermes.py`, `digest.py`, `scripts/send_kaguya_digest.py`, `hermes/skills/rotinas-makima/SKILL.md`, `hermes/scripts/memoria_leitura.py` |
| **4. Opcional** | energia 1–5 no digest, metas e valores em uma linha | skill + `digest_hermes.py` |
| **5. Conselho pelo Hermes** | `preparar_/salvar_conselho_do_dia`, skill, endpoint com reserva, gravação de memória (tarefa #985) | `agents/kurisu/counsel.py`, novo `conselho_hermes.py`, `webapp/backend/routers/journal.py`, `hermes/skills/violet-diario` |

### Ordem e dependências
`0a → 0b → 1 → 2 → 3` (a 0c, o modal, pode andar em paralelo à 0b e à 1; a 3 só precisa dos campos preenchidos). A **4** e a **5** são independentes. Ao fechar a 0b, as listas "Rápidas" e "Alta energia" deixam de ficar vazias e o digest atual já melhora.

### Testes e verificação
- **Pytest** em `tests/agents/test_kaguya_*`: campos novos, smart-lists por esforço, motor de agenda (dia útil, fim de semana, exceção, almoço), memória de sugestões e desfecho, dia vazio, texto sem cobrança. Os 256 testes que dependem de banco rodam num Postgres de teste antes do deploy.
- **Frontend:** `npm test` (Vitest, `node:22`), `npm run audit:design`, `impeccable detect --json`, claro/escuro e mobile `< 640px`.
- **Digest:** uma semana em `shadow` (07:00 antigo × 07:15 novo) antes do corte; medir SC-001 a SC-005.

### Entrega, reversão e riscos
- **Deploy por etapas**; cada migração é idempotente e aditiva (nada apaga dado). Reversão do digest: voltar `MOTOR_KAGUYA_DIGEST` para `shadow`/`python` (o script antigo ainda existe até a Fase 3 fechar). O vigia das 08:45 (reserva se o Hermes falhar) ainda **não existe** e entra na Fase 3.
- Preenchimento em lote e reagendamentos: só com aprovação e `undo_bulk_update`.
- **Checklist de entrega** (AGENTS.md): `ROADMAP.md`, `docs/referencia/POSTGRES.md`, `agents/kaguya/AGENTS.md`, `webapp/docs/{API,FRONTEND}.md`, `README.md`, `CHANGELOG.md`, skills do Hermes (copiar para `/opt/data/skills/`) e, se mudar o `SOUL.md`, commit + deploy.
- **Riscos:** o chute de esforço limita o encaixe (Fase 0b mede); pouca resposta ao digest (desfecho vem do `task_activity`); texto longo do modelo (corte e teste).

### Decisões que ainda dependem do usuário
`deadline_time` existir ou não · `reference` em `gtd_status` · ligar o chute do Hermes no chat · a frase pessoal sobre metas e experimentos.

## 1. Objetivo

O digest das 07:00 deixa de ser um aviso e passa a **organizar o dia**: lê o que está atrasado, o que é de hoje e o que vem
pela frente, encaixa tudo no tempo livre real e **propõe mudanças nas tarefas** (encaixar, reagendar, estimar, dividir). Ele
lembra o que sugeriu, o que foi aceito e o que deu certo — com o **contexto** (o motivo), não só feito/não feito.

## 2. Requisitos de design (TDAH + depressão)

- No máximo **3 prioridades** por dia; o restante fica recolhido.
- Plano por **energia** (urgente, prazo, administrativo, criativo), não por horário rígido; blocos de **15 min**; começar leve.
- **Passos mínimos** (ativação comportamental) e modo **"dia de baixa energia"** (mínimo viável, 1 ou 2 itens).
- **Sem cobrança**: nada de streak, culpa, ironia ou "você adiou N vezes" — perguntar o que trava e oferecer dividir a tarefa.
- Mudanças em massa (reagendar vencidas) **só com aprovação** e com desfazer (`undo_bulk_update`).
- Dia sem tarefa **ainda manda** agenda e aniversários (hoje o Hermes fica em `[SILENT]`).
- **Foco/Pomodoro fora de cena (decisão do usuário, 17/dez/2026):** para todos os efeitos o digest e os agentes agem como se a feature não existisse — não cobrar, não sugerir, não mencionar foco. Nada é apagado do código nem do banco.
- Fontes no RAG da Kurisu: `wiki/concepts/tdah.md`, "7 truques estranhos de TDAH para melhorar sua vida", "Tudo sobre TDAH",
  aulas do Reservatório de Dopamina sobre depressão e ativação comportamental.

## 3. Estado atual (medido no VPS em 17/dez/2026)

| Dado | Situação |
|---|---|
| Horário de trabalho / almoço / acordar / dormir | Já na Kaguya (`get_schedule_prefs`): seg–sex 10:00–19:00, almoço 12:00–14:00, 07:00/23:00 |
| Exceções de agenda | Existem, lista vazia |
| Estimativa de duração | **1 de 245** tarefas abertas (35 de 596 tarefas no total) → "capacidade" sempre 0. Decisão: para tarefas, **dificuldade/esforço substitui a duração** (§ 5A) |
| Prazos | 9 de 245 com data; 44% das tarefas com prazo saem no prazo; 11% do plano do dia é feito |
| Histórico | `task_activity`: 217 conclusões, 36 reagendamentos, 7 entradas no Meu Dia em 60 dias |
| Metas | 0 |
| Valores (Violet) | 1 avaliação, 0 check-ins, 0 compromissos |
| Emoções (Violet) | 10 registros no total, 3 em 30 dias |
| `kaguya_digests` | 123 digests, **todos `pending`** (nenhum resolvido) |
| Motor | `MOTOR_KAGUYA_DIGEST=shadow` (beta às 07:15); cala em dia sem tarefa (11 e 16/12) |

## 4. O que a Kaguya já tem, avaliado para TDAH

| Feature | Uso (60 dias) | Veredito |
|---|---|---|
| Captura de tarefas | 416 criadas | **Funciona** — proteger |
| Conclusão | 217 | **Funciona** |
| Estados que não cobram (`task_state.py`) | ativo | **Funciona** — é a regra "sem culpa" |
| Evento nunca atrasa | ativo | **Funciona** |
| Lembretes push do app | ativo (uso não medido) | **Funciona** — âncora externa |
| Recorrência / dependências / subtarefas | 8 / 3 / — | Ajuda; subusado |
| Tiny Experiments | 1 ativo, 5 registros | **Alinhado** — escala pequena, sem culpa |
| Foco / Pomodoro | **2 sessões, última em jul/2026** | **Fora de cena por decisão do usuário** (não cobrar nem mencionar); timer fixo + árvore/streak/conquistas já não serviam |
| Hábitos | 5 cadastrados, 1 check-in | **Atrapalha**: "força" e frequência-alvo viram régua de fracasso |
| Metas | 0 | Não evoluir agora |
| Meu Dia | 7 entradas | Deveria ser central; atrito de montar de manhã → o digest passa a montá-lo |
| Revisão semanal guiada | não medido | Só vale curta |
| Vencidas acumuladas, prazos-promessa, muita estrutura (15 listas, 52 colunas, 25 tags) | — | **Atrapalha**: custo de decisão e paralisia |

Limites: uso baixo é inferência (pode ser atrito, esquecimento ou mudança de rotina), não prova de inutilidade.

## 5-Método. Experimentos antes de metas (decisão de 17/dez/2026)

Base no caderno da Kurisu (Tiny Experiments, de Anne-Laure Le Cunff, via Ruri Ohama): meta é um sistema binário que ativa o medo de fracassar; 99% das
"metas" são processos contínuos, não linhas de chegada; muitas prioridades ao mesmo tempo viram nenhuma. O experimento ("Eu vou X por N dias", PACT:
proposital, acionável, contínuo, rastreável) só é avaliado no fim e todo resultado vira dado. No uso real: **0 metas** e **1 experimento ativo**.
Regra para o digest e para o Hermes: oferecer experimento primeiro, meta só como direção leve; check-in sem julgamento nem sequência; revisão só no fim.
Em conversa sobre desenvolvimento pessoal (criar experimento/meta, hábito, energia, TDAH, depressão) o Hermes **pergunta se pode buscar no RAG da Kurisu** (`buscar_na_base`, não `buscar_notas`) antes de propor; em cron não busca.
Onde isso vive: memória do Hermes (por quê, curto) · skill `kaguya-tarefas` (como usar) · este plano (o que estamos construindo).
**Pendente:** o significado pessoal de metas e experimentos, em uma frase do usuário, ainda não foi registrado — é o que mais muda o tom do Hermes.

## 5A. Dificuldade/esforço no lugar da duração (decisão de 17/dez/2026)

Para TDAH e depressão, o que decide se uma tarefa sai é o **peso** (esforço, dificuldade, carga emocional), não os minutos:
"ir ao hospital" pode levar 10 min e ser a mais difícil do dia. Por isso, em tarefas do tipo `task`:

- **Escala simples de 3 níveis, que é a do GTD que já existe (decisão de 17/dez/2026):** **Rápida** (leve, hoje "Rápidas (5 min)") · **Média** (nível novo, no meio) · **Alta energia** (pesada, hoje "Alta energia"). Marcada em um toque; o digest pode **chutar** e o usuário corrige.
- Serve para (a) combinar a tarefa com a energia do dia, (b) decidir quando oferecer um **primeiro passo de 5 min** e
  (c) limitar o plano (ex.: no máximo 1 pesada por dia; em dia de baixa energia, nenhuma).
- **Eventos (`type='event'`) mantêm duração** (início/fim); data e data fim das tarefas continuam como hoje.

**O que o GTD da Kaguya já tem (verificado no código e no banco):** o status GTD (`gtd_status`: próximas ações, aguardando,
algum dia), **prioridade 0–3** e dois critérios de "engajar" como smart-lists fixas — "Rápidas (5 min)" (tag `#5min`) e
"Alta energia" (tag `#alta-energia`), em `tools_filters.py`. Não há campo próprio de esforço: depende de tags livres, que
não aparecem entre as mais usadas. Decisão proposta: **coluna nova `tasks.effort` (smallint 1–3, nula = não avaliado)**,
em vez de reaproveitar tags (tag livre é fácil de esquecer e impossível de validar). As smart-lists "Rápidas" (`effort=1`) e "Alta
energia" (`effort=3`) passam a usar `effort` (compatível com as tags antigas) e ganha uma terceira, "Média" (`effort=2`). `duration_min` **continua existindo** (eventos,
blocos de tempo, `set_time_block`), mas deixa de ser o insumo do plano das tarefas; a "capacidade" do digest passa a ser
calculada por esforço (pontos por nível) e não por minutos.

**Datas com hora (pedido de 17/dez/2026):** em tarefa, só dois campos de data, cada um com calendário **e opção de hora**: **Data inicial** (quando fazer → `due_date` + `due_time`, que já existem) e **Data fim** (prazo → `deadline` + nova coluna `deadline_time`). Some o seletor de duração e o botão "Marcar horário" separado. **Não** mapear Data inicial para `start_date` (é "adiar até" e esconde a tarefa das visões). **Decidido (17/dez/2026):** a hora da Data fim **não dispara alarme nem muda "atrasada"** — a regra (`COALESCE(deadline, due_date)`) e os lembretes continuam por data; `deadline_time` é só informação. (Se a intenção era nem ter hora na Data fim, basta não criar a coluna; confirmar na implementação.)

**Layout do modal (criar e editar iguais, definido pelo usuário em 17/dez/2026):** título → lista → coluna do Kanban → tipo (tarefa/evento) → prioridade → Data inicial → Data fim → **bloco GTD embaixo, sempre à mostra** — tudo que é GTD junto: **esforço** (Rápida · Média · Alta energia), **classificação GTD** (próxima ação / aguardando / algum dia; "aguardando" pede de quem) e **local (@)**. **Não há um "Mais opções" único:** o resto vira **seções recolhidas separadas**, cada uma com seu próprio toggle — **Repetir** (recorrência: repete ou não, e quando termina), **Adiar até** (`start_date`; some da lista até o dia), **Etiquetas**, **Pessoas**, **Avisar** (só aparece com hora), **Notas** e **Subtarefas**. Seção com conteúdo já preenchido abre sozinha ao editar.

**Mudança no modal de criar/editar tarefa** (`NewTaskModal.tsx`, `TaskDetailPanel.tsx`, `QuickAddBar.tsx`): tarefa troca o
seletor de duração por **Dificuldade/esforço** (3 opções de um toque); evento mantém a duração. Atenção: hoje a duração do
modal está ligada a início/fim (`changeDuration`/`endFromDuration`); para tarefa com horário marcado, o fim passa a vir só
de "data fim" explícita. Detalhado em tarefa própria na Kaguya (lista Makima Project).

## 5B. Campos do GTD (diagrama de processamento, decisão de 17/dez/2026)

O usuário mandou o diagrama "Fluxo de trabalho — processamento" (tralha → caixa de entrada → "o que é isto?" → "é passível de ação?"). Pedido: criar campos **de verdade** (não tags)
para o esforço e para os outros passos do método. Mapa do diagrama para o que a Kaguya tem hoje (medido no VPS) e o que falta:

| Passo do diagrama | Hoje | Decisão |
|---|---|---|
| Caixa de entrada / "o que é isto?" | Inbox + `process_inbox_item` (spec 034); **0 tarefas sem lista** | já existe |
| Não é passível de ação → **Lixo** | lixeira | já existe |
| → **Algum dia/talvez** | `gtd_status = 'someday'` (0 usadas) | já existe |
| → **Referência** | **não existe** (vira nota na Kurisu, ou tarefa esquecida) | novo valor `gtd_status = 'reference'`: sai das listas de ação e do digest; ou mandar para o Caderno (decidir na implementação; preferência: mandar para o Caderno da Kurisu e apagar a tarefa) |
| É ação → **projeto de vários passos** / planos de projeto | lista (projeto) com colunas e subtarefas | já existe; falta marcar "qual é a próxima ação" do projeto (derivável: a primeira aberta sem dependência) |
| "Qual é a próxima ação?" → **Próximas ações** | `gtd_status = 'next_action'` (**0 usadas**: 243 tarefas abertas com status vazio) | já existe; o Hermes classifica em lote (como esforço) |
| **Menos de 2 minutos? → Faça** | não existe | não precisa de campo: é `effort = Rápida` + tempo estimado ≤ 2 min; o digest só sugere "faça agora" |
| **Delegue → Esperar** | `gtd_status = 'waiting'` (o código já o chama de "delegada (aguardando terceiros)") + `waiting_person_id` + `waiting_note` + `waiting_since` (4 usadas); o modal e a skill só falam em "aguardando" | **sem valor novo:** o modal ganha a opção **"Delegar"** (pedido do usuário, 17/dez). Ela grava `waiting` e **exige "para quem?"** (pessoa da Komi → `waiting_person_id`) + `waiting_since`. "Aguardando" continua para esperar um fato ou resposta (`waiting_note`, sem pessoa). O digest distingue pela pessoa: "delegada ao João desde dia 10". Os dois não cobram (`NON_CHARGEABLE_GTD`) |
| **Adie → Calendário** | `due_date`/`due_time` (Data inicial) | já existe |
| **Esforço / energia** | só as listas "Rápidas" e "Alta energia", por tag (0 tarefas marcadas) | **campo novo `effort`** (§ 5A) |
| **Local (@)** | `context_id` (**nenhum contexto cadastrado**) | já existe; criar casa/escritório/celular (§ 6D) |
| **Quem faz** (eu / IA / IA e eu) | não existe | **campo novo `executor`** (`me` padrão, `ai`, `ai_me`): tarefas `ai` ficam fora das 3 prioridades e da capacidade do dia e aparecem em uma linha "a IA pode adiantar" |

**Resumo:** o GTD da Kaguya já tem quase todos os campos; o problema é que **quase nenhuma tarefa os usa** (só 4 `waiting`, 0 `next_action`, 0 contextos @, 0 tags de esforço).
Campos novos de verdade: **`effort`** e **`executor`** (e, no máximo, o valor `reference` em `gtd_status`). O resto é **preencher** o que existe: o Hermes classifica as 243 abertas em lotes
(`gtd_status`, `effort`, `executor`, `@`) e o usuário só corrige. Mudanças em massa só com a aprovação dele e com desfazer (`undo_bulk_update`).
No modal, tudo isso fica junto no bloco GTD sempre visível (§ 5A): esforço, classificação GTD (**próxima ação · aguardando · delegar · algum dia**; "aguardando" pede "o quê", "delegar" pede "para quem"), local @ e quem faz.

**Delegar × quem faz:** são coisas diferentes. *Delegar* é passar a tarefa a **outra pessoa** (Komi) e esperar; *quem faz = IA* é a **IA** que executa e você aprova. Uma tarefa `ai` continua sua; uma delegada sai das suas listas de ação até o retorno. Código: só a interface e as tools (`process_inbox_item` com decisão "delegar", `update_task`, skill `kaguya-tarefas`); a vinculação com a Komi segue a regra de `link_people` (nunca vincular sem confirmação).

## 5. Princípio de custo

O **código calcula, o modelo só decide**. Antes do modelo, o Python entrega pronto: blocos livres do dia (trabalho − almoço −
agenda), 20–25 candidatos ordenados com duração, uma linha de histórico por candidato, metas ativas e a última leitura de
energia. Meta: **~5–7 mil tokens de entrada por dia** (o digest antigo usa ~4,5 mil). Sem busca de memória a meio caminho.

## 6. Memória do digest

Tabela nova `kaguya_digest_itens` (uma linha por tarefa sugerida por dia): data, tarefa, horário proposto, resposta
(aceitou/recusou/ajustou/ignorou), **motivo em texto livre** (opcional) e **desfecho** (feita/adiada/nada). Um job noturno
preenche o desfecho lendo `task_activity` — não depende de o usuário responder.

O código resume por tarefa ("sugerida 3×, feita 0; recusada 1×: 'sem tempo'"). Regras antes do modelo:
- Sugerida 3+ vezes sem sair → **não repetir a proposta**; perguntar o que trava e oferecer dividir / horário fixo / desistir.
- Motivos recorrentes ("sem energia") pesam no encaixe (tarefa pesada vai para a janela em que rende).

Memória de longo prazo do Hermes só recebe um padrão **depois de aprovado no chat**; os crons não gravam memória sozinhos.

## 6B. Conselho do dia escrito pelo Hermes, com memória (decisão de 17/dez/2026)

**Problema:** o botão "Conselho do dia" (Violet) gera o texto em código (`agents/kurisu/counsel.py`, 3 passos com Gemini + RAG + web) com um prompt fixo
(`violet_ai.TOM_VIOLET`) que era duro (confronto, exigência, 800–1.200 palavras) — o oposto do que serve a TDAH e depressão. **Feito em 17/dez/2026
(passo provisório, no código, sem deploy):** `TOM_VIOLET` reescrito (honesta e gentil, sem cobrança, sem exigência, passo mínimo de 5 min), conselho de
250–450 palavras, até 2 ações, o chat de resposta termina com pergunta ou passo mínimo. Testes dos conselhos passam (68).

**Desenho final:** o botão continua igual na tela, mas quem escreve é o **Hermes** (nada de prompt fixo no código; o tom vem de `USER.md`/`MEMORY.md` e de uma skill
editável sem deploy):
1. `preparar_conselho_do_dia(date)` (só leitura): dia, contexto (tarefas, emoções, última revisão) e trechos do RAG — mesmo desenho de `preparar_revisao_semanal`.
2. `salvar_conselho_do_dia(...)`: grava em `journal_counsel`/`journal_counsel_messages` no formato de hoje (a tela não muda).
3. O endpoint do botão (`POST /api/journal/counsel`) chama a API do Hermes (`HERMES_API_URL`, o mesmo caminho do chat) com uma instrução curta, aguarda e devolve o
   registro salvo; **se o Hermes estiver fora, cai no caminho antigo** (já suavizado). Tempo maior que os ~90 s de hoje: o botão mostra "gerando…".
4. **A conferir antes de codar:** se a sessão da API do Hermes lê `USER.md`/`MEMORY.md` (o chat lê; os crons não). Sem isso o tom de TDAH não chega ao conselho.
5. O chat de resposta ao conselho (`counsel_chat.py`) entra na mesma troca.

**O conselho pode salvar memórias (pedido do usuário):** o Hermes, no fluxo do botão (conversa iniciada por ele, não cron), pode gravar no `MEMORY.md`/`fact_store`
o que for **durável e útil** (padrões que se repetem, o que funciona para ele, preferências), nunca o texto cru de emoções nem do "não dito". Guardas:
- no máximo 1 a 2 memórias por conselho, curtas, e o conselho **diz o que guardou** ("Guardei: ...") para o usuário ver, corrigir ou apagar;
- nada de dado de saúde sensível copiado do diário; só conclusões ("tarefas de saúde travam quando são vagas");
- memória tem teto de caracteres: ao guardar, resumir/trocar a antiga em vez de acrescentar sem fim;
- os crons continuam sem gravar memória.

## 6C. O digest lê o diário de ontem para saber como o usuário está (pedido de 17/dez/2026)

**Já existe:** `agents/kaguya/digest.py::_recent_journal_notes` lê os últimos **3 dias** com conteúdo no diário (Violet) — texto das bullets cortado em 500 caracteres
+ emoções registradas com intensidade — e `preparar_digest_dia` entrega isso como `diario_recente`. O beta já usou (13/12: "a sexta foi de esgotamento"). Lacunas: a skill tratava como
opcional ("se importar") e não dizia o que fazer com o sinal.

**Regra (já na skill `rotinas-makima`, job `digest-dia`):**
- Ler `diario_recente` **antes** de escolher as tarefas. Estado de energia: **baixa** (cansado/mal) → dia de baixa energia (só rápidas, no máximo 2 itens, nada de reagendar em massa);
  **boa** → pode entrar 1 tarefa de alta energia; **desconhecida** (sem diário ontem) → plano neutro, sem perguntar e sem inventar.
- Só como **sinal**: nunca citar o texto do diário nem dizer "li que você estava mal"; se ajudar, uma frase delicada ("ontem pareceu pesado, deixei hoje leve").
- "Não dito" e cartas ficam fora (a leitura é só das bullets do dia e das emoções).

**Código (fase 3):** para ontem, subir o corte de 500 para ~800 caracteres e entregar um campo `ontem` explícito (data, emoções com intensidade, se há texto) além de `diario_recente`; manter a
leitura pura (`get_page`/`list_emotion_logs`, sem criar página). O estado (baixa/boa/desconhecida) é julgado pelo Hermes, com a evidência no contexto.

## 6D. Trabalho × tempo livre, local (@) e o que o usuário escreveu (pedido de 17/dez/2026)

O digest planeja **os dois tipos de tempo**: o trabalho e as janelas livres. Regras:
- **Dia útil:** tarefas de trabalho só dentro do expediente (hoje 10:00–19:00, almoço 12:00–14:00 não livre) e tarefas pessoais só nas janelas livres (07:00–10:00 e 19:00–23:00;
  almoço só se `lunch_is_free`). **Fim de semana, folga ou exceção de agenda (`set_schedule_override`):** só pessoais. Modo férias (spec 065) continua escondendo o trabalho.
- **Local (@ — GTD):** respeitar `casa`, `escritório`, `celular` quando a tarefa tiver. **Hoje não há nenhum contexto @ cadastrado** (`task_contexts` vazio; 247 tarefas abertas sem @): a Fase 0 cria os 3 e o Hermes
  chuta o @ de cada tarefa em lote (como o esforço), o usuário corrige.
- **Espaço:** já existe (lista é `work` ou `personal`: 4 listas de trabalho com 28 tarefas abertas e 11 pessoais com 219).
- **O que ele escreveu pesa mais que a emoção registrada** (a emoção é só um dado a mais), e o **conselho de ontem** (ações propostas e se viraram tarefa) entra como pano de fundo, nunca como cobrança.
- O limite de **3 prioridades vale para o dia todo**, não por janela; no tempo livre, rápidas e leves.

**Código (fase 3):** hoje `_slim_tasks` só entrega `project_name` e `duration_min`; passa a entregar também `espaco`, `contexto_local` e `esforco`; o contexto ganha `janelas` (trabalho e livres, já
descontando agenda e almoço, calculadas de `get_schedule_prefs` + exceções) e `conselho_ontem`. A skill `rotinas-makima` já descreve a regra e usa os campos quando vierem.

## 7. Saída do digest

Plano do dia com até 3 prioridades e três tipos de ação, aplicáveis por número ("só a 1 e 3"): **encaixar**, **reagendar**,
**ajustar** (estimar/dividir). Usa as tools existentes (`bulk_update_tasks`, `add_to_my_day_by_name`, `set_estimate_by_name`).
Mostra em uma linha o que ficou de fora e por quê. Nesta versão **só propõe**; aplicar sozinho fica para depois.

## 8. Fases

0. **Dados (1 vez):** campos `effort` e `executor` (GTD, hoje o esforço só existe como tag) + modal (§ 5A); o Hermes chuta leve/média/pesada para as 245 tarefas abertas em lotes de 30 e o usuário só corrige. Corrigir `USER.md`
   (feito em 17/dez) e registrar o horário de trabalho como fato (#768). Criar os contextos @ (casa, escritório, celular; hoje não há nenhum) e deixar o Hermes chutar o @ de cada tarefa (§ 6D).
1. **Motor de agenda, só código:** blocos livres e ordenação/encaixe dos candidatos; testável com dados reais, sem modelo.
2. **Memória de sugestões:** `kaguya_digest_itens`, gravação em `salvar_digest_dia`, job noturno de desfecho, resumo por tarefa.
3. **Novo digest do Hermes:** `preparar_digest_dia` entrega blocos/candidatos/histórico, `espaco`, `contexto_local`, `esforco`, `janelas`, `ontem` e `conselho_ontem` (§ 6C e 6D); skill `digest-dia` reescrita; dia sem
   tarefa manda agenda; comparação lado a lado por uma semana e só então `MOTOR_KAGUYA_DIGEST=hermes`.
4. **Opcional — energia, metas e valores:** pergunta de energia 1–5 no próprio digest (resposta por número); metas e valores
   entram como uma linha quando existirem. Cadastrar metas/valores é decisão do usuário.
5. **Conselho do dia pelo Hermes, com memória** (§ 6B): tools `preparar_/salvar_conselho_do_dia`, skill do conselho, endpoint do botão chamando o Hermes com reserva no caminho antigo, e gravação de memória com as guardas acima. Tarefa própria na Kaguya.

## 9. Fora de escopo (primeira versão)

Telas novas além do modal de tarefa; RAG por padrão no digest; evoluir hábitos/metas (foco está fora de cena); aplicar mudanças sem aprovação; revisão da spec 084 — nutrição (tarefa à parte, pendente no ROADMAP). O prompt do conselho da Violet já foi suavizado no código; a geração pelo Hermes é a fase 5 (tarefa #985).

## 10. Riscos

- A qualidade do chute de esforço limita a qualidade do encaixe → Fase 0 obrigatória, com correção em um toque.
- Resposta do usuário ao digest quase inexistente (123 `pending`) → desfecho vem do `task_activity`.
- Sem o script antigo não há reserva se o Hermes falhar; o vigia das 08:45 (digest antigo como reserva) ainda não existe.
- Lembrar que a Kaguya `digest-dia` e `weekly_review_reminder` (absorvido por `auditoria-domingo`) seguem como estão até a Fase 3.
