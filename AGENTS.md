# AGENTS.md — makima_personal_agent

## O que é este repo

**Makima** é o conjunto de agentes especialistas multi-domínio. Em produção, quem atende Telegram/WhatsApp/Discord é o **Hermes Agent** (`hermes/`), falando com os domínios via MCP HTTP (`mcp_servers/makima/` → `agents/<domínio>/toolset.py`). O `coordinator/` (Google ADK) é o caminho legado para dev local (desligado no VPS). Jobs recorrentes rodam em `scheduler/` e a interface web vive em `webapp/`.

- Roadmap, status de fases e pendências (fonte única da verdade): **Kaguya** (`Makima Project`, id `11`, via MCP `kaguya`; infra em `VPS & Projetos`, id `50`). `ROADMAP.md` está **congelado** como histórico (não editar).
- Mapa de documentação: **`docs/README.md`** · Mapa de telas/invariantes (usuário): **`webapp/docs/FEATURE_MAP.md`**.
- Schema do banco (coluna a coluna): **`docs/referencia/POSTGRES.md`**.
- Durante o desenvolvimento, o gate padrão é **`./scripts/makima-check affected`**. Ele roda guardrails, confere os tipos (`tsc -b`) quando há TypeScript alterado e seleciona os testes pelo diff local. Use `affected --since origin/master` para incluir os commits da branch. Mudança no banco de um agente roda os testes dele; arquivo compartilhado roda os testes que citam o nome dele; dependências, configuração e fixtures rodam a suíte inteira. O CI de testes (`tests.yml`) está **desligado** por decisão do usuário (2026-12-25): nenhuma conferência completa roda sozinha. Não o religue sem pedido (`gh workflow enable tests.yml`). Os gates `guardrails`, `backend`, `frontend`, `preview` e `all` seguem disponíveis para verificações específicas.

---

## Convenções globais

### 1. Fuso horário — tudo em UTC-3 (`America/Sao_Paulo`)
- **Frontend (TS/React):** nunca usar `new Date().toISOString().slice(0, 10)` para "hoje" (após 21h local vira o dia seguinte). Usar `todayLocalISO()` de `webapp/frontend/src/pages/violet/dateUtils.ts` ou partes locais (`getFullYear/getMonth/getDate`).
- **Backend (Python/Postgres):** armazenar como `TIMESTAMPTZ`, mas derivar datas locais com `AT TIME ZONE 'America/Sao_Paulo'`. Nunca usar `CURRENT_DATE`, `date.today()` ou `NOW()::date` em UI/relatórios — usar `(NOW() AT TIME ZONE 'America/Sao_Paulo')::date` e `EXTRACT(HOUR FROM col AT TIME ZONE 'America/Sao_Paulo')`.

### 2. Documentação compartilhada (`AGENTS.md` + symlinks)
- **Sempre editar `AGENTS.md`:** `CLAUDE.md` e `GEMINI.md` em cada pasta (e `.agents/rules/claude.md`) são **symlinks relativos** para `AGENTS.md`. Nunca duplicar nem substituir symlink por cópia. Ao criar doc em pasta nova, criar `AGENTS.md` + symlinks `CLAUDE.md` e `GEMINI.md`.
- **Skills compartilhadas:** origem em `.claude/skills/<nome>/` com symlink em `.agents/skills/<nome>`.
- **Fonte única da verdade:** cada informação vive em um só lugar (**Kaguya `Makima Project` id 11** para roadmap/fases/pendências, `docs/referencia/POSTGRES.md`, `agents/<nome>/AGENTS.md`, `webapp/docs/{API,FRONTEND,FEATURE_MAP,DESIGN_SYSTEM}.md`).
- **Não tocar:** `specs/` (artefatos imutáveis do Spec Kit), `docs/arquivo/` (histórico congelado; só banner se mover algo novo) e `ROADMAP.md` (congelado em 2026-12-20 — roadmap agora vive na Kaguya).

