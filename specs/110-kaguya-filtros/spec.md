# Feature Specification: Filtros ao lado da lista, em todos os agentes

**Feature Branch**: `110-kaguya-filtros`

**Created**: 2026-12-30

**Status**: Em implementação (direção C escolhida em 2026-12-30)

**Input**: "Esse modal de filtros é ruim, procura todos da Kaguya e me traz sugestão de melhorias" depois das sugestões: "Redesenhar tudo"; depois do Laboratório: "C · Painel ao lado"; e, por fim: "faz ser padrão em todos os filtros de todos os agentes, ajusta oq tem e deixa no design pros futuros".

## Resumo

Lista, Quadro, Matriz e Calendário da Kaguya abrem hoje o mesmo modal de filtros. Ele mostra até 60 opções de uma vez, cobre as tarefas e, no celular, pede mais de três telas de rolagem.

O redesenho troca o modal por filtros que ficam **junto das tarefas**: poucos controles à vista, a quantidade de tarefas em cada opção e o resto recolhido. Também corrige os sete defeitos encontrados na análise.

O mesmo painel vira o **padrão de filtros da Makima**: as listas de todos os agentes passam a usá-lo, e as telas futuras já nascem com ele.

### Defeitos que esta spec corrige

1. Regra avançada montada e não aplicada se perde ao tocar em "Ver N tarefas".
2. Regras avançadas somem ao sair da tela, enquanto os outros filtros ficam.
3. "Só no Meu Dia" traz tarefas de dias passados.
4. Limpar os filtros não tem Desfazer.
5. Quadro e Calendário mostram só a quantidade de filtros ligados, sem dizer quais.
6. O filtro de etiquetas aparece vazio quando nenhuma tarefa da tela tem etiqueta.
7. "Todas" mistura subtarefas com tarefas, e nenhum filtro as esconde.

### Decisões do Gustavo

- Redesenhar tudo, já com os defeitos corrigidos (2026-12-30).
- Direção **C, painel ao lado**: no computador, uma coluna à direita da lista, que fica aberta enquanto a pessoa quiser; no celular, os mesmos grupos numa folha que sobe do pé da tela (2026-12-30).
- O painel é o **padrão de todos os agentes**, com ajuste do que já existe e regra no Design System para o que vier (2026-12-30).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Filtrar vendo o resultado (Priority: P1)

Escolho uma lista ou uma prioridade e vejo as tarefas mudarem na hora, sem nada na frente delas.

**Why this priority**: É a reclamação que deu origem ao pedido. Sozinha, já resolve o pior do modal.

**Independent Test**: Em cada uma das quatro telas, filtrar por lista (quando houver) e por prioridade e conferir que as tarefas mudam sem fechar nada.

**Acceptance Scenarios**:

1. **Given** uma das quatro telas no computador, **When** abro um filtro, **Then** as tarefas continuam visíveis e mudam a cada escolha.
2. **Given** um filtro aberto, **When** olho uma opção, **Then** vejo quantas tarefas desta tela ela traria.
3. **Given** opções sem nenhuma tarefa, **When** abro o filtro, **Then** elas ficam recolhidas, e as marcadas continuam à vista.
4. **Given** um tipo de filtro sem nenhuma opção útil nesta tela, **When** olho os filtros, **Then** ele não aparece.
5. **Given** uma tela de menos de 640 px, **When** abro um filtro, **Then** ele sobe do pé da tela e não rola para o lado.

---

### User Story 2 - Saber o que está ligado e voltar atrás (Priority: P1)

Olho para a tela e sei por que algumas tarefas não aparecem. Tiro um filtro com um toque e, se errar, desfaço.

**Why this priority**: Filtro esquecido faz tarefa sumir sem explicação.

**Independent Test**: Ligar três filtros no Quadro e no Calendário, tirar um, limpar os outros e desfazer.

**Acceptance Scenarios**:

1. **Given** filtros ligados, **When** olho qualquer uma das quatro telas, **Then** leio o nome de cada um e quantas tarefas aparecem do total.
2. **Given** um filtro ligado, **When** toco no x dele, **Then** só ele sai.
3. **Given** filtros ligados, **When** toco em **Limpar**, **Then** todos saem, inclusive as regras avançadas, e aparece **Desfazer**, que devolve tudo.
4. **Given** filtros e regras avançadas ligados, **When** saio da tela e volto, **Then** todos continuam ligados.
5. **Given** nenhum resultado, **When** olho a tela, **Then** ela diz que os filtros esconderam tudo e oferece limpar.

---

### User Story 3 - Ver só as tarefas principais (Priority: P1)

Abro "Todas" e vejo as tarefas, sem as subtarefas soltas no meio.

**Why this priority**: As subtarefas são a maior parte da lista e escondem o que importa.

**Independent Test**: Abrir "Todas", comparar com a contagem de tarefas principais e ligar **Mostrar subtarefas**.

**Acceptance Scenarios**:

1. **Given** "Todas", **When** abro, **Then** vejo só tarefas principais, e **Mostrar subtarefas** está desligado.
2. **Given** **Mostrar subtarefas** desligado, **When** o ligo, **Then** elas aparecem na lista com o nome da tarefa principal, e a escolha fica guardada.
3. **Given** as contagens das opções, **When** ligo ou desligo as subtarefas, **Then** os números acompanham.
4. **Given** uma subtarefa com data de hoje ou atrasada, **When** abro Hoje, Amanhã ou Próximos 7 dias, **Then** ela continua aparecendo como hoje.

---

### User Story 4 - Achar o resto quando preciso (Priority: P2)

Etiquetas, status, local e regras avançadas continuam existindo, mas só aparecem quando peço.

**Why this priority**: São pouco usados, mas nada pode deixar de ser possível.

**Independent Test**: Para cada filtro do modal atual, achar o equivalente e obter o mesmo resultado.

**Acceptance Scenarios**:

1. **Given** qualquer filtro que existe hoje, **When** o procuro, **Then** o encontro com no máximo dois toques.
2. **Given** ao menos uma opção marcada em Lista, Grupo ou Etiquetas, **When** olho o filtro, **Then** posso trocar para "todas, menos as marcadas". Sem nada marcado, essa escolha não aparece.
3. **Given** uma regra avançada completa, **When** termino de montá-la, **Then** ela vale na hora, sem botão de aplicar.
4. **Given** uma regra ainda incompleta, **When** fecho o filtro, **Then** ela não muda o resultado e continua lá quando eu voltar.
5. **Given** **Meu Dia** ligado, **When** olho o resultado, **Then** só vejo o que está no Meu Dia de hoje.

---

### User Story 5 - Guardar um filtro (Priority: P2)

Dou nome a uma combinação que uso sempre e a abro depois em qualquer tela.

**Why this priority**: Hoje há dois jeitos de guardar (View e smart-list), e nenhum é usado para isso.

**Independent Test**: Salvar um filtro na Lista, abri-lo no Quadro e na Matriz, renomear, excluir e desfazer.

**Acceptance Scenarios**:

1. **Given** ao menos um filtro ligado, **When** toco em **Salvar filtro** e dou um nome, **Then** ele aparece nos filtros salvos das quatro telas e na barra lateral.
2. **Given** um filtro salvo, **When** o abro numa tela que não tem um dos campos, **Then** o que não se aplica é avisado em uma frase, e o resto vale.
3. **Given** um filtro salvo, **When** o excluo, **Then** aparece **Desfazer**.
4. **Given** as Views do Quadro, **When** as abro, **Then** elas cuidam só da aparência dos cartões.
5. **Given** uma View antiga com filtro, **When** a novidade entra no ar, **Then** o filtro dela vira um filtro salvo, sem perda.

---

