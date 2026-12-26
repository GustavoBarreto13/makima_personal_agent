# Feature Specification: Experimentos no Android

**Feature Branch**: `104-experimentos-android`

**Created**: 2026-12-26

**Status**: Planejada (nada implementado). Cada experimento precisa de um "sim" próprio

**Input**: Etapa 16 da [proposta do Mobile Rework](../../docs/planos/097-mobile-rework/spec.md). Kaguya: #1197.

## Resumo

Testar, um por vez e com pouco código, novas formas de chegar à Makima: rotinas no celular, etiquetas NFC, conversa por cima de outros apps, relógio, localização e Tasker. Cada teste termina numa decisão: manter, mudar ou parar.

### Como funciona um experimento

1. A Makima mostra o que ele faz, que permissão pede e qual é o jeito manual.
2. O Gustavo diz sim. Sem isso, nada é construído nem ligado.
3. Protótipo por 14 dias, com a bateria medida antes e depois.
4. Conversa curta: ajudou, atrapalhou ou tanto faz. Parar é um resultado normal.

### O que já existe

- Rotinas no Windows (Trabalho, Estudo e Encerrar o dia), com prévia, resultado por passo, parar e desfazer.
- Links `makima://`, avisos com botões e o Registrar.
- O relógio já recebe os avisos do celular, porque o Android faz isso sozinho.

### Decisões propostas (a confirmar com o Gustavo)

- **Ordem:** rotinas, NFC, conversa por cima, relógio, localização e Tasker. As primeiras custam menos e pedem menos permissão.
- **Localização e Tasker ficam por último** e só andam se fizerem falta de verdade.
- **O relógio começa sem app próprio**, só melhorando os avisos que ele já mostra.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Rotinas no celular (Priority: P1)

Toco em Estudar. A Makima abre o caderno, oferece cinco cartões, começa um foco e, se eu deixei, reduz os avisos.

**Independent Test**: Rodar a rotina, parar no meio, ver o que foi feito e desfazer.

**Acceptance Scenarios**:

1. **Given** uma rotina, **When** toco nela, **Then** vejo os passos antes de começar.
2. **Given** a rotina andando, **When** paro no meio, **Then** vejo o que foi feito e posso desfazer cada passo que tem volta.
3. **Given** a rotina Sair de casa, **When** ela mostra o mapa, **Then** eu escolho o destino antes.
4. **Given** Encerrar o dia, **When** há tarefas abertas, **Then** nada é reagendado em grupo sem eu aprovar.
5. **Given** o fim ou a parada de Estudar, **When** os avisos tinham sido reduzidos, **Then** eles voltam.

---

### User Story 2 - Encostar numa etiqueta (Priority: P2)

**Independent Test**: Cadastrar uma etiqueta para a mesa, encostar, regravar e tentar com uma etiqueta de fora.

**Acceptance Scenarios**:

1. **Given** uma etiqueta cadastrada, **When** encosto o celular desbloqueado, **Then** abre o destino escolhido, e nada é gravado.
2. **Given** uma etiqueta desconhecida, **When** encosto, **Then** a Makima não obedece e explica.
3. **Given** uma etiqueta perdida, **When** a removo em Preferências, **Then** ela deixa de funcionar.

---

### User Story 3 - Falar com a Makima por cima de outro app (Priority: P3)

**Independent Test**: Abrir a conversa em bolha sobre outro app e chamar a Makima pelo gesto de assistente.

**Acceptance Scenarios**:

1. **Given** um celular compatível, **When** peço "abrir em bolha", **Then** a conversa flutua sem fechar o outro app.
2. **Given** a Makima como assistente, **When** faço o gesto, **Then** abre o Registrar, sem ler a tela em que eu estava.
3. **Given** um celular sem suporte, **When** procuro a opção, **Then** ela não aparece, e o Chat funciona.

---

### User Story 4 - No relógio (Priority: P3)

**Independent Test**: Agir num aviso pelo relógio e, se aprovado, ver a próxima tarefa e controlar o foco nele.

**Acceptance Scenarios**:

1. **Given** um aviso, **When** ele chega ao relógio, **Then** o texto cabe, é neutro quando privado e os botões funcionam.
2. **Given** que aprovei um app no relógio, **When** abro, **Then** vejo a próxima tarefa, o foco e os hábitos, com Desfazer.
3. **Given** o relógio longe do celular, **When** ajo, **Then** ele diz que não enviou.

---

### User Story 5 - Lembrar no lugar certo (Priority: P4)

**Independent Test**: Cadastrar um mercado, passar por ele, negar a permissão e revogar.

**Acceptance Scenarios**:

1. **Given** um lugar que cadastrei, **When** chego, **Then** recebo uma oferta, como abrir a lista de compras.
2. **Given** que revoguei a permissão, **When** abro a Makima, **Then** os lugares ficam desligados e nada insiste.
3. **Given** o experimento ligado, **When** olho o servidor, **Then** não há nenhuma localização minha.

---

### User Story 6 - Automatizar pelo Tasker (Priority: P4)

**Independent Test**: Liberar só "abrir agente", usar, tentar outra ação e revogar.

**Acceptance Scenarios**:

1. **Given** ações liberadas, **When** o Tasker chama uma delas, **Then** ela abre preparada, e gravar pede minha confirmação.
2. **Given** uma ação não liberada, **When** é chamada, **Then** é recusada e aparece no registro.

### Edge Cases

- Celular bloqueado: qualquer caminho pede o desbloqueio antes de mostrar algo.
- Foco já em andamento: nenhuma rotina troca a sessão.
- Experimento desligado: permissões, lugares, etiquetas e tarefas em segundo plano saem junto.
- Agente protegido (spec 100): vale a mesma trava.

## Requirements *(mandatory)*

- **FR-001**: Cada experimento DEVE vir desligado e ter decisão, ligação e remoção próprias.
- **FR-002**: Antes de ligar, a tela DEVE mostrar o que faz, a permissão, o risco e o jeito manual.
- **FR-003**: Desligar DEVE apagar os dados do experimento e devolver as preferências alteradas.
- **FR-004**: Rotinas DEVEM existir no celular com prévia, resultado por passo, parar e desfazer.
- **FR-005**: Rotina NÃO DEVE reagendar em grupo, trocar um foco ativo nem gravar sem confirmação.
- **FR-006**: Etiqueta DEVE guardar só um código, e só código cadastrado na conta abre destino.
- **FR-007**: A bolha DEVE usar o recurso do Android. Sem ele, fica o Chat normal.
- **FR-008**: Como assistente, a Makima NÃO DEVE receber o conteúdo da tela em uso.
- **FR-009**: Avisos no relógio DEVEM ter texto curto, neutro quando privado, e botões que funcionam.
- **FR-010**: Localização DEVE ficar no aparelho, com lugares cadastrados à mão, e nunca ir ao servidor.
- **FR-011**: Tasker SÓ DEVE alcançar ações liberadas uma a uma, sem ler dados.
- **FR-012**: Bateria DEVE ser medida em repouso antes e depois de cada experimento.
- **FR-013**: O resultado de cada experimento DEVE ser registrado na Kaguya, inclusive quando parar.

### Key Entities

- **Experimento**: situação (proposto, ligado, mantido, encerrado), data e resultado.
- **Rotina**: nome e passos.
- **Etiqueta**: código e destino. **Lugar**: nome, ponto e oferta, só no aparelho.

## Success Criteria *(mandatory)*

- **SC-001**: Nenhum experimento é ligado sem decisão registrada.
- **SC-002**: Desligar qualquer um leva dois toques e deixa a Makima como antes.
- **SC-003**: Gasto extra em repouso de até 2% da bateria em 24 horas, por experimento.
- **SC-004**: Ao fim de 14 dias, há uma resposta clara: manter, mudar ou parar.

## Assumptions

- O Gustavo usa um Galaxy Watch, com Wear OS.
- O app é instalado por fora da loja. Se um dia for à Play Store, a localização em segundo plano passa por regras próprias.

## Fora do escopo

Palavra de ativação, ler a tela, automação que grava sozinha, etiqueta com senha ou comando e dados de saúde do relógio (spec 096).
