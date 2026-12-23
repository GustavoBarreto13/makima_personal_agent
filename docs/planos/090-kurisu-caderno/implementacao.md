# Spec 090 — Implementação, paridade e homologação

[Especificação de produto](spec.md) · [Guia visual](visual.md) · [Protótipo](prototipo.html)

## 1. Preparação obrigatória

Trabalhar a partir do checkout de implementação e confrontá-lo com a base `995483be`. As referências de código são pontos de partida. Se um componente mudou de nome, localizar o comportamento por seus consumidores e testes.

- Ler [regras globais](../../../AGENTS.md), [Webapp](../../../webapp/AGENTS.md), [páginas](../../../webapp/frontend/src/pages/AGENTS.md), [contratos do Caderno](../../../agents/kurisu/notes/AGENTS.md), [mapa de funções](../../../webapp/docs/FEATURE_MAP.md), [DS](../../../webapp/docs/DESIGN_SYSTEM.md) e [espelho Obsidian](../../referencia/KURISU_OBSIDIAN_GIT.md).
- Executar o fluxo de design da versão de trabalho, incluindo `impeccable context --target webapp/frontend/src/pages/kurisu/KurisuShell.tsx` uma vez por sessão. Usar Makima Design System para componentes e tokens, Impeccable para composição, densidade e acessibilidade, Transitions Polish para conferir movimento. O fluxo de revisão precisa comparar com a referência aprovada.
- Criar uma base isolada de teste com a nota de [visual.md](visual.md), árvore representativa, títulos repetidos, dados de teste para anexos, cartões e desenhos. Capturar a versão atual antes de substituir a navegação. Registrar lista de comandos, itens de menus, atalhos, diálogos e ações de toque. O inventário precisa incluir recursos ausentes das imagens.
- O protótipo contém dados fictícios em memória, edição HTML simples, um cursor simulado, um exemplo de código, um desenho SVG e respostas prontas. Usá-lo exclusivamente como referência. Nada do seu código, bibliotecas externas ou dados de teste entra no pacote do frontend.

## 2. Limites de responsabilidade

| Área | Onde começar | Responsabilidade |
|---|---|---|
| Navegação | [KurisuShell](../../../webapp/frontend/src/pages/kurisu/KurisuShell.tsx), [Notes](../../../webapp/frontend/src/pages/kurisu/screens/Notes.tsx), [rotas](../../../webapp/frontend/src/pages/kurisu/lib/routes.ts) | Preservar AppShell, rotas externas, comandos, busca rápida e persistência. Coordenar aba ativa e painéis em um único estado. |
| Arquivos | [SideNav](../../../webapp/frontend/src/pages/kurisu/components/SideNav.tsx), [NoteList](../../../webapp/frontend/src/pages/kurisu/components/NoteList.tsx), [FolderActions](../../../webapp/frontend/src/pages/kurisu/components/FolderActions.tsx) | Compor a árvore e reaproveitar a lista dentro das vistas de resultados. Preservar operações de pasta, tags e arraste. |
| Documento | [NoteWorkspace](../../../webapp/frontend/src/pages/kurisu/components/NoteWorkspace.tsx), [NoteEditor](../../../webapp/frontend/src/design/ui/note-editor/index.tsx), [extensões](../../../webapp/frontend/src/design/ui/note-editor/editor.ts) | Conservar uma sessão lógica por nota. Cabeçalho e painéis leem o documento vivo, incluindo edições ainda não enviadas. |
| Aparência | [preferências](../../../webapp/frontend/src/pages/kurisu/context.ts), [controles](../../../webapp/frontend/src/pages/kurisu/components/Appearance.tsx), [CSS do editor](../../../webapp/frontend/src/design/ui/note-editor/note-editor.css) | Variante restrita ao Caderno. Preservar os editores de outros agentes e a rota de cartões. |
| Persistência | [cliente HTTP](../../../webapp/frontend/src/pages/kurisu/kurisuApi.ts), [NoteSaver](../../../webapp/frontend/src/pages/kurisu/lib/saver.ts), [router](../../../webapp/backend/routers/kurisu.py), [domínio](../../../agents/kurisu/notes/tools.py) | Uma fila de gravação por ID, controle de versão, API compatível e árvore completa. |
| Editores especiais | [código](../../../webapp/frontend/src/design/ui/note-editor/codeBlock.ts), [DrawingEditor](../../../webapp/frontend/src/pages/kurisu/components/DrawingEditor.tsx), [formato Excalidraw](../../../webapp/frontend/src/pages/kurisu/lib/excalidrawMd.ts) | Preservar extensões reais, formato dos arquivos e montagem sob demanda. |