### User Story 6 - O mesmo filtro em todos os agentes (Priority: P1)

Aprendo a filtrar uma vez e uso igual em livros, filmes, finanças, pessoas, avisos e no que vier depois.

**Why this priority**: Pedido direto do Gustavo. Cada agente com um filtro diferente obriga a reaprender.

**Independent Test**: Abrir uma lista de cada agente, filtrar, tirar um filtro, limpar e desfazer, sem encontrar nenhum modal de filtros.

**Acceptance Scenarios**:

1. **Given** uma lista filtrável de qualquer agente, **When** toco em **Filtros**, **Then** abre o mesmo painel, no mesmo lugar, com os mesmos gestos.
2. **Given** uma tela com filtro próprio (Futaba, Maomao, Avisos, Kurisu), **When** a novidade entra no ar, **Then** ela usa o painel comum e continua filtrando tudo o que filtrava.
3. **Given** uma tela nova com lista, **When** ela é feita com as peças do Design System, **Then** o painel vem pronto, e a conferência automática recusa um filtro feito por fora.
4. **Given** o painel aberto num agente, **When** volto a ele depois, **Then** continua aberto; os outros agentes não mudam.

### Edge Cases

- **Períodos buscados no servidor** (Lançamentos da Nami): o painel não mostra contagem por período, porque só conhece o que já carregou.
- **Lista estreita no computador** (Avisos com uma mensagem aberta): sem espaço para a coluna, os filtros abrem na folha.

- **Lista, etiqueta ou local excluído** com o filtro ligado: o filtro sai, e a tela avisa.
- **Mesma tarefa em contagens de etiquetas diferentes**: conta uma vez em cada etiqueta.
- **Quadro**: a coluna de concluídas segue os mesmos filtros. Os botões de prioridade mínima saem, e quem os usava acha o mesmo em Prioridade.
- **Calendário**: os filtros valem só para o que é da Kaguya. Google e outros agentes continuam no painel de calendários, e a tela diz isso.
- **Regras avançadas sem conexão**: os outros filtros continuam valendo, a regra fica guardada, e um aviso oferece tentar de novo.
- **Muitas listas ou etiquetas**: acima de 8 opções, o filtro oferece busca.
- **Arrastar no Quadro e na Matriz com filtro ligado**: a tarefa que deixa de passar no filtro some da tela com um aviso e **Desfazer**.
- **Filtros já guardados no aparelho** antes da mudança: continuam valendo.

## Requirements *(mandatory)*

### Functional Requirements

**Os filtros na tela**

- **FR-001**: Lista, Quadro, Matriz e Calendário DEVEM usar os mesmos filtros, com os mesmos nomes, no mesmo lugar.
- **FR-002**: No computador, os filtros DEVEM abrir numa coluna à direita, sem cobrir nem borrar as tarefas. Ela fica aberta até a pessoa fechar, e a escolha é lembrada por agente. Em tela estreita, abrem numa folha com **Ver N tarefas**.
- **FR-003**: Cada escolha DEVE valer na hora, sem botão de aplicar.
- **FR-004**: Com o painel fechado, DEVE haver um só botão de filtro. Aberto, os dois primeiros grupos vêm abertos (no celular, só o primeiro), e os outros mostram apenas o nome e o que está marcado.
- **FR-005**: Cada opção DEVE mostrar quantas tarefas traria, considerando a tela aberta e os outros filtros ligados.
- **FR-006**: Opções com zero tarefas DEVEM ficar recolhidas, exceto as marcadas. Tipos de filtro sem opção útil NÃO aparecem.
- **FR-007**: "Todas, menos as marcadas" DEVE aparecer só quando houver algo marcado.
- **FR-008**: No Quadro, os filtros DEVEM ocupar uma linha só no computador, e a prioridade mínima repetida DEVE sair.

**O que está ligado**

