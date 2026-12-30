# Feature Specification: Visão Cartões no Calendário da Kaguya

**Feature Branch**: `109-kaguya-calendario-cartoes`

**Created**: 2026-12-29

**Status**: Rascunho (nada implementado)

**Input**: "Quero uma visão de calendário parecida com a visão de calendário de database do Notion." e, depois do desenho: "não é pra substituir nada, só adicionar essa visão". Kaguya: #718.

## Resumo

O Calendário da Kaguya ganha uma quarta visão, **Cartões**, ao lado de Dia, Semana e Mês. Ela mostra o mês com cartões que dá para ler sem clicar: o título em mais de uma linha e, embaixo, o horário e a lista.

**É só um acréscimo.** Dia, Semana e Mês continuam exatamente como estão, na aparência e no funcionamento.

### O que já existe e será reaproveitado

- As fontes do calendário (Kaguya, Google e os outros agentes), com ligar, desligar e mudar a cor de cada uma.
- Os Filtros do calendário e o espaço Trabalho/Pessoal.
- O detalhe que abre ao clicar num item, com as mesmas ações.
- A criação rápida de tarefa, com as mesmas regras de lista de destino.

### Decisões do Gustavo

- Acrescentar a visão, sem substituir nenhuma (2026-12-29).
- Visual da opção A do desenho: cartões com a cor da origem.
- Letra grande. A primeira versão do desenho foi recusada por não dar para ler.
- Os ajustes da User Story 4, com os valores iniciais da tabela.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ler o mês sem clicar (Priority: P1)

Abro o Calendário, escolho Cartões e entendo o que tem em cada dia só de olhar.

**Why this priority**: É o motivo do pedido. Sozinha, já entrega a visão nova.

**Independent Test**: Abrir Cartões num mês com tarefas, eventos do Google e itens de outros agentes, e comparar com a visão Mês: os mesmos itens, nos mesmos dias.

**Acceptance Scenarios**:

1. **Given** o Calendário aberto, **When** olho o seletor de visões, **Then** vejo Dia, Semana, Mês e Cartões.
2. **Given** a visão Cartões, **When** olho um cartão, **Then** vejo um ícone do tipo do item, o título em até 3 linhas e, embaixo, horário e lista, com a cor da origem.
3. **Given** um dia com mais itens que o limite, **When** toco em "+N mais", **Then** o dia abre ali mesmo com todos, e "Mostrar menos" volta ao limite.
4. **Given** um cartão, **When** clico no título, **Then** abre o mesmo detalhe das outras visões.
5. **Given** que saí em Cartões, **When** volto ao Calendário, **Then** ele abre em Cartões.
6. **Given** que uso Dia, Semana ou Mês, **When** a novidade entra no ar, **Then** nada mudou nelas.

---

### User Story 2 - Mexer direto no cartão (Priority: P1)

Mudo uma tarefa de dia, crio outra e concluo uma terceira sem sair do mês. Se errar, desfaço.

**Why this priority**: Só olhar não basta: o valor do calendário do Notion está em reorganizar ali mesmo.

**Independent Test**: Mover uma tarefa com horário, criar uma num dia vazio, concluir outra e desfazer as três ações.

**Acceptance Scenarios**:

1. **Given** uma tarefa, **When** arrasto o cartão para outro dia, **Then** ela passa para aquele dia com o mesmo horário e a mesma duração, e aparece **Desfazer**.
2. **Given** que não quero ou não consigo arrastar, **When** abro as ações do cartão, **Then** acho "Mudar dia", com o mesmo resultado.
3. **Given** um dia, **When** aciono **+**, escrevo e teclo Enter, **Then** a tarefa nasce naquele dia, e aparece **Desfazer**.
4. **Given** uma tarefa aberta, **When** toco na bolinha do cartão, **Then** ela é concluída, com **Desfazer**. Se tiver subtarefas abertas, vale a confirmação que já existe.
5. **Given** um evento do Google ou um item de outro agente, **When** olho o cartão, **Then** ele não tem bolinha e não pode ser arrastado.
6. **Given** que uma ação falhou, **When** o aviso aparece, **Then** o cartão volta ao lugar e o Desfazer da ação anterior continua valendo.

---

### User Story 3 - Dar um dia ao que está solto (Priority: P2)

Na aba **Sem data**, vejo o que ainda não tem dia e escolho um com um toque.

**Why this priority**: Corresponde ao "Need to schedule" do Notion. A visão já é útil sem ela.

**Independent Test**: Com três tarefas sem data, dar "Hoje" a uma, "Escolher dia" a outra e desfazer.

**Acceptance Scenarios**:

