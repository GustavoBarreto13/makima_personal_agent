# Feature Specification: Makima Desktop para Windows

**Feature Branch**: `093-makima-desktop`

**Created**: 2026-12-25

**Status**: Draft

**Input**: proposta de 24/12/2026 em `docs/planos/093-makima-desktop/spec.md`: "Quero abrir a Makima pelo menu Iniciar, receber as mudanças do site e registrar algo sem perder o contexto do trabalho."

## Resumo

Um programa instalado no Windows mostra a mesma Makima do site e acrescenta o que só um programa pode fazer. São 14 histórias, uma por etapa da proposta, em três marcos:

| Marco | Histórias | O que passa a ser possível |
|---|---|---|
| 1. Uso inicial | 1 a 4 | Instalar, entrar, usar pelo teclado e receber mudanças do site |
| 2. Uso cotidiano | 5 a 9 | Deixar a Makima por perto e agir sem trocar de contexto |
| 3. Extras opcionais | 10 a 14 | Integrar conteúdo, aparelhos e rotinas |

**O marco 1 é o MVP e funciona sozinho.** Os marcos 2 e 3 são backlog: cada história só começa quando for escolhida.

### O que muda quando o site é publicado

| Mudança | Como chega ao computador |
|---|---|
| Tela, design, correção ou agente novo que usa recursos existentes | Pela publicação do site, ao abrir ou aceitar a atualização |
| Regras dos agentes e rotinas do servidor | Na próxima operação |
| Tecla de um atalho já configurável | Preferência local, na hora |
| Recurso novo do Windows, permissão, bandeja ou atualizador | Versão nova do programa |
| Tela que depende de recurso nativo ausente | O site percebe, oferece atualizar e mantém o resto funcionando |

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Instalar e abrir pelo menu Iniciar (Priority: P1) · Marco 1

Quero instalar a Makima num computador comum e abri-la pelo menu Iniciar, sem terminal nem ferramentas de programação.

**Why this priority**: sem programa instalado, nenhuma outra história existe.

**Independent Test**: num Windows 11 limpo, instalar, abrir, derrubar a conexão e voltar a usar sem reinstalar.

**Acceptance Scenarios**:

1. **Given** um Windows 11 limpo, **When** executo o instalador de teste e abro pelo Iniciar, **Then** vejo o login ou o Hoje, sem usar terminal.
2. **Given** o componente de navegação do Windows ausente, **When** instalo ou abro, **Then** o programa oferece recuperá-lo.
3. **Given** o servidor fora do ar, **When** abro, **Then** vejo uma explicação, detalhes sem credenciais e "Tentar novamente", nunca uma tela branca.
4. **Given** o servidor de volta, **When** toco em "Tentar novamente", **Then** continuo de onde deveria, sem reinstalar.

---

### User Story 2 - Entrar com o Google e proteger a sessão (Priority: P1) · Marco 1

Quero entrar com a minha conta e controlar quem vê meus dados num computador que outras pessoas podem usar.

**Why this priority**: os dados são pessoais, financeiros e de saúde.

**Independent Test**: entrar, reiniciar, sair, revogar o aparelho por outro dispositivo e conferir que nada fica visível.

**Acceptance Scenarios**:

1. **Given** o programa sem sessão, **When** escolho entrar, **Then** o navegador padrão abre o Google e, ao concluir, o programa entra sozinho.
2. **Given** uma sessão válida, **When** reinicio o computador, **Then** o programa abre já conectado.
3. **Given** um login cancelado, expirado, repetido ou vindo de outra origem, **When** o retorno chega, **Then** ele é recusado e posso tentar de novo.
4. **Given** o aparelho revogado em outro lugar, **When** faço a próxima ação depois de até 1 minuto, **Then** o programa pede login.
5. **Given** o bloqueio ligado, **When** minimizo, suspendo ou fico inativo pelo tempo escolhido, **Then** o conteúdo some até eu me identificar.
6. **Given** que saí da conta, **When** outra pessoa abre o programa, **Then** nenhuma janela, aviso ou cópia local mostra dados anteriores.

---

### User Story 3 - Receber as mudanças do site sem reinstalar (Priority: P1) · Marco 1

Quero que uma tela publicada no site apareça no computador sem baixar outro instalador.

**Why this priority**: é o que evita manter dois produtos.

**Independent Test**: publicar duas mudanças seguidas e ver as duas na mesma instalação.

**Acceptance Scenarios**:

