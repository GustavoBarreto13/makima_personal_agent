# Feature Specification: Widgets dos agentes e galeria

**Feature Branch**: `098-widgets-agentes`

**Created**: 2026-12-26

**Status**: Planejada (nada implementado)

**Input**: Etapas 6 e 7 da [proposta do Mobile Rework](../../docs/planos/097-mobile-rework/spec.md). Kaguya: #1165 e #1166. Visual, prioridade e suavidade definidos pelo Gustavo em 26/12/2026.

## Resumo

Registrar, ver as tarefas, ver a agenda e anotar refeições e água direto da tela inicial do Android, sem abrir a Makima. Os quatro widgets principais são **Captura rápida, Tarefas, Agenda e Maomao**. Os outros só entram depois que esses quatro estiverem suaves no celular do Gustavo.

## Regra número 1: suave de usar

**Todo widget tem que ser bem suave de usar. Isto é condição de entrega: widget que trava, pisca ou faz esperar não vai ao ar, mesmo que o resto funcione.** Quando suavidade e quantidade de recursos entrarem em conflito, sai o recurso.

| Suave quer dizer | Na prática |
|---|---|
| Responde na hora | O toque muda o widget em até meio segundo, sem esperar a internet |
| Não pisca | Atualizar troca só o que mudou. Nunca some tudo, nunca aparece "Carregando" por cima de dados |
| Não perde o lugar | A lista continua onde estava depois de concluir, desfazer ou atualizar |
| Não faz pensar | Uma ação principal por widget. Concluir leva um toque. Registrar leva dois passos: escrever e salvar |
| Não erra o dedo | Alvos de pelo menos 48 dp, sem dois botões colados |
| Não pune | Tudo tem Desfazer. Sem internet, o toque vale e é enviado depois |
| Não grita | Sem vermelho de atraso, sem contagem de atrasadas, sem sequências. Movimento curto, que respeita "Reduzir animações" |

### O que já existe e o que hoje não é suave

Cinco widgets: Tarefas, Agenda, Hábitos, um hábito e Nami. Cada um guarda a própria configuração e tem modo discreto. Hoje:

- o toque espera o servidor responder antes de mudar qualquer coisa;
- sem internet, o toque é recusado;
- cada toque redesenha todos os widgets e, segundos depois, busca tudo de novo;
- só a última ação tem Desfazer, por 8 segundos;
- a tarefa concluída some na hora, e a próxima sobe para debaixo do dedo;
- Tarefas e Agenda mostram atraso em vermelho e com contagem;
- Hábitos mostra porcentagem e um anel de consistência.

## Clarifications

### Session 2026-12-26

- Q: Qual o visual dos widgets? → A: Um só, em linha com os widgets do Makima Desktop (spec 093). Saem os três estilos à escolha.
- Q: E a Agenda? → A: Bem parecida com a do Google Calendar, com o número e o dia da semana em **uma linha acima** dos compromissos, nunca numa coluna ao lado.
- Q: Quais são os principais? → A: Captura rápida, Tarefas e Agenda.
- Q: O que não pode faltar? → A: Ser bem suave de usar, em todos.
- Q: E a Maomao? → A: Precisa de um widget bom, porque é atualizada algumas vezes por dia. Substitui a decisão de ela ser só um atalho.
- Q: A ordem está certa? → A: Sim: principais, galeria, Agora e Continuar, e o resto em espera.

### Decisões confirmadas pelo Gustavo em 26/12/2026

- **Meu dia vira uma visão do widget Tarefas**, em vez de um widget à parte.
- **O cronômetro de foco mora no widget Agora**: começar 15 minutos transforma o próprio widget no cronômetro.
- **Violet vira um botão opcional da Captura rápida**, sem conteúdo à mostra, em vez de um atalho separado.
- Nota adesiva, Estudar, Agente e Favoritos ficam **em espera**: só são feitos se o Gustavo sentir falta.

### Decisão mostrada ao Gustavo no desenho

- **O widget da Maomao mostra só palavras do dia a dia**: Café, Almoço, Lanche, Janta e Água. Sintoma, fase do intestino, nome de comida, suplemento e peso nunca aparecem na tela inicial.

## Os widgets, por ordem

| Ordem | Widget | Para quê | Situação |
|---|---|---|---|
| Principal | Captura rápida | Tirar da cabeça sem abrir o app | Novo |
| Principal | Tarefas, com a visão Meu dia | Ver e concluir | Existe, melhora |
| Principal | Agenda | Saber o que vem | Existe, muda o visual |
| Principal | Maomao | Anotar refeição e água várias vezes ao dia | Novo |
| Bom no dia a dia | Agora, com foco | Destravar o começo com um passo só | Novo |
| Bom no dia a dia | Continuar | Livro, anime, série e jogo de onde parou | Novo |
| Já existem | Hábitos, um hábito, Nami | Marcar hábito, registrar gasto | Só visual e suavidade |
| Em espera | Nota adesiva, Estudar, Agente, Favoritos | Usos de vez em quando | Só se fizer falta |

