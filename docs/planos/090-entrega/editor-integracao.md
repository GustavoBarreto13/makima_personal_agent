# Spec 090 · Integração do documento e das abas

## Documento e aparência

- A superfície contínua já entra pelo `NoteWorkspace`. Mantenha `data-kurisu-caderno` e `appearanceStyle(prefs)` na raiz do workspace. Os tokens `--ds-notebook-*` são gerados a partir de `tokens.json` e seguem o tema do Design System. A coluna e o estilo editorial ficam em `notebookDocument.css`.
- O nome acima do documento vem do último segmento de `note.path`. Monte o cabeçalho `Properties` após o nome, antes do Markdown, seguindo [yaml-integracao.md](yaml-integracao.md). Mantenha a instância e a chave do `NoteEditor` estáveis ao ajustar aparência, painéis ou tema. A opção `highlightExamples` dá ao callout `EXAMPLE` sua apresentação do Caderno.
- `AppearanceButton` fica no rodapé. O painel desktop abre sob a barra central, à direita, e o móvel usa o portal do Caderno. Mantenha o rodapé fora do contêiner de rolagem do documento. O undo de aparência fica no mesmo objeto de preferências, em `appearanceUndo`. Um arraste grava mudanças ao vivo e registra a inversa do início do gesto. `usePrefs` preenche chaves ausentes antes de `migratePrefs` atualizar a versão.
- A tipografia e as cores mudam por CSS, sem recriar campos do CodeMirror. O cursor e a seleção continuam a usar o `drawSelection` existente de 1.100 ms. Os editores de seção, cartão e item usam seus próprios estilos.

## Faixa de abas

- Hidrate `loadTabs(sessionStorage, accountId, space)` apenas com uma identidade autenticada estável. A rota explícita deve prevalecer, aplicando `openTab` à nota da URL. Ao mudar de espaço, troque o estado da faixa antes de renderizar os títulos. `saveTabs` guarda ordem, aba ativa e referências de reabertura por ID; `clearTabSessions` limpa as três chaves da conta no logout.
- Resolva a lista `DocumentTab[]` com os metadados do índice daquele espaço. Passe `active`, `onActivate`, `onClose`, `onMove` e `onReopen` conforme o estado. Use um `idPrefix` estável e `panelId` para associar ao `tabpanel` visível, com `aria-labelledby={documentTabId(idPrefix, active)}`. Setas, Home e End movem foco; Enter ou Espaço ativam. Delete fecha, Alt+setas reordena quando o callback existe e o botão Reabrir aba fechada recupera a aba mais recente.
- A troca de nota e o fechamento passam pelo fluxo de gravação da Spec 090 §3.2. Proteja o rascunho da aba anterior antes de chamar `closeTab` ou disparar navegação. Mantenha o estado do editor por ID. Use `discardTabs` apenas para notas cuja ausência foi confirmada. Fechamento recusado deixa a aba na faixa e exibe o erro pelo workspace.
- `closeTab` escolhe a vizinha à direita ou, se faltar, à esquerda. Se a última fechar, o host abre o estado vazio e oferece foco à ação de abrir nota caso não haja acionador de reabertura. Quando a rota já tiver mudado pelo histórico do navegador, reflita a seleção sem criar outra entrada.
