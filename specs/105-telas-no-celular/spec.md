# Feature Specification: Telas dos agentes no celular

**Feature Branch**: `105-telas-no-celular`

**Created**: 2026-12-26

**Status**: Planejada (nada implementado)

**Input**: O que sobrou da etapa 1 da [proposta do Mobile Rework](../../docs/planos/097-mobile-rework/spec.md), com a tabela "Entrada compacta por agente". Kaguya: #1160.

## Resumo

Levar a todos os agentes o que a spec 097 fez em tarefa, gasto e nota: o que importa primeiro, uma ação clara, formulário curto que não perde o texto e capas que não atrasam a lista.

### O que já existe

- Barra igual, seções no topo, volta ao mesmo ponto e botões acima do teclado, em todos.
- Rascunho com Continuar, Descartar e Desfazer ao criar tarefa, lançamento e registro rápido. Ao editar algo que já existe, ainda não há.
- O Registrar já mostra primeiro a ação principal do agente aberto.

### Decisões propostas (a confirmar com o Gustavo)

- **Um agente por vez**, com antes e depois para aprovar. Ordem: Kaguya, Nami, Kurisu, Frieren, Marin, Akane, Futaba, Komi, Violet e Maomao.
- **Ajuste, não redesenho.** A arte de cada agente continua.
- **Mai e Yato** ficam nas specs [106](../106-mai-ds/spec.md) e [107](../107-yato-ds/spec.md). **Lucy** fica na [095](../095-gmail-completo/spec.md), porque ainda não tem tela.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Registrar sem perder o texto (Priority: P1)

Escrevo a resenha de um filme, atendo uma ligação, volto e o texto está lá.

**Independent Test**: Em cada formulário, preencher metade, fechar o app pelo sistema, voltar, descartar e desfazer.

**Acceptance Scenarios**:

1. **Given** um formulário pela metade, **When** o app é interrompido, **Then** o rascunho volta, só para a mesma conta.
2. **Given** um formulário aberto, **When** olho, **Then** vejo os campos essenciais, e o resto fica em "Mais detalhes".
3. **Given** que só estou consultando, **When** abro uma tela, **Then** o teclado não aparece.
4. **Given** um erro ao salvar, **When** tento de novo, **Then** nada precisa ser redigitado.

---

### User Story 2 - Ver primeiro o que importa (Priority: P1)

**Independent Test**: Abrir cada agente em 360 px e fazer a ação principal com o polegar.

**Acceptance Scenarios**:

1. **Given** um agente, **When** abro, **Then** a primeira tela mostra o que a tabela abaixo define, com uma ação principal visível.
2. **Given** uma lista, **When** toco em Filtrar, **Then** o painel sobe do pé, e fechar mantém a lista no lugar.
3. **Given** o Frieren, a Marin ou a Futaba, **When** avanço o progresso, **Then** é um toque, com Desfazer.

---

### User Story 3 - Listas com capas leves (Priority: P2)

**Independent Test**: Abrir a biblioteca com internet lenta e rolar até o fim.

**Acceptance Scenarios**:

1. **Given** internet lenta, **When** abro uma lista com capas, **Then** os textos aparecem primeiro e nada pula quando a capa chega.
2. **Given** uma capa que falha, **When** olho, **Then** vejo um desenho neutro com o título.
3. **Given** uma alteração num item, **When** ela é salva, **Then** só aquele item muda, sem recarregar a lista.

### O que cada agente mostra primeiro

| Agente | Primeiro | Ação principal | Outras ações |
|---|---|---|---|
| Kaguya | Hoje e próximo passo | Tarefa | Compromisso, hábito, foco e agenda |
| Nami | Resumo protegido | Despesa | Receita e transferência |
| Kurisu | Recentes e em andamento | Nota | Flashcard, link e revisão |
| Violet | Entrada privada | Pensamento | Bullet, carta e não dito |
| Maomao | Dia protegido | Refeição | Sintoma, preparo e freezer |
| Komi | Pessoas e aniversários | Interação | Contato e aniversário |
| Frieren | Leituras atuais | Atualizar página | Livro e capítulo |
| Akane | Filmes recentes e sessões | Marcar assistido | Cinema e lista |
| Marin | Animes em andamento | Avançar episódio | Adicionar anime |
| Futaba | Jogando agora | Registrar sessão | Jogo e progresso |

### Edge Cases

- Dois formulários do mesmo tipo com rascunho: cada item editado guarda o seu.
- Rascunho de algo já apagado: a tela avisa e oferece copiar o texto.
- Fonte no maior tamanho: a ação principal continua visível.
- Agente vazio: a tela convida para o primeiro registro, em uma frase.

## Requirements *(mandatory)*

- **FR-001**: Todo formulário de criação e edição DEVE guardar rascunho por conta e por item, com descarte reversível.
- **FR-002**: Formulários DEVEM mostrar primeiro os campos essenciais e recolher os demais.
- **FR-003**: Abrir uma tela NÃO DEVE abrir o teclado, salvo ao tocar para escrever.
- **FR-004**: A primeira tela de cada agente DEVE seguir a tabela, com uma ação principal visível.
- **FR-005**: Filtros DEVEM abrir em painel inferior e preservar posição e seleção.
- **FR-006**: Capas DEVEM reservar espaço, carregar sob demanda no tamanho certo e ter alternativa.
- **FR-007**: Salvar um item DEVE atualizar só ele na lista.
- **FR-008**: As telas DEVEM distinguir carregando, vazio, dados antigos, aguardando envio, falha e salvo.
- **FR-009**: Rascunho e tela de Violet e Maomao DEVEM seguir protegidos e sair com a conta.
- **FR-010**: Nenhuma tela ou ação de hoje DEVE ficar inalcançável.

## Success Criteria *(mandatory)*

- **SC-001**: A ação principal de cada agente é feita com uma mão em até três toques, além do texto.
- **SC-002**: Em 20 interrupções provocadas, nenhum texto se perde.
- **SC-003**: Nenhum elemento muda de lugar quando as capas carregam.
- **SC-004**: A lista de capas usa pelo menos 40% menos dados do que hoje na primeira abertura.

## Assumptions

- O teste do Gustavo na spec 097 pode mudar prioridades. Vale fazê-lo antes de começar.

## Fora do escopo

Nova direção de arte, telas novas, computador (só não pode piorar) e registros novos.