1. **Given** a mesma instalação, **When** duas mudanças são publicadas em sequência, **Then** vejo as duas sem reinstalar.
2. **Given** um formulário aberto ou foco em andamento, **When** há versão nova, **Then** posso adiar, e texto e sessão são preservados.
3. **Given** a tela Ajuda, **When** a abro, **Then** vejo separadas a versão do site e a do programa.
4. **Given** uma tela que pede um recurso nativo ausente, **When** a abro, **Then** recebo a oferta de atualizar e o resto continua funcionando.
5. **Given** uma tarefa criada no computador, **When** abro o Android, **Then** ela está lá, e desfazer no computador vale nos dois.
6. **Given** queda de rede durante um envio, **When** a conexão volta, **Then** o programa confere o resultado antes de reenviar e nada é duplicado.

---

### User Story 4 - Janelas, navegação e atalhos (Priority: P1) · Marco 1

Quero usar a Makima pelo teclado e pôr dois agentes lado a lado.

**Why this priority**: é a diferença entre um site numa janela e um programa de computador.

**Independent Test**: abrir Kaguya e Kurisu lado a lado, navegar sem mouse e desconectar um monitor.

**Acceptance Scenarios**:

1. **Given** o programa aberto, **When** destaco um agente, **Then** ele abre em outra janela com a mesma sessão.
2. **Given** janelas em dois monitores, **When** um é desconectado, **Then** as duas voltam para a área visível.
3. **Given** o programa já aberto, **When** abro de novo pelo Iniciar, **Then** a janela existente vem à frente, sem duplicar.
4. **Given** o foco num editor, **When** uso Ctrl + Z, **Then** o editor desfaz; fora dele, desfaço a última ação identificada na tela.
5. **Given** só o teclado, **When** uso os atalhos do [contrato](contracts/ui.md), **Then** chego a Hoje, Conversar, Avisos, busca, voltar, avançar e tela cheia, com foco sempre visível.

---

### User Story 5 - Ficar disponível na bandeja (Priority: P2) · Marco 2

Quero acessar ações frequentes sem manter a janela aberta.

**Why this priority**: prepara captura, avisos e mini janelas, mas o MVP vive sem ela.

**Independent Test**: reiniciar o Windows com cada preferência e confirmar uma única instância.

**Acceptance Scenarios**:

1. **Given** o primeiro fechamento da janela, **When** fecho, **Then** o programa explica onde ficou e deixa escolher entre encerrar, recolher ou perguntar.
2. **Given** o programa recolhido, **When** abro o menu da bandeja, **Then** vejo só ações disponíveis agora.
3. **Given** "Sair", **When** confirmo, **Then** atalhos são liberados e nenhum processo do programa continua.
4. **Given** uma instalação nova, **When** reinicio o Windows, **Then** o programa não inicia sozinho, a menos que eu tenha ligado isso.

---

### User Story 6 - Instalar e atualizar com segurança (Priority: P2) · Marco 2

Quero que o programa se atualize sem perder trabalho e volte atrás se algo der errado.

**Why this priority**: necessária antes de qualquer distribuição automática.

**Independent Test**: atualizar uma versão antiga, interromper o download e oferecer um pacote inválido.

**Acceptance Scenarios**:

1. **Given** uma versão nova, **When** sou avisado, **Then** vejo as notas e posso adiar ou reiniciar depois de salvar.
2. **Given** um pacote com assinatura inválida ou download interrompido, **When** a atualização tenta seguir, **Then** ela é recusada e a versão atual continua funcionando.
3. **Given** uma versão com defeito, **When** peço recuperação, **Then** volto a uma versão anterior assinada e compatível.
4. **Given** a desinstalação, **When** concluo, **Then** atalhos e associações somem, sou informado sobre preferências e pendências locais, e os dados do servidor ficam intactos.

---

### User Story 7 - Avisos do Windows ligados à Central (Priority: P2) · Marco 2

Quero resolver ações curtas direto no aviso.

**Why this priority**: reduz trocas de tela, mas depende da bandeja.

**Independent Test**: com site e programa abertos, gerar um aviso e conferir uma entrega só.

**Acceptance Scenarios**:

1. **Given** site e programa abertos, **When** um aviso é gerado, **Then** ele aparece uma vez, com texto genérico por padrão.
2. **Given** Não Perturbe, silêncio ou foco ligados, **When** chega um aviso, **Then** a preferência é respeitada.
3. **Given** um item já concluído em outro aparelho, **When** clico na ação do aviso, **Then** nada é repetido e sou informado.
4. **Given** uma ação feita pelo aviso, **When** escolho Desfazer, **Then** ela é revertida uma única vez.
5. **Given** um aviso sem suporte a botões, **When** clico nele, **Then** o destino equivalente abre.