## Visual

- Cartão arredondado que deixa ver o papel de parede, com transparência ajustável de 0 a 60%. Acima disso o texto perde leitura, porque o widget do Android não aceita o contorno usado no desktop.
- **Tarefas**: grupos que recolhem (Hoje aberto, Se sobrar energia e Amanhã recolhidos), caixinha na cor da prioridade, horário à direita e, embaixo, lista, prioridade e etiquetas.
- **Agenda**: mês no alto e botão de adicionar. Cada dia começa com uma linha só, como "**26** sábado", com hoje dentro de um círculo. Os compromissos usam a largura toda, em blocos na cor do calendário, com horário de início e fim e local. Uma linha marca o agora. Tarefas têm um círculo para concluir.
- **Agenda, visão de mês**: grade com os compromissos em faixas. Tocar num dia abre esse dia no Calendário.
- **Maomao**: quatro refeições lado a lado, uma linha de água com "½" e "+ garrafa", e dois botões, Pequena dose e Como estou. Refeição anotada ganha um visto. A que ainda não foi anotada fica igual às outras, sem destaque de falta. A escolha de quanto comeu aparece no lugar da linha de água, sem mudar o tamanho do cartão.
- Tema claro, escuro ou automático.

## Detalhe de cada widget

Medidas, desenhos e textos exatos estão em [contracts/ui.md](contracts/ui.md). Aqui fica o comportamento.

### Tamanhos

| Nome | Células (largura × altura) | Regra |
|---|---|---|
| Pequeno | até 2 × 2 | Uma informação e uma ação |
| Médio | 3 ou 4 × 2 | O essencial, sem cabeçalho quando faltar altura |
| Grande | 3 ou 4 × 3 ou mais | Tudo, com lista que rola |

Ao diminuir, some nesta ordem: etiquetas, lista e prioridade, botões extras, cabeçalho. Título, horário e ação principal ficam.

### O que acontece num toque

1. O item muda na tela: visto, cor ou número novo.
2. A linha de baixo troca para "Concluída · Desfazer". O cartão não muda de tamanho.
3. O envio segue sozinho, com o dia e a hora do toque.
4. Deu certo: nada mais acontece na tela.
5. Sem internet: a linha de baixo diz quantos registros esperam. O envio sai quando a internet voltar.
6. Recusado: o item volta e a linha de baixo explica em uma frase.
7. Depois de 60 segundos, a linha de baixo volta ao horário da última atualização.

**Vários toques seguidos**: "Desfazer" na linha de baixo volta o último. Tocar de novo num item ainda apagado volta só aquele. O resto fica em "Feito pelos widgets".

### 1. Captura rápida

**Para quê**: guardar algo antes de esquecer.

| Item | Comportamento |
|---|---|
| Botões | Até quatro. De início: Texto, Tarefa, Gasto e Nota. Podem ser trocados por qualquer ação do Registrar |
| Pequeno | Dois botões, só com ícone e nome para leitor de tela |
| Largo, com uma linha de altura | Quatro botões com ícone e nome |
| Texto | Abre o Registrar sem tipo. A Makima entende o que é e mostra a prévia |
| Tarefa, Gasto, Nota, Receita | Abre já no tipo. Salva ali mesmo |
| Diário, Foco, Leitura e os demais | Abre o registro do agente dono, como o Registrar faz hoje |

**A janela de escrever**: campo com teclado aberto, o que a Makima entendeu logo abaixo (data, lista, valor) e um botão Salvar. "Mais opções" leva ao Registrar completo.

**Fechar**: Voltar ou tocar fora fecha e guarda o rascunho. Ao reabrir, o texto está lá com "Limpar" ao lado. Limpar tem Desfazer.

**Depois de salvar**: volta para onde a pessoa estava. A confirmação com Desfazer aparece na janela que fecha e, por 60 segundos, no próprio widget.

**Falta informação** (gasto sem valor, por exemplo): Salvar não fecha. O campo que falta aparece com uma frase curta.

**Modo privado**: não muda, porque o widget não mostra dado nenhum. O rascunho nunca aparece na tela inicial.

### 2. Tarefas

**Para quê**: ver o que importa hoje e concluir.

**Visões**: Meu dia (padrão em widget novo) ou uma lista, etiqueta, visão pronta ou filtro salvo.

