# Feature Specification: Hermes que vê a tela e escuta

**Feature Branch**: `108-hermes-tela-voz`

**Created**: 2026-12-26

**Status**: Backlog (nada implementado, sem plano)

**Input**: Pedido do Gustavo em 26/12/2026, depois de ver o [Perssua](https://perssua.com/pt), um assistente de IA para reuniões: "Daria pra usar o Hermes pra essas funções?" No mesmo dia, a pedido dele, entraram três ideias do [Wispr Flow](https://wisprflow.ai), um ditado por voz: ditar em qualquer programa, limpar a fala e ter um dicionário pessoal.

## Resumo

No computador, ditar em qualquer programa sem mandar a voz para fora, perguntar sobre um pedaço da tela e transformar uma reunião em nota e tarefas. Tudo com o Hermes, que já responde no chat, sem outro serviço nem assinatura.

### O que já existe

- **Voz no programa do Windows** (spec 093, história 13): segurar o microfone transcreve a fala e deixa revisar. O reconhecimento é o da Microsoft, pela internet, então o áudio sai do computador.
- **Recorte da tela** (spec 093, história 10): vira nota no Caderno, com prévia. Não vai para o chat.
- **Hermes**: recebe áudio e imagem pelos canais de mensagem, como o Telegram. A transcrição dele está configurada para rodar no próprio servidor, em português.
- **Chat do app**: conversa por texto, sem imagem.

### Limites com outras specs

- **099, captura de fora do app**: cuida da voz, da câmera e da leitura de imagem **no celular**. Esta cuida do computador e do chat.
- **093, Makima Desktop**: o botão de falar e o recorte continuam sendo os de lá. Aqui muda para onde vão.

### Decisões propostas (a confirmar com o Gustavo)

- **A voz é transcrita no servidor da Makima.** O reconhecimento da Microsoft só continua se for escolhido em Preferências, com aviso.
- **Imagem marcada como saúde não vai para o chat**, porque o Hermes usa modelos de IA de fora (Anthropic e, de reserva, OpenAI e Google). Ela pode ir para a pasta Privado.
- **A limpeza da fala acontece dentro da Makima**, e o texto original fica sempre a um toque. O que só der para limpar com uma IA de fora não entra.
- **O dicionário começa vazio e sugere** nomes da Komi e dos projetos. Nada entra sem confirmação.
- **Reunião só é resumida depois que acaba.** Sugestões ao vivo ficam de fora.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ditar sem a voz sair da Makima (Priority: P1)

Seguro o microfone, falo e solto. O texto aparece no campo para eu revisar, e o áudio não foi para a Microsoft.

**Why this priority**: corrige um ponto que hoje foge da regra de manter dados de saúde dentro da Makima. O botão já existe.

**Independent Test**: ditar frases curtas e longas, uma com hesitação e correção e outra com um nome do dicionário, cancelar uma, desligar o servidor no meio de outra e conferir que nenhum áudio foi para fora nem ficou guardado.

**Acceptance Scenarios**:

1. **Given** a voz ligada, **When** falo e solto o botão, **Then** o texto aparece editável e nada é enviado ao chat sozinho.
2. **Given** uma fala em andamento, **When** cancelo, **Then** o microfone desliga e o áudio é descartado.
3. **Given** o servidor sem resposta, **When** solto o botão, **Then** vejo o motivo e posso tentar de novo com o mesmo áudio ou escrever. A Makima nunca troca para a Microsoft sozinha.
4. **Given** uma fala sem som ou incompreensível, **When** a transcrição termina, **Then** a Makima diz que não entendeu e não inventa texto.
5. **Given** que falei "ééé, reunião às 5, aliás, às 6", **When** o texto aparece, **Then** leio "Reunião às 6", com pontuação, e posso voltar ao que foi dito palavra por palavra.
6. **Given** um nome que corrigi no texto, **When** a Makima oferece guardá-lo no dicionário e eu aceito, **Then** ele sai certo nas próximas falas, e posso desfazer.

---

### User Story 2 - Ditar em qualquer programa (Priority: P2)

Estou escrevendo um e-mail. Seguro um atalho, falo e solto. O texto aparece onde o cursor estava, sem abrir a Makima.

**Why this priority**: é onde o ditado mais poupa esforço no dia a dia, mas só vale se a história 1 for rápida e certa.

**Independent Test**: ditar no navegador, no Bloco de Notas e num editor de texto, trocar de janela no meio, tentar num campo de senha e desfazer.

**Acceptance Scenarios**:

1. **Given** o cursor num campo de outro programa, **When** seguro o atalho, falo e solto, **Then** o texto entra ali, e o Ctrl + Z daquele programa o retira.
2. **Given** o atalho pressionado, **When** olho a tela, **Then** vejo um sinal pequeno de que a Makima está ouvindo, e Esc cancela.
3. **Given** que troquei de janela antes de o texto ficar pronto, **When** ele chega, **Then** a Makima não escreve no lugar errado: mostra o texto e me deixa copiar.
4. **Given** um campo de senha ou um programa que não aceita texto de fora, **When** uso o atalho, **Then** nada é digitado, e o texto é oferecido para copiar.
5. **Given** um atalho já usado por outro programa, **When** tento escolhê-lo, **Then** o anterior é mantido e sou avisado.
6. **Given** a Makima bloqueada, **When** uso o atalho, **Then** o microfone não liga.

---

### User Story 3 - Perguntar sobre um pedaço da tela (Priority: P2)

Recorto um gráfico, um erro ou um texto em outro idioma e pergunto "o que é isso?" sem sair do que estava fazendo.

**Why this priority**: é o maior ganho novo, mas a imagem sai da Makima, então precisa de prévia e aviso claros.

**Independent Test**: recortar um erro e um texto em inglês, perguntar sobre os dois, cancelar um terceiro e tentar um marcado como saúde.

**Acceptance Scenarios**:

1. **Given** um recorte feito, **When** escolho "Perguntar", **Then** vejo a imagem, o campo da pergunta e o aviso de que ela será lida por uma IA de fora.
2. **Given** a prévia, **When** cancelo, **Then** nada foi transmitido e o recorte temporário é apagado.
3. **Given** a pergunta enviada, **When** a resposta chega, **Then** ela fica na conversa, junto da imagem, e posso continuar perguntando.
4. **Given** que não escrevi nada, **When** envio, **Then** posso escolher entre Explicar, Resumir e Traduzir.
5. **Given** que marquei "É assunto de saúde", **When** vou enviar, **Then** o chat não é oferecido, e a pasta Privado sim.
6. **Given** uma resposta útil, **When** escolho guardar, **Then** ela vira nota ou tarefa depois da prévia, com Desfazer.

---

### User Story 4 - Notas de reunião (Priority: P3)

Ligo a gravação numa reunião online. No fim, recebo um resumo curto e até três tarefas sugeridas, e escolho o que fica.

**Why this priority**: a parte mais nova e mais cara. Só vale depois que a história 1 provar que a transcrição é boa e rápida.

**Independent Test**: gravar uma conversa de teste de 30 minutos com duas pessoas, parar, revisar o resumo, criar uma tarefa, desfazer e apagar tudo.

**Acceptance Scenarios**:

1. **Given** uma reunião aberta, **When** vou gravar, **Then** a Makima lembra de avisar os participantes e só começa depois que confirmo.
2. **Given** a gravação ligada, **When** olho a tela, **Then** há um sinal sempre visível, com pausar e parar.
3. **Given** a gravação encerrada, **When** a transcrição está em andamento, **Then** posso fechar a janela e sou avisado quando ficar pronta.
4. **Given** a transcrição pronta, **When** a abro, **Then** posso corrigi-la antes de pedir o resumo. Só o texto vai para a IA.
5. **Given** o resumo, **When** o reviso, **Then** cada tarefa sugerida tem uma marca para incluir, e nada foi criado ainda.
6. **Given** que confirmei, **When** a nota e as tarefas são criadas, **Then** há um Desfazer para tudo.
7. **Given** uma reunião marcada como saúde, **When** a transcrição termina, **Then** ela vai para a pasta Privado, sem resumo feito por IA de fora.

### Edge Cases

- Programa bloqueado durante uma gravação: a gravação pausa e a tela esconde o conteúdo.
- Queda de internet: o que já foi gravado fica no computador e é enviado uma única vez quando a conexão volta.
- Computador suspenso ou programa fechado no meio: o trecho gravado até ali é recuperado ao abrir.
- Duas transcrições ao mesmo tempo: o ditado passa na frente da reunião.
- Recorte com senha ou dado de outra pessoa: a prévia permite recortar de novo antes de enviar.
- Computador da empresa: a Makima não tenta contornar regras que bloqueiem microfone, som ou captura.
- Navegador comum, sem o programa: perguntar com imagem funciona escolhendo ou colando um arquivo. Ditar em outros programas e gravar o som do computador não aparecem.
- Limpeza que muda o sentido: na dúvida, a Makima mantém o que foi dito.
- Fala que parece um comando, como "apaga tudo": é só texto. O ditado nunca executa nada.

## Requirements *(mandatory)*

### Functional Requirements

**Gerais**

- **FR-001**: Todas as funções DEVEM vir desligadas ou exigir um gesto da pessoa, sem captura de som ou de tela em repouso.
- **FR-002**: A pessoa DEVE saber, antes de enviar, o que sai da Makima e para qual tipo de serviço.
- **FR-003**: Conteúdo marcado como saúde NUNCA DEVE ir para uma IA de fora.
- **FR-004**: Tudo o que for criado DEVE ter prévia e Desfazer.
- **FR-005**: Áudio, imagem e transcrição NÃO DEVEM aparecer em registros de erro.

**Voz (US1)**

- **FR-006**: O áudio do ditado DEVE ser transcrito no servidor da Makima e apagado em seguida.
- **FR-007**: O reconhecimento da Microsoft só DEVE ser usado se a pessoa o escolher, e a escolha pode ser desfeita.
- **FR-008**: Na Makima, o texto DEVE ficar editável, e nada é enviado sem confirmação. Em outro programa, ele entra no campo, mas a Makima nunca aperta Enter.
- **FR-009**: A limpeza DEVE retirar hesitações, repetições e correções ditas no meio da frase, sem acrescentar ideias, e PODE ser desligada.
- **FR-010**: O texto original DEVE continuar disponível até a pessoa enviar ou descartar.
- **FR-011**: O dicionário DEVE permitir ver, acrescentar, corrigir e apagar palavras, com Desfazer, e nunca sair da Makima.

**Ditar em qualquer programa (US2)**

- **FR-012**: O atalho DEVE vir desligado, ser escolhido pela pessoa e ligar o microfone só enquanto estiver pressionado.
- **FR-013**: O texto DEVE entrar só no campo que estava ativo quando a fala começou. Se ele mudou, o texto é oferecido para copiar.
- **FR-014**: A Makima NÃO DEVE ler o conteúdo dos outros programas nem guardar em quais deles a pessoa ditou.
- **FR-015**: O que estava copiado antes DEVE continuar copiado depois de ditar.
- **FR-016**: O texto ditado em outro programa NÃO DEVE ficar guardado na Makima.

**Tela (US3)**

- **FR-017**: O chat DEVE aceitar imagem vinda do recorte, de um arquivo ou de colar.
- **FR-018**: Só o pedaço escolhido DEVE ser enviado. Não pode haver captura contínua, por tempo ou por seleção de texto.
- **FR-019**: A imagem DEVE poder ser apagada da conversa, com Desfazer.

**Reunião (US4)**

- **FR-020**: A gravação DEVE exigir confirmação a cada reunião e mostrar um sinal visível o tempo todo.
- **FR-021**: O sistema DEVE captar o microfone e o som do computador, com a opção de usar só um deles.
- **FR-022**: O áudio da reunião DEVE ser apagado quando a transcrição for confirmada, ou em até 7 dias.
- **FR-023**: O resumo DEVE sugerir no máximo três tarefas e nunca criar nada sozinho.

### Key Entities

- **Fala**: áudio curto do ditado. Existe só até virar texto.
- **Palavra do dicionário**: nome ou termo com a escrita certa. Pode vir de uma correção, da Komi ou de um projeto, sempre com confirmação.
- **Imagem da conversa**: recorte ou arquivo ligado a uma mensagem do chat.
- **Reunião**: gravação temporária, transcrição corrigível, resumo e as tarefas escolhidas.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Uma fala de 10 segundos vira texto em até 5 segundos, com a Makima em uso normal.
- **SC-002**: Em 20 frases do dia a dia, pelo menos 17 não precisam de correção que mude o sentido.
- **SC-003**: Com a configuração padrão, nenhum áudio sai para serviços externos nas quatro histórias.
- **SC-004**: Do recorte até a pergunta enviada são no máximo dois passos, além de escrever.
- **SC-005**: Uma reunião de 30 minutos fica transcrita em até 30 minutos, sem deixar o resto da Makima lento.
- **SC-006**: Em testes com cancelamento, erro e conteúdo de saúde, nada é transmitido indevidamente e nenhum arquivo temporário sobra.
- **SC-007**: Em 20 ditados em três programas diferentes, nenhum texto entra no lugar errado.
- **SC-008**: Em 20 frases com hesitação ou correção, a limpeza não muda o sentido de nenhuma.

## Assumptions

- **Conferir antes de planejar**: o servidor não tem placa de vídeo. Medir a velocidade e a qualidade da transcrição em português é o primeiro passo. Se SC-001 não for possível, a alternativa a estudar é transcrever no próprio computador.
- **Conferir antes de planejar**: como o chat do app entrega uma imagem ao Hermes. Hoje isso só está em uso pelos canais de mensagem.
- **Conferir antes de planejar**: quanto da limpeza dá para fazer dentro da Makima, sem IA de fora e sem demorar.
- Há um único usuário, com o programa do Windows instalado no computador pessoal.
- Avisar os participantes de uma reunião e respeitar as regras da empresa é responsabilidade de quem grava.
- A história 2 depende da 1. A 3 é independente. A 4 depende de a 1 provar que a transcrição é boa e rápida.

**Fora do escopo**

- Sugestões ao vivo durante a reunião, tradução simultânea e réplicas prontas para vendas.
- Esconder a Makima do compartilhamento de tela.
- Entrar na reunião como participante ou robô.
- Tom diferente para cada programa e textos prontos chamados pela voz.
- Resposta falada, celular (spec 099), macOS e Linux.