---

### User Story 8 - Captura e busca globais, Makima Quick (Priority: P2) · Marco 2

Quero registrar algo em até dois passos e voltar ao programa em que estava.

**Why this priority**: é o maior ganho diário depois do MVP.

**Independent Test**: dez capturas claras a partir de outro programa, sem duplicatas.

**Acceptance Scenarios**:

1. **Given** outro programa em primeiro plano, **When** uso o atalho global, **Then** o painel abre no monitor ativo e Esc devolve o foco.
2. **Given** uma frase clara, **When** pressiono Enter, **Then** o registro é salvo uma vez, com agente, resultado e Desfazer visíveis.
3. **Given** uma frase ambígua, **When** envio, **Then** só o dado que falta é perguntado.
4. **Given** erro ou queda de rede, **When** o envio falha, **Then** o texto é preservado.
5. **Given** um atalho já usado por outro programa, **When** tento escolhê-lo, **Then** o anterior é mantido e sou avisado.

---

### User Story 9 - Mini janelas de foco, notas e conversa (Priority: P2) · Marco 2

Quero uma ferramenta pequena sobre os outros programas.

**Why this priority**: útil no dia a dia, mas repete funções que já existem na janela principal.

**Independent Test**: iniciar foco no site, pausar no computador e retomar no Android com uma sessão só.

**Acceptance Scenarios**:

1. **Given** um foco iniciado no site, **When** abro a mini janela, **Then** ela mostra a mesma sessão e permite pausar, retomar e concluir.
2. **Given** a mini janela fechada, **When** a atividade está em andamento, **Then** ela continua.
3. **Given** uma nota ou conversa em mini janela, **When** reabro, **Then** volto ao mesmo ponto.
4. **Given** o bloqueio acionado, **When** há mini janelas abertas, **Then** todas ocultam o conteúdo.

---

### User Story 10 - Arquivos, texto e capturas de tela (Priority: P3) · Marco 3

Quero mandar conteúdo de outro programa para o agente certo, vendo antes o que será enviado.

**Why this priority**: opcional; já é possível importar pela tela do agente.

**Independent Test**: cancelar um PDF e uma captura sem transmitir nada; depois importar e desfazer.

**Acceptance Scenarios**:

1. **Given** um arquivo ou texto escolhido, **When** aciono o envio, **Then** vejo prévia e destino antes de qualquer transmissão.
2. **Given** a prévia, **When** cancelo, **Then** nada é transmitido e temporários são apagados.
3. **Given** um formato sem importador ou link malformado, **When** tento abrir, **Then** sou informado e o original é preservado.
4. **Given** conteúdo de saúde, **When** envio, **Then** ele não sai da Makima para serviços externos.

---

### User Story 11 - Widgets na área de trabalho (Priority: P3) · Marco 3

Quero consultar e atualizar informações sem abrir a janela principal.

**Why this priority**: opcional e com custo permanente de recursos.

**Independent Test**: duas instâncias diferentes, reiniciar, remover um monitor e recuperar posições.

**Acceptance Scenarios**:

1. **Given** dois widgets configurados, **When** reinicio ou removo um monitor, **Then** cada um volta com sua configuração, em área visível.
2. **Given** um item concluído pelo widget, **When** escolho Desfazer, **Then** ele volta.
3. **Given** a configuração padrão, **When** há valores privados, **Then** eles aparecem ocultos.
4. **Given** dados antigos ou envio pendente, **When** olho o widget, **Then** isso está indicado.

---

### User Story 12 - Continuar entre Windows e Android (Priority: P3) · Marco 3

Quero trocar de aparelho sem perder progresso.

**Why this priority**: opcional; os dados já são os mesmos nos dois.

**Independent Test**: começar no Android e continuar no computador, depois o inverso.

**Acceptance Scenarios**:

1. **Given** uma atividade em um aparelho, **When** a envio ao outro e aceito lá, **Then** ela abre no mesmo ponto.
2. **Given** edições simultâneas, **When** ambas são salvas, **Then** nenhuma é sobrescrita em silêncio.
3. **Given** destino desligado ou envio recusado, **When** envio, **Then** sou informado e nada se perde.
4. **Given** a central de aparelhos, **When** revogo um, **Then** ele perde o acesso.

---