| Grupo em Meu dia | Mostra | De início |
|---|---|---|
| Hoje | Até três prioridades, escolhidas pela mesma regra do Hoje do app | Aberto |
| Se sobrar energia | Até dez, com "Mais N na Kaguya" | Recolhido |
| Amanhã | Tarefas de amanhã | Recolhido |

Numa lista ou filtro, os grupos são por dia (Hoje, Amanhã, dia da semana, Depois, Sem data). Só o primeiro nasce aberto. Cada grupo mostra cinco linhas e "Mais N". Aberto ou recolhido fica guardado em cada widget.

**Linha**: caixinha com a cor da prioridade, título em até duas linhas, horário à direita e, embaixo, lista, prioridade escrita e até duas etiquetas. A prioridade nunca depende só da cor.

| Toque | Resultado |
|---|---|
| Caixinha | Conclui. A linha fica no lugar, apagada e com visto, até o prazo do Desfazer acabar |
| Título | Abre a tarefa no app |
| Nome do grupo | Abre ou recolhe |
| Botão de adicionar | Abre a escrita já na lista e no dia do widget |
| Botão de filtro | Abre os filtros deste widget |

**Tarefa que se repete**: concluir vale só para a vez de hoje. Desfazer volta a mesma vez, sem criar outra.

**Tarefa com subtarefas ou bloqueada**: se a Kaguya não deixar concluir, o item volta com o motivo dela.

**Tarefa de pagamento**: concluir não lança a despesa. O toque na caixinha abre a tarefa no app, onde a pessoa confirma o valor.

**Tarefas de dias anteriores**: aparecem junto das outras, sem data, cor ou palavra de atraso.

**Pequeno**: a primeira prioridade, com caixinha. Concluída, entra a próxima quando o prazo do Desfazer acabar.

**Vazio**: "Nada pedindo você agora." com o botão de adicionar. Com filtro: "Nada com esses filtros." e "Limpar filtros".

**Modo privado**: só "3 para hoje" e o botão de adicionar. As caixinhas somem, para ninguém concluir sem saber o quê.

### 3. Agenda

**Para quê**: saber o que vem, como no Google Calendar.

**Lista**: mês no alto. Cada dia começa com uma linha só, como "**26** sábado". Hoje fica num círculo. Dias sem nada não aparecem, menos hoje, que diz "Nada marcado hoje". O período padrão são os próximos 30 dias, ajustável.

| Item | Aparência | Toque |
|---|---|---|
| Dia inteiro (feriado, aniversário) | Bloco baixo, no topo do dia | Abre o item |
| Compromisso | Bloco na cor do calendário, título, início e fim, local | Abre o item |
| Tarefa com data | Bloco claro com círculo | Círculo conclui, título abre |
| Conta a pagar | Bloco na cor da Nami, sem valor | Abre a conta |
| Item de saúde | Bloco cinza "Item privado" com horário | Abre o app |

**Ordem**: dia inteiro primeiro, depois por horário. Compromissos ao mesmo tempo ficam um embaixo do outro.

**Já passou**: compromissos de hoje que acabaram ficam mais claros. A linha do agora fica entre o último que começou e o próximo. Ela anda a cada atualização, não minuto a minuto.

**Compromisso de vários dias**: aparece em cada dia, com "dia 2 de 3".

**Mês**: começa no domingo, como o Google. Cada dia mostra até duas faixas com o começo do título, ou só a cor quando não couber, e "+N" para o resto. Setas trocam o mês e "Hoje" volta. Sem voltar por conta própria enquanto a pessoa olha: retorna ao mês atual na virada do dia.

**Pequeno**: hoje e o próximo compromisso. Sem nada à frente hoje, mostra o próximo dia que tem algo.

**Cores**: as mesmas do Calendário da Kaguya. O texto sobre a cor é claro ou escuro conforme o que for mais legível.

**Botão de adicionar**: abre a escrita no dia de hoje.

**Modo privado**: horários e cores, com "Ocupado" no lugar de título e local.

### 4. Maomao

**Para quê**: anotar refeição e água várias vezes por dia, sem pensar.

| Estado da refeição | Aparência | Toque |
|---|---|---|
| Sem anotação | Ícone e nome, igual às outras | Pergunta quanto comeu |
| Planejada | Igual, com um ponto discreto | Anota com um toque |
| Anotada | Fundo verde claro e visto | Abre a refeição na Maomao |

**A pergunta**: ocupa o lugar da linha de água, com "Tudo", "Boa parte" e "Umas garfadas". A refeição escolhida ganha contorno. Tocar nela de novo cancela. Sem resposta em cerca de 30 segundos, volta ao normal. "Não consegui agora" existe só no app: aqui, basta não tocar.