1. **Given** a visão Cartões, **When** olho as abas, **Then** vejo **Calendário**, **Sem data** e **Todas**.
2. **Given** a aba Sem data, **When** toco em Hoje, Amanhã ou Escolher dia, **Then** a tarefa ganha a data e sai da lista, com **Desfazer**.
3. **Given** mais de 8 tarefas sem data, **When** abro a aba, **Then** vejo 8 e um "Mostrar mais".
4. **Given** nenhuma tarefa sem data, **When** abro a aba, **Then** leio uma frase curta dizendo que tudo já tem um dia.
5. **Given** a aba Todas, **When** a abro, **Then** vejo os itens do mês exibido em lista, separados por dia, sem os dias vazios.

---

### User Story 4 - Ajustar o que aparece (Priority: P2)

Escolho o que quero ver nos cartões, num menu só, e a visão lembra.

**Why this priority**: É a parte "database" do Notion. Os valores iniciais precisam servir sem ninguém abrir o menu.

**Independent Test**: Mudar cada ajuste, recarregar a página, conferir que ficou e usar "Voltar ao padrão".

**Acceptance Scenarios**:

1. **Given** o menu **Propriedades**, **When** o abro, **Then** vejo só os ajustes desta tabela:

   | Ajuste | Opções | Valor inicial |
   |---|---|---|
   | Campos no cartão | horário, lista, pessoa, etiqueta | horário e lista |
   | Concluídas | mostrar ou esconder | mostrar |
   | Fins de semana | mostrar ou esconder | mostrar |
   | Cartões por dia | 3, 5 ou todos | 3 |
   | Cor do cartão | por origem, por lista ou sem cor | por origem |

2. **Given** um ajuste, **When** o mudo, **Then** o mês atrás do menu muda na hora.
3. **Given** ajustes mudados, **When** recarrego a página no mesmo aparelho, **Then** eles continuam.
4. **Given** ajustes mudados, **When** toco em "Voltar ao padrão", **Then** todos voltam, com **Desfazer**.
5. **Given** fins de semana escondidos e itens num sábado, **When** olho o mês, **Then** uma linha discreta diz quantos itens estão escondidos e permite mostrá-los.

---

### User Story 5 - Usar no celular (Priority: P2)

No celular, vejo o mês com pontinhos e, embaixo, a lista do dia que toquei, com letra boa de ler.

**Why this priority**: O celular é tão importante quanto o computador, e cartões não cabem em sete colunas estreitas.

**Independent Test**: Em 360 px, achar um dia com itens, abrir, concluir uma tarefa e criar outra com o polegar.

**Acceptance Scenarios**:

1. **Given** uma tela com menos de 640 px, **When** abro Cartões, **Then** cada dia mostra o número e até 3 pontinhos com a cor do cartão, sem rolagem para o lado.
2. **Given** o mês no celular, **When** toco num dia, **Then** a lista embaixo mostra os itens dele em cartões inteiros. Ao abrir, o dia escolhido é hoje.
3. **Given** um dia escolhido, **When** toco em **Tarefa**, **Then** crio direto naquele dia.
4. **Given** uma tarefa na lista, **When** abro as ações, **Then** acho "Mudar dia", sem precisar arrastar.

### Edge Cases

- **Item sem lista** (evento do Google ou de outro agente): no lugar da lista aparece o nome do calendário. Campo vazio não ocupa linha.
- **Cor por lista**: o que não tem lista, ou cuja lista não tem cor, usa a cor da origem.
- **Tarefa que se repete**: a ocorrência de agora pode mudar de dia. As futuras previstas aparecem mais claras, não se arrastam e abrem a série.
- **Soltar no mesmo dia**: nada é gravado e nenhum aviso aparece.
- **Concluídas escondidas**: ao concluir, o cartão some, mas o Desfazer fica disponível.
- **Dias do mês vizinho** na primeira e na última semana: aparecem mais claros e aceitam as mesmas ações.
- **Filtro ligado sem resultado**: a tela diz que o filtro escondeu tudo e oferece limpar.
- **Tarefa criada que o filtro ou o espaço esconderia**: o aviso diz onde ela ficou.
- **Google ou outro agente fora do ar**: as tarefas continuam aparecendo.
- **Tarefa vencida**: fica no dia dela, com o mesmo visual das outras. Nada de vermelho, contagem ou cobrança.
- **Mudança feita em outro lugar durante a edição**: vale o dado mais novo, com um aviso curto. O Desfazer anterior não some.

## Requirements *(mandatory)*

### Functional Requirements

**A visão**