### User Story 13 - Personagem flutuante e voz (Priority: P3) · Marco 3

Quero chamar a assistente por um gesto e poder escondê-la por completo.

**Why this priority**: experimental, desligada por padrão.

**Independent Test**: negar o microfone, cancelar uma fala e conferir ausência de captura em repouso.

**Acceptance Scenarios**:

1. **Given** uma instalação nova, **When** abro o programa, **Then** personagem e voz estão desligadas.
2. **Given** a voz ligada, **When** solto ou cancelo o botão de falar, **Then** o microfone desliga.
3. **Given** uma fala transcrita, **When** ela aparece, **Then** posso revisar antes de enviar.
4. **Given** movimento reduzido, apresentação ou bloqueio, **When** a personagem está ligada, **Then** ela respeita a condição.

---

### User Story 14 - Rotinas locais e uso sem conexão (Priority: P3) · Marco 3

Quero executar sequências que eu escolhi e continuar registrando durante quedas de conexão.

**Why this priority**: a mais complexa e a menos urgente.

**Independent Test**: interromper uma rotina no meio; criar itens sem conexão, reiniciar, cancelar um e reconectar duas vezes.

**Acceptance Scenarios**:

1. **Given** uma rotina, **When** a inicio, **Then** vejo as ações antes, só programas cadastrados abrem e cada passo mostra o resultado.
2. **Given** uma rotina interrompida, **When** paro no meio, **Then** o que foi feito continua reversível e nenhum documento aberto é fechado.
3. **Given** itens criados sem conexão, **When** reconecto duas vezes, **Then** cada um é enviado uma única vez e o cancelado não é enviado.
4. **Given** um conflito, **When** ele ocorre, **Then** comparo as versões antes de escolher.

### Edge Cases

- Servidor cai entre o envio e a confirmação: mostrar "conferindo", nunca "salvo".
- Conflito com mudança feita em outro aparelho: avisar e manter o Desfazer da ação anterior.
- Retorno de login depois de cancelar ou em duplicidade: recusar.
- Programa antigo com site novo, e o contrário: desabilitar só o recurso incompatível.
- Escala diferente entre monitores, suspensão durante foco, troca de conta com janelas abertas.
- Sair com pendências ainda não enviadas: oferecer sincronizar ou cancelar a saída.

## Requirements *(mandatory)*

### Functional Requirements

**Gerais, valem para todas as histórias**

- **FR-001**: Todas as funções do marco 1 DEVEM funcionar com as integrações dos marcos 2 e 3 desligadas ou ausentes.
- **FR-002**: Toda ação que altera dados ou preferências DEVE oferecer Desfazer, que continua disponível após recarga, erro ou conflito. Sem volta possível, DEVE pedir confirmação antes.
- **FR-003**: O sistema DEVE diferenciar dado antigo, envio pendente e envio confirmado.
- **FR-004**: Dados de saúde DEVEM permanecer dentro da Makima, inclusive em diagnósticos e registros de erro.
- **FR-005**: O site no navegador e o Android DEVEM continuar funcionando sem o programa.
- **FR-006**: As telas DEVEM seguir o padrão visual da Makima, com tema claro e escuro, teclado, foco visível e movimento reduzido.
- **FR-007**: O Hoje DEVE manter até três prioridades visíveis, sem sequências nem cobrança.

**Marco 1**

- **FR-008** (US1): O instalador DEVE funcionar no Windows 11 x64 sem ferramentas de desenvolvimento e tratar a falta do componente de navegação.
- **FR-009** (US1): Falhas de conexão DEVEM mostrar uma tela de recuperação própria do programa.
- **FR-010** (US2): O login DEVE ocorrer no navegador padrão, com autorização temporária, de uso único e ligada à tentativa que a iniciou.
- **FR-011** (US2): As credenciais DEVEM ficar no cofre do sistema e nunca em endereços, registros de erro ou ao alcance das páginas do site.
- **FR-012** (US2): O usuário DEVE poder cancelar, repetir, sair e revogar o aparelho. Sair DEVE limpar sessão, cópias locais e avisos.
- **FR-013** (US2): O bloqueio local DEVE ser separado de sair e ocultar todas as superfícies.
- **FR-014** (US2): O site só DEVE alcançar os recursos nativos liberados para aquela origem, janela e operação.
- **FR-015** (US3): O programa DEVE mostrar a versão publicada do site e avisar de versão nova sem descartar rascunho ou foco.
- **FR-016** (US3): Ajuda DEVE mostrar a versão do site e a do programa em separado.
- **FR-017** (US3): O site DEVE detectar os recursos disponíveis e degradar só o que faltar.
- **FR-018** (US4): O usuário DEVE poder abrir agentes em janelas próprias, com tamanho e posição restaurados dentro da área visível.
- **FR-019** (US4): O programa DEVE manter uma única instância principal.
- **FR-020** (US4): Os atalhos DEVEM seguir o [contrato](contracts/ui.md) e ceder a vez aos editores.

