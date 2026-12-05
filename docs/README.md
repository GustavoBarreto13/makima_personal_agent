# docs/ — mapa da documentação

> **Vai criar ou mover um doc?** O guia de manutenção da estrutura (onde cada coisa vive,
> checklist por fase, ciclo de vida dos docs) está no `CLAUDE.md` da raiz, seção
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

- [`../CHANGELOG.md`](../CHANGELOG.md) — histórico de versões (SemVer 0.x, tags `vX.Y.Z` na `master`); convenção em [`CLAUDE.md`](../CLAUDE.md) § "Versionamento"

- [`referencia/POSTGRES.md`](referencia/POSTGRES.md) — o banco inteiro: 9 domínios, 68 tabelas coluna a coluna, padrões e pegadinhas
- [`referencia/BACKUP_POSTGRES.md`](referencia/BACKUP_POSTGRES.md) — como o backup diário funciona, como verificar e restaurar
- [`referencia/APP_ANDROID_BUILD.md`](referencia/APP_ANDROID_BUILD.md) — app Android: chave de assinatura (onde estão as cópias), como gerar/instalar o APK (PC ou GitHub Actions) e como recuperar tudo se perder o PC
- [`referencia/KURISU_OBSIDIAN_GIT.md`](referencia/KURISU_OBSIDIAN_GIT.md) — Caderno ↔ Obsidian: repositório, token, variáveis `NOTES_GIT_*`, plugin Obsidian Git e como o espelho decide (conflitos, apagar, renomear)
- [`referencia/KURISU_BASE_CONHECIMENTO.md`](referencia/KURISU_BASE_CONHECIMENTO.md) — explicação **em linguagem leiga** da base de conhecimento (RAG) da Kurisu
- [`referencia/FERRAMENTAS_DE_UI.md`](referencia/FERRAMENTAS_DE_UI.md) — ferramentas de design instaladas (Impeccable, Transitions.dev, SplitText, Taste Skill, Stageshow) e as pegadinhas; a regra de uso vive na skill `makima-design-system`
- [`../webapp/docs/DESIGN_SYSTEM.md`](../webapp/docs/DESIGN_SYSTEM.md) — Design System do frontend (tokens, componentes, padrões de coleção/captura/estatísticas, governança) e [`DESIGN_CONFORMANCE.md`](../webapp/docs/DESIGN_CONFORMANCE.md) (status de adoção por página, gerado)

## Planos futuros

- [`planos/PLANO_VIOLET_EVERGARDEN.md`](planos/PLANO_VIOLET_EVERGARDEN.md) — personalidade Violet + rename `agents/journal → agents/violet`
- [`planos/PLANO_KAGUYA_MELHORIAS_2026H2.md`](planos/PLANO_KAGUYA_MELHORIAS_2026H2.md) — roadmap das 6 melhorias da Kaguya (specs 034–039: GTD core, weekly review, vínculos cross-agent, pomodoro, work/pessoal no Meu Dia, QoL)
- [`planos/PLANO_NAMI_REFORMA_2026H2.md`](planos/PLANO_NAMI_REFORMA_2026H2.md) — reforma completa do webapp de finanças (specs 040–048: bugs/timezone, parcelamentos com drill-down, dashboard insights, QoL, contas fixas, lista de compras, unificação de dívidas, cross-agent, jobs do scheduler)
- [`planos/app_android/`](planos/app_android/README.md) — estudo e roteiro (etapas 0–8) para transformar a Makima em app Android: Capacitor + push + widgets + offline + chat (planejado, não executado)
- [`planos/PLANO_ANKI_KAGUYA.md`](planos/PLANO_ANKI_KAGUYA.md) — hábito automatizado de flashcards (spec 068): Anki Sync Server no VPS + espelho do revlog no Postgres + provider `habit_source_providers` + tela de estatísticas na Kaguya

## Arquivo (histórico)

- [`arquivo/PLANO_INTEGRACAO_VIOLET_KOMI.md`](arquivo/PLANO_INTEGRACAO_VIOLET_KOMI.md) — autocomplete `@menção` no diário usando a Komi (✅ implementado nas specs 076/077)
- [`arquivo/PLAN.md`](arquivo/PLAN.md) — design original do projeto (congelado ~jun/2026); o roadmap atual é o [`ROADMAP.md`](../ROADMAP.md) na raiz
- [`arquivo/MIGRACAO_POSTGRES.md`](arquivo/MIGRACAO_POSTGRES.md) — checklist da migração BigQuery → PostgreSQL (concluída em 2026-06-28)
- [`arquivo/persistencia-sessao-postgres.md`](arquivo/persistencia-sessao-postgres.md) — plano da persistência de sessões ADK (já implementado)
- [`arquivo/setup-hook.md`](arquivo/setup-hook.md) — hook TickTick (obsoleto; TickTick foi aposentado na spec 011)
- [`arquivo/superpowers/`](arquivo/superpowers/) — plans/specs do fluxo antigo (mai–jun/2026), anteriores ao Spec Kit
