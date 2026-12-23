# Spec 090 — Caderno da Kurisu · Especificação de implementação

**Estado** — experiência aprovada em protótipo, implementação pendente. Base consultada em `995483be`. O escopo é o espaço de notas de `/kurisu` no navegador e no aplicativo que usa a interface web.

**Objetivo** — abrir um arquivo diretamente na árvore, escrever com mais espaço útil e alternar entre documentos sem perder o ponto de leitura. A referência é a última versão **Kurisu — Experiência de escrita**, com as abas Primeiros Passos, Código e Excalidraw.

[Protótipo interativo](prototipo.html) · [Medidas, cores e 13 capturas](visual.md) · [Implementação, testes e entrega](implementacao.md)

![Referência principal de 992 px com as três áreas abertas](caderno.png)

## 1. Como usar esta especificação

1. Abra o arquivo HTML no navegador. Em uma interface Git que só exibe o código, abra o arquivo local do checkout. A reprodução interativa usa fontes e ícones de CDN. As imagens locais continuam disponíveis sem rede.
2. Reproduza o trajeto da seção 2. Compare com as capturas no mesmo tamanho, com as fontes carregadas. O HTML define composição, densidade, cores e interações demonstradas. O [guia visual](visual.md) resolve medidas e diferenças entre demonstração e produção.
3. Para persistência, atalhos, edição e segurança de dados, preserve os componentes reais e siga os requisitos abaixo. Uma função omitida no protótipo continua obrigatória. Antes de codificar, registre como acessar e testar cada função da versão de trabalho. Inclua funções adicionadas desde a revisão de base.
4. Quando houver conflito, a integridade das notas, acessibilidade, Desfazer e o Design System prevalecem. Registre no relatório de entrega qualquer desvio visual necessário, com comparação lado a lado e motivo.

**Decisões explícitas de Gustavo.** Árvore única, prévias em buscas e filtros, cores discretas nas pastas e hierarquia colorida no texto, propriedades editáveis com fonte original acessível, abas e painel direito, movimentos atuais e nenhuma perda funcional. O padrão novo da entrelinha é **1,5**, mantendo a barra de ajuste.

**Decisões de implementação adotadas nesta especificação.** A estrela representa a fixação já existente. O painel abre no Sumário em telas largas na primeira visita. Preferências explícitas têm prioridade sobre os novos padrões. As abas de exemplo servem à homologação. Nunca criar exemplos ou fixar notas na conta real.

## 2. Percurso que define a entrega

| Passo | Ação | Resultado observável |
|---|---|---|
| 1 | Em Arquivos, expandir 70 Documentação → Makima → 01 - Visão Geral | Canais de Acesso, Como Funciona na Prática, O que é a Makima e Primeiros Passos aparecem como irmãos dentro da pasta. A nota aberta continua no lugar. |
| 2 | Abrir Primeiros Passos | Uma aba ativa, caminho da pasta, nome, cinco propriedades, divisor e H1 coral. Nenhuma coluna de prévias entre árvore e nota. |
| 3 | Editar a propriedade ordem e alternar para YAML | Só o valor alterado muda. Desfazer restaura o valor e a representação anterior. |
| 4 | Digitar no segundo parágrafo, selecionar uma palavra e abrir outra nota | A seleção, o histórico, o rascunho e a rolagem da primeira nota são recuperados ao voltar. |
| 5 | Abrir Aa e arrastar a entrelinha de 1,5 para 1,8 | O texto se ajusta ao vivo, sem recriar o editor. Voltar ao padrão retorna a 1,5. |
| 6 | Clicar em um H3 do Sumário e abrir Conexões | A seção fica em evidência. Um vínculo abre a nota de destino em aba e permite voltar ao trecho anterior. |
| 7 | Abrir Kurisu e solicitar uma sugestão | A proposta corresponde à nota ativa. Nada é aplicado sem decisão do usuário. |
| 8 | Alternar entre código e desenho, entrar e sair de tela cheia | Os editores reais preservam conteúdo e ferramentas. Esc fecha primeiro a camada que está por cima. |
| 9 | Repetir a navegação no celular | Uma lateral por vez, acesso direto à nota e retorno à mesma posição da árvore. |