**Água**: total do dia, "½" e "+ garrafa". Com mais de uma garrafa cadastrada, usa a última. Sem nenhuma, o botão abre "Outro volume" no app. Nunca há meta, barra nem porcentagem.

**Pequena dose**: um toque anota, porque a quantidade já é pequena. Pode ser usada quantas vezes for preciso.

**Como estou**: abre no app o registro de como a pessoa está.

**Câmera**: abre no app o registro com foto. Nada é fotografado ou enviado pelo widget.

**Freezer**: confirmar uma refeição planejada com porções do freezer dá a mesma baixa que o app dá. Desfazer volta a refeição para planejada, sem baixa em dobro.

| Tamanho | Mostra |
|---|---|
| Pequeno | A refeição do horário com "Anotar". Se já foi anotada, a água |
| Médio | As quatro refeições e a água |
| Grande | Tudo, com câmera, Pequena dose e Como estou |

**Refeição do horário**: Café até 10h59, Almoço até 14h59, Lanche até 17h59, Janta depois. Serve só para escolher o que mostrar no pequeno. Nenhuma refeição é marcada como perdida.

**Virada do dia**: à meia-noite de São Paulo, tudo volta a ficar sem anotação. Se faltar internet, o widget mostra o dia novo vazio, nunca o de ontem.

**Modo privado ou proteção ligada**: só "Registrar" com um cadeado. O toque abre o app, com o desbloqueio antes.

### 5. Agora

**Para quê**: ajudar a começar quando está difícil escolher.

- Mostra **uma** sugestão, o primeiro passo dela e a lista. A sugestão vem da mesma regra do Hoje.
- Sem primeiro passo escrito, mostra o título da tarefa.
- **Trocar** passa para outra sugestão, até três, e volta à primeira. Não fica registrado como recusa.
- **Começar 15 min** inicia o foco e o widget vira o cronômetro, com anel, tempo, Pausar e Concluir.
- **Concluir** encerra o foco, não a tarefa. Depois disso, o widget oferece "Concluir tarefa" e "Mais 15 min".
- Foco começado no computador ou no app também aparece aqui.
- O tempo é contado pelo Android. O anel avança aos poucos. Se o celular não atualizar, aparece "Termina às 15:20".
- **Vazio**: "Nada pedindo você agora."
- **Modo privado**: "Uma sugestão para você" e Começar. No cronômetro, só o tempo.

### 6. Continuar

**Para quê**: voltar ao que estava lendo, vendo ou jogando.

| Tipo | Mostra | Ação |
|---|---|---|
| Livro ou mangá | Página ou capítulo atual | "Marcar página" abre o registro de leitura no livro |
| Anime ou série | Episódio atual | "+1 episódio", com um toque |
| Jogo | Última vez que jogou | "Registrar" abre a sessão no jogo |

- Até quatro obras, da mais recente para a mais antiga. Uma obra fixada fica em primeiro.
- A ordem só muda na atualização, nunca logo depois do toque.
- No último episódio, "+1" termina a temporada, mas a nota e a conclusão da obra ficam no app.
- Se o progresso mudou em outro lugar, o widget mostra o número novo e não soma por cima.
- **Vazio**: "Nada em andamento." com "Escolher algo", que abre a lista de quero ver.
- **Modo privado**: tipo e ação, sem título, capa nem número.

### 7. Hábitos, Um hábito e Nami

- **Hábitos**: os que faltam hoje primeiro, com círculo colorido. Um toque marca e outro desmarca. Sem porcentagem, sequência nem dias perdidos.
- **Um hábito**: o cartão inteiro é o botão.
- **Nami**: "Livre" com o mesmo rótulo do Início dela, olho para mostrar ou ocultar e "Registrar gasto". Mostrar vale só naquele widget.

### 8. Em espera

Nota adesiva, Estudar, Agente e Favoritos têm só o desenho inicial. O detalhe é escrito se o Gustavo pedir um deles.

### Quando os widgets se atualizam

| Momento | O que acontece |
|---|---|
| Toque no widget | Na hora, só os que mostram aquele item |
| Mudança no app do mesmo celular | Ao gravar |
| Mudança no computador ou no site | Aviso silencioso, em até 2 minutos |
| Mudança feita por conversa (Telegram e afins) | Na próxima atualização, em até 30 minutos |
| De tempos em tempos | A cada 30 minutos, com internet |
| Meia-noite em São Paulo | Troca o dia, mesmo sem internet |
| Botão de atualizar | Na hora, mantendo os dados na tela |

O Android pode atrasar as atualizações automáticas para poupar bateria. Por isso, dado antigo sempre mostra o horário.

### Galeria e ajustes

**Widgets na tela inicial**, em Preferências, tem três partes:

1. **Principais**: os quatro, com nome, uma frase e Adicionar. "Mais 5 widgets" abre os outros.
2. **Na sua tela**: os já instalados, com Ajustar. Dois do mesmo tipo mostram a lista ou o filtro para diferenciar. Retirar é feito na tela inicial, porque o Android não deixa o app remover.
3. **Feito pelos widgets**: ações dos últimos 7 dias, com Desfazer.

**Ajustar** mostra a prévia no alto e muda na hora: o que mostrar, filtros, tema, transparência e esconder títulos. Cada mudança tem Desfazer. A mesma tela abre ao segurar o widget e tocar em configurar.

**Adicionar**: abre a confirmação do Android. Se o celular não aceitar, aparecem três passos com desenho.

### O que cada widget pode mostrar

| Widget | Normal | Modo privado | Nunca |
|---|---|---|---|
| Captura rápida | Botões | Igual | Rascunho |
| Tarefas | Título, lista, etiquetas | Quantidade de hoje | Título de saúde |
| Agenda | Título, horário, local | Horário e "Ocupado" | Título de saúde, valor de conta |
| Maomao | Refeição anotada, água | Botão neutro | Sintoma, fase, comida, suplemento, peso, emoção |
| Agora | Tarefa e primeiro passo | Só o tempo | Título de saúde |
| Continuar | Obra e progresso | Tipo | Nota e resenha |
| Hábitos | Nome | Quantidade | Nome de saúde |
| Nami | Valor livre, se a pessoa mostrar | Só Registrar gasto | Saldo, dívida, lançamentos |

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Registrar sem abrir o app (Priority: P1) · principal

Lembro de algo, toco em Tarefa na Captura rápida, escrevo e salvo. Volto para onde estava.

**Why this priority**: É o caminho mais curto entre lembrar e guardar.

**Independent Test**: Com o app fechado, registrar uma tarefa, um gasto e uma nota, um deles sem internet.

**Acceptance Scenarios**:

1. **Given** o app fechado, **When** toco em um botão, **Then** o campo aparece com o teclado aberto em até 1 segundo.
2. **Given** que escrevi, **When** salvo, **Then** a janela fecha, volto para a tela inicial e vejo a confirmação com Desfazer.
3. **Given** falta de internet, **When** salvo, **Then** o registro fica guardado e é enviado depois, uma vez só.
4. **Given** que fechei sem salvar, **When** abro de novo, **Then** o texto continua lá e nada foi gravado.
5. **Given** um botão da Violet, **When** toco, **Then** o app pede o desbloqueio, se houver, antes de abrir o registro.

---

### User Story 2 - Ver e concluir tarefas (Priority: P1) · principal

Olho o widget, vejo no máximo três prioridades do dia e concluo uma com um toque.

**Independent Test**: Concluir cinco tarefas seguidas, desfazer duas e repetir em modo avião.

**Acceptance Scenarios**:

1. **Given** um dia com vinte tarefas, **When** olho Meu dia, **Then** vejo até três prioridades, e o resto recolhido.
2. **Given** uma tarefa na lista, **When** toco na caixinha, **Then** ela aparece concluída em até meio segundo, a lista não pula e aparece Desfazer.
3. **Given** cinco toques seguidos em tarefas diferentes, **When** termino, **Then** as cinco estão concluídas, sem toque perdido nem repetido.
4. **Given** uma lista rolada até o meio, **When** o widget se atualiza, **Then** ela continua no meio.
5. **Given** filtros de lista, etiqueta, prioridade, data ou espaço, **When** olho o widget, **Then** ele diz o que está filtrado.
6. **Given** tarefas de dias anteriores, **When** olho o widget, **Then** não vejo vermelho nem contagem de atraso.

---

### User Story 3 - Ver a agenda (Priority: P1) · principal

Olho o widget e sei o que tenho hoje e nos próximos dias, como no Google Calendar.

**Independent Test**: Comparar com o Google Calendar no mesmo dia, no tamanho pequeno, no grande e na visão de mês.

**Acceptance Scenarios**:

1. **Given** um dia com compromissos, **When** olho, **Then** o número e o dia da semana estão em uma linha e os blocos ocupam a largura toda.
2. **Given** calendários com cores, **When** olho, **Then** cada bloco usa a cor do calendário dele, com texto legível.
3. **Given** a visão de mês, **When** toco num dia, **Then** o Calendário abre naquele dia.
4. **Given** o tamanho pequeno, **When** olho, **Then** vejo hoje e o próximo compromisso, com título e horário.
5. **Given** um item de saúde, **When** olho, **Then** vejo "Item privado" com o horário, sem o título.

---

### User Story 4 - Anotar refeição e água (Priority: P1) · principal

