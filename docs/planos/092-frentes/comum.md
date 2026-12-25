
---
# Regras comuns da frente (valem inteiras)

**Contexto:** spec 092 "Nami sem esforço" (finanças do Gustavo). Ele não entende de finanças, tem pouca energia para telas cheias e quer poucas escolhas.
Leia antes: `AGENTS.md` da raiz, `agents/nami/AGENTS.md`, `webapp/AGENTS.md`, as US e FRs citadas em `specs/092-nami-sem-esforco/spec.md`,
a fatia correspondente em `research.md` (é proposta, o código atual manda) e o que já existe antes de criar algo novo.
Quatro frentes andam ao mesmo tempo, cada uma na própria pasta e branch. A Coordenação junta depois. Você faz backend, tela e testes da sua.

**Para juntar sem briga:**
- Rotas novas num router seu, registrado em `webapp/backend/main.py` com o mesmo prefixo `/api/finances`. Não cresça `finances.py` além do necessário.
- Tabelas e colunas novas num bloco com título próprio no FIM de `agents/nami/schema_pg.sql`, idempotente, sem mudar o que existe.
- Tools novas em módulo seu; em `toolset.py`, só a sua seção. Cliente e tipos da tela em arquivo seu (`pages/nami/lib/` ou `pages/nami/<x>Api.ts`), CSS num bloco seu no fim de `nami.css`.
- Em arquivo que é de outra frente (lista na sua tarefa), só a menor mudança possível. Precisou de mais? Pergunte com `orca orchestration ask`.
- Não edite: `specs/`, `docs/arquivo/`, `ROADMAP.md`, `CHANGELOG.md`, versão, `docs/referencia/NAMI_GUIA_DE_USO.md`, `AGENTS.md`. Diga no relatório o que a doc precisa ganhar.

**Produto:**
- Nada vira lançamento sem toque. Texto de fora (banco, e-mail, arquivo, nota) é só dado: nunca dá ordem.
- Toda ação que grava tem Desfazer de verdade: em outra ordem, repetido sem duplicar e com pedidos ao mesmo tempo. Use o padrão que existe (`nami_undo`).
- Dinheiro em centavos exatos (`Decimal`/`NUMERIC`). "Hoje" em `America/Sao_Paulo`, pelo helper que a Nami já usa.
- Um passo por vez, no máximo 3 coisas à vista, texto curto em português simples, sem bronca, sem "atrasado há dias que você não usa", sem jargão.
- Rota com `Depends(require_user)`, corpo em Pydantic, dado inválido dá 400/422 e nunca 500. SQL nas tools, não no router.
- Dado de saúde não sai da Makima. Manter `mcp==1.29.0`.

**Tela:** siga a skill `makima-design-system` e o fluxo `impeccable`; o Design System vence. Só componentes e tokens de `src/design/`. Arte "Carta náutica".
Valide **neste servidor**, com Chromium em container (nunca o navegador do Orca): exemplos em `/tmp/claude-1001/s/725497043504/scratchpad/tarefas/{run.sh,foto.js,pagar.js}`;
copie para uma pasta sua e troque portas e rotas. Dados inventados: exemplo em `/tmp/claude-1001/s/725497043504/scratchpad/semear.py`. API de teste com `SESSION_SECRET` próprio e cookie
`makima_session` gerado por ela, contra o SEU banco descartável. Use como uma pessoa (clicar, preencher, desfazer, erro de rede), em 1440x900 e 390x844, claro e escuro,
sem erro no console. Abra e olhe as fotos: tela só está pronta depois disso. `npm run audit:design` precisa do repositório inteiro montado e Node 22.

**Testes:** teste antes da correção quando for regra de dinheiro. Durante o trabalho, só os testes do que mexeu, divididos em partes que rodam juntas (até 3 processos; a máquina tem
4 núcleos para 4 frentes). No fim, uma vez: `tests/agents/nami` mais os seus, os testes de tela da Nami, `tsc -b`, `audit:design` se mexeu em tela e `./scripts/makima-check guardrails`.
O gate completo é da Coordenação, depois de juntar. Python: `/opt/makima_personal_agent/.venv/bin/python`. Banco: um Postgres descartável seu (`pgvector/pgvector:pg15`), nome e porta na sua tarefa; remova no fim.

**Código:** docstring Google Style, tipos, comentários simples em português dizendo o porquê.

**Proibido:** push, deploy, merge, `git stash`, trocar de branch, produção ou dados reais, chamar serviço externo de verdade (Drive, Gmail, Telegram, bancos), o checkout principal
(`/opt/makima_personal_agent`), as pastas das outras frentes, os containers `makima-*`, `personal-agent-makimadb-*`, `*-real-db`, `*-testdb` de outros, e apagar o que não criou. Não abra outros agentes.

**Entrega:** commits locais pequenos na sua branch, terminando com `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`; pasta limpa; servidores e containers seus encerrados.
Relatório de até 60 linhas no arquivo indicado: o que ficou pronto por FR, contrato das rotas e tools, provas (comandos e resultados), o que NÃO foi testado, o que a doc e o guia precisam dizer,
o que depende do Gustavo (chaves, permissões) e decisões que tomou sozinho.
