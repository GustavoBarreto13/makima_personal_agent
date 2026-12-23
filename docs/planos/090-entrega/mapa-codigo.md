# Spec 090 — Mapa curto do código do Caderno

Base: `webapp/frontend/src/`. Paridade completa em [paridade.md](paridade.md).

## Quem faz o quê

| Arquivo | Papel |
|---|---|
| `pages/kurisu/KurisuShell.tsx` | AppShell, rota, `tree` + `index` (500), um `NoteSaver` para o app, comandos, diálogos globais, zen |
| `pages/kurisu/context.ts` | Contexto `useKurisu` e preferências (`PREFS_VERSION = 3`) |
| `pages/kurisu/lib/routes.ts` | `routeFromHash` / `hashFor` (usar `useShellRoute('/kurisu')`) |
| `screens/Notes.tsx` | Grade lista + nota, ações da pasta, zen (teclas), folha vazia |
| `components/SideNav.tsx` | Menu do Caderno + pastas/tags com dnd-kit (vai no `navSlot` do AppShell) |
| `components/NoteList.tsx` | Lista e busca |
| `components/FolderActions.tsx`, `lib/treeDnd.ts`, `lib/treeOps.ts` | Menus, regras de soltar e gravação (`runDrop`) |
| `components/NoteWorkspace.tsx` | A nota: carga, gravação, barra, painéis, diálogos, autocomplete |
| `design/ui/note-editor/index.tsx` | `NoteEditor` (mapa de `EditorState` por ID), menus, cápsula, toque |
| `design/ui/note-editor/editor.ts`, `livePreview.ts`, `codeBlock.ts` | Extensões, atalhos, apresentação |
| `design/ui/note-editor/note-editor.css`, `pages/kurisu/kurisu.css` | Aparência do editor e das telas |
| `components/Appearance.tsx` | Controles e `appearanceStyle(prefs)` |
| `pages/kurisu/kurisuApi.ts` | Único cliente HTTP; `explorerTree()` já pede `include_files=true` |

## Onde mexer

**F2 (árvore)** — trocar `SideNav` + coluna `NoteList` por um explorador com Arquivos/Busca/Tags. Dados: `kurisuApi.explorerTree(space)` no shell (com `[rev, listRev, space]` como hoje, mas sem recarregar a árvore inteira por gravação). Reusar `treeMenuItems`, `resolveDrop`, `runDrop`. `NoteList` vira a vista de resultados.

**F3 (abas/rotas)** — a rota continua sendo a fonte da nota ativa; abas são estado auxiliar no shell. `openNote`, `newNote`, `openDaily` e o `trash` do workspace são os pontos de entrada. Uma única instância de `NoteEditor`.

**F4 (editor/aparência)** — `appearanceStyle`, `FONT_DEFAULTS`, `LEADING`, `migratePrefs` (vai para v4) e CSS escopado em `.kr-notes`. Token novo nasce em `design/` (depois `npm run tokens`).

## Armadilhas

- **Trocar de nota sem perder texto:** o debounce é de 900 ms; quem grava é o `flush` na limpeza do efeito em `NoteWorkspace`. Não mudar a `key` de montagem do editor nem do workspace.
- **Ordem dos efeitos:** `useTitleFollow` precisa ficar antes do efeito que carrega a nota.
- **Refs de contexto:** `kRef`/`noteRef` evitam recarregar a nota a cada render; não pôr `k` nas dependências.
- **Barra em ícones:** `.kr-sn-tree` some entre 640 e 899 px (`@container ds-frame`) e entra o menu "Pastas e tags". Há ainda `@container kr-notes` em 1099 e 899 px.
- **Busca no celular:** `design/ui/components.css:246` esconde todo `.ds-search` em ≤640 px; a busca da lista some junto. Não reutilizar essa classe no modo Busca.
- **Campo de busca duplicado:** `Input` dentro de `.ds-search` desenha duas bordas (visível em `antes/lista-desktop-claro.png`).
- **Zen e Esc:** `Notes.onKeyDown` ignora Esc vindo de menu, diálogo, listbox ou `.kr-pop`; o desenho tem seu próprio Esc.
- **Desenho:** o host do canvas é movido no DOM para a tela cheia; remontar perde o histórico.
- **Tooltips do autocomplete:** precisam de `tooltipParent` fora de ancestral com `transform`.
- **CSS compartilhado:** o `NoteEditor` é usado por outros agentes (paridade §8); estilo novo só escopado.
- **CSS de página:** nunca estilizar tags nuas (`section`) dentro de `.kr-*`; o DS usa `<section>`.
- **Preferências:** o objeto gravado é misturado com o padrão; mudar padrão exige migração.
- **Testes:** `KurisuShell.test.tsx` depende dos nomes acessíveis da barra lateral e da lista; vai precisar de ajuste na F2.