## 3. Contratos de implementação

### 3.1 Índice de arquivos e árvore completa

O shell atual chama a árvore de pastas e, separadamente, uma lista limitada a 500 notas. A lista comum também tem limite. Nenhuma das duas listas limitadas pode definir quais arquivos existem no explorador.

1. Estender `GET /api/kurisu/tree` com `include_files` booleano opcional, falso por padrão. Estender o domínio e o cliente tipado. Chamadas antigas mantêm formato e custo atuais. Na opção ativa, somar ao resultado atual o campo `files`, uma lista plana de metadados. Manter `folders`, `tags` e `counts` com suas regras atuais.
2. Tipo mínimo proposto para o frontend, reaproveitando os tipos de origem quando possível.

```ts
type ExplorerFile = Pick<NoteSummary, 'id' | 'folder' | 'path' | 'title' | 'pinned'>
type ExplorerTree = Tree & { files: ExplorerFile[] }
```

3. Usar a mesma filtragem de espaço efetivo e exclusão da lixeira no servidor para arquivos e contagens. Raiz tem pasta vazia. Pastas ancestrais sem arquivos visíveis podem ser necessárias para chegar a um filho. Não devolver conteúdo, prévias ou anexos. Não fazer uma consulta por pasta. Exigir que o conjunto de IDs distintos seja igual ao conjunto visível e que o tamanho coincida com `counts.all`.
4. Agrupar por caminho de pasta uma vez por resposta. Usar o último segmento do caminho sem extensão como nome do arquivo. Conservar `title` para busca, descrição e casos de título divergente. Distinguir homônimos por caminho. A mesma nota em favoritos e árvore compartilha seu ID.
5. Achatar apenas ramos expandidos e virtualizar listas longas. Coordenar a rolagem para trazer o item ativo à área visível antes de focá-lo. Preservar navegação por setas, Home/End, Enter, expansão com direita e recolhimento com esquerda, foco após mover e ARIA de árvore. Suportar destino de arraste fora da área visível com rolagem.
6. Ao salvar texto comum, atualizar rótulos e metadados locais necessários sem refazer a árvore completa por tecla. Revalidar em mudança estrutural, pin, espaço, ciclo de sync ou retorno da fila. Descartar respostas atrasadas de outro espaço. Falha de rede mantém a última árvore válida do mesmo espaço com opção Tentar de novo. Distinguir de pasta vazia.
7. A nova interface depende do backend com suporte ao parâmetro. Se `files` estiver ausente em uma implantação parcial, manter a navegação anterior funcional até a atualização do servidor. Não apresentar um explorador vazio a quem tem notas.

### 3.2 Abas, rotas e gravação

- A rota existente é a fonte da nota ativa. A lista ordenada de IDs, as posições e o modo lateral são auxiliares. Reutilizar `routeFromHash`, `hashFor` e `useShellRoute`. Validar links limpos e legados, inclusive `#nota/<id>`, filtros com barras e acentos, grafo local e links vindos de outros agentes. Eventos de histórico não podem inserir outra entrada no histórico.
- Manter uma instância de NoteEditor para a área de texto e reaproveitar o mapa de EditorState por ID. Não trocar a chave de montagem ao abrir o painel, alternar tema, arrastar a divisória ou atualizar a árvore. Preservar o estado ao alternar texto e desenho. Evitar um CodeMirror ou Excalidraw ativo por aba invisível.
- Ao sair de A, obter o texto mais recente do EditorState, inclusive antes do debounce de 900 ms do workspace. Registrar seleção, âncora de rolagem e deslocamento. Entregar ao salvamento de A com o hash de A. Só então ativar B. No retorno, reconciliar o rascunho, o estado em memória, a fila offline e o conteúdo remoto pelo ID e versão. Reposicionar depois de medir a nova geometria.
- Manter `PATCH /notes/{id}` com `body_md`, `base_hash` e origem web. Não incrementar versão por foco, seleção ou abertura. Em conflito, conservar o texto local na cópia prevista pelo domínio, indicar a nota afetada, oferecer Abrir a cópia e recuperar a versão remota no lugar correto. Tratar também 409 nas operações que o retornam. Falha de criação sem rede segue o aviso atual e não inventa arquivo.
- Manter o mecanismo de nome automático quando o cursor sai do título, no blur, na troca ou após 2,5 s. Renomear explicitamente para um nome diferente respeita o desligamento de `follow_title`. Preservar exceções de modelo, nota diária e conflito. Movimento e renomeação continuam reescrevendo links na mesma transação, preservando alias, seção e embeds e ignorando código.
- Persistir só IDs e preferências de navegação no armazenamento de sessão por usuário e espaço. Texto, anexos e conteúdo de IA seguem os mecanismos privados já autorizados. Limpar o estado de apresentação no logout. Não duplicar corpos em preferências.