- **FR-009**: As quatro telas DEVEM mostrar o nome de cada filtro ligado, com um x, e "N de M tarefas".
- **FR-010**: Tirar um filtro, Limpar, abrir e excluir um filtro salvo DEVEM oferecer **Desfazer**.
- **FR-011**: Todos os filtros, inclusive regras avançadas e "Mostrar subtarefas", DEVEM continuar ao sair e voltar, separados por tela.

**Regras de resultado**

- **FR-012**: "Todas" DEVE esconder subtarefas por padrão. Hoje, Amanhã, Próximos 7 dias e as visões GTD continuam como estão.
- **FR-013**: O filtro Meu Dia DEVE considerar só o dia de hoje, no fuso de São Paulo, também nas regras avançadas e nos filtros salvos.
- **FR-014**: Todo filtro que existe hoje DEVE continuar possível e trazer o mesmo resultado, exceto pelas correções desta spec.
- **FR-015**: Regra avançada incompleta NÃO filtra e NÃO se perde.

**Filtros salvos**

- **FR-016**: DEVE haver um só tipo de filtro salvo, o mesmo das smart-lists de hoje, disponível nas quatro telas.
- **FR-017**: Views do Quadro DEVEM cuidar só da aparência. Filtros guardados em Views DEVEM virar filtros salvos, sem perda.
- **FR-018**: As ferramentas de conversa que listam e abrem filtros pelo nome DEVEM continuar funcionando.

**Todos os agentes**

- **FR-021**: Toda lista filtrável de todos os agentes DEVE usar o mesmo painel, a mesma linha do que está ligado e o mesmo Desfazer.
- **FR-022**: Nenhum filtro que existe hoje nos outros agentes pode deixar de ser possível.
- **FR-023**: O Design System DEVE oferecer o painel pronto, com exemplo vivo em `/design` e instruções, e a conferência automática DEVE recusar filtro em modal próprio.

**Uso**

- **FR-019**: Tudo DEVE funcionar por teclado e ter nome para leitor de tela. No celular, os alvos de toque têm 44 px.
- **FR-020**: Os textos DEVEM ser neutros: nada de cobrança por tarefa atrasada nem contagem em vermelho.

### Key Entities

- **Filtro ligado**: o que está valendo numa tela agora. Fica guardado por tela, no aparelho.
- **Filtro salvo**: uma combinação com nome, que vale em qualquer tela. É a smart-list de hoje.
- **View do Quadro**: a aparência dos cartões e do rodapé. Deixa de guardar filtro.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Filtrar por uma lista leva no máximo 2 toques, no computador e no celular.
- **SC-002**: Ao abrir os filtros, cada grupo mostra no máximo 5 opções antes de pedir mais, e só dois grupos vêm abertos (hoje, até 60 opções de uma vez).
- **SC-003**: Num celular de 390 × 844, escolher lista ou prioridade não exige rolagem.
- **SC-004**: Em 2.560 × 1.440, as tarefas continuam legíveis com um filtro aberto nas quatro telas.
- **SC-005**: Cada número ao lado de uma opção bate com a quantidade de tarefas que aparece ao marcá-la.
- **SC-006**: Os sete defeitos listados não acontecem mais.
- **SC-007**: O Gustavo aprova a direção no Laboratório antes de qualquer mudança nas telas (feito em 2026-12-30).
- **SC-008**: Nenhuma tela de nenhum agente abre um modal de filtros no computador.

## Assumptions

- Não são filtros de lista, e ficam como estão: abas e seletores de período ou espaço (Não lidas/Lidas, Tudo/Pessoal/Trabalho), campos de formulário, seletores de favoritos e as telas de Etiquetas, onde escolher a etiqueta é a própria navegação.
- Concluídas continua só com a busca por texto.
- O seletor Tudo/Pessoal/Trabalho no topo não muda e vale antes dos filtros.
- Agrupar, ordenar e exportar continuam existindo, sem redesenho próprio.
- Os exemplos do Laboratório são inventados, porque o repositório é público.
