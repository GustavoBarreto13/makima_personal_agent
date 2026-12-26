# Feature Specification: Continuar entre o celular e o Windows

**Feature Branch**: `103-continuidade-aparelhos`

**Created**: 2026-12-26

**Status**: Planejada (nada implementado)

**Input**: Etapa 15 da [proposta do Mobile Rework](../../docs/planos/097-mobile-rework/spec.md), alinhada à [spec 093](../093-makima-desktop/spec.md). Kaguya: #1196.

## Resumo

Largar algo no celular e retomar no computador no mesmo ponto, mandar um link ou arquivo de um para o outro e cuidar dos aparelhos num lugar só.

### O que já existe

- "Continuar em outro aparelho" envia a tela aberta. Quem recebe aceita ou recusa, e o pedido vale 24 horas.
- A lista de aparelhos mostra o último uso e permite desconectar.
- Foco com pausar e retomar no servidor. Notas, cartões e chat já são os mesmos nos dois lados.

Falta o ponto exato (página do PDF, trecho, conversa), enviar conteúdo, guardar para depois, dar nome e permissões aos aparelhos e avisar num só.

### Decisões propostas (a confirmar com o Gustavo)

- **Conteúdo enviado passa pela caixa de entrada** da spec 099. Não nasce outro lugar para olhar.
- **Nada abre sozinho.** Todo envio pede aceite, como hoje.
- **"Avisar só no aparelho em uso" começa desligado.** Ligado, o servidor sabe apenas a hora do último uso, nunca o que a pessoa fazia.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Retomar no mesmo ponto (Priority: P1)

Leio um PDF na página 34 no computador. No celular, o Hoje oferece continuar na página 34.

**Independent Test**: Parar num PDF, numa nota e numa conversa em um aparelho e retomar no outro, nos dois sentidos.

**Acceptance Scenarios**:

1. **Given** um PDF ou nota lido em um aparelho, **When** abro no outro, **Then** a Makima oferece ir ao ponto mais recente, e posso ficar onde estou.
2. **Given** um foco começado no celular, **When** pauso no computador e retomo no celular, **Then** existe uma sessão só e o tempo confere.
3. **Given** uma conversa com a Makima, **When** abro no outro aparelho, **Then** ela está completa.
4. **Given** uma revisão de cartões interrompida, **When** continuo no outro, **Then** nenhum cartão respondido volta.

---

### User Story 2 - Enviar conteúdo (Priority: P1)

**Independent Test**: Enviar um artigo e um PDF, aceitar um, recusar outro e guardar um terceiro, com o destino ligado e desligado.

**Acceptance Scenarios**:

1. **Given** um link, texto ou arquivo, **When** escolho o aparelho, **Then** o destino mostra nome, origem e Abrir, Guardar ou Recusar.
2. **Given** o destino desligado, **When** envio, **Then** o item espera 24 horas e depois vai para a caixa de entrada.
3. **Given** que me enganei, **When** toco em Desfazer, **Then** o pedido some do destino, se ainda não foi aberto.
4. **Given** um item de saúde ou privado, **When** envio, **Then** a pergunta no destino não mostra o título.

---

### User Story 3 - Cuidar dos aparelhos (Priority: P2)

**Independent Test**: Renomear, tirar a permissão de receber, desconectar e desfazer o que tem volta.

**Acceptance Scenarios**:

1. **Given** a tela Aparelhos, **When** abro, **Then** vejo nome, tipo, último uso, se recebe conteúdo e se recebe avisos.
2. **Given** um aparelho, **When** mudo o nome ou uma permissão, **Then** posso desfazer.
3. **Given** um aparelho desconectado, **When** ele tenta agir, **Then** é recusado, e os envios para ele são cancelados.

---

### User Story 4 - Um aviso só (Priority: P3)

**Independent Test**: Com a opção ligada, receber avisos usando o computador, usando o celular e com os dois parados.

**Acceptance Scenarios**:

1. **Given** a opção ligada e o computador em uso, **When** chega um aviso comum, **Then** ele aparece só no computador.
2. **Given** que não respondi em 5 minutos, **When** o aviso continua valendo, **Then** ele vai ao celular.
3. **Given** nenhum aparelho em uso ou dúvida, **When** chega um aviso, **Then** ele vai a todos, como hoje.
4. **Given** um lembrete com hora marcada, **When** chega a hora, **Then** ele vai ao celular sempre.

### Edge Cases

- Windows desligado para sempre: o celular funciona igual, e nada espera por ele.
- Os dois aparelhos leem o mesmo PDF ao mesmo tempo: vale o ponto mais recente, sempre como oferta.
- Conteúdo apagado antes de abrir: a tela explica e oferece dispensar.
- Pausar e retomar no mesmo segundo nos dois lados: o servidor aceita um e devolve o estado real ao outro.
- Arquivo acima de 20 MB: recusado antes de enviar, com o motivo.

## Requirements *(mandatory)*

- **FR-001**: O sistema DEVE guardar o último ponto de nota, PDF e conversa, e oferecê-lo no outro aparelho sem mover a tela sozinho.
- **FR-002**: Diário e saúde NÃO DEVEM ter ponto guardado nem aparecer em ofertas.
- **FR-003**: Foco, cartões, leituras, jogos e viagem DEVEM usar o estado do servidor, sem cópia por aparelho.
- **FR-004**: A pessoa DEVE poder enviar tela, link, texto ou arquivo de até 20 MB a um aparelho escolhido.
- **FR-005**: O destino DEVE oferecer Abrir, Guardar e Recusar, e nada abre sozinho.
- **FR-006**: Envio sem resposta em 24 horas DEVE ir para a caixa de entrada. Tela sem resposta vence, como hoje.
- **FR-007**: Quem enviou DEVE poder desfazer até o destino abrir, e saber o resultado.
- **FR-008**: Cada aparelho DEVE ter nome editável, permissão de receber conteúdo e de receber avisos, e desconexão.
- **FR-009**: Desconectar DEVE cancelar pendências daquele aparelho.
- **FR-010**: Avisar só no aparelho em uso DEVE ser opcional, guardar apenas a hora do último uso e, na dúvida, avisar em todos.
- **FR-011**: Nenhuma função do celular DEVE depender do Windows ligado.

### Key Entities

- **Ponto de retomada**: item, posição, aparelho e hora. Só o mais recente de cada item.
- **Envio**: origem, destino, conteúdo e resposta.
- **Aparelho**: nome, tipo, permissões e último uso.

## Success Criteria *(mandatory)*

- **SC-001**: Retomar um PDF ou nota no outro aparelho leva um toque depois de abrir o item.
- **SC-002**: Em 20 trocas de aparelho durante um foco, existe sempre uma sessão só.
- **SC-003**: Um envio com o destino aberto aparece em até 1 minuto.
- **SC-004**: Nenhum aviso se perde em 20 testes com a opção de aparelho em uso ligada.

## Assumptions

- A caixa de entrada (spec 099, entrega 1) e as preferências por aparelho (spec 100, entrega 4) já existem. Sem elas, só a entrega 1 desta spec pode ser feita.
- O programa do Windows carrega o site, então recebe quase tudo sem instalador novo.

## Fora do escopo

Área de transferência compartilhada, controlar um aparelho pelo outro, envio direto sem o servidor e outras contas.
