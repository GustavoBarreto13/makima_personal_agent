# docs/ — mapa da documentação

> **Vai criar ou mover um doc?** O guia de manutenção da estrutura (onde cada coisa vive,
> checklist por fase, ciclo de vida dos docs) está no [`AGENTS.md`](../AGENTS.md) da raiz, seção
> **"Como manter a documentação"**.

A pasta é organizada por **tipo de documento**, para que fique claro o que é confiável hoje,
o que é intenção futura e o que é só registro do passado:

| Pasta | O que contém | Confiar? |
|---|---|---|
| [`referencia/`](referencia/) | Documentação **viva** — descreve o sistema como ele é hoje e é mantida junto com o código | ✅ Sim |
| [`planos/`](planos/) | Planos **futuros** aprovados mas ainda não executados | 📋 É intenção, não realidade |
| [`arquivo/`](arquivo/) | Documentos **históricos** — planos já executados, checklists concluídos e docs obsoletas, mantidos só como registro | 🗄️ Não seguir como guia |
| [`claude_design/`](claude_design/) | Design handoffs (HTML/CSS de referência) usados na construção dos shells do webapp | 🎨 Referência visual |

## Referência viva

- [`../CHANGELOG.md`](../CHANGELOG.md) — histórico de versões (SemVer 0.x, tags `vX.Y.Z` na `master`); convenção em [`AGENTS.md`](../AGENTS.md) § "Versionamento"
- [`../webapp/README.md`](../webapp/README.md) e [`../webapp/docs/`](../webapp/docs/) — documentação técnica do webapp (arquitetura, API REST, frontend, deploy, Design System)

- [`referencia/POSTGRES.md`](referencia/POSTGRES.md) — o banco inteiro: 129 tabelas ativas em todos os domínios/infra, coluna a coluna, padrões e pegadinhas
- [`referencia/NAMI_GUIA_DE_USO.md`](referencia/NAMI_GUIA_DE_USO.md) — Nami em linguagem leiga: começo, "Pra conferir", ligar o celular, e-mail e boletos, importar, metas, dívidas, regras, avisos e recomeçar
- [`referencia/ORCA.md`](referencia/ORCA.md) — equipe de agentes no Orca: o que é próprio da Makima (papéis e modelos ficam na skill global `equipe-orca`)
- [`referencia/MAESTRI.md`](referencia/MAESTRI.md) — como remontar a equipe de agentes do Maestri do zero (cópia da configuração em [`referencia/maestri/`](referencia/maestri/))
- [`referencia/BACKUP_POSTGRES.md`](referencia/BACKUP_POSTGRES.md) — como o backup diário funciona, como verificar e restaurar
- [`referencia/APP_ANDROID_BUILD.md`](referencia/APP_ANDROID_BUILD.md) — app Android: chave de assinatura (onde estão as cópias), como gerar/instalar o APK (PC ou GitHub Actions) e como recuperar tudo se perder o PC
- [`referencia/KURISU_OBSIDIAN_GIT.md`](referencia/KURISU_OBSIDIAN_GIT.md) — Caderno ↔ Obsidian: repositório, token, variáveis `NOTES_GIT_*`, plugin Obsidian Git e como o espelho decide (conflitos, apagar, renomear)
- [`referencia/KURISU_BASE_CONHECIMENTO.md`](referencia/KURISU_BASE_CONHECIMENTO.md) — explicação **em linguagem leiga** da base de conhecimento (RAG) da Kurisu
- [`referencia/FERRAMENTAS_DE_UI.md`](referencia/FERRAMENTAS_DE_UI.md) — ferramentas de design instaladas (Impeccable, Transitions.dev, SplitText, Taste Skill, Stageshow) e as pegadinhas; a regra de uso vive na skill `makima-design-system`
- [`referencia/AUTENTICACAO_MCP_LLMS.md`](referencia/AUTENTICACAO_MCP_LLMS.md) — como autenticar LLMs externos na Makima via Bearer token (Claude Code, Antigravity, GitHub Copilot, Cursor, Gemini CLI, Codex CLI, Claude Desktop), começando pela Kaguya e expandindo para os 12 domínios MCP
- [`../webapp/docs/DESIGN_SYSTEM.md`](../webapp/docs/DESIGN_SYSTEM.md) — Design System do frontend (tokens, componentes, padrões de coleção/captura/estatísticas, governança) e [`DESIGN_CONFORMANCE.md`](../webapp/docs/DESIGN_CONFORMANCE.md) (status de adoção por página, gerado)

## Planos futuros

- [Spec 090 — Caderno da Kurisu · especificação e referência interativa](planos/090-kurisu-caderno/spec.md) — explorador único, abas, propriedades e painel de apoio. Design aprovado, implementação pendente.
- [`planos/PLANO_VIOLET_EVERGARDEN.md`](planos/PLANO_VIOLET_EVERGARDEN.md) — personalidade Violet + rename `agents/journal → agents/violet` (personalidade já aplicada em `agents/journal/`, rename mantido pendente)
- [`planos/app_android/`](planos/app_android/README.md) — estudo e roteiro (etapas 0–8) para transformar a Makima em app Android: Capacitor + push + widgets + offline + chat (em execução — base e widgets já entregues; ver `README.md` da pasta)
- [`planos/PLANO_ANKI_KAGUYA.md`](planos/PLANO_ANKI_KAGUYA.md) — **substituído pela spec 089** (histórico): hábito automatizado de flashcards (spec 068): Anki Sync Server no VPS + espelho do revlog no Postgres + provider `habit_source_providers` + tela de estatísticas na Kaguya

## Arquivo (histórico)

- [`arquivo/PLANO_KAGUYA_MELHORIAS_2026H2.md`](arquivo/PLANO_KAGUYA_MELHORIAS_2026H2.md) — roadmap das 6 melhorias da Kaguya (✅ implementado nas specs 034–039)
- [`arquivo/PLANO_NAMI_REFORMA_2026H2.md`](arquivo/PLANO_NAMI_REFORMA_2026H2.md) — reforma completa do webapp de finanças (✅ implementado nas specs 040–048)
- [`arquivo/specs_app_tasks_recomendacoes.md`](arquivo/specs_app_tasks_recomendacoes.md) — recomendações iniciais do app de tarefas próprio da Kaguya (✅ implementado nas specs 011–075)
- [`arquivo/WEBAPP_PLAN.md`](arquivo/WEBAPP_PLAN.md) — plano inicial do webapp pré-BigQuery→Postgres (histórico)

- [`arquivo/PLANO_INTEGRACAO_VIOLET_KOMI.md`](arquivo/PLANO_INTEGRACAO_VIOLET_KOMI.md) — autocomplete `@menção` no diário usando a Komi (✅ implementado nas specs 076/077)
- [`arquivo/PLAN.md`](arquivo/PLAN.md) — design original do projeto (congelado ~jun/2026); o roadmap atual é o [`ROADMAP.md`](../ROADMAP.md) na raiz
- [`arquivo/MIGRACAO_POSTGRES.md`](arquivo/MIGRACAO_POSTGRES.md) — checklist da migração BigQuery → PostgreSQL (concluída em 2026-06-28)
- [`arquivo/persistencia-sessao-postgres.md`](arquivo/persistencia-sessao-postgres.md) — plano da persistência de sessões ADK (já implementado)
- [`arquivo/setup-hook.md`](arquivo/setup-hook.md) — hook TickTick (obsoleto; TickTick foi aposentado na spec 011)
- [`arquivo/superpowers/`](arquivo/superpowers/) — plans/specs do fluxo antigo (mai–jun/2026), anteriores ao Spec Kit
