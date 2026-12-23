# Spec 090 — Paridade do Caderno (Fase 0)

Inventário feito sobre o código de `37066ede` (tela ainda sem mudança). Capturas em [antes/](antes/). Caminhos sem prefixo são de `webapp/frontend/src/pages/kurisu/`; `design/…` e `pages/…` partem de `webapp/frontend/src/`.

**Status:** `A migrar` = muda de lugar na 090 · `Manter` = não deve mudar, só conferir · `Lacuna` = já falta hoje (teste ou Desfazer), resolver na fase que tocar. Ao concluir, trocar por `Feito` + evidência. `OK` = conferido em 2026-12-23 sem mudança pedida (ou já migrado em fase anterior sem marca).

## 1. Shell, navegação e rotas

| Funcionalidade | Local atual | Novo local | Teste existente | Status |
|---|---|---|---|---|
| Início (tela): saudação, Continuar de onde parou (cursor no fim), Fixadas, Recentes, Ver todas, vazio "Primeira nota" | screens/Home.tsx | Menu do cabeçalho Kurisu → Início | KurisuShell.test | Feito (F2): menu Kurisu |
| Início: botões Nova nota, Novo desenho, Nota de código, Perguntar às notas, Nota de hoje | screens/Home.tsx | Mantidos no Início | AiDialogs.test (perguntar); demais sem teste | OK: os 5 botões no navegador (`fixture/paridade.cjs` inicio); AiDialogs.test (perguntar) |
| Hoje / nota do dia (cria se não existir), atalho g d | KurisuShell (openDaily) | Menu do cabeçalho Kurisu | sem teste | Feito (F2): menu Kurisu e menu Criar |
| Notas (todas), atalho g o, contador | SideNav | Arquivos + menu do cabeçalho (Todas) | KurisuShell.test | Feito (F2): menu Kurisu → lista na Busca |
| Fixadas | SideNav, filtro #notas/fixadas | Favoritos na árvore + filtro Fixadas | KurisuShell.test, routes.test | Feito (F2): Favoritos + menu Kurisu |
| Flashcards + "Começar leve" (telas de cards inteiras) | SideNav, cards/* | Menu do cabeçalho; telas inalteradas | cards/*.test | Feito (F2): menu Kurisu |
| Grafo (g f), Estatísticas (g e), Lixeira (g l) com contador | SideNav | Menu do cabeçalho Kurisu | routes.test, Screens.test | Feito (F2): menu Kurisu |
| Barra inferior do celular: Início, Notas, Flashcards, Mais (gaveta) | KurisuShell (mobileTabs) | Preservar; gavetas novas não podem cobrir | sem teste | Feito (F2): Mais abre a gaveta já no menu Kurisu |
| Botão "Nova nota" (lateral, topo, flutuante no celular), tecla N | KurisuShell (primary) | Cabeçalho da árvore + atalho | KurisuShell.test | Feito (F2): cabeçalho; topo, flutuante e N mantidos |
| Espaço Tudo / Pessoal / Trabalho (filtro e subtítulo) | topbarExtra | Preservar; rodapé da árvore conta o espaço | KurisuShell.test | Feito (F2): topo e menu Kurisu; rodapé conta o espaço |
| Indicador e diálogo de sincronização | SyncChip no topo | Preservar acesso | SyncChip.test | Feito (F2): topo e menu Kurisu |
| Troca de agente, voltar à Makima, arte da página, sino de avisos | AppShell | Preservar AppShell | ui.test (DS) | Feito (F2): menu Kurisu |
| Preferências (?): aparência, meta do dia, lista com prévia/títulos, Sincronização… | KurisuShell (preferences) | Preservar; mesmos valores do Aa | Appearance.test | Feito (F2): menu Kurisu; tecla ? mantida |
| Paleta Ctrl+K: nova nota, desenho, código, hoje, modelo, abrir, lixeira, sincronizar, grafo, estatísticas, 3 espaços, lista títulos/prévia, todas as notas | KurisuShell (commands) | Preservar todos os ids | sem teste | Feito (F2): ids mantidos + kurisu.undo e kurisu.side |
| Paleta Ctrl+K: novo card, buscar cards, modelos, estatísticas, verificar coleção, propostas | KurisuShell (commands) | Preservar | cards/*.test | OK: os 6 comandos levam à tela certa (`fixture/paridade.cjs` paleta) |
| Abrir nota Ctrl+O (setas, Enter) | Dialogs.QuickSwitcher | Preservar; abre em aba | sem teste | OK: com o foco no texto, setas e Enter abrem em aba (`fixture/paridade.cjs` seletor) |
| Atalhos do app: / foca busca, ? preferências, Ctrl+Z desfaz último aviso, Esc fecha gaveta | design/ui/shell.tsx | Preservar (conferir conflito com editor) | ui.test (DS) | OK: /, ?, Ctrl+Z (aviso x texto) e Esc na gaveta (`fixture/paridade.cjs` atalhos) |
| Links #nota/<id>, /kurisu/nota/<id>, notas/pasta\|tag\|raiz\|sem-tag\|fixadas, grafo/<id>, grafo/tag/<t>, cards/* | lib/routes.ts | Mesmas rotas; rota define a aba ativa | routes.test | OK: routes.test; 13 endereços no navegador (`fixture/paridade.cjs` rotas), aba ativa pela rota |
| Voltar / Avançar do navegador | useShellRoute | + botões na barra da nota | sem teste | Feito (F3): botões na barra; no celular, em Mais |
| Recarga mantém tela, filtro e nota pela URL; filtro sobrevive ao abrir nota | KurisuShell (adopt) | + abas na sessão por conta e espaço | routes.test | OK: F5 mantém abas, nota ativa e filtro da URL (`fixture/paridade.cjs` recarga); tabs.test (conta, espaço, logout) |

## 2. Pastas e tags

| Funcionalidade | Local atual | Novo local | Teste existente | Status |
|---|---|---|---|---|
| Árvore de pastas com contador direto, Raiz (some em Trabalho) | SideNav | Árvore única mista (pastas + arquivos), sem contador | KurisuShell.test | Feito (F2): explorer.test, KurisuShell.test; Raiz no menu Kurisu |
| Abrir/recolher pasta e tag (lembrado em prefs.collapsed) | SideNav | Árvore única; + recolher todas | sem teste | Feito (F2): prefs.expanded; recolher todas com Desfazer |
| Seção Tags recolhível, tags aninhadas, Sem tag com contador | SideNav | Modo Tags da lateral | routes.test, notes.test | Feito (F2): modo Tags |
| Arrastar pasta: antes/depois reordena, dentro move (com confirmação e aviso de mesclar) | SideNav + lib/treeDnd, treeOps | Árvore única virtualizada (rolar ao arrastar) | treeDnd.test | Feito (F2): VirtualTree (rola na borda), com Desfazer |
| Arrastar tag (só reordena irmãs); alça; toque: segurar 250 ms; teclado (KeyboardSensor) | SideNav | Árvore / modo Tags | treeDnd.test | Feito (F2): modo Tags; toque segura 250 ms; teclado Alt+↑/↓ |
| Ícone de espaço Pessoal/Trabalho na pasta | SideNav | Linha da pasta | sem teste | Feito (F2): linha da pasta |
| Menu … pasta/tag: Subir, Descer; pasta: Mover para…, Espaço herdar/Pessoal/Trabalho | FolderActions.treeMenuItems | Menu contextual da árvore (também toque e teclado) | treeDnd.test (lógica) | Feito (F2): botão direito, "…" e Shift+F10 |
| Nova pasta (+), com caminho da pasta atual; em Trabalho nasce Trabalho | SideNav, NameDialog | Cabeçalho/menu da árvore | sem teste | Feito (F2): menu Criar e menu da pasta, com Desfazer |
| Menu da pasta aberta: Renomear (reescreve links), Nova subpasta, Apagar (confirma, notas vão à lixeira) | screens/Notes.tsx (folderItems) | Menu contextual da pasta | sem teste | Feito (F2): menu da pasta na árvore |
| Apagar pasta e renomear pasta NÃO têm Desfazer hoje (lacuna) | screens/Notes.tsx | Criar Desfazer (implementacao §3.5) | criar | Feito (F2): registro do servidor (undo_id) |
| Menu "Pastas e tags" na largura média (barra em ícones) | screens/Notes.tsx (whereItems) | Substituído pela lateral própria | sem teste | Feito (F2): explorador inteiro a partir de 640 px |
| Escolher pasta de Trabalho antes de criar nota | FolderPickerDialog | Preservar | treeDnd.test (destinos) | Feito (F2): mantido |

## 3. Listas e busca

| Funcionalidade | Local atual | Novo local | Teste existente | Status |
|---|---|---|---|---|
| Busca "Buscar nas notas" com trecho, 250 ms, sem acento (20 resultados) | NoteList | Modo Busca da lateral | KurisuShell.test | Feito (F2): modo Busca, tecla / |
| Contagem "Filtro · N notas" | NoteList | Cabeçalho do resultado | KurisuShell.test | Feito (F2): KurisuShell.test |
| Alternar Só títulos / Com prévia (botão, preferência, paleta) | NoteList | Vistas de resultado (Todas, Fixadas, tags) | KurisuShell.test | Feito (F2): KurisuShell.test |
| Item: fixada, título, ponto "não sincronizada", prévia, data relativa, pasta | NoteList | Vistas de resultado; ponto também na árvore | parcial | Feito (F2): lista; ponto também na árvore |
| Lista limitada a 300 (índice a 500) | NoteList, KurisuShell | Árvore usa include_files (sem limite) | kurisuApi.test | Feito (F2): árvore com 10.000 (teste e navegador) |
| Carregando, erro com tentar de novo, vazio com Nova nota, busca sem resultado | NoteList | Mesmos estados | KurisuShell.test | Feito (F2): + última árvore válida em falha de rede |
| Sem nota aberta: folha em branco, Começar uma nota, Nota de hoje, dicas N e Ctrl+O | screens/Notes.tsx (BlankSheet) | Estado sem abas | sem teste | Feito (F2): + Ver os arquivos |
| No celular uma coluna por vez; botão "‹ Notas" volta | Notes, NoteWorkspace | Gaveta de arquivos | sem teste | Feito (F2): "‹ Notas" abre a gaveta na mesma rolagem |
| ATENÇÃO: em ≤640 px o DS esconde .ds-search, logo a busca da lista não aparece no celular | design/ui/components.css:246 | Modo Busca precisa ficar visível no celular | criar | Feito (F2): classe própria (.kr-find) |

## 4. Barra e ações da nota

| Funcionalidade | Local atual | Novo local | Teste existente | Status |
|---|---|---|---|---|
| Migalhas "Pasta / Subpasta" (Raiz) | NoteWorkspace | Caminho navegável na barra | sem teste | Feito (F3): cada pasta do caminho a revela em Arquivos |
| Estado Salvando… / Salvo (2 s) / Salvo no aparelho / Não salvou + Tentar de novo | NoteWorkspace | Rodapé | saver.test | Feito (F3): rodapé, por nota (KurisuTabs.test) |
| Aa Aparência (popover; folha no celular) | AppearanceButton | Rodapé, painel 304 px | AppearanceButton.test | Feito (F4) |
| Desenho: tela cheia / sair (Esc) | NoteWorkspace, DrawingEditor | Preservar | DrawingEditor.test | Feito (F7): botão na barra; Esc sai com o canvas real (DrawingEditor.test) |
| Fixar / Soltar (reversível pelo mesmo botão) | NoteWorkspace | Estrela na barra | sem teste | Feito (F3): estrela; no celular também em Mais |
| Informações: palavras, min de leitura, tags, sumário, caminho | NoteWorkspace (.kr-info) | Painel direito Sumário + rodapé; caminho em Mais | sem teste | Feito (F6): Sumário → Sobre a nota |
| Modo zen Ctrl+\ / botão / Esc (some menu, topo e listas) | Notes, KurisuShell | Botão foco; oculta abas e laterais | KurisuShell.test | Feito (F3): esconde abas também |
| Mais: Abrir o código no editor (nota de código) | NoteWorkspace (menuItems) | Mais | sem teste | Feito (F3) |
| Mais: IA resumir, sugerir links, tags, tarefas, flashcards | NoteWorkspace, AiDialog, SuggestCardsDialog | Painel Kurisu + Mais | AiDialogs.test | Feito (F6): painel Kurisu e Mais; aceite com Desfazer |
| Mais: Ver no grafo; Ligar a um item (some se já ligada) | NoteWorkspace | Painel Conexões + Mais | EntityBar.test | Feito (F3) em Mais |
| Mais: Mover ou renomear (pasta + nome, avisa links, diálogo sujo) | Dialogs.MoveDialog | Mais + menu do arquivo na árvore | sem teste; sem Desfazer (lacuna) | Feito (F2): Mais e árvore; mover e Desfazer pelo Mais (`fixture/paridade.cjs` mover) |
| Mais: Salvar como modelo | NoteWorkspace | Mais | sem teste; sem Desfazer (lacuna) | Feito (F6): com Desfazer |
| Mais: Versões (lista, texto, restaurar; anterior vira versão) | Dialogs.VersionsDialog | Mais | sem teste | Feito (F3) em Mais; Desfazer (F6); restaurar e desfazer no navegador (F7) |
| Mais: Mandar para a lixeira (confirma + Desfazer) | NoteWorkspace | Mais + menu do arquivo | sem teste | Feito (F3): fecha a aba e vai para a vizinha |
| Aviso de conflito: Abrir a cópia, dispensar | NoteWorkspace | Acima do documento, na aba certa | saver.test | Feito (F3); F7: conferido no navegador, cópia com o texto digitado |
| Nota inexistente / erro / carregando | NoteWorkspace | Estado da aba | sem teste | Feito (F3): a barra continua à mão |
| Gravar ao trocar de nota, esconder página, fechar aba (beforeunload) | NoteWorkspace (flush) | Por aba, antes de ativar outra | saver.test | Feito (F3): saver.test, KurisuTabs.test |
| # Título conduz o nome do arquivo (2,5 s, sair da linha, blur) e reescreve links | lib/useTitleFollow | Preservar; atualiza a aba | titleFollow.test | Feito (F3) |
| Barra esmaece enquanto digita (data-typing) | NoteWorkspace | Preservar | sem teste | Feito (F3) |
| Contador de palavras da nota e do dia, anel da meta, aviso ao bater | WordCount | Rodapé | WordCount.test | Feito (F3): rodapé |

## 5. Painéis e apoio

| Funcionalidade | Local atual | Novo local | Teste existente | Status |
|---|---|---|---|---|
| Trilho de sumário na margem (2+ títulos, marca o atual, clique pula) | OutlineRail | Painel direito → Sumário | OutlineRail.test | Feito (F6): connections.test, KurisuPanel.test |
| Conexões abaixo da folha: backlinks, pessoas citadas, menções, Linkar, Linkar todas | Connections | Painel direito → Conexões (+ saída e relacionadas) | Connections.test | Feito (F6): Connections.test |
| Linkar não tem Desfazer próprio (lacuna) | Connections | Desfazer pelo domínio | criar | Feito (F6): registro do servidor; em massa com prévia |
| Faixa do item ligado (livro/filme/anime/série/pessoa): abrir item | EntityBar | Topo do documento | EntityBar.test | Feito (F6): topo do documento e Conexões |
| Ligar a um item: chips de tipo + busca | LinkEntityDialog | Preservar; sem Desfazer (lacuna) | EntityBar.test | Feito (F6): Conexões e Mais, com Desfazer |
| IA: resumo editável, escolher links/tags/tarefas (cria na Kaguya), conflito não aplica | AiDialog | Painel Kurisu reabre estes fluxos | AiDialogs.test | Feito (F6): presa à nota de origem (KurisuPanel.test) |
| Perguntar à Kurisu (Ctrl+Enter, citações, fontes) | AskDialog (Início) | Preservar no Início | AiDialogs.test, ask.test | Feito (F6): Início e painel Kurisu |

## 6. Editor: teclado, toque e menus

| Funcionalidade | Local atual | Novo local | Teste existente | Status |
|---|---|---|---|---|
| Ctrl+B negrito, Ctrl+I itálico, Ctrl+E código, Ctrl+Shift+H marca-texto, Ctrl+Shift+K link, Ctrl+Shift+L repetir cor | design/ui/note-editor/editor.ts | Inalterado | note-editor.test | OK: as 6 teclas no navegador (`fixture/paridade.cjs` teclas) |
| Ctrl+Alt+1/2/3 título; Ctrl+Enter marca tarefa; Tab/Shift+Tab aninha lista | editor.ts | Inalterado | note-editor.test | OK: título, tarefa, Tab e Shift+Tab (`fixture/paridade.cjs` teclas) |
| Atalhos padrão do CodeMirror e desfazer/refazer (histórico por nota) | editor.ts | Um EditorState por aba | note-editor.test | OK: KurisuTabs.test (histórico por aba), note-editor.test; desfazer, refazer e Alt+↑ (`fixture/paridade.cjs` teclas) |
| Menu ao selecionar (mouse): B, I, marca, código, link, última cor, paleta; Esc | note-editor/index.tsx | Inalterado | note-editor.test | OK: note-editor.test (abre, age na seleção, paleta, Esc) |
| Cápsula de formatação recolhível: +título, lista, tarefa, citação, cores de texto e fundo | FormatBar (.kr-capsule) | Preservar acesso (não está no protótipo) | note-editor.test | OK: +título, lista, tarefa, citação e cor, em 1200 e 390 px; continua aberta após F5 (`fixture/paridade.cjs` capsula) |
| Toque para escrever no celular (rolar não abre teclado; toque em link não edita) | index.tsx | Inalterado | note-editor.test | OK: note-editor.test (4 casos de toque) |
| "/" blocos: títulos, listas, tarefa, citação, callout, tabela, divisor, código por linguagem, Mermaid, fórmula, marca-texto, data | completions.ts | Inalterado | completions.test | Feito (F7): conferido no navegador |
| "/modelo" e "/agente item" (chips de outros agentes) | completions.ts | Inalterado | completions.test | Feito (F7): conferido no navegador (/modelo) |
| "[[nota", "[[nota#seção", "[[..\|apelido", Criar nota; "@pessoa" (Komi); "#tag" | completions.ts | Inalterado | completions.test | OK: completions.test; completions.ts sem mudança na 090 |
| Ctrl+clique: wikilink (cria se não existe), link http, @pessoa, chip de item, embed de nota; clique em #tag filtra | livePreview.ts, NoteWorkspace (preview) | Abre em aba; tag abre modo Tags | links.test | OK: wikilink (existente e novo), http, @pessoa, chip, nota embutida e #tag (`fixture/paridade.cjs` cliques) |
| Checkbox clicável; callouts; tabelas; cores; frontmatter cru | livePreview.ts | Propriedades acima do texto; YAML pelo botão de fonte | KurisuProperties.test, note-editor.test | Feito (F5) |
| Colar URL sobre seleção vira link; colar código vira bloco (aviso com Desfazer) | editor.ts, codeBlock.ts | Inalterado | codeBlock.test | OK: codeBlock.test (código); URL sobre seleção no navegador (`fixture/paridade.cjs` teclas) |
| Colar/arrastar imagem e PDF, deduplicação e erros; abrir anexo | editor.ts, lib/attachments | Inalterado | attachments.test | Feito (F7): entra na nota e no ponto de origem (note-editor.test); navegador com envio simulado |
| Tipografia esperta (aspas, —, …, →; Ctrl+Z desfaz a troca; desligável) | smartTypography.ts | Inalterado | smartTypography.test | OK: smartTypography.test; smartTypography.ts sem mudança na 090 |
| Bloco de código: linguagem (busca), título, copiar, numeração, destaque, recolher, ampliar; Tab/Shift+Tab/Enter/Ctrl+/ | codeBlock.ts | Inalterado (cores novas) | codeBlock.test, codeFence.test | Feito (F7): todas as funções no navegador; Tab/Enter sem misturar recuo (note-editor.test) |
| Editor de código ampliado (Ctrl+F, Ctrl+Enter salva, cancelar) | CodeEditor.tsx | Inalterado | sem teste direto | Feito (F7): salva na nota de origem, avisa se o bloco sumiu (note-editor.test, codeBlock.test) |
| Mermaid e fórmulas KaTeX; clique edita o fonte | richRender.ts, mathDeco.ts | Inalterado | mathDeco.test | Feito (F7): conferido no navegador |
| Cartões dos agentes: arrastar, ↑ ↓, Editar em modal | blockCards.ts, CardDialog | Inalterado | blockCards.test, noteBlocks.test | OK: blockCards.test, noteBlocks.test; blockCards.ts sem mudança. O gesto de arrastar em si não foi repetido aqui |
| Desenho Excalidraw: ferramentas, texto, zoom, desfazer, tela cheia, formato do plugin, montagem sob demanda | DrawingEditor, ExcalidrawCanvas, lib/excalidrawMd | Dentro da aba | DrawingEditor.test, excalidrawMd.test | Feito (F7): antigo e novo, histórico e zoom entre abas, cena comparada (DrawingEditor.test, excalidrawMd.test) |

## 7. Telas e proteção

| Funcionalidade | Local atual | Novo local | Teste existente | Status |
|---|---|---|---|---|
| Lixeira: Restaurar, Excluir de vez (confirma, sem volta) | screens/Trash.tsx | Inalterada | sem teste | Feito (F7): restaurar conferido no navegador |
| Modelos: Nova nota a partir de modelo | Dialogs.TemplatePicker | Menu do cabeçalho + paleta | completions.test (/modelo) | OK: pela paleta e pelo menu Kurisu (`fixture/paridade.cjs` modelos) |
| Grafo: modos, saltos, busca, filtros, sliders, tela cheia, zoom, detalhes | screens/Graph.tsx, StarMap.tsx | Inalterado | Screens.test, graphLayout.test | OK: Screens.test, graphLayout.test; tela sem mudança; abre no navegador (`fixture/paridade.cjs` telas). Limite antigo: a tag pai não junta as subtags no grafo |
| Estatísticas do ano | screens/Stats.tsx | Inalterada | Screens.test | OK: Screens.test; abre no navegador (`fixture/paridade.cjs` telas) |
| Sincronização Obsidian: conectar, sincronizar, prévia, pendentes, atividade, desfazer mescla, desligar | SyncDialog, lib/sync | Inalterada | SyncDialog.test, sync.test | OK em parte: SyncDialog.test, sync.test; código sem mudança; diálogo abre (`fixture/paridade.cjs` telas). Não verificável aqui: conectar, prévia e desligar contra um repositório real |
| Fila offline: gravação "Salvo no aparelho" e recarga ao sincronizar | lib/saver, lib/offlineWrites | Preservar por ID | saver.test | Feito (F3); F7: rede cortada no navegador, duas notas, sem conflito na volta |
| Migração de preferências (PREFS_VERSION 3) | context.ts | Versão 4, entrelinha 1,5, letra lisa só para perfil novo | Appearance.test | OK: Appearance.test; perfil novo lisa e 1,5, perfil antigo mantém as escolhas e vira v4 (`fixture/paridade.cjs` prefs) |

## 8. Componentes compartilhados com outros agentes (não mudar contrato nem aparência)

| Funcionalidade | Local atual | Novo local | Teste existente | Status |
|---|---|---|---|---|
| SessionTextField (NoteEditor em sessões) | Frieren, Akane, Marin, Mai: LogForm/SessionEditor/LogWatchModal | Sem estilo novo do Caderno | telas de cada agente | OK: telas dos agentes (Vitest); antes × depois em 1200 e 390 px, mesma altura e texto. Única diferença: botão de linguagem do código passou a 44 px no toque |
| ItemNoteField → SectionEditor (resenha/nota do item, cópia em conflito) | BookDetail, MovieDetail, AnimeDetail, mai DetailScreen, futaba GameDetail | Idem | EntityBar.test, itemNoteSync.test | OK: ItemEditors.test, EntityBar.test, itemNoteSync.test; antes × depois igual, salvo o botão de 44 px acima |
| FullNoteField → FullNoteEditor, OpenInNotebookButton | komi NotesTab | Idem; link abre aba no Caderno | sem teste | OK: ItemEditors.test; antes × depois igual, salvo o botão de 44 px; OpenInNotebookButton sem mudança |
| ItemMentions "Citado em notas" (vai a /kurisu/nota/<id>) | páginas de item | Idem | EntityBar.test | OK: EntityBar.test; arquivo sem mudança e rota /kurisu/nota/<id> conferida (`fixture/paridade.cjs` rotas) |
| CodeEditor | cards/ModelEditor | Idem | cards/models.test | OK: cards/models.test; antes × depois idêntico em 1200 e 390 px |
| design/ui/note-editor (commands, editor) usado pelo laboratório | pages/design/views/LabNotebook | API compatível | note-editor.test | OK: note-editor.test, `tsc -b`; laboratório monta o editor (`fixture/paridade.cjs` laboratorio) |
| Atalho para "Começar leve" (/kurisu/cards/leve) | pages/makima/screens/Today | Rota preservada | routes.test | OK: MakimaShell.test, routes.test; rota abre (`fixture/paridade.cjs` rotas) |

## Fase 3 — abas (decisões)

- A aba ativa é a nota da rota. IDs e ordem ficam na sessão do navegador, por conta e espaço; sair da conta apaga.
- Fechar espera a gravação. Se falhar, a aba fica aberta com aviso e "Tentar de novo". "Reabrir aba fechada" devolve cursor e histórico das 10 últimas.
- Desenho mexido continua montado fora da página enquanto a aba existir (o histórico do Excalidraw não sai dele).
- "Desfazer" da barra abre as ações recentes do servidor; o texto se desfaz com Ctrl+Z.
- O ícone da aba restaurada vem do tipo informado pela árvore (`files[].kind`).

## Fase 5 — propriedades e casca (decisões)

- Medido em 992 px (alvo de visual.md §2): texto x 281 (282), nome y 103 (104), divisor y 368 (366), H1 y 390 (391). Em 1408 px, x 352 (353); em 358 px, x 16 (17).
- Abrir, recolher, alternar a fonte e trocar de aba: nenhuma gravação da nota nem `sync-name` (KurisuProperties.test em LF e CRLF; navegador sem PATCH ao abrir).
- Cada edição do painel mostra "Propriedades atualizadas" com Desfazer. Se as propriedades mudaram depois, ele não sobrescreve: aponta Ctrl+Z e Versões.
- YAML quebrado ou campo técnico alterado na fonte fica no rascunho, com "Propriedades a revisar" no rodapé; a aba não fecha até corrigir ou desfazer.
- O topo do app sai só na tela Notas. Espaço, sincronização, busca e comandos, avisos, tema e preferências ficam no menu Kurisu; Nova nota fica no cabeçalho do explorador. Início, Grafo, Estatísticas, Lixeira e Flashcards mantêm o topo.
- Um valor recusado fica guardado por nota ao trocar de aba, com aviso no campo (fase 8). Recarregar a página ainda o descarta.
- Diferenças intencionais: menu ⋯, cápsula de formatação, barra inferior e botão flutuante no celular; os `#` do título aparecem só com o texto em foco.

## Fase 6 — painel direito (decisões)

- Medido em 992 px: painel x 774, largura 218, cabeçalho 44, primeira linha do Sumário y 90 com 32 px, como em `caderno.png`. Em 400 px, gaveta de 290 px com alvos de 44 px.
- A partir de 920 px fica ao lado do texto e a escolha (aberto, ferramenta) é guardada. Abaixo disso começa fechado e abre por cima; até 680 px é gaveta com fundo escurecido.
- Abrir a Kurisu não envia nada. As propostas abrem nos diálogos que já existiam (editar, marcar, aprovar), não no corpo estreito do painel.
- A proposta fica presa à nota em que foi pedida; o servidor confere o hash no aceite. Sem gravação confirmada, a proposta não é pedida.
- Links de saída vêm do texto na tela; nome repetido ou fora do espaço é resolvido no servidor. Relacionadas: mesma pasta e mesmas tags, sem as já ligadas.
- "Linkar todas" abre uma prévia por nota. O servidor linka todos os trechos de uma nota, então a escolha é por nota; para um trecho só, há o "Linkar".
- Margem de 16 px do texto passou a valer só até 480 px de coluna: com o painel aberto, a coluna do computador caía na regra do celular.

## Fase 7 — especiais (decisões)

- "Excalidraw (conflito …)": duas telas abriram o desenho juntas às 03:46 e cada uma gravou só por abrir, com 230 ms de diferença. A trava da F3 (só grava depois de um toque) resolve: dois navegadores ao mesmo tempo, nenhuma gravação.
- Editor ampliado: fica preso à nota e ao bloco de origem. Se a pessoa troca de nota, o código volta para a origem; se o bloco mudou, a janela continua aberta com o texto e um aviso. Fechar com mudança pergunta antes; Cancelar descarta.
- Crases dentro do código aumentam a cerca do bloco. Tab insere espaços, ou tabulação se o bloco já usa.
- Anexo entra na nota e no ponto em que foi colado, mesmo que a aba tenha mudado durante o envio.
- Desenho: gravar troca só o JSON, a lista de textos e as imagens novas; propriedades e seções do plugin ficam. Imagem colada vira anexo, em "Embedded Files" (formato do plugin).
- Desenho compactado pelo plugin (`compressed-json`): passou a abrir na fase 8.
- Com o foco no canvas, letras soltas e Ctrl+Z são do desenho; Ctrl+K e o modo foco continuam do app.
- Limite do ambiente: o servidor de teste não tem o depósito de anexos, então o envio foi simulado no navegador.
- Ao voltar para uma aba, o clique caía na linha de baixo: o editor ficava com a altura estimada do título. Agora mede de novo a cada troca.
- Esc no canvas: o Excalidraw consome a tecla sempre, então a tela cheia e o modo foco tratam o Esc antes dele, só quando não há nada em andamento no desenho.

## Fase 8 — responsivo, movimento e fidelidade (decisões)

- Perfil novo abre em letra lisa (conferido em perfil limpo). A serifa vista no portal é preferência salva naquele navegador.
- Medido em 992 px, em relação ao protótipo: H1 na mesma altura; parágrafo, divisor, H2, H3, listas e destaque até 2,5 px acima. Antes, o desvio passava de 55 px.
- A linha em branco do Markdown é o respiro entre blocos (0,55 da letra). Vale só no Caderno (`documentLayout`); os outros agentes não mudam.
- Larguras 320, 390, 639, 680, 681, 768, 919, 920, 1024, 1440 e 1920, claro e escuro: sem rolagem lateral. O painel encaixa em 920. Alvos de 44 px conferidos em 320, 390, 681 e 768. Zoom de 200% em 1440 e 1024.
- Gavetas no celular: o foco entra, Esc fecha e o foco volta ao botão.
- Movimento reduzido do sistema: durações zeradas e cursor sem piscar. Cursor normal intacto: 2 px, 80 ms, pulsação de 1.100 ms.
- Desempenho na versão de produção, com 10.036 notas em banco descartável: primeira árvore em 1,7 s (resposta de 1,9 MB), no máximo 49 linhas na página, pasta com 4.000 notas aberta em 163 ms, rolagem com mediana de 18 ms por quadro, p95 de 34 e pior de 73, busca em 329 ms.
- Desenho compactado: abrir não grava; editar regrava compactado, com origem, tema e elementos preservados (navegador e teste de ida e volta em LF e CRLF).
- `@pessoa` conferido no celular escuro e no computador claro. "/agente item" conferido com resposta de busca simulada: o banco de teste não tem as tabelas dos outros agentes.
- "Excalidraw (conflito …)" não se repete: abrir desenho não gera nenhuma gravação.
- Os `#` do título somem sem foco de propósito: sem foco não há o que editar. Com o cursor na linha, eles voltam.
- Ícone errado na aba: era a API do servidor de teste, iniciada antes do commit que informa o tipo. Com a API atual, código e desenho vêm certos.
- Limite: arquivo do plugin sem `tipo: desenho` nas propriedades continua abrindo como texto (regra da tela e do servidor).

## Revisão final (Prisma), 2026-12-23

| Achado | Status | Evidência |
|---|---|---|
| 1, 3, 4, 6, 7, 9 a 12, 14, 15 | Feito | commit d1430d6c; abas e toque em `fixture/conferir.cjs` |
| 2. Desfazer da propriedade depois do F5 | Feito | `test_kurisu_undo_db.py`, `KurisuProperties.test`, `conferir.cjs` |
| 5. Desenho com nome, propriedades, Aa e contagem | Feito | `KurisuDrawings.test`, `comparativo/desenho.png` |
| 8. Kurisu dentro do painel | Feito | `KurisuPanel.test`, `comparativo/kurisu.png` |
| 13, 16 | Divergência registrada | `refinamentos.md` |
| Guardrails | Feito | `undoCoverage.test` e `api.test` no CI; aba cortada e 44 px só em `conferir.cjs`, à mão (precisam de navegador) |
