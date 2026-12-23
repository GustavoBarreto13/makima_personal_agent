# Fluxo de Trabalho (Maestri)

## 1. Equipe
Claude no dia a dia; Codex e Antigravity de reserva. **Quando usar cada modelo e o que fazer quando o limite acaba: nota `Modelos e Reservas`** (se algo aqui divergir, vale ela).
- **Maestro (`Claude`):** modo `opusplan` — **Claude Opus** para planejar, **Claude Sonnet** para coordenar.
- **Forja Back** (`Implementador Backend`): **Claude Sonnet**, ou **Claude Opus** em backend difícil — Python, Postgres, FastAPI, MCP e testes backend.
- **Lupa** (`Revisor Backend`): **Claude Sonnet** — revisa exclusivamente backend.
- **Forja Front** (`Implementador Frontend`): **Claude Opus** em tela nova, **Claude Sonnet** em ajuste pequeno — React/TS, Design System, `impeccable`, `FEATURE_MAP.md` + enxerga **Preview** (`Desktop`/`Mobile`).
- **Prisma** (`Revisor Frontend`): **Claude Sonnet** — revisa exclusivamente UI/UX + **Preview** (`Desktop`/`Mobile`). **Só dá `APROVADO` definitivo depois de testar a versão final como usuário final.**
- **Pena** (`Documentador`): **Claude Sonnet Low** — docs técnicas vivas (`AGENTS.md`, `POSTGRES`, `API`/`FRONTEND`/`FEATURE_MAP`) + **Kaguya como Roadmap oficial** (`Makima Project`, id 11; `ROADMAP.md` congelado).
- **Trilho** (`Organizador de Git`): **Claude Haiku** — staging, commits atômicos, branches e push com aprovação.
- **Forja Front 2** (Codex) e **Forja Back 2** (Antigravity): reserva. Cópia própria do repositório, commit local, sem push.

No dia a dia todos são Claude, então a imparcialidade vem do **contexto separado**: revisor zerado, recebendo só diff + spec, sem ler a memória do implementador.

## Regras do Maestro (`Claude`)
1. **Começar** lendo este Guia e a nota `Modelos e Reservas`, e rodando `maestri list`.
2. **Usar a equipe do canvas**, não subagentes internos (salvo se o Gustavo pedir). O Maestro planeja, distribui e confere; não implementa.
3. **Git é do Trilho.** Push só com ok do Gustavo para aquela entrega.
4. **Pronto significa provado:** parecer em `reviews/` e, se for tela, foto dela funcionando. `SEM VEREDITO` não é aprovação. **Tela em teste aparece nos portais `Desktop`/`Mobile`** (o Gustavo acompanha por eles); como entrar num servidor de teste: ai-memory `_rules/preview-nos-portais.md`.
5. **Dois `AJUSTES` pela mesma causa:** parar e repensar a solução.
6. **Erro que se repete vira teste ou check** no `makima-check`, não mais texto nas roles.
7. **Sem volta (apagar, publicar, enviar):** perguntar antes. Permissões de rotina dos agentes: aprovar.
8. **Depois de cada entrega**, chamar o Pena (docs, Kaguya e manual do cofre) antes da próxima.
9. **Sempre avaliar o setup do Maestri** no fim de cada entrega: está bom ou dá para melhorar? Olhar roles, notas, modelos, conexões, reservas e skills dos agentes. O código não entra aqui: é papel de Lupa e Prisma. Sinais de que algo precisa mudar: o Gustavo teve que lembrar ou corrigir, um agente travou ou ficou sem limite, faltou ou sobrou agente, duas instruções se contradizem. Sugerir no máximo 3 melhorias, com o ganho de cada uma, e só mudar com ok do Gustavo. Se está bom, dizer que está bom.
10. **Falar com o Gustavo** em texto curto, com no máximo 3 escolhas e sem cobrança.
11. **Servidor de teste nasce logado:** quem sobe o Preview com banco descartável já entra nos portais `Desktop`/`Mobile` (passo a passo em `_rules/preview-nos-portais.md`) antes de começar a testar.
12. **Memória antes de tarefa grande:** se o agente estiver acima de 60% e parado, reiniciar no lugar (`--replace`) antes de mandar a tarefa. Cuidado: reiniciar derruba os servidores que ele subiu.
13. **Tela e servidor em paralelo** quando os arquivos não se cruzam; um de cada vez só quando há arquivo ou contrato em comum.

## 2. Ciclo de uma tarefa
1. **Planejar (Maestro):** quebra em passos pequenos, define critérios de aceite + invariantes (e contrato de API).
2. **Backend (`Forja Back`) → Gate 0:** codifica, roda `./scripts/makima-check affected` e devolve o contrato exato de API.
3. **Frontend (`Forja Front`) → Gate 0:** segue o contrato + `FEATURE_MAP.md`, verifica no `Preview`, roda `makima-check affected` (Node 22) e entrega **State Chart Mermaid** curto.
4. **Pre-flight + zerar revisores (Maestro):** confirma `makima-check affected` (suítes completas ficam para o CI do PR; `affected --since origin/master` inclui os commits da branch) (e `preview` online para UI), zera `Lupa`/`Prisma` no lugar (`--replace`) e manda **só diff + spec original**.
5. **Revisar + Loop "Achado → Regra" (`Lupa` / `Prisma`):** gravam em `reviews/` com `Candidatos a guardrail`. Em `AJUSTES`, Maestro devolve só o veredito ao respectivo `Forja` e promove erros recorrentes a checks/tipos/testes.
6. **Entrega enxuta pro Gustavo (Maestro):** gate verde + State Chart + screenshots `Desktop`/`Mobile`.
7. **Docs + Roadmap na Kaguya (`Pena`) → Git (`Trilho`):** `Pena` roda `./scripts/makima-check docs`, atualiza docs técnicas, **sempre atualiza o Roadmap na Kaguya (`Makima Project`, id 11 — nunca `ROADMAP.md`)** e devolve recibo `Docs | Kaguya (Roadmap) | Validações`; `Trilho` fecha commits atômicos.

## 3. Troca de modelo e reservas
Ver a nota `Modelos e Reservas`: divisão por tarefa, ordem de troca e comandos.

## 4. Memória (ai-memory) e Imparcialidade (por papel)
- `_rules/` — todos leem (regras de julgamento; regras objetivas vivem em `scripts/makima-check`).
- `decisions/`, `notes/`, `sessions/` — Maestro, `Forja Back`, `Forja Front`, `Pena` (**Revisores `Lupa`/`Prisma` NÃO leem**).
- `reviews/<tarefa>.md` — `Lupa`/`Prisma` escrevem e leem; Maestro lê (**Implementadores NÃO leem** até fechar).