## 3. Histórias e requisitos funcionais

Todas as histórias abaixo são necessárias para a entrega final. P1 indica dependências críticas para a integridade do acervo e a navegação. P2 organiza a sequência de execução.

### H1 · P1 · Encontrar e abrir um arquivo

- **NAV-01** A lateral esquerda contém o cabeçalho Kurisu, criar nota, recolher pastas e ocultar lateral. Em seguida vêm Arquivos, Busca e Tags. Arquivos abre Favoritos recolhível e a árvore mista. Rodapé com acesso ao Caderno e total de notas do espaço ativo.
- **NAV-02** Pastas ordenadas pela preferência manual existente. Sem ordem definida, usar ordenação natural em pt-BR, com números. Dentro de cada ramo aparecem primeiro subpastas e depois arquivos ordenados pelo nome sem extensão. Raiz, pastas vazias e arquivos homônimos em pastas distintas funcionam. O caminho completo aparece no foco ou ao passar o ponteiro. A seleção combina fundo, contraste e peso de fonte.
- **NAV-03** Clicar na pasta alterna expansão e define o destino para criar ali. Clicar em arquivo abre imediatamente. O botão de nova nota usa a pasta explicitamente selecionada, ou a da nota ativa, ou a regra de criação atual do espaço. Menu contextual de pasta inclui nova nota, nova subpasta, renomear, mover, ordenar, definir espaço e excluir. Oferecer o mesmo acesso por teclado e toque. Preservar arrastar, soltar e validações de destino. Recolher tudo não fecha abas.
- **NAV-04** Abrir por URL, busca rápida, menção, grafo ou link expande somente os ancestrais necessários. Rolar o mínimo para revelar a seleção em Arquivos. Manter os demais ramos, filtro, consulta e rolagem de cada modo. Entrar em uma pasta por URL antiga deve revelá-la e preservar o filtro correspondente.
- **NAV-05** Busca e filtros substituem o conteúdo da lateral. Busca exibe trechos. Todas, Fixadas, Sem etiqueta e filtros por tag preservam as opções atuais de lista só com títulos ou prévias. Exibir estado vazio, ação para limpar filtro, carregamento e erro com nova tentativa. A nota aberta continua editável.
- **NAV-06** A estrela e Fixar/Soltar operam sobre a mesma propriedade. Um arquivo fixado aparece tanto na árvore quanto em Favoritos. Cada ocorrência abre o mesmo ID. Ao remover o último favorito, manter o cabeçalho recolhível. Excluir, restaurar, mover e trocar de espaço atualizam ambas as representações.
- **NAV-07** O cabeçalho Kurisu abre a navegação complementar do Caderno. Manter acesso ao Início, Hoje, Todas, Fixadas, Flashcards, Grafo, Estatísticas, Lixeira, Modelos, sincronização, espaços, preferências e troca de agente. Conservar a paleta de comandos. Ações recorrentes Hoje e Novo desenho também ficam no menu de criação junto de código, pasta e modelo. Clique principal em nova nota continua criando nota em uma ação.

### H2 · P1 · Trabalhar com várias notas

- **ABA-01** Uma aba por ID no espaço ativo. Abrir um arquivo novo acrescenta uma aba à direita e ativa. Reabrir um ID seleciona a aba existente. Renomear ou mover atualiza nome e caminho sem duplicar aba. A aba ativa fica visível mesmo com rolagem horizontal. Ícones distinguem texto, código e desenho.
- **ABA-02** Alternar preserva seleção, cursor, rolagem, estado do editor, histórico de desfazer/refazer, conteúdo digitado e estado de salvamento por ID. Uma resposta lenta de A nunca altera B. A barra apresenta o estado da nota visível. Aba com erro ou conflito mantém indicador acessível até resolução.
- **ABA-03** O X fecha só a aba. Fechar a ativa seleciona a vizinha à direita ou, na falta desta, à esquerda. Fechar a última mostra um estado vazio com Abrir nota e Nova nota. Oferecer Reabrir aba fechada. Uma alteração precisa estar salva ou protegida pela fila durável antes de descartar o estado em memória. Se isso falhar, manter a aba e oferecer nova tentativa.
- **ABA-04** Sincronizar aba ativa com a rota, Voltar e Avançar do navegador e botões da tela. Restaurar IDs e ordem na sessão do navegador por conta e espaço. Uma URL explícita vence a última aba. Descartar referências comprovadamente inválidas, sem excluir abas por falta de rede. Ao trocar de espaço, ocultar títulos, resultados e favoritos do espaço anterior.
- **ABA-05** Sem abrir uma segunda janela, permitir teclado na faixa de abas com setas, Home, End e Delete. Não capturar Ctrl+W do navegador. Preservar Ctrl+O, Ctrl+K, Ctrl+\\ e comandos atuais do editor. No modo foco ocultar abas e laterais. Na saída restaurar o arranjo anterior, inclusive uma lateral já oculta.