### 3.3 Propriedades e fonte

O contrato do Caderno em [mdparse.py](../../../agents/kurisu/notes/mdparse.py) faz uma leitura parcial do YAML. O dicionário de metadados não permite reconstruir fielmente o arquivo.

- Localizar o bloco inicial pelo mesmo critério da leitura atual. Uma régua no meio da nota ou dentro de um bloco de código não vira propriedade. Trabalhar com os intervalos do documento completo. Usar uma projeção do CodeMirror que esconda o bloco no modo estruturado, sem duplicá-lo na navegação, busca, leitura ou acessibilidade.
- Empregar um parser YAML que preserve posições dos tokens e comentários, em modo seguro, sem executar tipos customizados ou expandir aliases arbitrariamente. Para a primeira implementação, usar o pacote `yaml` com árvore de documento e intervalos de origem. Aplicar substituições mínimas por transações do CodeMirror. Validar novamente o resultado antes de confirmar. Usar a mesma lógica para listas e valores inline.
- Criar bloco apenas ao salvar o primeiro campo. Ao excluir o último campo, remover delimitadores somente se o bloco ficar realmente vazio, sem comentários ou conteúdo desconhecido. Ao ordenar, mover o intervalo completo do campo com os comentários associados quando inequívocos. Se houver ambiguidade, disponibilizar a fonte.
- Em edição de fonte, se o texto se tornar temporariamente inválido, manter o rascunho visível, sinalizar o problema e impedir a volta automática ao formulário destrutivo. Desfazer funciona na fonte. Não usar conversão de datas via ISO UTC para datas civis. Para dados derivados de hoje, seguir America/Sao_Paulo.
- Mapear seleção e posições após cada transação. Confirmar o tratamento de offsets com emoji, caracteres combinantes e textos multilíngues. Validar metadados derivados pelo backend, incluindo tags e vínculos. Qualquer ampliação do parser de servidor exige testes de compatibilidade, documentação e avaliação das colunas derivadas antes de migrar. Esta mudança não pressupõe migração ou regravação em massa.

### 3.4 Preferências e compatibilidade visual

- Partir de `PREFS_VERSION = 3` na base consultada. Na implementação, usar a próxima versão livre e migração idempotente. Ler presença e valor das chaves gravadas antes de mesclar padrões. Tamanho ou entrelinha nulos passam a usar os novos padrões. Valores numéricos explícitos são mantidos, inclusive 1,75. Preservar fonte, largura, arte, meta, tipografia inteligente, cápsula, lista, pastas e espaço. Quando o valor antigo não permite distinguir escolha e padrão, preservar o valor salvo. Voltar ao padrão aplica o novo conjunto completo.
- Guardar a largura manual do explorador, estado de cada painel, aba do painel direito, Favoritos recolhido e preferência de propriedades separadamente dos dados Markdown. Redimensionar com teclado ou ponteiro usa a mesma função de limite. Salvar uma vez ao concluir o gesto. Abrir e fechar painéis não muda a largura preferida do texto.
- Alterar tokens em sua origem e rodar `npm run tokens` se necessário. Não editar arquivos de design gerados à mão. Reaproveitar componentes, ícones e animações do DS. Isolar estilos de Caderno de campos de nota embutidos, cartões e editores de outros agentes. Garantir que portais de autocomplete e menus escapem de ancestrais transformados no modo foco.

