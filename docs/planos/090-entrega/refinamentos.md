# Spec 090 — Refinamentos além do protótipo

Cada item segue a direção do pedido e não muda o arquivo da nota.

| Refinamento | Por quê | Onde |
|---|---|---|
| O botão de formatação ("T") mora no rodapé, ao lado do Aa; a cápsula só flutua quando aberta | Em telas médias o botão flutuante cobria palavras da nota | `NoteWorkspace.tsx`, `notebookDocument.css` |
| Todos os destaques (`> [!TIPO]`) usam a mesma caixa, com ícone e título na mesma linha | O protótipo só mostra o de exemplo. Cor e nome de cada tipo continuam | `livePreview.ts`, `notebookDocument.css` |
| A linha em branco do cursor não muda de altura quando há outra vazia ao lado | O texto não pula enquanto se escreve um parágrafo novo | `gapLines` em `livePreview.ts` |
| A seta da pasta gira, em vez de trocar de desenho | Movimento contínuo ao abrir e fechar | `explorer.css` |
| As linhas da árvore só surgem com fade quando a lista muda, não na rolagem | Com milhares de notas, rolar rápido piscava | `VirtualTree.tsx` |
| Filete e fundo da aba ativa trocam em 150 ms; a lateral some com fade ao ser ocultada | Antes eram cortes secos | `tabs.css`, `components.css` |
| Com "Reduzir animações", o cursor fica aceso, sem piscar | A duração quase zero virava tremor | `note-editor.css` |
| O ícone de desenho e de código aparece também na árvore | Reconhecer o arquivo antes de abrir | `Explorer.tsx` |
| Em coluna estreita, o caminho mostra as duas últimas pastas (com toque, só a da nota) | Antes viravam pedaços como "7… / M" | `notebookDocument.css` |
| No tablet com toque, todos os alvos têm 44 px, e Voltar, Avançar e tema entram também no Mais | A regra só valia no celular | `explorer.css`, `properties.css`, `NoteBar.tsx` |