### 3. Acessibilidade cognitiva — o usuário tem TDAH e depressão
Requisito de design para **todo** agente, aviso, digest, conselho e tela (decisão do usuário em 2026-12-17):
- **Poucas escolhas:** no máximo 3 prioridades por dia; o resto fica recolhido por padrão.
- **Energia, não relógio:** planejar por tipo de energia (urgente, prazo, administrativo, criativo), em blocos de 15 min, começando por algo leve (sem "comer o sapo"). Horário de trabalho e almoço da Kaguya são só fronteiras.
- **Passos mínimos:** ativação comportamental — propor o primeiro passo pequeno, e ter um modo "dia de baixa energia" (mínimo viável).
- **Sem cobrança:** nada de sequências (streaks), culpa, ironia ou comparação com o ideal; nunca "você adiou N vezes" — perguntar o que trava e oferecer dividir a tarefa. Mudanças em massa (ex.: reagendar vencidas) só com aprovação.
- **Fluxos curtos:** registrar em até 2 passos; depois de dias sem registro, retomar com uma frase curta e acolhedora.
- **Experimentos antes de metas:** meta binária paralisa; preferir "Eu vou X por N dias" (Tiny Experiments), check-in sem julgamento e revisão só no fim. Metas só como direção leve (hoje: 0 metas, 1 experimento).
- **Dado sensível:** informação de saúde fica só dentro da Makima (nunca em serviços externos).
- Fontes no RAG da Kurisu: `wiki/concepts/tdah.md`, "7 truques estranhos de TDAH" e aulas do Reservatório de Dopamina sobre depressão. Revisar com isso: digest da Kaguya (spec 088 planejada), conselho da Violet e spec 084 (nutrição).

### 4. Tudo que é feito pode ser desfeito
Regra do usuário (reforçada em 2026-12-21) para **toda** tela, tool, bot e automação:
- Toda ação que grava, move, arquiva, suspende, marca ou apaga oferece **Desfazer** (no toast, com atalho quando a tela tiver, ou tool de desfazer no MCP).
- Se desfazer for impossível de verdade, pedir confirmação **antes** e dizer que não tem volta.
- Erro, conflito (409) ou recarga de tela não podem tirar o Desfazer da ação anterior.
- Revisores: ação sem Desfazer é `AJUSTES`, não melhoria menor.

### 5. Testes: poucos e que valem
Regra do usuário (2026-12-25). **Vale acima de skills e fluxos que mandem testar tudo** (TDD, Spec Kit, GSD etc.):
- **Só teste o que dói se quebrar:** regra de negócio, dinheiro, gravação/perda de dados, Desfazer, segurança e bug que já aconteceu.
- **Não teste:** texto, rótulo, cor, layout, getter, repasse de chamada, "a função foi chamada" nem o que o tipo do TypeScript já garante.
- **Um teste por regra**, com o caso normal e a borda que muda o resultado. Nada de multiplicar combinações com `parametrize`.
- **Antes de criar arquivo novo**, veja se um teste existente já cobre: ampliar é melhor que duplicar.
- **Tasks de spec:** não gerar uma task de teste para cada task de código.
- **Teto:** 40 testes novos por entrega e 20 casos por teste (o `makima-check guardrails` barra). Passar disso só com aprovação do Gustavo.

### 6. Inglês: o Gustavo está praticando
Pedido do usuário (2027-01-02). Ele lê bem e quer aprender a **falar e escrever** em inglês:
- Quando ele escrever em inglês, responda em inglês simples e claro. Em português, responda em português.
- Corrija os erros dele no fim da resposta, sem interromper o trabalho: no máximo 3, os que mais ajudam, no formato "você disse → mais natural", com o motivo em uma linha quando não for óbvio.
- Ele costuma ditar por voz: palavra trocada pelo ditado (ex.: "Chorizo" por "Kurisu") não é erro de inglês, não corrija.
- Tom leve, sem nota nem cobrança. Mensagem sem erro não precisa de comentário.
- Vale só para a conversa: código, telas, documentação e commits seguem em português.

---

## Mapa do repositório