**Marco 2**

- **FR-021** (US5): A bandeja DEVE oferecer ações rápidas, e o início com o Windows DEVE ser opcional e desligado por padrão.
- **FR-022** (US6): Atualizações sem assinatura válida DEVEM ser recusadas, e deve existir retorno a uma versão anterior.
- **FR-023** (US7): Avisos DEVEM usar as preferências da Central, não se repetir e validar o estado do item antes de agir.
- **FR-024** (US8): A captura DEVE levar no máximo dois passos além da digitação, enviar uma vez e preservar o texto em falha.
- **FR-025** (US9): Mini janelas DEVEM compartilhar o estado com o site e o Android.

**Marco 3**

- **FR-026** (US10): Nenhum conteúdo externo DEVE ser transmitido sem prévia e confirmação. Não pode haver leitura contínua da área de transferência nem execução de comandos por link.
- **FR-027** (US11): Widgets DEVEM ter configuração por instância e ocultar valores privados por padrão.
- **FR-028** (US12): Continuar em outro aparelho DEVE exigir aceite e nunca sobrescrever em silêncio. A presença é opcional e não registra programas abertos.
- **FR-029** (US13): Personagem e voz DEVEM vir desligadas, sem captura de áudio em repouso.
- **FR-030** (US14): Rotinas DEVEM abrir só programas cadastrados, com prévia e resultado por passo. A fila sem conexão DEVE enviar cada item uma única vez.

### Key Entities

- **Aparelho conectado**: computador ou celular com sessão própria. Tem nome, plataforma, último uso e revogação.
- **Tentativa de login**: pedido temporário de uso único, ligado ao programa que o iniciou.
- **Recurso nativo**: algo que o programa sabe fazer e o site pode consultar, com a versão mínima.
- **Preferência do aparelho**: janela, atalho, bloqueio e início. Vale só neste computador.
- **Captura, widget, rotina e pendência**: entram com as histórias 8, 11 e 14.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Instalar, entrar e ver o Hoje num Windows limpo em até 5 minutos, sem terminal.
- **SC-002**: Duas publicações seguidas do site aparecem na mesma instalação, sem reinstalar.
- **SC-003**: 100% das tentativas de teste com origem externa, retorno de login repetido e pacote inválido são recusadas, sem conteúdo privado em avisos ou registros de erro.
- **SC-004**: Depois de sair ou trocar de conta, nenhuma superfície mostra dados anteriores.
- **SC-005**: Todo o marco 1 pode ser usado só com o teclado.
- **SC-006**: Em dez capturas claras, todas são salvas em até duas ações além da digitação, sem duplicatas, e todas podem ser desfeitas (marco 2).
- **SC-007**: Memória, processamento e tempo de reabertura após 30 minutos recolhido são medidos e comparados com o site instalado como PWA no mesmo computador, antes de fixar limites (marco 2).
- **SC-008**: A cada entrega que muda o site, os fluxos compartilhados passam no navegador e no Android, em claro e escuro e abaixo de 640 px.

## Assumptions

- Existe um computador ou máquina virtual com Windows 11 x64 para a conferência. O servidor é Linux e não executa o programa.
- Há um único usuário, com a conta já autorizada na Makima.
- A versão de teste do marco 1 é instalada à mão e não tem assinatura de editor, então o Windows pode mostrar um alerta. A compra do certificado é decidida na história 6.
- A PWA continua disponível para quem só quer uma janela instalada.
- Fora do escopo: servidor local, controle geral do computador, migração do Android, macOS e Linux.

## Rastreabilidade

As etapas 1 a 14 da proposta são as histórias 1 a 14. As histórias US1 a US5 e os requisitos FR-01 a FR-10 da proposta estão cobertos por: US1 → 1 a 4; US2 → 5 a 7; US3 → 8; US4 → 9; US5 → 10 a 13. A história 14 amplia o uso sem conexão. Os textos de atalhos, captura, importação, preferências, rotinas e versões ficam em [contracts/ui.md](contracts/ui.md).
