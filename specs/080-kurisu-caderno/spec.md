# Feature Specification: Caderno da Kurisu

**Feature Branch**: `080-kurisu-caderno`

**Created**: 2026-12-03

**Status**: Draft

**Input**: Um caderno de anotações de verdade como página da Kurisu: editor de Markdown no estilo Obsidian/Bear, notas organizadas em pastas (principal) e `#tags` (secundário), links entre notas, espelho nos dois sentidos com o vault do Obsidian, anexos, IA da Kurisu e integração com os agentes — a nota da Kurisu passa a ser a fonte do texto de resenhas e anotações da Frieren, Akane, Marin, Mai e Komi. Violet, Kaguya e Yato ficam de fora. O protótipo do editor foi aprovado na aba "Caderno (editor)" do `/design`.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Escrever e organizar notas num caderno meu (Priority: P1)

Abro a página da Kurisu, crio uma nota, escrevo em Markdown vendo o texto já formatado (os marcadores somem quando o cursor sai da palavra) e guardo a nota numa pasta. Encontro notas pela árvore de pastas, pelas `#tags` ou pela busca, volto a versões antigas e recupero o que apaguei.

**Why this priority**: sem isso não existe caderno. É a menor entrega que já tem valor sozinha, e as outras histórias se apoiam nela.

**Independent Test**: criar uma nota em `Faculdade/Cálculo/`, escrever títulos, lista de tarefas, tabela e `#tags`, recarregar a página e ver tudo no mesmo lugar; buscar uma palavra do texto e achar a nota; apagar e restaurar da lixeira; voltar a uma versão anterior.

**Acceptance Scenarios**:

1. **Given** o caderno vazio, **When** crio uma nota e digito texto, **Then** o texto é salvo sozinho em poucos segundos, sem botão de salvar, e continua lá após recarregar a página.
2. **Given** uma nota com `**negrito**`, `==marca-texto==`, lista de tarefas e `#projetos/editor`, **When** o cursor está fora desses trechos, **Then** os marcadores de sintaxe ficam escondidos e a tag aparece como pílula clicável; **When** o cursor entra no trecho, **Then** a sintaxe reaparece.
3. **Given** notas em várias pastas, **When** clico numa pasta, **Then** a lista mostra as notas dela e das subpastas; **When** clico numa `#tag`, **Then** a lista mostra as notas com essa tag ou subtags.
4. **Given** uma nota editada várias vezes, **When** abro o histórico e escolho uma versão antiga, **Then** o texto volta a ela sem perder a versão atual (que entra no histórico).
5. **Given** uma nota apagada, **When** abro a lixeira, **Then** vejo a nota e posso restaurá-la na mesma pasta.
6. **Given** a tela do celular, **When** abro o caderno, **Then** navego pastas → lista → nota em telas sucessivas e a barra de formatação fica acima do teclado.

---

### User Story 2 - Ligar ideias com links e backlinks (Priority: P2)

Em qualquer nota, digito `[[` e escolho outra nota; o link aparece formatado e abre a nota ao clicar. Em cada nota vejo quem aponta para ela (backlinks) e menções ao título que ainda não viraram link. Digitar `@` cita uma pessoa da Komi e `/` cita um item de outro agente (tarefa, livro, filme…).

**Why this priority**: é o que faz um caderno virar uma base de conhecimento, e prepara o terreno para a integração com os agentes.

**Independent Test**: criar duas notas, ligar uma à outra com `[[`, abrir a segunda e ver a primeira nos backlinks; renomear a segunda e ver o link da primeira continuar funcionando.

**Acceptance Scenarios**:

1. **Given** uma nota A que contém `[[Nota B]]`, **When** abro a nota B, **Then** A aparece na lista de backlinks com o trecho em que B é citada.
2. **Given** um link para uma nota que não existe, **When** clico nele, **Then** a nota é criada com aquele título e abre pronta para escrever.
3. **Given** a nota B referenciada por várias notas, **When** renomeio B ou a movo de pasta, **Then** todos os `[[links]]` que apontam para ela são atualizados e nenhum fica quebrado.
4. **Given** o texto "Nota B" escrito sem link em outra nota, **When** abro B, **Then** essa menção aparece em "menções sem link" com opção de transformá-la em link.
5. **Given** que escrevo `@Bia`, **When** escolho a pessoa no menu, **Then** o nome vira um chip e a nota passa a aparecer na Memória dessa pessoa na Komi.

