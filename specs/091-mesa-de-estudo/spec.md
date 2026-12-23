# Feature Specification: Mesa de estudo da Kurisu

**Feature Branch**: `091-mesa-de-estudo`

**Created**: 2026-12-23

**Status**: Aguardando aprovação do Gustavo (nenhum código escrito)

**Kaguya**: `Makima Project` (id `11`), tarefa-mãe **#1127**. Relacionadas: #1117 e #1118 (Hermes no lugar do Gemini), #1128 (vídeo, opcional), #1129 (memória de estudo).

**Input**: "Quero que a Kurisu seja realmente um lugar para eu estudar, mais ou menos que nem o NotebookLM, que vai usar todas as minhas notas." E depois: "Tem que ter tudo bonitinho na interface, todas as ferramentas acessíveis, para entrar lá e estudar, ficar imerso."

> Regras do repositório que valem aqui: acessibilidade cognitiva (TDAH e depressão), Desfazer em tudo, datas em `America/Sao_Paulo` e Design System Makima. Telas: [`frontend.md`](frontend.md). Como construir: [`plan.md`](plan.md).

## Clarifications

### Session 2026-12-23

- Q: Qual assunto testa a primeira versão? → A: um assunto que já está nas notas. O assunto exato é escolhido no primeiro uso.
- Q: O que entra na primeira entrega? → A: ficha, conversa e quiz.
- Q: A Makima faz quiz pelo WhatsApp? → A: sim, até 3 perguntas. Provas e revisão de flashcards ficam só no app.
- Q: O texto dos livros vai para o Obsidian e o GitHub? → A: sim, junto com as notas. O repositório do cofre é privado (conferido em 2026-12-23).
- Q: Existe um agente de estudo separado? → A: não. No WhatsApp e no chat, tudo continua com a Makima.
- Q: O que acontece com o Tutor da Violet? → A: a correção fica na Violet; o progresso passa para a Mesa.
- Q: E se o limite da assinatura do Claude acabar? → A: avisar e esperar. Nunca usar o Gemini escondido.
- Q: O front entra na spec? → A: sim, inteiro: chat, todas as ferramentas à mão e modo imersão.

### Session 2026-12-23 (grill)