| Pasta | Papel | Documentação local |
|---|---|---|
| `agents/nami/` | Finanças (PostgreSQL) | `agents/nami/AGENTS.md` |
| `agents/kaguya/` | Tarefas, agenda, hábitos, foco, metas, experimentos, Calendar Hub | `agents/kaguya/AGENTS.md` |
| `agents/kurisu/` | Knowledge base (RAG local no Postgres), Tutor, IA da Violet, Caderno (`notes/`) e Flashcards FSRS (`cards/`, spec 089) | `agents/kurisu/AGENTS.md` · `agents/kurisu/notes/AGENTS.md` · `agents/kurisu/cards/AGENTS.md` |
| `agents/frieren/` | Livros (Google Books + sync mangás MAL) | `agents/frieren/AGENTS.md` |
| `agents/akane/` | Filmes (TMDB, Letterboxd, sessões de cinema) | `agents/akane/AGENTS.md` |
| `agents/marin/` | Animes (Jikan/AniList + MAL OAuth) | `agents/marin/AGENTS.md` |
| `agents/mai/` | Séries de TV (TMDB API v3) | `agents/mai/AGENTS.md` |
| `agents/komi/` | Pessoas, contatos, aniversários e Memória cross-agent | `agents/komi/AGENTS.md` |
| `agents/journal/` | Diário (**Violet**): bullets, cartas, não ditos, emoções, valores | `agents/journal/AGENTS.md` |
| `agents/maomao/` | Nutrição e cuidado alimentar (Crohn): dia, blocos, sintomas, freezer, receitas, padrões e relatório | `agents/maomao/AGENTS.md` |
| `agents/yato/` | Viagens: roteiro, mobilidade urbana, orçamento (integrado à Nami) | `agents/yato/AGENTS.md` |
| `agents/lucy/` | Email (Gmail IMAP, somente leitura) + digest e newsletters | `agents/lucy/AGENTS.md` |
| `agents/avisos/` | Domínio MCP `avisos` (`enviar_aviso`) para a Central de Avisos | `agents/avisos/AGENTS.md` |
| `mcp_servers/makima/` | Host MCP HTTP multi-domínio (`/mcp/<domínio>` + `/mcp/calendar`) | `mcp_servers/makima/AGENTS.md` |
| `hermes/` | Hermes Agent em produção (`SOUL.md`, `config.yaml`, `skills/`) | `hermes/AGENTS.md` |
| `scheduler/` | Jobs recorrentes (APScheduler, `makima-scheduler`) | `scheduler/AGENTS.md` |
| `notifications/` | Central de Avisos (store, prefs, sanitização, newsletters) | `notifications/AGENTS.md` |
| `webapp/` | Backend FastAPI + Frontend React/TS | `webapp/AGENTS.md` · `webapp/frontend/src/pages/AGENTS.md` |
| `desktop/` | Makima Desktop: programa para Windows (Tauri 2) que abre o site publicado (spec 093) | `desktop/AGENTS.md` |
| `services/makima_embed/` | Serviço interno de embeddings (FastEmbed/ONNX) do RAG local | `services/makima_embed/AGENTS.md` |
| `coordinator/` | Bot Telegram ADK legado (uso local/dev) | `coordinator/AGENTS.md` |
| `claude_ai/` | Skills empacotadas para `claude.ai` via `/mcp/makima` | `claude_ai/AGENTS.md` |

---

## Integrações cross-agent

- **Komi (`agents/komi/integration.py`):** nenhum agente escreve direto em `person_links`. Para integrar:
  1. Na mesma transação do item, chamar `link_people(cur, entity_type, item_id, person_ids)` (criação) ou `sync_people(...)` (edição) via import lazy.
  2. Criar `agents/<agente>/komi_provider.py` com `LINK_TYPES` (descoberta automática).
  3. Antes de vincular, resolver com `resolve_person`/`find_people`: 0 matches → oferecer cadastro; 1 → usar e confirmar; 2+ → desambiguar (nunca vincular sem confirmação).
- **Kaguya + Nami:** `complete_payment_task` conclui a tarefa e lança a despesa na mesma transação PostgreSQL; `create_expense_reminder` cria apenas o lembrete.

---

## Frontend: Design System + fluxo Impeccable (obrigatório)

Toda alteração de UI segue o fluxo `impeccable` sobre o Design System (`webapp/frontend/src/design/`, skill `makima-design-system`, guia `webapp/docs/DESIGN_SYSTEM.md`):