> **Decisões da fatia 2 (04/12/2026):** o `[[link]]` aponta para o **nome do arquivo** (como no Obsidian); o **`# Título` conduz o arquivo** — mudar o título renomeia o arquivo sozinho
> (quando o título "assenta") e reescreve os links das outras notas; a nota do dia é `Notas do dia/AAAA-MM-DD.md`, separada do diário da Violet; modelos são notas comuns da pasta `Modelos/`
> (`{{title}}`, `{{date}}`, `{{time}}`); o grafo fica para o fechamento (T068).

---

### User Story 3 - Resenhas e anotações dos agentes vivem no Caderno (Priority: P2)

Na página de um livro (Frieren), filme (Akane), anime (Marin), série (Mai) ou pessoa (Komi), a seção de resenha ou anotações mostra o texto e abre o mesmo editor do Caderno. O texto é, de fato, uma nota da Kurisu (pasta `Livros/`, `Filmes/`, `Animes/`, `Séries/`, `Pessoas/`), com uma nota por item e as sessões (vezes que li ou assisti) como seções datadas. Nas marcações coloridas dos livros, cada trecho vira uma citação na nota. O que já existia é migrado sem perda.

**Why this priority**: é a decisão central do dono: tudo que exige escrever, fora Violet, Kaguya e Yato, usa o editor do Caderno. Depende da P1 e da P2 (vínculo com pessoas e itens).

**Independent Test**: escrever uma resenha na página de um livro, abrir o Caderno e achá-la em `Livros/`; editar a nota no Caderno e ver a resenha atualizada na página do livro; pedir pelo Hermes "resenha do livro X: …" e ver o texto na nota.

**Acceptance Scenarios**:

1. **Given** um livro sem resenha, **When** escrevo a primeira linha na seção "Resenha" da página do livro, **Then** é criada a nota `Livros/<Título>.md` ligada a esse livro e a resenha aparece nas duas telas.
2. **Given** a nota de um filme com uma seção `### 20 de nov. · cinema`, **When** salvo, **Then** a sessão daquela data no Diário da Akane passa a ter esse texto; e se eu editar o texto da sessão pelo Diário, a seção na nota muda.
3. **Given** um livro com marcações coloridas, **When** abro a nota dele, **Then** cada marcação aparece como citação com a cor e a página, e uma marcação nova criada na página do livro aparece na nota.
4. **Given** que o Hermes (Telegram/WhatsApp) recebe "anota: gostei do episódio 12 de Frieren", **When** a ação é concluída, **Then** o texto é acrescentado na seção de sessões da nota do anime, criada se não existir.
5. **Given** que removo uma seção de data da nota, **When** salvo, **Then** a sessão correspondente no agente não é apagada sem eu confirmar.
6. **Given** que a nota e o campo do agente foram editados ao mesmo tempo em lugares diferentes, **When** os dois chegam, **Then** nada é sobrescrito: fica uma cópia de conflito e sou avisado.
7. **Given** um item cuja resenha já existe hoje no agente, **When** a migração roda, **Then** cada resenha vira a nota do item, com as sessões nas seções certas, e o texto antigo continua legível pelo agente.

---

### User Story 4 - Espelho com o Obsidian (Priority: P3)

Minhas notas ficam espelhadas numa pasta de arquivos `.md` num repositório Git; o Obsidian no computador abre essa pasta. O que escrevo no caderno aparece no Obsidian e o que edito no Obsidian volta para o caderno, sem eu precisar exportar ou importar à mão.

**Why this priority**: dá a saída do cadeado (os dados nunca ficam presos) e permite usar o Obsidian quando quiser. Não bloqueia o uso diário.

**Independent Test**: criar uma nota no caderno e vê-la como arquivo no repositório em até 5 minutos; editar o arquivo e ver a mudança no caderno no mesmo prazo.

**Acceptance Scenarios**:

1. **Given** o espelho ligado, **When** crio ou edito uma nota, **Then** o arquivo `.md` correspondente (mesma pasta, mesmo nome) aparece ou muda no repositório em até 5 minutos.
2. **Given** um arquivo editado no Obsidian, **When** o espelho roda, **Then** a nota correspondente é atualizada no caderno.
3. **Given** que a mesma nota mudou nos dois lados desde a última sincronização, **When** as mudanças tocam trechos diferentes, **Then** elas são combinadas; **When** tocam o mesmo trecho, **Then** a versão do outro lado vira "Nota (conflito AAAA-MM-DD HHmm)" e sou avisado.
4. **Given** a primeira sincronização, **When** aponto o repositório de um vault existente, **Then** todas as notas e pastas dele são importadas.
5. **Given** arquivos de configuração do Obsidian (`.obsidian/`), **When** o espelho roda, **Then** eles são ignorados.