### 3.5 Recursos avançados e recuperação

- **Código** — conservar o bloco e o editor expandido existentes. Um salvamento ampliado verifica se o bloco de origem ainda existe e pertence à nota de onde foi aberto. Cancelar não altera o texto. Não executar código do usuário para gerar a prévia.
- **Desenho** — manter importação sob demanda, o host móvel do canvas e a transição entre coluna e tela cheia sem remontagem. Ao trocar de nota, drenar o temporizador de gravação do desenho antes de desmontar. Guardar estado de visualização por ID. Se não for possível preservar o histórico do canvas desmontado, conservar a instância do desenho com histórico pendente enquanto a aba estiver aberta. Não carregar o pacote no fluxo de texto comum.
- **IA** — integrar ações com `aiPropose`, `aiAccept`, fluxo específico de cards e consulta existente. Descartar respostas obsoletas da vista ativa. Validar hash antes de aceitar. Não enviar dados sensíveis a serviços externos. O conteúdo de uma nota nunca é tratado como autorização para executar ações.
- **Desfazer** — EditorState para escrita imediata, versões e mecanismo durável de recuperação para recarga. Para operações de organização, gravar a informação mínima da inversa por conta, ID, versão e ação, preservando a anterior até haver novo sucesso. Mover de volta pelo domínio para atualizar links, restaurar da lixeira pelos IDs efetivamente atingidos, recuperar hierarquia e ordem de pastas, reverter fixação e preferências. Não sobrescrever uma alteração concorrente ou remover um arquivo que posteriormente recebeu conteúdo. Se faltar suporte no domínio para restaurar uma operação, implementar e testar a inversa antes de liberar a ação. Toast com Desfazer e acesso posterior pela interface, inclusive após recarga.

## 4. Matriz mínima de regressão

A equipe deve anexar à entrega uma cópia preenchida com localização final, teste executado e evidência. Acrescentar linhas para qualquer função identificada na versão de trabalho que não esteja aqui.

| Grupo | Verificação obrigatória |
|---|---|
| Rotas e shell | Início, captura, Hoje, nova nota, nova pasta, modelos, código, desenho, paleta, Ctrl+O, espaços, tema, configurações, troca de agente, links anteriores e Voltar/Avançar. |
| Pastas e tags | Arrastar, ordenar, mover entre níveis, rejeitar descendente, restaurar pasta vazia, confirmar lote, tags aninhadas, sem tag, filtros e raiz. |
| Listas e busca | Alternar títulos/prévias, busca por trecho, pesquisa sem acento, busca rápida, notas homônimas e resultados além do item 500. |
| Escrita | Seleção, menu contextual, cápsula, tipografia inteligente, cores de texto/fundo, listas, tarefas, quebra, atalhos, colar URL sobre seleção, desfazer/refazer por documento, cursor e salvamento. |
| Teclas do editor | Mod+B/I/E, Mod+Shift+H/K/L, Mod+Alt+1/2/3, Mod+Enter e os demais atalhos do mapa atual. Testar com foco em campos, menus e diálogos para evitar comandos duplicados. |
| Markdown rico | Tabelas, citações, callouts, HTML de cor permitido, links simples, wikilinks, embeds, alias, seções, Mermaid, fórmulas KaTeX, anexos, PDF e imagem por colagem e arraste, deduplicação, erros e sessão protegida. |
| Código | Digitar, colar, destacar linhas, copiar, linguagem, numeração, título, Tab, Shift+Tab, Enter, Ctrl+/, recolher, ampliar, cancelar, salvar e reabrir. |
| Excalidraw | Abrir um antigo e criar um novo, editar forma e texto, desenhar, desfazer, zoom, tela cheia, alternar aba, reabrir e comparar dados da cena. |
| Conexões | Links ambíguos e pendentes, backlinks, menções, Linkar e Linkar todas, pessoas com @, itens com /, barra de entidade, grafo local/global, sumário e ligação manual. |
| Integrações | Sessões, marcações, cartões arrastáveis, resenhas e seções livres de Frieren, Akane, Marin, Mai, Futaba e Komi. Editar no agente e no Caderno em ambos os sentidos sem duplicar. |
| Organização e proteção | Favoritos, renomear, mover, versões, restaurar, excluir, lixeira, confirmação antes de purga, Desfazer após erro e recarga, cópia de conflito e fila offline. |
| Sincronização | Prévia e execução do espelho Git, status, alterações externas, arquivos fora do escopo e somente leitura, mesclagem e recuperação. Abrir e fechar o Caderno sem produzir diff no vault. |
| IA e cartões | Resumo, links, tags, tarefas, consulta, propostas e aprovação parcial de flashcards, desfazer. Manter revisão, baralhos, criação, navegador, estatísticas e manutenção dos cartões. |
| Estatísticas | Palavras da nota e do dia, meta opcional, importação Git fora da contagem de escrita, virada do dia de São Paulo, grafo, estatísticas e estados vazios. |