Acabei de almoçar. Toco em Almoço, toco em "Boa parte" e pronto. Mais tarde, toco em "+ garrafa".

**Why this priority**: É registrado algumas vezes por dia, e cada passo a mais vira motivo para deixar para depois.

**Independent Test**: Num dia comum, anotar as refeições e a água só pelo widget, desfazer uma e conferir na Maomao.

**Acceptance Scenarios**:

1. **Given** uma refeição sem anotação, **When** toco nela, **Then** o próprio widget pergunta quanto comi, com três opções, sem teclado e sem abrir o app.
2. **Given** a pergunta aberta, **When** escolho, **Then** a refeição ganha um visto na hora e aparece Desfazer.
3. **Given** uma refeição planejada na Maomao, **When** toco nela, **Then** fica anotada com um toque só.
4. **Given** a linha de água, **When** toco em "+ garrafa" ou "½", **Then** o registro entra com um toque.
5. **Given** uma refeição que não anotei, **When** olho o widget à noite, **Then** nada cobra, conta ou muda de cor.
6. **Given** alguém olhando minha tela inicial, **When** vê o widget, **Then** não descobre sintoma, fase, comida, suplemento nem peso.
7. **Given** o botão Como estou, **When** toco, **Then** o app abre o registro, com o desbloqueio antes, se houver.
8. **Given** a pergunta aberta e esquecida, **When** passam 30 segundos, **Then** o widget volta ao normal sem gravar nada.

---

### User Story 5 - Confiar no que o widget mostra (Priority: P1)

**Independent Test**: Concluir uma tarefa sem internet, com internet e pelo computador, e conferir o que cada widget mostra.

**Acceptance Scenarios**:

1. **Given** um toque já mostrado como feito, **When** o servidor recusa, **Then** o item volta ao estado anterior com uma frase curta dizendo o motivo.
2. **Given** falta de internet, **When** olho o widget, **Then** vejo os últimos dados com o horário, em tom discreto.
3. **Given** uma tarefa concluída no computador, **When** o celular tem internet, **Then** os widgets afetados mudam em até 2 minutos, sem abrir o app.
4. **Given** que o item mudou depois em outro lugar, **When** desfaço, **Then** a Makima avisa e não sobrescreve.
5. **Given** que saí da conta, **When** olho a tela inicial, **Then** nenhum widget mostra dados da conta anterior.
6. **Given** widgets instalados antes desta versão, **When** atualizo o app, **Then** continuam no lugar, com os filtros e fontes que eu tinha escolhido.

---

### User Story 6 - Achar, adicionar e ajustar (Priority: P2)

Abro a lista de widgets em Preferências, toco em Adicionar e ele aparece na tela inicial.

**Independent Test**: Adicionar um pela galeria, cancelar outro no meio e ajustar dois do mesmo tipo com filtros diferentes.

**Acceptance Scenarios**:

1. **Given** a galeria aberta, **When** olho, **Then** cada widget diz para que serve e mostra uma prévia com dados inventados.
2. **Given** um celular que não aceita adicionar pelo app, **When** toco em Adicionar, **Then** vejo um passo a passo curto.
3. **Given** que cancelei a inclusão, **When** volto, **Then** não há widget fantasma.
4. **Given** dois widgets do mesmo tipo, **When** mudo um, **Then** o outro não muda, e posso desfazer.
5. **Given** o modo privado, **When** olho o widget ou a prévia, **Then** não vejo títulos, nomes, capas nem valores.
6. **Given** uma ação feita por engano há 10 minutos, **When** abro "Feito pelos widgets", **Then** posso desfazer.

---

### User Story 7 - Começar e continuar (Priority: P2)

**Independent Test**: Trocar a sugestão do Agora, começar 15 minutos, deixar o celular parado e avançar um episódio no Continuar.

**Acceptance Scenarios**:

1. **Given** o widget Agora, **When** a sugestão não serve, **Then** troco por outra com um toque, sem abrir o app.
2. **Given** que comecei 15 minutos, **When** o celular fica parado e volta, **Then** o tempo confere com o da sessão real.
3. **Given** o widget Continuar, **When** toco em "+1 episódio", **Then** o progresso avança na hora e aparece Desfazer.
4. **Given** uma obra fixada, **When** os dados se atualizam, **Then** ela continua no mesmo lugar.

---

### User Story 8 - Widgets em espera (Priority: P3)

Só começa se o Gustavo pedir algum pelo nome.

**Independent Test**: Colocar o widget pedido e usar por alguns dias.

**Acceptance Scenarios**:

1. **Given** a Nota adesiva, **When** escolho a nota, **Then** só ela aparece, e notas da pasta Privado nem são oferecidas.
2. **Given** o widget Agente em Komi ou Lucy, **When** não autorizei nomes, **Then** vejo só quantidades.
3. **Given** um favorito apagado, **When** toco nele, **Then** a Makima explica e oferece retirar só aquele.

### Edge Cases

- App antigo com a galeria nova: a galeria pede para atualizar o app, e os widgets instalados seguem funcionando.
- Virada do dia em São Paulo: os widgets trocam de dia sozinhos na primeira atualização depois da meia-noite.
- Fonte fora do ar: só o widget dela avisa.
- Toque duplo no mesmo item: vale uma vez.
- Tocar em Desfazer antes de o envio terminar: o item volta e nada fica pela metade.
- Toque às 23h59 sem internet: vale para o dia do toque, mesmo enviado depois.
- Tarefa concluída no computador enquanto o widget ainda mostra a antiga: o toque é aceito como já feito, sem erro.
- Mais de 50 ações esperando internet: nenhuma que ainda não foi enviada é descartada.
- Horário do celular errado ou em outro fuso: o dia segue São Paulo.
- Título muito longo: duas linhas e reticências. O leitor de tela lê inteiro.
- Trocar de conta: os widgets recomeçam vazios.
- Primeira vez, sem nenhum dado: o widget mostra o próprio formato vazio, nunca um cartão em branco.
- Cor de calendário mudada no widget: a tela diz antes de salvar que a cor muda também no Calendário.
- Celular que não atualiza o cronômetro: o widget mostra o horário em que o foco termina.

## Requirements *(mandatory)*

### Suavidade (vale para todos os widgets, inclusive os antigos)

- **FR-001**: O toque DEVE mudar o widget na hora, antes da resposta do servidor. Se o envio falhar de vez, o item DEVE voltar com uma explicação curta.
- **FR-002**: Sem internet, a ação DEVE ficar guardada e ser enviada depois, uma vez só.
- **FR-003**: Atualizar NÃO DEVE piscar, esvaziar o widget nem mostrar "Carregando" quando já há dados.
- **FR-004**: A lista DEVE manter a posição depois de uma ação ou atualização.
- **FR-005**: Uma ação DEVE redesenhar só os widgets que mostram aquele item.
- **FR-006**: Toques seguidos em itens diferentes DEVEM valer todos. Toque repetido no mesmo item DEVE valer uma vez.
- **FR-007**: Concluir, marcar, avançar e anotar água DEVEM levar um toque. Anotar refeição DEVE levar dois toques, sem teclado. Registrar DEVE levar no máximo dois passos.
- **FR-008**: Alvos de toque DEVEM ter pelo menos 48 dp, também no menor tamanho.
- **FR-009**: Movimento DEVE ser curto e respeitar "Reduzir animações".
- **FR-010**: Nenhum widget DEVE ser publicado sem passar no roteiro de suavidade do `quickstart.md`.
- **FR-037**: Toda ação DEVE levar o dia e a hora do toque, para um registro feito sem internet não cair no dia errado.
- **FR-038**: Item concluído DEVE ficar no lugar, apagado, até o prazo do Desfazer acabar. Nenhuma linha some debaixo do dedo.
- **FR-039**: A linha de baixo DEVE ter espaço reservado, para mensagens não mudarem o tamanho do conteúdo.

### Os quatro principais

- **FR-011**: A Captura rápida DEVE ter até quatro botões escolhidos pela pessoa (texto, tarefa, gasto, nota e os que o Registrar aceitar) e abrir o campo já com o teclado. O botão de falar entra quando a voz da spec 099 estiver no ar.
- **FR-012**: Nada DEVE ser gravado antes de salvar, e o rascunho DEVE continuar lá se a pessoa sair.
- **FR-013**: Tarefas DEVE ter a visão Meu dia, com até três prioridades, e os mesmos filtros do widget do desktop: lista, etiqueta, filtro salvo, prioridade, data e espaço.
- **FR-014**: Tarefas e Agenda DEVEM ter um botão de adicionar que abre o registro já no contexto (lista ou dia).
- **FR-015**: Agenda DEVE seguir a seção Visual, com visão de lista e de mês.

### Confiança e privacidade

- **FR-016**: Toda ação que grava DEVE ter Desfazer no widget por 60 segundos e em "Feito pelos widgets" por 7 dias.
- **FR-017**: Desfazer NÃO DEVE sobrescrever mudança posterior.
- **FR-018**: Dados antigos DEVEM mostrar o horário da última atualização e um botão de atualizar.
- **FR-019**: Mudança feita em outro lugar DEVE chegar aos widgets sem abrir o app, quando houver internet.
- **FR-020**: Sair da conta DEVE apagar dados, ações pendentes e histórico dos widgets.
- **FR-021**: Título de item de saúde e conteúdo do diário NUNCA DEVEM aparecer em widget. Violet é só botão de registrar. A Maomao segue a FR-034.
- **FR-022**: O modo privado DEVE esconder títulos, nomes, capas e valores, também nas prévias.
- **FR-023**: Os widgets DEVEM seguir as regras do Hoje: até três prioridades, sem contagem nem cor de atraso e sem sequências.

