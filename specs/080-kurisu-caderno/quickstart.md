# Quickstart: validar o Caderno da Kurisu

Referências: [contratos da API](contracts/api.md) · [formato da nota](contracts/note-format.md) · [modelo de dados](data-model.md).

## Pré-requisitos

- `DATABASE_URL` apontando para um Postgres de teste; `.venv` com `pip install -r requirements.txt`.
- Em `webapp/frontend`: `npm install` (CodeMirror já está no `package.json`).

## Fatia 1 — base (US1)

```powershell
# motores puros e tools (sem rede)
.venv\Scripts\python -m pytest agents/kurisu/notes -q
# API
.venv\Scripts\python -m pytest webapp/backend/tests -k kurisu -q
# frontend
cd webapp\frontend; npm test; npm run audit:design
uvicorn webapp.backend.main:app --reload --port 8000   # na raiz
npm run dev                                            # em webapp/frontend; abrir /kurisu
```

Cenários a conferir à mão (celular < 640 px e tema claro/escuro incluídos):
1. Criar nota em `Faculdade/Cálculo/`, escrever título, tarefas, tabela e `#projetos/editor`; recarregar → tudo igual (SC-001).
2. Árvore: pasta filtra a lista (só as notas diretas, sem as das subpastas); tag filtra; seção Tags recolhe.
3. Buscar uma palavra do corpo sem acento → acha a nota (FR-005).
4. Apagar → Lixeira → restaurar; voltar a uma versão antiga e conferir que a atual entrou no histórico.
5. Abrir a mesma nota em duas abas, editar nas duas → a segunda recebe aviso e a cópia `(conflito …)` existe (SC-007).
6. Desligar a rede, escrever, religar → texto enviado sem duplicar a nota (FR-010).

## Fatia 2 — conexões (US2)
`[[` autocompleta e cria sob demanda; backlinks e menções sem link aparecem; renomear a nota alvo deixa 0 links quebrados (SC-004); `@` e `/` vinculam e a nota aparece na Memória da pessoa na Komi.

## Fatia 3 — agentes (US3)
1. `.venv\Scripts\python -m scripts.migrate_kurisu_notes` (prévia, não grava) → conferir contagens por agente; `--apply` só depois.
2. Escrever resenha pela página de um livro → nota em `Livros/` (e o inverso) em até 5 s (SC-006).
3. Editar a nota de um filme com `### 20 de nov.` → sessão do Diário da Akane atualizada; apagar a seção → sessão intacta (FR-022).
4. Hermes: "resenha do livro X: …" grava na nota.

## Fatia 4 — arquivos e espelho (US4, US5)
Configurar `NOTES_GIT_TOKEN`, `NOTES_GIT_REPO` (repo de teste); `POST /api/kurisu/sync/run` e conferir arquivos no repo; editar um `.md` no repo e rodar de novo; forçar edição nos dois lados para ver o conflito. Colar imagem numa nota e vê-la no repo.

## Fatia 5 — IA (US6)
Com ≥ 10 notas: perguntar algo que está numa delas → resposta cita a nota certa; pergunta sem resposta → "não encontrei".

## Fatia 7 — cartões e paridade (FR-037 a FR-042)
1. `.venv\Scripts\python -m scripts.migrate_kurisu_blocks` (prévia, não grava; `converteria: N`) → `--apply` → rodar de novo: `converteria: 0`. Dentro do `makima-web` em produção.
2. Abrir a nota de um livro com marcações e sessões: aparecem **dois cartões**. Arrastar o cartão "Marcações" para o meio do texto e soltar; `Ctrl+Z` volta numa só ação. Repetir em 375 px com os botões ↑/↓ (o cartão não pode estourar a largura).
3. Clicar em Editar no cartão → janela com o conteúdo, `@` e `/` funcionando; salvar → a marcação muda na página do livro.
4. Na página do livro, abrir **Nota completa**, escrever um parágrafo solto e uma seção `## Ideias` → ambos aparecem na nota do Caderno (e o inverso, em até 5 s). A resenha editada num lado aparece no outro.
5. Komi: registrar um contato ("falei com a Bia ontem") → a nota `Pessoas/Bia.md` ganha o cartão "Interações"; editar o cartão na nota **não** muda o contato na Komi (a janela avisa).
6. `tests/agents/test_kurisu_komi_bridge.py`, `tests/agents/test_kurisu_sections.py` e, no frontend, `npx vitest run src/design/core src/design/ui/note-editor src/pages/kurisu`.

## Auditoria final
`npm run audit:design -- --report`, `impeccable detect --json <arquivos>`, `npm test`, atualizar `conformance.json`, docs do checklist de fase do `CLAUDE.md`.