- **FR-001**: O Calendário MUST oferecer Cartões como quarta opção do seletor, depois de Mês.
- **FR-002**: Dia, Semana e Mês MUST continuar com a mesma aparência, ações, atalhos e preferências.
- **FR-003**: Quem nunca escolheu Cartões MUST continuar abrindo o Calendário na visão de sempre.
- **FR-004**: Cartões MUST mostrar os mesmos itens da visão Mês, com os mesmos Filtros, calendários ligados e espaço Trabalho/Pessoal.
- **FR-005**: O mês MUST começar no domingo e mostrar só as semanas de que precisa (4 a 6).
- **FR-006**: A visão MUST ter período anterior, próximo período e Hoje, e destacar o dia de hoje no horário de São Paulo.
- **FR-007**: A visão MUST ter as abas Calendário, Sem data (com a quantidade) e Todas.

**O cartão**

- **FR-008**: O cartão MUST mostrar o tipo do item por ícone, e não só por cor.
- **FR-009**: O título MUST ocupar até 3 linhas antes de cortar, e o texto completo MUST estar disponível no detalhe.
- **FR-010**: O título MUST ter pelo menos 15 px, e os demais textos do cartão, pelo menos 14 px.
- **FR-011**: Tarefa concluída MUST se distinguir por ícone e cartão sem cor, sem texto riscado.
- **FR-012**: Itens com horário MUST aparecer em ordem de horário, depois dos itens sem horário.

**As ações**

- **FR-013**: Só tarefas da Kaguya MUST poder ser movidas nesta visão.
- **FR-014**: Mover uma tarefa MUST preservar horário, duração e lista, inclusive quando ela tem um bloco de tempo.
- **FR-015**: Mover, criar, concluir, reabrir, dar data e voltar ao padrão MUST oferecer Desfazer, que devolve exatamente o estado anterior.
- **FR-016**: Tudo que se faz arrastando MUST ter alternativa por toque e por teclado.
- **FR-017**: Criar uma tarefa MUST levar até 2 passos: acionar **+** e escrever o título.

**Os ajustes**

- **FR-018**: O menu Propriedades MUST ter só os ajustes da User Story 4, com aqueles valores iniciais.
- **FR-019**: Os ajustes MUST valer só para a visão Cartões e ser lembrados no aparelho, como as outras preferências da Kaguya.

**Regras da casa**

- **FR-020**: A visão MUST tratar carregando, vazio, erro com "Tentar de novo" e com dados, no claro e no escuro.
- **FR-021**: A visão MUST NOT enviar a serviços externos nenhum dado novo.

### Fora do escopo

- Mudar ou aposentar Dia, Semana ou Mês.
- Ajuste de tamanho do cartão, semana começando na segunda e várias visões salvas.
- Mover eventos do Google por esta visão. Isso continua em Dia e Semana.
- Levar a visão para outros agentes (filmes, livros etc.).
- Ferramentas novas no chat.

### Key Entities

- **Item do calendário**: o que aparece num dia. Tem título, dia, tipo e origem; pode ter horário, lista, pessoas e etiquetas. Já existe.
- **Ajustes da visão Cartões**: as escolhas da User Story 4. É a única informação nova, e não altera as tarefas.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Num mês real, pelo menos 9 em cada 10 títulos aparecem inteiros numa janela de 1.280 px.
- **SC-002**: O Gustavo lê os cartões sem dar zoom, em janela de 1.000 px e no celular, e aprova por escrito.
- **SC-003**: Mover, criar ou concluir leva menos de 5 segundos e no máximo 2 passos.
- **SC-004**: 100% das ações que gravam podem ser desfeitas, e a tarefa volta idêntica, com o mesmo horário.
- **SC-005**: No mesmo mês e com os mesmos filtros, Cartões e Mês mostram exatamente os mesmos itens.
- **SC-006**: Comparadas antes e depois, Dia, Semana e Mês não têm nenhuma diferença além da nova opção no seletor.
- **SC-007**: Em 360 px, nada exige rolar para o lado.

## Assumptions

- "Lembrar as escolhas" significa lembrar no aparelho, porque é assim que as preferências da Kaguya funcionam hoje. Celular e computador podem ter ajustes diferentes.
- "Pessoa" mostra os responsáveis da tarefa. Eventos do Google não trazem essa informação no calendário atual.
- O limite de cartões por dia vale no computador. No celular são sempre até 3 pontinhos, e a lista do dia mostra tudo.
- A aba Todas mostra só o mês exibido, para não repetir a tela Todas do menu.
- O desenho é a referência visual, mas a spec manda em caso de diferença. O desenho ainda chama a primeira aba de "Mês" e não mostra Dia, Semana, "Mudar dia" nem os ajustes além dos campos.
