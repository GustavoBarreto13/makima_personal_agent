# claude_ai/ — skills para o claude.ai e o Claude Duet

Skills para **subir na conta Claude** (claude.ai → Customize → Skills). O Claude Duet, o app do
celular e o Desktop usam as skills e os conectores dessa mesma conta, então um upload vale para
todos.

Elas ensinam ao Claude as convenções de um agente da Makima. As tools vêm do conector
personalizado que aponta para o `makima-mcp`. Como conectar:
`docs/referencia/AUTENTICACAO_MCP_LLMS.md`, seção "claude.ai e Claude Duet".

Todas usam o conector único **makima** (`/mcp/makima/`), cujas tools têm o prefixo do agente.

| Skill | Prefixo | Adaptada de |
|---|---|---|
| `makima` (visão geral, regras globais, fluxos cruzados) | todos | `hermes/SOUL.md` + skills de fluxo (`despejo-do-dia`, `tempo-livre`, `briefing-encontro`) |
| `nami-financas` | `nami_` | `hermes/skills/nami-financas` |
| `kaguya-tarefas` | `kaguya_` | `hermes/skills/kaguya-tarefas` |
| `frieren-livros`, `akane-filmes`, `marin-animes`, `mai-series` | `frieren_`, `akane_`, `marin_`, `mai_` | homônimas |
| `komi-pessoas` | `komi_` | `hermes/skills/komi-pessoas` (+ `briefing-encontro`) |
| `lucy-email` | `lucy_` | `hermes/skills/lucy-email` |
| `kurisu-conhecimento`, `kurisu-caderno` | `kurisu_` | homônimas |
| `violet-diario` | `violet_` | `hermes/skills/violet-diario` |
| `yato-viagens` | `yato_` | `hermes/skills/yato-viagens` |
| `futaba-games` | `futaba_` | `hermes/skills/futaba-games` |
| `maomao-nutricao` | `maomao_` | `hermes/skills/maomao-nutricao` |

Não vêm: `rotinas-makima`, `alertas-infra`, `compra-detectada`, `digest-lucy`, `leitura-artigo` (dependem
de cron ou webhook do Hermes).

## Por que não é um symlink para a skill do Hermes

O contexto é outro: os nomes das tools têm prefixo de agente, não há Google Calendar do `makima-mcp`
(o claude.ai tem o dele), e resumos agendados, alertas e webhooks não chegam na conversa. As skills tiram
essas partes e mantêm as regras de cada agente.

**Regra:** ao mudar uma skill em `hermes/skills/`, revisar a correspondente aqui.

## Como subir (ou atualizar)

```bash
python claude_ai/build_skills.py              # gera claude_ai/dist/<skill>.zip de todas
python claude_ai/build_skills.py nami-financas  # só uma
```

Depois, no claude.ai: Customize → Skills → enviar o `.zip`. Para atualizar, envie de novo: a cópia da conta
**não** sincroniza com o repo. `dist/` e os `.zip` ficam fora do Git.

**Teste:** `tests/test_mcp_makima.py::test_skills_do_claude_ai_citam_so_tools_que_existem` falha se uma skill
citar uma tool `prefixo_nome` que o servidor não tem. Rode `pytest tests/test_mcp_makima.py` ao editar.