---

### User Story 5 - Anexos e imagens nas notas (Priority: P3)

Colo ou arrasto uma imagem ou PDF numa nota; ele é guardado, aparece embutido no texto e é entendido pelo Obsidian pelo mesmo caminho.

**Why this priority**: notas reais têm imagens e PDFs, mas o caderno funciona sem isso.

**Independent Test**: colar uma imagem numa nota, recarregar e vê-la no lugar; abrir o arquivo espelhado no Obsidian e vê-la lá também.

**Acceptance Scenarios**:

1. **Given** uma imagem copiada, **When** colo na nota, **Then** ela é enviada, aparece embutida e o texto ganha `![[anexos/…]]`.
2. **Given** um arquivo acima do limite ou de tipo não aceito, **When** tento anexar, **Then** recebo uma mensagem clara e a nota não muda.
3. **Given** um anexo, **When** alguém sem sessão tenta abrir o endereço dele, **Then** o acesso é negado.

---

### User Story 6 - Perguntar à Kurisu sobre minhas notas (Priority: P3)

Pergunto "o que escrevi sobre foco este mês?" e a Kurisu responde com citações que abrem as notas de origem. Sobre uma nota ou seleção, peço resumo, sugestão de links, sugestão de tags ou extração de tarefas; ela propõe, eu aceito ou descarto.

**Why this priority**: é o diferencial de ter a Kurisu no caderno, mas só faz sentido com notas suficientes e depende de P1 e P2.

**Independent Test**: com dez notas escritas, perguntar algo que está numa delas e receber resposta citando a nota certa; aceitar uma sugestão de tag e vê-la aparecer no texto.

**Acceptance Scenarios**:

1. **Given** notas que falam do tema, **When** pergunto sobre ele, **Then** a resposta cita as notas usadas e cada citação abre a nota.
2. **Given** que peço para extrair tarefas de uma nota, **When** a Kurisu propõe a lista, **Then** nada é criado até eu aceitar, e ao aceitar as tarefas aparecem na Kaguya.
3. **Given** que nada nas notas responde à pergunta, **When** pergunto, **Then** a Kurisu diz que não encontrou, sem inventar.

---

### Edge Cases

- Duas notas com o mesmo título em pastas diferentes: o `[[link]]` pede para escolher e guarda o caminho completo se houver ambiguidade.
- Nota enorme (dezenas de milhares de palavras) ou colagem grande: o editor continua respondendo e o salvamento não perde texto.
- Perda de conexão ao escrever: o texto fica guardado e é enviado quando a rede volta, sem duplicar a nota nem apagar edição mais nova.
- Edição simultânea da mesma nota em duas abas ou no celular: a segunda a salvar recebe aviso de conflito e uma cópia, nunca sobrescreve em silêncio.
- Nome de nota com `/`, `\`, `:` ou emoji: o nome do arquivo no espelho é ajustado sem mudar o título mostrado.
- Pasta apagada com notas dentro: pede confirmação, e as notas vão para a lixeira (não são destruídas).
- Nota com `[[link]]` dentro de bloco de código ou `#` em URL: não são tratados como link nem tag.
- Item de agente apagado (livro, filme…): a nota dele não é apagada, perde o vínculo e continua no Caderno.
- Mesma pessoa citada por Nome, Apelido ou Nome completo: resolve para a mesma pessoa; se houver duas possíveis, pede para escolher.
- Texto de sessão com data que não existe no agente (ex.: seção `### 15 de dez.` sem sessão cadastrada): é mantido na nota e oferece criar a sessão.

## Requirements *(mandatory)*

### Functional Requirements

**Editor e notas (P1)**