1. Rodar `.agents/skills/impeccable/scripts/impeccable context --target <arquivo|rota>` uma vez por sessão.
2. Usar o comando adequado (`shape`/`craft` para novo; `polish`/`layout`/`adapt`/`harden`… para ajuste; `critique`/`audit` para revisão).
3. **Em conflito, o Design System vence** — só as Regras duras da `makima-design-system` são fixas.
4. **Nunca editar `DESIGN.md` ou `.impeccable/design.json` à mão** — alterar `tokens.json`/`DESIGN.body.md` e rodar `npm run tokens`.
5. Durante a implementação, rodar `./scripts/makima-check affected` com Node 22. Antes de entregar, rodar `impeccable detect --json <arquivos>` e `npm run audit:design`, verificar em claro/escuro, no celular (`< 640px`) e no monitor 2.5K (item 6) e atualizar `src/design/conformance.json`. O Vitest completo não roda sozinho (CI desligado).
6. **Toda tela é testada também em 2.560 × 1.440, o monitor do Gustavo** (regra do usuário, 2026-12-29): conferir se ela usa a largura **e** a altura da janela, sem faixa vazia sobrando, e se o texto continua legível.

---

## Versionamento e release

Monorepo em **SemVer `0.x`**. O número do meio (`0.N.0`) só sobe quando uma **spec fica completa**; parte de spec, melhoria e correção sobem só o último (`0.x.N`). `docs`/`chore` não geram versão.

Ao lançar release (sempre a partir da `master` limpa):
1. Definir versão via `git describe --tags --abbrev=0` + commits desde a última tag.
2. Mover `[Unreleased]` para `## [X.Y.Z] - AAAA-MM-DD` (UTC-3) no `CHANGELOG.md` e atualizar links no rodapé.
3. Atualizar versão em `webapp/frontend/package.json` e `package-lock.json` (e Android `versionName`/`versionCode` quando aplicável).
4. Commitar `chore(release): vX.Y.Z` e criar tag anotada `git tag -a vX.Y.Z -m "Makima X.Y.Z — resumo"`.
5. Com confirmação do usuário: `git push origin master && git push origin vX.Y.Z` e `scripts/publish_releases.sh --apply vX.Y.Z`.

---

## Operação e gotchas

- **Pin crítico:** manter `mcp==1.29.0` em `requirements.txt` (`mcp>=2.0` remove `FastMCP` e quebra o `McpToolset`/host MCP).
- **Modelo padrão:** em produção o **Hermes usa a OpenAI como LLM** (`gpt-6.1-terra`, pela assinatura do ChatGPT; orquestra as tools MCP dos domínios). O Gemini fica só em chamadas pontuais dentro das tools (ex.: Vision de fotos, importação estruturada de receitas) e no `coordinator/` legado (`gemini-4-hydrogen`, só dev local).
- **Scripts no VPS:** o hostname do Postgres (`personal-agent-makimadb-k3bxg9`) só resolve dentro da rede Docker Swarm. Sempre rodar scripts dentro do container `makima-web`:
  ```bash
  docker exec makima-web sh -c "cd /app && python -m scripts.<nome>"
  ```
- **Checklist ao entregar fase nova:** atualizar tarefas na **Kaguya (`Makima Project`, id 11)** respeitando as colunas do Kanban abaixo, `docs/referencia/POSTGRES.md` (se mudou schema), `agents/<nome>/AGENTS.md` (se mudou tools), `webapp/docs/{API,FRONTEND,FEATURE_MAP}.md` (se mudou rotas/telas) e `README.md` (se visível ao usuário). Não editar `ROADMAP.md`.
- **Kanban da lista `Makima Project` (`project_id=11`):** usar `column_id` em `create_task`/`update_task` para manter o fluxo fiel:
  - **Backlog (`13`)** — ideias, specs e pendências sem decisão de quando entram (padrão ao criar sem `column_id`).
  - **Do Next (`54`)** — *Próxima*: no máximo as poucas tarefas já escolhidas para atacar.
  - **Doing (`55`)** — *Em execução*: trabalho realmente aberto agora.
  - **Homolog (`56`)** — *Aguardando / validar*: bloqueadas por teste manual, decisão do Gustavo, publicação/deploy ou serviço externo (não marcar concluída nem deixar em `Doing`).
  - **Done (`57`)** — *Concluído*: histórico do que fechou (`complete_task` move para cá automaticamente).
- **Obsidian:** refletir alterações significativas no vault usando a skill `obsidian-vault`.


<!-- SPECKIT START -->
For additional context about technologies to be used, project structure,
shell commands, and other important information, read the current plan
at specs/113-metas-com-valores/plan.md
<!-- SPECKIT END -->
