# Feature Specification: Yato no Design System

**Feature Branch**: `107-yato-ds`

**Created**: 2026-12-26

**Status**: Planejada (nada implementado)

**Input**: Decisão de 25/12/2026 na [spec 097](../097-mobile-rework/spec.md): o Yato recebeu só a barra nova e migra depois. Kaguya: #1200.

## Resumo

Refazer as telas do Yato no padrão dos outros agentes, pensando em quem está na rua com uma mão livre: a próxima atividade, o endereço e o gasto primeiro.

### Como está hoje

- Seis telas (Início, Viagens, Roteiro, Mobilidade, Orçamento e Checklist) no estilo "caderno de bordo", com peças próprias e a moldura provisória do celular.
- Apagar atividade do roteiro ou item da checklist é definitivo. Excluir viagem é reversível no banco, mas a tela não oferece.
- Não há página de estatísticas.

### Decisão que falta

**Direção de arte do Yato.** A pergunta é se o "caderno de bordo" vira o estilo dele ou se muda. São três propostas no Laboratório.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Usar durante a viagem (Priority: P1)

**Independent Test**: Com uma viagem em andamento, abrir o mapa da próxima atividade, lançar um gasto e adicionar um lugar.

**Acceptance Scenarios**:

1. **Given** uma viagem em andamento, **When** abro o Yato, **Then** vejo a próxima atividade, com horário, endereço e abrir mapa.
2. **Given** um gasto, **When** registro, **Then** ele entra no orçamento da viagem e na Nami uma vez só, com Desfazer nos dois.
3. **Given** um lugar, **When** adiciono, **Then** preciso só do nome. Dia e horário podem ficar para depois.

---

### User Story 2 - Planejar sem medo de apagar (Priority: P1)

**Independent Test**: Apagar e desfazer atividade, item da checklist, gasto e viagem, e mudar as datas da viagem.

**Acceptance Scenarios**:

1. **Given** qualquer item apagado, **When** desfaço, **Then** ele volta no mesmo lugar e na mesma ordem.
2. **Given** datas encurtadas, **When** sobram atividades fora, **Then** a Makima pergunta o que fazer com elas, e a escolha tem volta.
3. **Given** a checklist refeita pela mobilidade, **When** desfaço, **Then** meus itens e marcas voltam.

---

### User Story 3 - Chegar e se locomover (Priority: P2)

**Independent Test**: Preencher o protocolo de mobilidade um passo por vez, sair no meio e retomar.

**Acceptance Scenarios**:

1. **Given** o protocolo pela metade, **When** volto, **Then** continuo do passo em que parei.
2. **Given** uma informação antiga, **When** abro o dossiê, **Then** vejo que precisa ser conferida, sem alarme.

---

### User Story 4 - Ver as viagens que fiz (Priority: P3)

**Independent Test**: Comparar dias, lugares e gasto por dia com as viagens do ano.

**Acceptance Scenarios**:

1. **Given** Estatísticas, **When** escolho um ano, **Then** vejo viagens, dias, cidades, gasto por dia comparado ao planejado e categorias.

### Edge Cases

- Nenhuma viagem, uma só ou duas ao mesmo tempo.
- Viagem com fuso diferente: o horário da atividade é o do lugar.
- Nami fora do ar: o gasto não é gravado pela metade.
- Atividade sem endereço: some o botão de mapa.

## Requirements *(mandatory)*

- **FR-001**: Todas as funções de hoje DEVEM continuar alcançáveis no celular e no computador.
- **FR-002**: Toda gravação DEVE ter Desfazer, inclusive apagar atividade, item, gasto e viagem, resolver sobras e refazer a checklist.
- **FR-003**: Gasto e lançamento na Nami DEVEM entrar e sair juntos.
- **FR-004**: Com viagem em andamento, a primeira tela no celular DEVE mostrar a próxima atividade. Adicionar lugar é a ação principal.
- **FR-005**: O mapa DEVE abrir só por toque da pessoa e receber apenas o endereço.
- **FR-006**: O Yato DEVE usar as peças do Design System, mantendo o dossiê e o protocolo um passo por vez.
- **FR-007**: DEVE existir a página de estatísticas no contrato comum.
- **FR-008**: Ferramentas do Hermes e links antigos DEVEM continuar funcionando.

## Success Criteria *(mandatory)*

- **SC-001**: Abrir o mapa da próxima atividade leva um toque a partir do Início.
- **SC-002**: Lançar um gasto da viagem leva até três toques, além do valor.
- **SC-003**: A lista de funções levantada antes está 100% presente depois.
- **SC-004**: A auditoria do Design System passa com o Yato como "conformant".

## Assumptions

- O motor de conforto, o dossiê e o cálculo de prontidão não mudam.

## Fora do escopo

Comprar passagens, reservas automáticas, mapa dentro do app, documentos da viagem (spec 099) e leitura sem internet (spec 102).