- **FR-001**: O sistema MUST permitir criar, editar, renomear, mover e apagar notas em Markdown, com salvamento automático sem ação do usuário.
- **FR-002**: O editor MUST mostrar o Markdown já formatado e revelar a sintaxe só no trecho onde o cursor está, sem alterar o texto que fica salvo (o que se digita é exatamente o que se guarda).
- **FR-003**: O editor MUST suportar títulos, negrito, itálico, marca-texto, código (inline e em bloco), citações, callouts, listas, listas de tarefas com marcação por clique, tabelas, links e `#tags` aninhadas.
- **FR-004**: O sistema MUST organizar as notas em pastas com subpastas (navegação principal) e oferecer `#tags` como navegação secundária, ambas com contagem de notas e filtro pela lista.
- **FR-005**: O sistema MUST oferecer busca por texto no título e no corpo, ignorando acentos e maiúsculas.
- **FR-006**: O sistema MUST guardar o histórico de versões de cada nota, permitir ver e restaurar uma versão anterior, e manter a versão atual no histórico ao restaurar.
- **FR-007**: Apagar uma nota MUST movê-la para uma lixeira, de onde pode ser restaurada; a exclusão definitiva exige confirmação.
- **FR-008**: O sistema MUST permitir fixar notas, e o editor MUST oferecer barra de formatação, atalhos de teclado, modo foco, sumário (H1–H3) e contagem de palavras com tempo de leitura.
- **FR-009**: Em caso de edição concorrente da mesma nota, o sistema MUST preservar as duas versões (cópia de conflito) e avisar o usuário; nunca sobrescrever em silêncio.
- **FR-010**: Escritas feitas sem conexão MUST ser enfileiradas e aplicadas ao reconectar, sem duplicar notas.
- **FR-011**: A interface MUST seguir o Design System (claro e escuro, celular, movimento reduzido) e ter os quatro estados de tela (carregando, vazio, erro, dados).

**Links e referências (P2)**

- **FR-012**: O sistema MUST suportar `[[Nota]]`, `[[Nota|apelido]]`, `[[Nota#Título]]` e `![[embed]]`, com autocomplete ao digitar `[[`, e abrir ou criar a nota ao clicar.
- **FR-013**: O sistema MUST listar os backlinks de cada nota com o trecho de contexto e as menções ao título que ainda não são links.
- **FR-014**: Renomear ou mover uma nota MUST atualizar os links que apontam para ela.
- **FR-015**: Digitar `@` MUST citar pessoa da Komi e `/` MUST citar item de outros agentes, vinculando a nota à pessoa/item e fazendo a nota aparecer na Memória da pessoa.
- **FR-016**: O sistema MUST oferecer modelos de nota, uma nota do dia e um seletor rápido por título.

**Integração com os agentes (P2)**

- **FR-017**: Cada livro (Frieren), filme (Akane), anime (Marin), série (Mai) e pessoa (Komi) MUST ter no máximo uma nota ligada, criada apenas na primeira vez em que o usuário escreve sobre o item.
- **FR-018**: A nota do item MUST ficar numa pasta própria do tipo (`Livros/`, `Filmes/`, `Animes/`, `Séries/`, `Pessoas/`), manter o vínculo mesmo se for movida ou renomeada e mostrar uma faixa com o item e atalho "Abrir na <agente>".
- **FR-018a**: A nota do item MUST ter seções fixas: `Resenha` (geral), `Sessões` (uma subseção por data, com onde/quando) e, conforme o tipo, `Marcações` (livros) ou `Anotações` (pessoas).
- **FR-019**: O texto da nota é a fonte; o sistema MUST manter os campos de texto existentes nos agentes (resenha, anotações, texto de sessão, marcações) sincronizados com a nota ao salvar, de modo que Hermes/Telegram, sincronização com Letterboxd e MyAnimeList e estatísticas continuem funcionando sem mudança.
- **FR-020**: Escrever resenha, anotação ou texto de sessão pelo agente (página do item ou Hermes) MUST gravar na nota ligada, criando-a se necessário.
- **FR-021**: As marcações coloridas dos livros MUST aparecer como citações com cor e página dentro da nota e permanecer sincronizadas nos dois sentidos.
- **FR-022**: A sincronização nota → agente MUST atualizar apenas sessões cujas datas existem e MUST NOT apagar sessão ou marcação do agente só porque a seção sumiu da nota, sem confirmação do usuário.
- **FR-023**: Reviews novas vindas do Letterboxd ou de outra fonte externa MUST entrar como seção datada na nota, sem duplicar as que já existem (mesma obra e mesma data).
- **FR-024**: Uma migração única, com prévia (nada gravado por padrão) e reexecução segura, MUST criar as notas a partir dos textos atuais, sem perda e sem alterar o que o agente já guarda.
- **FR-025**: Violet, Kaguya e Yato MUST permanecer como estão; o Caderno não substitui o diário nem as tarefas.