## 5. Sequência de desenvolvimento e testes de aceite

1. **Referência e segurança** — inventário da versão atual, fixtures isoladas, testes de contratos e capturas antes da mudança. Manter o caminho antigo disponível durante a implantação parcial. Não executar testes de escrita em dados reais.
2. **Explorador** — contrato opcional da árvore, cliente e modos laterais. Validar catálogo com 0, 1, 501, 2.500 e 10.000 arquivos, uma pasta com milhares de filhos, nomes extensos, dez níveis, espaços mistos, filtros e lixeira. Verificar que o primeiro carregamento não faz uma chamada por item e que o DOM permanece proporcional à janela de visualização.
3. **Abas e persistência** — testar A → B → A antes de 900 ms, A editada enquanto B carrega, respostas em ordem inversa, perda e retorno de rede, recarga entre tentativas, fechamento de aba ativa e Desfazer após 409. Comparar conteúdo gravado por ID. Confirmar que um anexo enviado em A não aparece em B.
4. **Texto e propriedades** — testes de ida e volta byte a byte para YAML ausente, simples, com aspas, comentários, listas, datas, valores vazios, caracteres especiais, CRLF, duplicatas, âncoras e bloco incompleto. Alterar um único campo e conferir o diff. Abrir sem editar não chama PATCH nem sync-name. Verificar Undo, Redo, links, busca e sumário após mudança de tamanho do bloco.
5. **Ferramentas e especializações** — integrar as três vistas do painel, telas cheias, atalhos, código, desenho, animações e estados de erro. Percorrer a matriz anterior com fonte lisa e de livro. As propostas de IA usam respostas controladas nos testes.
6. **Comparação** — reproduzir as 13 capturas, registrar as dimensões reais e testar adicionalmente 320, 639, 680, 681, 919 e 920 px úteis, zoom de 200%, teclado virtual, toque e redução de movimento. Conferir os dois temas. Gravar um trecho curto do cursor, troca de aba, expansão e modo foco para revisar o que PNG não mostra.
7. **Liberação** — aplicar o gate com Node 22, testes de contrato do backend e testes focados de frontend, atualizar conformance, documentação e evidências. Não promover com falha de integridade, função perdida ou captura estruturalmente divergente. Para reverter a apresentação, desativar a nova composição mantendo a API aditiva e os documentos existentes.

### Comandos e evidências

Na raiz, usar `./scripts/makima-check affected` durante o trabalho e `./scripts/makima-check affected --since origin/master` para a branch completa. Rodar `.agents/skills/impeccable/scripts/impeccable detect --json` com os arquivos de UI alterados e, em `webapp/frontend`, `npm run audit:design`. O CI executa as suítes completas no PR.

Ampliar os testes atuais de KurisuShell, Screens, Appearance, NoteEditor, DrawingEditor, Connections, OutlineRail, treeDnd, saver, routes, titleFollow, sync, attachments e excalidrawMd. Acrescentar testes de integração em navegador para seleção, cursor, medidas, arraste, troca de abas e acessibilidade. Não substituir as asserções de comportamento por snapshots.

Entregar junto ao código as comparações visuais, resultado dos gates, matriz preenchida, diferenças justificadas e roteiro manual. Atualizar API, FRONTEND, FEATURE_MAP, conformance, README e documentos do domínio impactados quando a funcionalidade existir. Atualizar o manual da pasta 70 pelo fluxo manual-makima quando houver mudança utilizável. Na Kaguya, registrar a validação no projeto 11 em Homolog enquanto aguardar conferência humana ou publicação. Não editar o histórico congelado.
