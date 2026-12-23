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
| Editar uma propriedade entra em "Desfazer ações recentes", separada do texto digitado na mesma gravação | A volta não some com o aviso nem com o F5, e não leva embora o que foi escrito | `agents/kurisu/notes/tools.py`, `saver.ts`, `NoteWorkspace.tsx` |
| O nome do desenho é um campo: Enter renomeia, Esc desiste | Desenho não tem `# Título` para conduzir o nome | `DrawingName.tsx` |
| A resposta da Kurisu espera no painel ao trocar de ferramenta | Dá para consultar o Sumário sem perder a proposta nem o resumo editado | `panel/ReplyFrame.tsx` |
| Mensagem com nome de variável de ambiente nunca chega à tela, em nenhum agente | Não ajuda quem usa; o detalhe fica no console e no log | `lib/api.ts` |

## Divergências intencionais (revisão final)

| Achado | Decisão |
|---|---|
| 13. Ordem dos Favoritos | Fica por nome: previsível e sem coluna nova no banco |
| 16. "Sobre a nota" no Sumário | Fica: a PAI-02 pede as informações da nota acessíveis |
| 5. Desenho | O quadro traz o Excalidraw real, com as ferramentas dele. O Desfazer do traço é o do próprio Excalidraw. Texto escrito acima dos dados continua no arquivo, mas não aparece na tela |
| 5. Desfazer uma propriedade do desenho | O canvas recomeça com a versão do servidor: o desenho fica igual, o histórico interno do Excalidraw zera |
| 6. Caminho no celular (até 430 px) | Só a pasta da nota: dois alvos de 44 px não cabem ao lado de estrela, Desfazer e tema |
| 8. `kurisu.png` | A resposta na captura é simulada pelo roteiro (o ambiente de teste não tem chave de IA) |