**Espelho Git (P3)**

- **FR-026**: O sistema MUST espelhar as notas e a estrutura de pastas num repositório Git, nos dois sentidos, em ciclos de poucos minutos e por botão "Sincronizar agora".
- **FR-027**: O espelho MUST combinar edições nos dois lados quando não se sobrepõem e, quando se sobrepõem, MUST gravar a versão do outro lado como nota de conflito e avisar.
- **FR-028**: A primeira sincronização MUST importar um vault existente inteiro; pastas de configuração (`.obsidian/`) MUST ser ignoradas.
- **FR-029**: Falhas de sincronização MUST aparecer no Caderno (estado e último erro) e alertar o dono pelos canais existentes, sem perder dados de nenhum lado.

**Anexos (P3)**

- **FR-030**: O sistema MUST aceitar imagens e PDF colados ou arrastados na nota, com limite de tamanho e tipos aceitos, mostrar imagens embutidas e referenciá-las por `![[anexos/…]]`.
- **FR-031**: Anexos MUST ser servidos só a usuários autenticados e MUST ir junto com o espelho quando couberem no limite do repositório.

**Kurisu e IA (P3)**

- **FR-032**: O usuário MUST poder perguntar sobre as notas e receber resposta com citações que abrem as notas de origem; sem base suficiente, a resposta diz que não encontrou.
- **FR-033**: Resumir, sugerir links, sugerir tags e extrair tarefas MUST aparecer como proposta que o usuário aceita ou descarta; a IA nunca edita nota sozinha.
- **FR-034**: As notas MUST ser indexadas na base de conhecimento da Kurisu sem duplicar o que o corpus da wiki já cobre.
- **FR-035**: O Hermes MUST ganhar ações de criar nota, acrescentar à nota, acrescentar à nota do dia, buscar e ler notas.

**Segurança e privacidade**

- **FR-036**: Todas as rotas e anexos MUST exigir o usuário autenticado; leitura de notas antigas não é guardada para uso offline.

**Cartões dos agentes e paridade (fatia 7)**

- **FR-037**: Marcações, textos de sessão e anotações dos agentes MUST aparecer na nota como **cartões** (um por tipo), que o usuário arrasta para qualquer ponto do texto; a resenha MUST continuar texto livre, visível e editável na nota e na página do item.
- **FR-038**: Mover um cartão MUST ser uma única ação desfazível, sem alterar o que o agente guarda; cada cartão MUST ter alternativa por teclado e por botão (sem depender de arrastar), inclusive no celular.
- **FR-039**: Editar um cartão MUST abrir uma janela com o conteúdo dele, com os mesmos `@` e `/` do editor; salvar regrava só o trecho do cartão.
- **FR-040**: Tudo o que é escrito sobre um item (livro, filme, anime, série, pessoa) MUST ser visível no Caderno e vice-versa: a página do item MUST ter a **nota completa** editável, e o que for escrito num lado MUST aparecer no outro em até 5 segundos.
- **FR-041**: Os contatos registrados na Komi MUST aparecer na nota da pessoa em um cartão "Interações", gerado pelo agente; editar esse cartão na nota NÃO MUST criar nem alterar contato na Komi, e a janela de edição MUST avisar isso.
- **FR-042**: As notas existentes MUST ser convertidas para cartões por migração com prévia e reexecução segura, e a leitura MUST continuar aceitando o formato antigo.
- **FR-043**: Uma marcação editada na nota MUST atualizar a existente (id por linha), sem criar outra. *(implementado)*
- **FR-044** *(ainda não implementado)*: Uma nota criada à mão MUST poder ser ligada a um item sem gerar nota duplicada.

### Key Entities *(include if feature involves data)*