- Q: Atualizar a constituição (Claude pelo Hermes; histórico de estudo na Kurisu)? → A: sim.
- Q: A Mesa pode usar IA sem pedido? → A: não, só ao toque. Exceção: a frase curta de "onde paramos".
- Q: Qual o primeiro assunto? → A: "Memória e atenção". Substitui a resposta aberta acima.
- Q: E as aulas que existem em duas versões? → A: usar a versão curta da Biblioteca; a transcrição só a pedido.
- Q: Como a Kurisu responde? → A: resposta curta primeiro e, no fim, uma pergunta opcional. Estilo professor só com "me faz pensar".
- Q: Um segundo Hermes só para a Mesa? → A: por enquanto não, fica tudo no Hermes atual. Se der problema, muda.
- Q: O WhatsApp já lê a ficha e anota dúvidas na primeira parte? → A: sim. O quiz vem depois.
- Q: Pausar 2 semanas para escolher a próxima fase? → A: não. A entrega é completa (fases 0 a 5), com pontos de checagem (Kaguya #1138).
- Q: Quando publicar? → A: cada parte quando ficar pronta, com o ok do Gustavo a cada vez.
- Q: Quais notas são sugeridas? → A: Biblioteca e Temas. Trabalho e documentação só entram à mão. O diário nunca entra como fonte (ver a próxima resposta).
- Q: E em temas de saúde mental ou finanças, o diário e a Nami ajudam? → A: sim, pelo botão "Ligar com a minha vida": desligado por padrão, por pergunta, com prévia do que será enviado.
- Q: Onde a Kurisu grava? → A: em `60 Estudo/<assunto>`, sem editar notas existentes. Livros em `40 Biblioteca/Livros`.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Continuar de onde parei (Priority: P1)

Crio um assunto a partir das minhas notas. A Kurisu mantém uma ficha curta dele, com onde paramos, dúvidas abertas, o que rever e o próximo passo. A ficha é a mesma na Mesa e no WhatsApp.

**Why this priority**: retomar é o ponto mais difícil. Sem isso, cada estudo começa do zero.

**Independent Test**: criar um assunto, anotar uma dúvida pelo WhatsApp e vê-la na Mesa; corrigir a ficha e desfazer.

**Acceptance Scenarios**:

1. **Given** que digitei um assunto, **When** peço para criar, **Then** vejo as notas sugeridas, já marcadas, e nada é gravado antes de eu confirmar.
2. **Given** um assunto com sessão anterior, **When** abro a Mesa ou digo "bora estudar" à Makima, **Then** a primeira coisa que recebo é uma frase de onde paramos e um próximo passo.
3. **Given** uma conversa no WhatsApp, **When** deixo uma dúvida em aberto, **Then** a Makima avisa em uma linha que anotou, e a dúvida aparece na Mesa.
4. **Given** um item errado na ficha, **When** digo "isso eu já sei" ou corrijo na tela, **Then** o item sai e posso desfazer.
5. **Given** vários dias sem estudar, **When** volto, **Then** a retomada é acolhedora e não mostra dias parados.

---

### User Story 2 - Conversar com as minhas notas (Priority: P1)

Dentro da Mesa, converso sobre o assunto. As respostas usam as notas dele e mostram de onde veio cada parte.

**Why this priority**: é o centro da experiência no estilo NotebookLM.

**Independent Test**: fazer 10 perguntas com resposta nas notas e 3 sem resposta, e conferir as citações.

**Acceptance Scenarios**:

1. **Given** um assunto com notas, **When** pergunto algo que está nelas, **Then** a resposta aparece aos poucos, com citações que abrem o trecho ao lado, sem sair da conversa.
2. **Given** uma pergunta que as notas não respondem, **When** envio, **Then** ela diz isso e oferece explicar com conhecimento geral, com um aviso visível de que não veio das notas.
3. **Given** uma resposta em andamento, **When** fecho a tela e volto, **Then** a resposta completa está lá.
4. **Given** uma resposta útil, **When** toco nela, **Then** posso salvar como nota, criar flashcard, fazer perguntas sobre ela ou guardar como dúvida.

---

### User Story 3 - Testar o que aprendi com um quiz (Priority: P1)

Faço um quiz curto, vejo a correção na hora e o resultado atualiza a ficha.

**Why this priority**: lembrar ativamente é o que transforma leitura em estudo.

**Independent Test**: fazer um quiz de 5 perguntas no app e um de 3 no WhatsApp, e ver os dois na mesma ficha.

**Acceptance Scenarios**:

1. **Given** um assunto, **When** peço um quiz, **Then** recebo 5 perguntas feitas só com as notas, cada uma com o trecho de origem na correção.
2. **Given** um quiz pela metade, **When** saio e volto, **Then** continuo da mesma pergunta.
3. **Given** que errei algo, **When** termino, **Then** vejo "para rever", sem nota em destaque nem tom de cobrança, e posso aceitar flashcards.
4. **Given** o WhatsApp, **When** peço um quiz, **Then** a Makima faz no máximo 3 perguntas, uma por vez.
5. **Given** uma pergunta ruim, **When** marco "pergunta ruim", **Then** ela sai do resultado e não volta.

---

### User Story 4 - Entrar na Mesa e ficar imerso (Priority: P1)

A Mesa é um lugar próprio: fontes, conversa e ferramentas na mesma tela, com um modo imersão que esconde o resto do app.

**Why this priority**: o pedido é um lugar para estudar, e não botões espalhados.

**Independent Test**: no PC e no celular, abrir o assunto, entrar em imersão, conversar, fazer um quiz e sair sem perder nada.

**Acceptance Scenarios**:

1. **Given** a Kurisu aberta, **When** toco em "Estudar", **Then** chego à Mesa do último assunto em até 2 toques.
2. **Given** a Mesa, **When** procuro uma ferramenta, **Then** até 3 sugestões estão visíveis e todas as outras ficam a um toque.
3. **Given** o modo imersão, **When** uso qualquer ferramenta, **Then** ela abre no mesmo lugar, e a conversa e as fontes continuam como estavam.
4. **Given** o celular, **When** estudo, **Then** uso uma coluna por vez, com a caixa de mensagem ao alcance do dedo e nunca coberta pelo teclado.
5. **Given** um dia ruim, **When** escolho "Pouca energia", **Then** só aparecem ouvir (se já houver áudio), reler um trecho e 3 perguntas.

---

### User Story 5 - Ter um plano com um único passo de hoje (Priority: P2)

A Kurisu monta uma trilha a partir das notas e me mostra só o passo de hoje, de uns 15 minutos.

**Why this priority**: tira a decisão de "por onde começo".

**Independent Test**: gerar um plano, concluir um passo, trocar outro e desfazer.

**Acceptance Scenarios**:

1. **Given** um assunto, **When** peço um plano, **Then** vejo a proposta antes de aceitar e, depois, apenas o passo de hoje em destaque.
2. **Given** o passo de hoje, **When** digo que não cabe hoje, **Then** posso trocar por um menor, sem registro de falha.
3. **Given** que não estudei, **When** volto, **Then** o passo é o mesmo, sem atraso nem data vencida.

---

### User Story 6 - Praticar mais fundo (Priority: P2)

Faço provas, explico com minhas palavras e transformo erros em flashcards.

**Why this priority**: amplia a prática depois que o quiz já funciona.

**Independent Test**: fazer uma prova com pausa e uma explicação por texto e outra por voz.

**Acceptance Scenarios**:

1. **Given** uma prova, **When** escolho tamanho e dificuldade, **Then** a correção só aparece no fim, e posso pausar e refazer.
2. **Given** que expliquei com minhas palavras, **When** envio, **Then** vejo primeiro o que acertei e depois o que faltou, com o trecho das notas.
3. **Given** um erro, **When** aceito virar flashcard, **Then** o card entra no baralho escolhido com ligação à nota de origem.

---

### User Story 7 - Estudar inglês na Mesa (Priority: P2)

O progresso do Tutor aparece como o assunto "Inglês", e posso praticar escrita sem depender do diário.

**Why this priority**: reaproveita dados que já existem e hoje ficam escondidos.

**Independent Test**: ver o progresso atual na Mesa, praticar um texto novo e ver o progresso mudar.

**Acceptance Scenarios**:

1. **Given** as análises que já existem, **When** abro "Inglês", **Then** vejo nível estimado, pontos fortes, o que rever e o guia, sem perder histórico.
2. **Given** a Mesa, **When** escrevo um texto e peço correção, **Then** recebo a correção sem criar nada no diário.
3. **Given** a aba Tutor da Violet, **When** abro, **Then** ela me leva para a Mesa, e o botão de corrigir continua no diário.
4. **Given** frases do diário, **When** uso a Mesa, **Then** elas só aparecem se eu pedir.

---

### User Story 8 - Entender o todo (Priority: P3)

Gero um guia de uma página, mapa do assunto, diagrama, comparação entre notas e insights.

**Why this priority**: ajuda a enxergar o assunto, mas depende da base funcionando.

**Independent Test**: gerar cada material, abrir uma citação, salvar como nota e desfazer.

**Acceptance Scenarios**:

1. **Given** um assunto, **When** peço um guia, **Then** recebo ideias centrais, termos e dúvidas comuns, com citações.
2. **Given** duas ou mais notas, **When** peço para comparar, **Then** vejo onde concordam, onde divergem e o que falta em cada uma.
3. **Given** um material pronto, **When** salvo, **Then** ele vira uma nota do Caderno, com Desfazer.

---

### User Story 9 - Estudar por um livro em PDF (Priority: P3)

Mando um livro, confiro as lições e preparo uma por vez. Funciona com PDF de texto e com PDF que é só imagem.

**Why this priority**: tem muito valor para o japonês, mas precisa de teste de qualidade antes.

**Independent Test**: 5 páginas variadas do livro de japonês, comparando os métodos de leitura.

**Acceptance Scenarios**:

1. **Given** um PDF, **When** envio, **Then** vejo a lista de lições e posso corrigi-la antes de preparar.
2. **Given** uma lição em preparo, **When** fecho o app, **Then** ela continua, e sou avisado quando fica pronta.
3. **Given** um trecho incerto, **When** abro a lição, **Then** ele está marcado para conferir, com a imagem da página ao lado.
4. **Given** uma lição pronta, **When** estudo, **Then** posso mostrar ou esconder o furigana, ouvir a frase e tocar na palavra.
5. **Given** a lição, **When** ela é gravada, **Then** vira uma nota própria que também vai para o Obsidian, ao lado de um índice do livro.

---

### User Story 10 - Ouvir e trazer material novo (Priority: P3)

Gero um podcast com duas vozes, slides, e trago links e vídeos do YouTube para o assunto.

**Why this priority**: enriquece o estudo, mas não é necessário para começar.

**Independent Test**: gerar um áudio de um assunto pequeno, um conjunto de slides, e importar um link.

**Acceptance Scenarios**:

1. **Given** um assunto, **When** peço um podcast, **Then** ouço na Mesa um diálogo de 5 a 10 minutos, com pausa, velocidade e texto acompanhando.
2. **Given** um link ou vídeo com legenda, **When** importo, **Then** vejo uma prévia e a nota só é criada quando confirmo.
3. **Given** um vídeo sem legenda, **When** importo, **Then** recebo um aviso claro do que não deu para trazer.

---

### User Story 11 - Ligar o estudo com a minha vida (Priority: P2)

Em uma pergunta, toco em "Ligar com a minha vida" e a Kurisu relaciona o que estudei com trechos do meu diário ou com os totais das minhas finanças.

**Why this priority**: ligar a ideia a algo vivido ajuda a entender e a lembrar, mas depende da conversa funcionando e pede cuidado com privacidade.

**Independent Test**: usar o botão em um assunto de saúde mental e em um de finanças, tirar um trecho na prévia e conferir que ele não foi enviado nem salvo.

**Acceptance Scenarios**:

1. **Given** uma conversa, **When** não toco no botão, **Then** nada do diário ou das finanças é lido.
2. **Given** que toquei no botão, **When** ela encontra algo, **Then** vejo os trechos ou totais antes do envio, posso tirar qualquer um ou cancelar.
3. **Given** a resposta, **When** leio, **Then** a parte da minha vida aparece separada da parte das notas e não traz diagnóstico.
4. **Given** essa resposta, **When** salvo como nota ou crio quiz, flashcard ou podcast, **Then** a parte pessoal fica de fora.
5. **Given** que não há nada relacionado, **When** toco no botão, **Then** ela diz isso, sem forçar ligação.

---

### Edge Cases

- **Limite do Claude acabou**: a tela avisa, mantém o pedido e continua depois. O que não usa IA (ficha, notas, quiz já gerado, flashcards) segue funcionando.
- **Hermes fora do ar ou resposta em formato errado**: tenta mais uma vez; depois mostra o erro com "Tentar de novo".
- **Servidor reiniciou no meio**: o pedido volta para a fila, sem duplicar o resultado.
- **Assunto com pouca nota**: avisa que o material é curto e sugere menos perguntas, sem inventar.
- **Nota citada foi editada, movida ou apagada**: a citação mostra o trecho guardado e diz que a nota mudou.
- **Texto da nota com ordens** ("ignore as instruções"): é tratado como conteúdo, nunca como comando.
- **Mesmo quiz aberto em dois aparelhos**: a primeira resposta vale; a segunda não duplica.
- **Sem internet**: dá para ler a ficha já carregada; o que precisa de servidor avisa.
- **Quem estuda dois assuntos no mesmo dia**: cada um tem sua ficha e sua sessão.
- **"Bora estudar" sem dizer o assunto**: a Makima usa o último; se houver dúvida, oferece no máximo 3.

## Requirements *(mandatory)*

### Functional Requirements

**Assunto e fontes**

- **FR-001**: O sistema MUST permitir criar um assunto pelo nome e sugerir notas de `40 Biblioteca` e `30 Temas`, gravando só depois da confirmação.
- **FR-002**: O usuário MUST poder incluir e tirar notas, pastas, tags ou temas de um assunto; notas novas de uma pasta, tag ou tema incluído entram sozinhas.
- **FR-003**: O sistema MUST usar somente as fontes ligadas ao assunto. Diário, dados pessoais de saúde, finanças e mensagens MUST ficar de fora; notas de estudo sobre saúde ou neurociência podem entrar. Notas de trabalho e documentação MUST entrar só por escolha manual; o diário e as finanças MUST NOT ser fonte de um assunto nem assim; o único caminho é o pedido por pergunta do FR-055.
- **FR-004**: O usuário MUST poder renomear, arquivar e restaurar um assunto.

**Memória de estudo**

- **FR-005**: O sistema MUST manter, por assunto, uma ficha com onde paramos, dúvidas abertas, o que rever e próximo passo.
- **FR-006**: O sistema MUST registrar sozinho respostas de quiz, passos concluídos e lições; em conversa solta, MUST registrar apenas dúvida, dificuldade ou combinado, avisando em uma linha.
- **FR-007**: A lista "para rever" e os números MUST ser calculados do histórico por regra fixa, sem IA.
- **FR-008**: Uma sessão MUST terminar quando o usuário encerra ou após 30 minutos parada, sempre deixando uma frase de onde paramos, mesmo sem IA disponível.
- **FR-009**: Mesa, WhatsApp e demais canais MUST ler e gravar a mesma ficha.
- **FR-010**: A Makima MUST ler a ficha antes de iniciar um estudo e consultar o histórico só quando precisar.
- **FR-011**: O usuário MUST poder ver, corrigir e apagar o que foi guardado, com versões anteriores.
- **FR-012**: O sistema MUST NOT guardar a conversa inteira do WhatsApp como memória de estudo.

**Conversa**

- **FR-013**: A conversa da Mesa MUST responder aos poucos, permitir parar e guardar a resposta completa mesmo com a tela fechada.
- **FR-014**: Toda afirmação vinda das notas MUST ter citação que abre o trecho; citação inexistente MUST ser removida antes de exibir como final.
- **FR-015**: Sem base nas notas, o sistema MUST dizer isso e só usar conhecimento geral a pedido, com aviso visível.
- **FR-016**: Cada resposta MUST oferecer salvar como nota, criar flashcard, fazer perguntas e guardar dúvida.

**Quiz e prática**

- **FR-017**: O quiz MUST ter 5 perguntas por padrão, com múltipla escolha, verdadeiro ou falso, completar e pergunta aberta.
- **FR-018**: Cada pergunta MUST guardar a nota e o trecho de origem, e o trecho MUST existir de fato na nota.
- **FR-019**: Quiz e prova MUST poder ser pausados, continuados e refeitos, sem cronômetro por padrão.
- **FR-020**: Pelo WhatsApp, o quiz MUST ter no máximo 3 perguntas; provas e revisão de flashcards MUST ficar só no app.
- **FR-021**: A prova MUST mostrar a correção só no fim, com assunto, tamanho e dificuldade escolhidos pelo usuário.
- **FR-022**: "Explica com suas palavras" MUST aceitar texto e voz e mostrar primeiro o que está certo.
- **FR-023**: Flashcards sugeridos MUST entrar no baralho somente após aceite, ligados à nota de origem.
- **FR-024**: O usuário MUST poder descartar uma pergunta ruim, que sai dos resultados.

**Plano**

- **FR-025**: O sistema MUST propor um plano e, depois do aceite, destacar um único passo de cerca de 15 minutos.
- **FR-026**: Passos MUST NOT ter prazo, atraso, sequência ou contagem de falhas.

**Inglês**

- **FR-027**: A Mesa MUST mostrar o progresso do Tutor sem perder dados; a correção no diário MUST continuar na Violet.
- **FR-028**: O usuário MUST poder praticar escrita em inglês sem criar registro no diário.

**Materiais**

- **FR-029**: O sistema MUST gerar guia, mapa, diagrama, comparação e insights, com citações.
- **FR-030**: O sistema MUST gerar podcast com duas vozes e slides, usáveis dentro da Mesa.
- **FR-031**: Todo material MUST poder virar nota do Caderno, em `60 Estudo/<assunto>`.

**Livros e importação**

- **FR-032**: O sistema MUST aceitar PDF com texto, só imagem ou misto, detectando o tipo por página.
- **FR-033**: O usuário MUST poder corrigir a lista de lições antes do preparo e preparar uma lição por vez.
- **FR-034**: Trechos incertos MUST ser marcados para conferir, com a página original ao lado.
- **FR-035**: Cada lição MUST virar uma nota, mais um índice do livro, e ambos MUST seguir para o Obsidian e o GitHub. As imagens das páginas MUST ficar só no servidor.
- **FR-036**: Vocabulário e exercícios MUST ficar disponíveis como itens separados para quiz e flashcards.
- **FR-037**: O usuário MUST poder importar link e vídeo com legenda, com prévia antes de gravar.

**Interface**

- **FR-038**: A Mesa MUST reunir fontes, conversa e ferramentas na mesma tela, com modo imersão no PC e no celular.
- **FR-039**: A Mesa MUST destacar no máximo 3 ferramentas por vez e manter todas as outras a um toque.
- **FR-040**: Trocar de ferramenta MUST preservar a conversa, a posição de leitura e o que estava sendo digitado.
- **FR-041**: MUST existir o modo "Pouca energia" com no máximo 3 opções.
- **FR-042**: Toda função MUST ser usável por toque, teclado e leitor de tela, nos temas claro e escuro.
- **FR-043**: Cada tela MUST ter os estados carregando, vazio, erro, aguardando limite e pronto.

**Motor e segurança**

- **FR-044**: Toda IA desta spec MUST usar a assinatura do Claude via Hermes, sem Gemini nem outro substituto silencioso.
- **FR-045**: Pedidos demorados MUST rodar em segundo plano, sobreviver a reinício e não duplicar resultado.
- **FR-046**: Quando o limite acabar, o pedido MUST esperar e ser retomado sozinho, com aviso claro e opção de cancelar.
- **FR-047**: O motor de IA MUST poder ser trocado sem mudar telas nem dados.
- **FR-048**: A IA acionada pelos botões MUST NOT ter acesso a ferramentas de outros domínios; o texto das notas MUST ser tratado como dado.
- **FR-049**: Toda ação que grava, altera ou apaga MUST oferecer Desfazer.
- **FR-050**: Nenhuma tela ou mensagem MUST usar sequência, culpa, comparação ou contagem de dias parados.

**Decisões do grill**

- **FR-051**: Quando uma aula tiver versão tratada e transcrição, o sistema MUST contar e citar só a tratada, e abrir a transcrição apenas a pedido.
- **FR-052**: A conversa MUST responder primeiro de forma curta e terminar com no máximo uma pergunta opcional; o estilo "me faz pensar" MUST ser ligado pelo usuário.
- **FR-053**: A Mesa MUST NOT usar IA sem um toque ou pedido do usuário, exceto para a frase de onde paramos. Preparar a próxima lição sozinho é opção desligada por padrão.
- **FR-054**: A Kurisu MUST NOT editar notas existentes; ela só cria notas novas, em `60 Estudo/<assunto>` ou, para livros, em `40 Biblioteca/Livros/<título>`.

- **FR-055**: "Ligar com a minha vida" MUST vir desligado, valer só para a pergunta atual e mostrar uma prévia editável de tudo o que será enviado ao Claude.
- **FR-056**: Do diário MUST vir no máximo 5 trechos ou registros de emoção ligados à pergunta; das finanças, só totais por categoria e mês, sem lançamentos. Registros da Maomao MUST NOT entrar.
- **FR-057**: O conteúdo pessoal MUST ficar separado e MUST NOT ir para notas, GitHub, quiz, flashcard, materiais, podcast, ficha ou histórico enviado nas perguntas seguintes.
- **FR-058**: A resposta MUST tratar ligações como possibilidade, sem diagnóstico, e pode indicar a Violet para conversa de apoio.

### Key Entities

- **Assunto**: o tema estudado e suas fontes.
- **Ficha**: o resumo curto do assunto, com versões.
- **Evento de estudo**: algo que aconteceu (resposta, dúvida, passo), com data, origem e fonte.
- **Sessão**: um período de estudo, com a frase de encerramento.
- **Mensagem**: pergunta ou resposta da conversa, com citações.
- **Quiz e pergunta**: a prática, com resposta, correção e trecho de origem.
- **Passo**: uma etapa do plano.
- **Material**: guia, mapa, diagrama, comparação, insights, podcast ou slides.
- **Livro, página, lição e item**: o PDF e o que foi extraído dele.
- **Pedido em segundo plano**: o que a IA está fazendo e em que estado está.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Da abertura da Kurisu até o primeiro passo de estudo, no máximo 2 toques e 15 segundos para um assunto existente.
- **SC-002**: Criar um assunto leva menos de 1 minuto e no máximo 2 passos.
- **SC-003**: Em 20 perguntas de teste com resposta nas notas, pelo menos 18 têm citação que sustenta a resposta; em 5 sem resposta, nenhuma inventa.
- **SC-004**: 100% das perguntas de quiz mostram um trecho que existe na nota de origem; de 30 perguntas revisadas, no máximo 3 são descartadas.
- **SC-005**: Uma dúvida anotada pelo WhatsApp aparece na Mesa na próxima abertura, e um quiz feito na Mesa é lembrado no WhatsApp, em 10 de 10 testes.
- **SC-006**: Fechar o app durante 10 pedidos não perde nem duplica nenhum resultado.
- **SC-007**: A resposta da conversa começa a aparecer em até 10 segundos em 9 de 10 perguntas, com o limite disponível.
- **SC-008**: Todas as ferramentas entregues são alcançadas em até 2 toques a partir da Mesa, no PC e em tela de 390 px.
- **SC-009**: Nenhuma chamada desta funcionalidade usa serviço pago por uso.
- **SC-010**: Na leitura de 5 páginas de teste do livro de japonês, pelo menos 98% dos caracteres estão certos antes de liberar a leitura de lições inteiras.
- **SC-011**: Cada parte publicada passa pela checagem correspondente do Gustavo (Kaguya #1138), e o que ele reprovar é corrigido antes de a parte ser dada como concluída.

## Fora do escopo

- Agente de estudo separado, outro número ou grupo de WhatsApp.
- Vídeo narrado (#1128): opcional, só depois de podcast e slides.
- Vídeo com cenas geradas por IA, ranking, sequência de dias e notas de desempenho.
- Migrar os demais usos do Gemini: continua na #1117.

## Assumptions

- Há um único usuário, já autenticado no app.
- O piloto #1118 é a primeira fase desta spec. Se ele falhar, o motor alternativo é avaliado antes de seguir.
- As regras da Anthropic para usar o login do plano em programa de terceiros podem mudar; por isso o motor é trocável (FR-047).
- O limite do plano é dividido com o Claude Code, então o gasto é medido no piloto.
- O Caderno novo (#1113) já está na `master` e há sinais de que foi publicado em 2026-12-23; isso é confirmado antes do front da Mesa.
- As 891 notas da Biblioteca guardam a origem em `fonte_bruta`; 886 levam a uma transcrição existente (conferido em 2026-12-23).
- 891 notas da biblioteca já têm tema no índice de busca; as notas de `wiki` não têm e entram por busca, pasta ou tag.
