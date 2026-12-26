# Feature Specification: Hermes que vê a tela e escuta

**Feature Branch**: `108-hermes-tela-voz`

**Created**: 2026-12-26

**Status**: Backlog (nada implementado, sem plano)

**Input**: Pedido do Gustavo em 26/12/2026, depois de ver o [Perssua](https://perssua.com/pt), um assistente de IA para reuniões: "Daria pra usar o Hermes pra essas funções?"

## Resumo

No computador, falar com a Makima sem mandar a voz para fora, perguntar sobre um pedaço da tela e transformar uma reunião em nota e tarefas. Tudo com o Hermes, que já responde no chat, sem outro serviço nem assinatura.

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
- **Reunião só é resumida depois que acaba.** Sugestões ao vivo ficam de fora.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ditar sem a voz sair da Makima (Priority: P1)

Seguro o microfone, falo e solto. O texto aparece no campo para eu revisar, e o áudio não foi para a Microsoft.

**Why this priority**: corrige um ponto que hoje foge da regra de manter dados de saúde dentro da Makima. O botão já existe.

**Independent Test**: ditar frases curtas e longas, cancelar uma, desligar o servidor no meio de outra e conferir que nenhum áudio foi para fora nem ficou guardado.

**Acceptance Scenarios**:

1. **Given** a voz ligada, **When** falo e solto o botão, **Then** o texto aparece editável e nada é enviado ao chat sozinho.
2. **Given** uma fala em andamento, **When** cancelo, **Then** o microfone desliga e o áudio é descartado.
3. **Given** o servidor sem resposta, **When** solto o botão, **Then** vejo o motivo e posso tentar de novo com o mesmo áudio ou escrever. A Makima nunca troca para a Microsoft sozinha.
4. **Given** uma fala sem som ou incompreensível, **When** a transcrição termina, **Then** a Makima diz que não entendeu e não inventa texto.

---

### User Story 2 - Perguntar sobre um pedaço da tela (Priority: P2)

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

### User Story 3 - Notas de reunião (Priority: P3)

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
- Navegador comum, sem o programa: perguntar com imagem funciona escolhendo ou colando um arquivo. Gravar o som do computador não aparece.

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
- **FR-008**: O texto DEVE ficar editável, e nada é enviado sem confirmação.

**Tela (US2)**

- **FR-009**: O chat DEVE aceitar imagem vinda do recorte, de um arquivo ou de colar.
- **FR-010**: Só o pedaço escolhido DEVE ser enviado. Não pode haver captura contínua, por tempo ou por seleção de texto.
- **FR-011**: A imagem DEVE poder ser apagada da conversa, com Desfazer.

**Reunião (US3)**

- **FR-012**: A gravação DEVE exigir confirmação a cada reunião e mostrar um sinal visível o tempo todo.
- **FR-013**: O sistema DEVE captar o microfone e o som do computador, com a opção de usar só um deles.
- **FR-014**: O áudio da reunião DEVE ser apagado quando a transcrição for confirmada, ou em até 7 dias.
- **FR-015**: O resumo DEVE sugerir no máximo três tarefas e nunca criar nada sozinho.

### Key Entities

- **Fala**: áudio curto do ditado. Existe só até virar texto.
- **Imagem da conversa**: recorte ou arquivo ligado a uma mensagem do chat.
- **Reunião**: gravação temporária, transcrição corrigível, resumo e as tarefas escolhidas.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Uma fala de 10 segundos vira texto em até 5 segundos, com a Makima em uso normal.
- **SC-002**: Em 20 frases do dia a dia, pelo menos 17 não precisam de correção que mude o sentido.
- **SC-003**: Com a configuração padrão, nenhum áudio sai para serviços externos nas três histórias.
- **SC-004**: Do recorte até a pergunta enviada são no máximo dois passos, além de escrever.
- **SC-005**: Uma reunião de 30 minutos fica transcrita em até 30 minutos, sem deixar o resto da Makima lento.
- **SC-006**: Em testes com cancelamento, erro e conteúdo de saúde, nada é transmitido indevidamente e nenhum arquivo temporário sobra.

## Assumptions

- **Conferir antes de planejar**: o servidor não tem placa de vídeo. Medir a velocidade e a qualidade da transcrição em português é o primeiro passo. Se SC-001 não for possível, a alternativa a estudar é transcrever no próprio computador.
- **Conferir antes de planejar**: como o chat do app entrega uma imagem ao Hermes. Hoje isso só está em uso pelos canais de mensagem.
- Há um único usuário, com o programa do Windows instalado no computador pessoal.
- Avisar os participantes de uma reunião e respeitar as regras da empresa é responsabilidade de quem grava.
- As histórias são independentes. A 1 e a 2 podem ser entregues sem a 3.

**Fora do escopo**

- Sugestões ao vivo durante a reunião, tradução simultânea e réplicas prontas para vendas.
- Esconder a Makima do compartilhamento de tela.
- Entrar na reunião como participante ou robô.
- Resposta falada, celular (spec 099), macOS e Linux.