### Aparência e galeria

- **FR-040**: Cada widget DEVE seguir "Detalhe de cada widget" e `contracts/ui.md`, inclusive os textos.
- **FR-024**: Todos DEVEM seguir a seção Visual. Cada instância DEVE guardar, sem afetar as outras: tema, transparência, filtro, ordem e privacidade.
- **FR-025**: Widgets já instalados DEVEM manter lugar, filtros e fontes após a atualização. Só o visual e o bloco de atrasadas mudam.
- **FR-026**: O conteúdo DEVE se ajustar ao espaço: somem primeiro os detalhes, nunca a ação principal.
- **FR-027**: Preferências DEVE ter a lista de widgets, com finalidade, prévia fictícia, Adicionar e os que já estão na tela.
- **FR-028**: Cancelar a inclusão NÃO DEVE deixar sobra.

### Os outros

- **FR-029**: DEVE existir o widget Agora, com uma sugestão, primeiro passo, trocar e começar 15 minutos. O tempo DEVE ser calculado pela sessão real, sem consultar o servidor a cada segundo.
- **FR-030**: DEVE existir o widget Continuar, com até quatro obras em andamento.
- **FR-031**: Um widget novo da Nami DEVE começar com valores ocultos. Os já instalados não mudam.
- **FR-032**: Nota adesiva, Estudar, Agente e Favoritos só DEVEM ser feitos a pedido.

### Maomao

- **FR-033**: O widget da Maomao DEVE anotar café, almoço, lanche, janta, pequena dose e água sem abrir o app. Refeição planejada DEVE ser confirmada com um toque.
- **FR-034**: O widget da Maomao DEVE mostrar só o nome da refeição, se foi anotada e o total de água. Sintoma, fase, comida, suplemento, peso e emoção NÃO DEVEM ser enviados ao widget pelo servidor.
- **FR-035**: O widget da Maomao NÃO DEVE ter meta, porcentagem, sequência, lembrete nem destaque do que falta.
- **FR-036**: No modo privado, ou com a proteção da Maomao ligada (spec 100), o widget DEVE mostrar só um botão neutro de registrar.

### Key Entities

- **Modelo de widget**: tipo oferecido na galeria, com finalidade, tamanhos, ações e o que mostra em modo privado.
- **Instância**: um widget na tela inicial, com a configuração própria.
- **Ação do widget**: o que foi feito, quando, em qual item, se já foi enviada e como desfazer.

## Success Criteria *(mandatory)*

- **SC-001**: Em 9 de 10 toques, o widget muda em até meio segundo, com ou sem internet, medido em gravação de tela.
- **SC-002**: Vinte ações seguidas acontecem sem piscada, sem pulo da lista, sem toque perdido e sem repetição.
- **SC-003**: Do toque na Captura rápida ao teclado aberto passa até 1 segundo, com o app fechado, em 9 de 10 vezes.
- **SC-004**: Registrar uma tarefa curta, do toque ao salvo, leva até 10 segundos.
- **SC-005**: Depois de três dias de uso, o Gustavo confirma que os quatro principais estão suaves. Sem isso, a entrega seguinte não começa.
- **SC-006**: Mudança feita no computador aparece no widget em até 2 minutos em 9 de 10 tentativas.
- **SC-007**: Todos os widgets instalados antes da atualização continuam funcionando depois dela.
- **SC-008**: Nenhum título de saúde, sintoma, comida, diário ou valor oculto aparece nos testes de tela inicial, prévia e saída da conta.
- **SC-009**: Anotar uma refeição leva até 3 segundos, e a água, até 1, a partir da tela inicial.
- **SC-010**: O gasto de bateria em repouso, em 24 horas, não aumenta de forma perceptível na tela de bateria do Android.

## Assumptions

- Só o Gustavo usa. Os testes usam o celular dele.
- Recursos que dependem da versão do Android têm alternativa, e não bloqueiam a entrega.
- O Android não deixa digitar dentro do widget: escrever sempre abre uma janela.

## Fora do escopo

Widget de conversa com resposta dentro dele, widgets na tela de bloqueio, relógio (spec 104) e widgets do Windows (spec 093). Levar o novo desenho da Agenda para o Windows é sugestão para depois.