### H3 · P1 · Escrever e ajustar o texto

- **ESC-01** Superfície contínua. Ordem vertical fixa da composição — abas, ferramentas e caminho, área rolável da nota e rodapé. Nome do arquivo, propriedades e corpo rolam juntos. Nome sem extensão e primeiro H1 são distintos, inclusive quando iguais. Manter a regra atual de `follow_title`, a validação de nome e a atualização dos links.
- **ESC-02** Corpo em Markdown com edição visual em tempo real. Manter todas as extensões atuais. Cor e espaçamento são apresentação. Nunca inserir HTML de estilo, linhas em branco ou marcadores no arquivo para produzir a aparência. Respeitar cores explícitas já escritas pelo usuário.
- **ESC-03** Aa no rodapé abre os controles sobre o editor. Os mesmos valores aparecem nas preferências do Caderno. A alteração é imediata e persiste entre aberturas. Padrões e faixas estão no [guia visual](visual.md#4-aparência-e-movimento). Manter a tipografia inteligente, o estado da cápsula e o acesso a restaurar/desfazer ajustes.
- **ESC-04** Manter cursor deslizante, pulsação, seleção, animações, comportamento durante digitação e redução de movimento. Abrir um painel, atualizar propriedades ou mudar a largura preserva a posição lógica no texto. A largura de leitura continua limitada pelo espaço real, sem corte de conteúdo.
- **ESC-05** Preservar contador de palavras, meta opcional, status de salvamento, nova tentativa e alertas de conflito. Ações que não cabem na nova barra ficam no menu de ações da nota, acessível também em telas estreitas. O estado de erro nunca depende de abrir esse menu.

### H4 · P1 · Editar propriedades com segurança

- **YML-01** Mostrar os dados do bloco YAML inicial em linhas de ícone, chave, valor e remover. Botões para recolher, alternar fonte e adicionar. Manter a ordem do arquivo. Sem bloco inicial, oferecer Adicionar propriedade no menu e não reservar espaço vazio. Não criar YAML até confirmar o primeiro campo válido.
- **YML-02** Edição de chave e valor no local, reordenação via arraste ou teclado e remoção reversível. Enter confirma o campo, Esc cancela o rascunho, Tab avança. Impedir chave vazia ou duplicada com mensagem junto ao campo, sem descartar o texto pendente. Abrir YAML permite editar a fonte original e retornar à visualização estruturada.
- **YML-03** Tratar texto, número, booleano, data, data/hora, listas simples, tags e links internos. Mostrar data civil em DD/MM/AAAA e gravar AAAA-MM-DD sem conversão de fuso. Preservar fuso e precisão de datas com hora. Manter valores entre aspas como texto e não converter identificadores com zeros à esquerda. Manter `[[links]]` válidos no YAML.
- **YML-04** YAML incompleto, duplicado ou complexo sem representação segura permanece acessível na fonte. Desabilitar somente as transformações inseguras. Preservar comentários, espaços, aspas, delimitadores, finais de linha, campos desconhecidos e corpo fora da edição. Nunca substituir o bloco pela serialização do dicionário retornado pela API.
- **YML-05** Campos de vínculo entre agentes e identificadores técnicos de desenho, código ou nota vinculada seguem os contratos atuais. Exibi-los protegidos no formulário. Mudanças de vínculo passam pela ação própria. Uma modificação em fonte não pode burlar validações de integridade.
- **YML-06** Abertura, alternância de modo, recolhimento e navegação sem edição produzem zero escritas de nota. Uma edição confirmada equivale a uma operação de Desfazer. Sumário, tags, contagem, sugestões e navegação por seção devem permanecer corretos quando o bloco crescer ou diminuir.

### H5 · P2 · Consultar a nota sem sair da escrita

- **PAI-01** Um painel direito por vez. Ícones na ordem Sumário, Conexões, Kurisu e fechar. Manter a seleção da ferramenta ao trocar de aba, atualizando os dados para o novo ID. Carregamento independente do editor. Reabrir pelo botão da barra central.
- **PAI-02** Sumário deriva dos títulos reais H1–H3. Indentação, pontos coloridos e linha em destaque acompanham a rolagem. Clique navega para a ocorrência certa, inclusive em títulos repetidos. Ignorar exemplos em código e dados YAML. Nota sem título de seção tem estado vazio curto. Manter informações da nota acessíveis.
- **PAI-03** Conexões mostra backlinks com contexto, links de saída, menções sem vínculo, Linkar, Linkar todas e acesso ao grafo local. Agrupar relacionadas por pasta ou tag quando disponíveis, excluindo a própria nota e duplicatas. Ações em massa exigem prévia, aprovação e Desfazer.
- **PAI-04** Kurisu expõe Resumir, Extrair tarefas e Sugerir flashcards, com Sugerir links e Sugerir tags também acessíveis. Reaproveitar os fluxos reais de proposta, aprovação e Desfazer. O exemplo de perguntas do HTML é ilustrativo. Não prometer um novo serviço de chat. Nunca enviar conteúdo em segundo plano ao abrir a lateral. Preservar os limites de privacidade e o fluxo de consulta atual.
- **PAI-05** Na ausência de rede, mostrar indisponibilidade das ações dependentes de servidor. Não preencher resultados com exemplos. Se uma proposta terminar depois de mudar de nota, vinculá-la à origem e conferir a versão antes de aplicar.

### H6 · P1 · Preservar código, desenho e todo o acervo

- **ESP-01** Manter código em linha e blocos cercados no mesmo documento. Preservar colagem inteligente, cabeçalho, linguagem, título, copiar, números e destaque de linhas, recolher, atalhos de indentação e comentário, editor ampliado, salvar e cancelar. Recolher não edita a nota.
- **ESP-02** Um desenho abre o Excalidraw real. Preservar ferramentas, edição de elementos e textos, anexos, zoom, deslocamento, histórico, tela cheia, saída por Esc, formato e sincronização atuais. Não substituir o desenho por uma imagem, SVG ou quadro simplificado. Evitar atalhos concorrentes com o editor de texto. Em desenhos, Conexões continua na lateral.
- **ESP-03** A matriz de regressão em [implementacao.md](implementacao.md) é obrigatória. Cada recurso precisa de um caminho de acesso, teste e evidência. Um recurso sem equivalente acessível impede a entrega, mesmo com aparência idêntica à captura.

## 4. Critérios de aceite globais

- [ ] Todas as histórias passam com teclado, ponteiro e toque onde aplicável. O percurso principal cabe em uma seleção de arquivo depois de expandir a pasta.
- [ ] Todos os arquivos do conjunto de 2.500 e de 10.000 notas estão acessíveis. Conferir IDs, além das contagens, sem baixar corpos para montar a árvore.
- [ ] Nenhuma nota muda em percurso de leitura. Edições alternadas entre abas, conflitos, sincronização e retorno da fila offline não perdem texto nem aplicam alterações ao ID errado.
- [ ] Nenhuma ação nova que grave dados fica sem Desfazer. Erro, 409 e recarga não apagam a ação anterior. Se uma operação for realmente irreversível, exigir confirmação informando a consequência antes de executá-la.
- [ ] As 13 comparações de referência e a matriz de paridade são entregues com resultados. Divergências justificadas aparecem no relatório, nunca ocultas por atualização das imagens de referência.
- [ ] O usuário consegue conservar todos os ajustes manuais antigos e adotar o novo padrão de 1,5. A troca de tema, de aba ou de espaço não altera os arquivos.