- **Nota**: texto em Markdown com título, pasta, fixada ou não, datas de criação e edição e estado de lixeira. O caminho (`Pasta/Subpasta/Título.md`) é a identidade no espelho.
- **Pasta**: agrupador hierárquico de notas, pode existir vazia.
- **Tag**: `#assunto/sub` extraída do texto; não é guardada à parte do que está escrito.
- **Link**: ligação de uma nota a outra (ou a um título que ainda não existe), com tipo (link ou embed) e trecho.
- **Vínculo com pessoa ou item**: liga a nota a uma pessoa da Komi ou a um item de agente; uma nota de item é ligada a exatamente um item.
- **Versão**: cópia do texto num momento, com a origem (editor, espelho, IA, Hermes, agente).
- **Anexo**: imagem ou PDF guardado fora do texto e referenciado nele.
- **Estado do espelho**: último ponto sincronizado, momento e último erro.
- **Sessão (dentro da nota de item)**: subseção datada que corresponde a uma sessão de leitura/exibição do agente.
- **Cartão**: bloco de callout (`> [!marcacoes]`, `[!sessoes]`, `[!anotacoes]`, `[!interacoes]`) que agrupa os dados de um agente na nota, arrastável para qualquer ponto; um por tipo por nota.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Criar uma nota e começar a escrever leva menos de 3 segundos a partir da página da Kurisu, e nenhuma digitação é perdida ao recarregar ou fechar a página logo em seguida.
- **SC-002**: Numa nota de 10 mil palavras, o editor responde a cada tecla sem atraso perceptível, e a lista de 2 mil notas filtra por pasta, tag ou busca em menos de 1 segundo.
- **SC-003**: Em 95% das tentativas, uma nota nova ou editada aparece no repositório espelhado em até 5 minutos, e uma edição feita no Obsidian aparece no caderno no mesmo prazo.
- **SC-004**: Renomear ou mover uma nota referenciada por 20 outras deixa 0 links quebrados.
- **SC-005**: 100% das resenhas, anotações, textos de sessão e marcações que existem hoje em Frieren, Akane, Marin, Mai e Komi são migrados para notas sem perda de texto, e nenhum agente deixa de ler seus campos depois da migração.
- **SC-006**: Escrever uma resenha pela página de um item aparece na nota do Caderno e vice-versa em até 5 segundos, nos dois sentidos.
- **SC-007**: Em dois testes de edição simultânea (mesma nota e mesmo item), 0 textos são sobrescritos em silêncio: sempre há aviso e cópia.
- **SC-008**: Uma resposta da Kurisu sobre as notas traz pelo menos uma citação que abre a nota de origem em 90% das perguntas cuja resposta está nas notas, e 0 respostas inventadas quando não está.
- **SC-009**: Todas as telas do Caderno passam na auditoria do Design System, funcionam em celular (menos de 640 px) e nos temas claro e escuro, e a escrita funciona sem conexão (fila).
- **SC-010**: O dono consegue sair do sistema a qualquer momento: todas as notas, na mesma estrutura de pastas, estão disponíveis como arquivos `.md` comuns no espelho.
- **SC-011**: Arrastar um cartão para outro ponto da nota leva uma ação e um desfazer, em desktop e em celular (375 px), sem o cartão estourar a largura.
- **SC-012**: 100% do texto que o dono escreve sobre um item, em qualquer dos dois lados, está visível no outro lado (nota completa), incluindo parágrafos soltos e seções que o agente não entende.

## Assumptions

- Uso por um único usuário (o dono); não há edição colaborativa em tempo real nem permissões por nota.
- O texto em Markdown é a fonte única de verdade de uma nota; tags, links e referências são extraídos dele, não cadastrados à parte.
- A pasta é a navegação principal e a `#tag` a secundária (decisão do dono, 03/12/2026); notas na raiz sem pasta são permitidas.
- Violet (diário), Kaguya (tarefas e agenda) e Yato (viagens) ficam fora da integração; a Kaguya só recebe as tarefas que o usuário aceitar extrair.
- Leitura offline de notas antigas fica fora (privacidade, como o diário); offline significa fila de escrita.
- Plugins do Obsidian (Dataview, Canvas, Excalidraw), bancos de dados tipo Notion e edição colaborativa ficam para outra spec; o texto deles passa intacto pelo caderno mas não é renderizado.
- Os textos de sessão curtos de hoje ("O que ficou da sessão?") passam a ser seções datadas da nota do item, com o mesmo editor em versão compacta.
- O repositório do vault de destino (o existente ou um novo) é decidido na hora de ligar o espelho.
- A primeira entrega é a P1 (editor, pastas, tags, busca, versões, lixeira, página `/kurisu`); as demais histórias entram em fatias, cada uma testável sozinha, na ordem P2 → P3.
- A direção de arte da página da Kurisu será definida junto ao registro do agente no Design System (pergunta única, no início da fatia de UI real).
- O protótipo da aba "Caderno (editor)" do `/design` é a referência visual aprovada para layout e comportamento do editor.
