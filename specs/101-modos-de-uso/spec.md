# Feature Specification: Modos de uso e baixa energia

**Feature Branch**: `101-modos-de-uso`

**Created**: 2026-12-26

**Status**: Planejada (nada implementado)

**Input**: Etapa 13 da [proposta do Mobile Rework](../../docs/planos/097-mobile-rework/spec.md), mais duas sobras do Hoje (mudar o tamanho dos blocos e fixar formulários). Kaguya: #1194.

## Resumo

Escolher um modo (Trabalho, Estudos, Lazer, Viagem, Baixa energia ou um próprio) e ver o Hoje e o Registrar se arrumarem para ele. Voltar ao de antes leva um toque.

### O que já existe

- O Hoje deixa ordenar, esconder e recolher blocos, com Restaurar.
- O interruptor "Dia leve" mostra só o essencial até o fim do dia.
- O Registrar tem até seis atalhos escolhidos pela pessoa.

### Decisões propostas (a confirmar com o Gustavo)

- **Só escolha manual.** A Makima não troca de modo por horário, lugar ou comportamento.
- **"Dia leve" vira o modo Baixa energia**, com o mesmo interruptor no Hoje. Não ficam dois recursos parecidos.
- **O modo fica neste aparelho.** Celular em Lazer e computador em Trabalho é um uso normal.
- **Baixa energia acaba sozinha à meia-noite**, como o Dia leve de hoje. Os outros ficam até a pessoa trocar.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Trocar de modo (Priority: P1)

Toco no nome do modo no topo do Hoje, escolho Estudos, vejo a prévia e aplico.

**Why this priority**: É a base. Sem a troca, nenhum modo existe.

**Independent Test**: Alternar entre Meu dia, Trabalho e Lazer com um rascunho aberto no Registrar, e desfazer.

**Acceptance Scenarios**:

1. **Given** o Hoje aberto, **When** escolho um modo, **Then** vejo quais blocos e atalhos mudam antes de aplicar.
2. **Given** um modo aplicado, **When** toco em Desfazer, **Then** volta exatamente a organização anterior.
3. **Given** um rascunho no Registrar ou um foco em andamento, **When** troco de modo, **Then** os dois continuam.
4. **Given** qualquer troca, **When** olho a Kaguya, **Then** nenhuma tarefa, prazo ou registro mudou.
5. **Given** uma organização que já montei no Hoje, **When** a novidade chega, **Then** ela vira o modo Meu dia sem perder nada.

---

### User Story 2 - Um dia com pouca energia (Priority: P1)

Ligo Baixa energia. O Hoje diz "Vamos com calma hoje." e mostra uma ação pequena.

**Independent Test**: Ligar com vinte tarefas atrasadas, trocar a sugestão, registrar algo e esperar a virada do dia.

**Acceptance Scenarios**:

1. **Given** o modo ligado, **When** olho o Hoje, **Then** vejo uma ação pequena, o botão de outra sugestão e o Registrar, sem atrasos nem contagens.
2. **Given** que a sugestão não serve, **When** peço outra, **Then** ela troca sem perguntar por quê.
3. **Given** que ligo o modo pela primeira vez, **When** a Makima oferece reduzir avisos, **Then** nada muda se eu não aceitar.
4. **Given** a virada do dia, **When** abro o Hoje, **Then** o modo anterior e os avisos voltaram, sem comentário sobre o dia passado.

---

### User Story 3 - Modos com conteúdo próprio (Priority: P2)

**Independent Test**: Usar Trabalho com um projeto, Estudos com um caderno, Lazer com pouco tempo e Viagem com e sem viagem marcada.

**Acceptance Scenarios**:

1. **Given** Trabalho, **When** escolho um projeto, **Then** vejo as tarefas, as notas e o foco dele.
2. **Given** Estudos, **When** abro o Hoje, **Then** posso revisar cinco cartões, abrir material recente, focar e anotar uma dúvida.
3. **Given** Lazer, **When** digo quanto tempo tenho, **Then** recebo até três opções entre assistir, jogar e ler, só do meu catálogo.
4. **Given** Viagem sem viagem próxima, **When** aplico, **Then** a tela explica e oferece criar uma.
5. **Given** o Yato fora do ar, **When** estou em Viagem, **Then** só o bloco dele avisa.

---

### User Story 4 - Montar o meu (Priority: P3)

**Independent Test**: Criar um modo, renomear, apagar com Desfazer e restaurar o Trabalho ao padrão.

**Acceptance Scenarios**:

1. **Given** um modo pronto, **When** mudo blocos e atalhos, **Then** posso salvar por cima ou restaurar o padrão.
2. **Given** um modo próprio, **When** apago, **Then** posso desfazer.
3. **Given** o editor, **When** mudo o tamanho de um bloco, **Then** escolho entre compacto e completo.
4. **Given** um formulário do Registrar, **When** fixo, **Then** ele aparece nos Fixados do Hoje e abre preenchido com o tipo certo.

### Edge Cases

- Projeto ou caderno do modo apagado: o modo pede outro e o resto funciona.
- Agente protegido (spec 100): o bloco dele fica neutro até o desbloqueio.
- App reiniciado: o modo continua. Outra conta começa em Meu dia.
- Widgets instalados: não mudam com o modo, a não ser os que a pessoa vincular.

## Requirements *(mandatory)*

- **FR-001**: DEVEM existir os modos Meu dia, Trabalho, Estudos, Lazer, Viagem, Baixa energia e até três próprios.
- **FR-002**: A troca DEVE ser manual, com prévia e Desfazer.
- **FR-003**: Trocar de modo NÃO DEVE alterar registros, prazos, rascunhos, foco nem inferir como a pessoa está.
- **FR-004**: Cada modo DEVE guardar blocos, ordem, tamanho e até seis atalhos do Registrar.
- **FR-005**: A organização atual DEVE virar o modo Meu dia na primeira abertura.
- **FR-006**: Baixa energia DEVE mostrar uma ação pequena, outra sugestão e o registro essencial, sem atrasos, e acabar na virada do dia em São Paulo.
- **FR-007**: Avisos e widgets SÓ DEVEM mudar com o modo se a pessoa autorizar em cada um, e DEVEM voltar ao sair.
- **FR-008**: Trabalho e Estudos DEVEM aceitar um projeto ou caderno escolhido.
- **FR-009**: Lazer DEVE sugerir até três itens do catálogo, conforme tempo e disposição.
- **FR-010**: Viagem DEVE mostrar a próxima atividade, endereço, gasto e documentos disponíveis.
- **FR-011**: Todo modo DEVE poder ser editado e restaurado, e os próprios, apagados com Desfazer.
- **FR-012**: Blocos do Hoje DEVEM ter tamanho compacto e completo.
- **FR-013**: Formulários do Registrar DEVEM poder ser fixados no Hoje.
- **FR-014**: Nenhum modo DEVE mostrar dado de saúde ou do diário.

### Key Entities

- **Modo**: nome, blocos, atalhos, referência opcional (projeto, caderno) e autorizações de avisos e widgets.

## Success Criteria *(mandatory)*

- **SC-001**: Trocar de modo leva até três toques, e desfazer, um.
- **SC-002**: Em 20 trocas de teste, nenhuma tarefa, nota, foco ou rascunho muda.
- **SC-003**: Em Baixa energia, a tela inicial tem no máximo três coisas para decidir.
- **SC-004**: O Hoje em qualquer modo abre tão rápido quanto antes.

## Assumptions

- Os modos valem também no navegador e no Windows, cada aparelho com o seu.
- O silêncio por aparelho vem da spec 100. Antes dela, a opção de avisos não aparece.

## Fora do escopo

Troca automática por horário ou local, sincronizar o modo entre aparelhos e rotinas com vários passos (spec 104).
