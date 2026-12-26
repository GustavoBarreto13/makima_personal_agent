# Feature Specification: Widgets dos agentes e galeria

**Feature Branch**: `098-widgets-agentes`

**Created**: 2026-12-26

**Status**: Planejada (nada implementado)

**Input**: Etapas 6 e 7 da [proposta do Mobile Rework](../../docs/planos/097-mobile-rework/spec.md). Kaguya: #1165 e #1166.

## Resumo

Ver o dia, registrar e continuar uma atividade direto da tela inicial do Android, sem abrir a Makima. Uma galeria dentro do app mostra os widgets que existem, com prévia, e ajuda a colocar cada um na tela.

### O que já existe

Cinco widgets: Tarefas, Agenda, Hábitos, um hábito e Nami. Cada um guarda a própria configuração, tem modo discreto, atualiza a cada 30 minutos e depois de cada toque, e oferece Desfazer por 8 segundos. Esta spec evolui esses cinco e cria os que faltam.

### Decisões propostas (a confirmar com o Gustavo)

- A galeria é validada primeiro com os cinco widgets de hoje. Só depois entram os novos.
- Komi, Lucy, Yato, Akane, Marin, Mai, Frieren, Futaba e o personagem usam **um só widget, "Agente"**, em que a pessoa escolhe qual agente mostrar. A lista do Android fica curta: 14 widgets em vez de mais de 20.
- Violet e Maomao aparecem apenas como atalho neutro, sem nenhum conteúdo.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Escolher e adicionar um widget (Priority: P1)

Abro a galeria na Makima, vejo a prévia do widget de Tarefas e toco em "Personalizar e adicionar". Ele aparece na tela inicial já com a lista que escolhi.

**Why this priority**: Hoje é preciso saber que o widget existe e achá-lo no menu do Android.

**Independent Test**: Com os cinco widgets atuais, adicionar um pela galeria, editar outro já instalado e cancelar uma inclusão no meio.

**Acceptance Scenarios**:

1. **Given** a galeria aberta, **When** olho Explorar, **Then** cada widget mostra para que serve, os tamanhos e uma prévia com dados inventados.
2. **Given** um celular que aceita adicionar pelo app, **When** confirmo, **Then** o widget entra na tela inicial com a configuração escolhida.
3. **Given** um celular que não aceita, **When** toco em adicionar, **Then** vejo um passo a passo curto para fazer pelo menu da tela inicial.
4. **Given** que cancelei a inclusão, **When** volto a Seus widgets, **Then** não há nenhum widget fantasma na lista.
5. **Given** widgets instalados antes desta versão, **When** atualizo o app, **Then** continuam no lugar, com a mesma configuração.

---

### User Story 2 - Deixar do meu jeito (Priority: P1)

Quero dois widgets de tarefas: um de trabalho, informativo, e um da casa, pequeno e sem títulos à mostra.

**Independent Test**: Instalar duas listas com filtros, temas e privacidade diferentes, redimensionar as duas e reiniciar o celular.

**Acceptance Scenarios**:

1. **Given** dois widgets do mesmo tipo, **When** mudo filtro, tema ou estilo de um, **Then** o outro não muda.
2. **Given** um widget reduzido, **When** falta espaço, **Then** somem primeiro imagem e itens extras. A ação principal e o tamanho do toque ficam.
3. **Given** o modo privado, **When** olho o widget ou a prévia dele, **Then** não vejo títulos, nomes, capas nem valores.
4. **Given** uma mudança de configuração, **When** me arrependo, **Then** posso desfazer.

---

### User Story 3 - Confiar no que o widget mostra (Priority: P1)

**Independent Test**: Concluir uma tarefa sem internet, com internet e pelo computador, e conferir o que cada widget mostra.

**Acceptance Scenarios**:

1. **Given** um toque em concluir, **When** o servidor ainda não respondeu, **Then** o widget mostra que está enviando e ignora toques repetidos.
2. **Given** falta de internet, **When** olho o widget, **Then** vejo os últimos dados com o horário e um botão de atualizar.
3. **Given** uma tarefa concluída no computador, **When** o celular tem internet, **Then** todos os widgets afetados mudam em até 2 minutos, sem abrir o app.
4. **Given** uma ação feita por engano há 10 minutos, **When** abro "Feito pelos widgets" na galeria, **Then** posso desfazer.
5. **Given** que o item mudou depois em outro lugar, **When** desfaço, **Then** a Makima avisa e não sobrescreve.
6. **Given** que saí da conta, **When** olho a tela inicial, **Then** nenhum widget mostra dados da conta anterior.

---

### User Story 4 - Ver o dia e agir (Priority: P2)

**Independent Test**: Com Meu dia, Captura rápida e Agora na tela inicial, concluir uma tarefa, começar 15 minutos de foco e abrir o Registrar já em Gasto.

**Acceptance Scenarios**:

1. **Given** um dia com vinte tarefas, **When** olho Meu dia, **Then** vejo no máximo três prioridades, o próximo compromisso e os hábitos de hoje.
2. **Given** o widget Agora, **When** a sugestão não serve, **Then** posso trocar por outra sem abrir o app.
3. **Given** a barra de Captura rápida, **When** toco em Gasto, **Then** o painel Registrar abre em Gasto e nada é gravado antes de eu salvar.
4. **Given** uma tarefa de saúde no dia, **When** olho qualquer widget, **Then** o título dela não aparece.

---

### User Story 5 - Continuar de onde parei (Priority: P2)

**Independent Test**: Avançar um episódio, pausar um foco, abrir cinco cards e abrir a nota escolhida, desfazendo o que gravou.

**Acceptance Scenarios**:

1. **Given** uma sessão de foco, **When** o celular fica parado e volta, **Then** o tempo do widget confere com o da sessão real.
2. **Given** o widget Continuar, **When** toco em "+1 episódio", **Then** o progresso avança e aparece Desfazer.
3. **Given** uma obra fixada no widget, **When** os dados se atualizam, **Then** ela continua no mesmo lugar.
4. **Given** a Nota adesiva, **When** escolho a nota, **Then** só ela aparece, e notas da pasta Privado nem são oferecidas.
5. **Given** o widget da Nami recém-colocado, **When** olho, **Then** os valores estão ocultos até eu escolher mostrar.

---

### User Story 6 - Ter os outros agentes à mão (Priority: P3)

**Independent Test**: Colocar o widget Agente como Yato e como Komi, o widget de Favoritos e o atalho da Violet.

**Acceptance Scenarios**:

1. **Given** o widget Agente em Komi, **When** não autorizei nomes, **Then** vejo só quantos aniversários estão próximos.
2. **Given** o widget Agente em Lucy, **When** chegam e-mails importantes, **Then** vejo só a quantidade.
3. **Given** o atalho da Violet ou da Maomao, **When** toco, **Then** o app pede o desbloqueio antes de abrir o registro.
4. **Given** um favorito apagado, **When** toco nele, **Then** a Makima explica e oferece retirar só aquele.

### Edge Cases

- App antigo com a galeria nova: a galeria pede para atualizar o app, e os widgets instalados seguem funcionando.
- Virada do dia em São Paulo: Meu dia, Agora e Hábitos trocam de dia sozinhos na primeira atualização depois da meia-noite.
- Fonte fora do ar: só o widget dela avisa.
- Cor de calendário mudada no widget: a tela diz antes de salvar que a cor muda também no Calendário.
- Celular que não atualiza o cronômetro: o widget mostra o horário em que o foco termina.

## Requirements *(mandatory)*

- **FR-001**: A galeria DEVE ter "Seus widgets" e "Explorar", com filtro por organização, lazer e agente.
- **FR-002**: Cada ficha DEVE mostrar finalidade, tamanhos, recursos e prévia com dados fictícios.
- **FR-003**: O app DEVE oferecer a inclusão assistida quando o celular permitir e instruções quando não.
- **FR-004**: Cancelar a inclusão NÃO DEVE deixar configuração ou item sobrando.
- **FR-005**: Widgets já instalados DEVEM manter lugar e configuração após a atualização.
- **FR-006**: Cada instância DEVE guardar, sem afetar as outras: estilo (minimalista, com personalidade, informativo), tema (automático, claro, escuro), identidade (Makima, agente, neutra), transparência, título, retrato, filtro, ordem, destino e privacidade.
- **FR-007**: O conteúdo DEVE se ajustar ao espaço real, mantendo a ação principal e alvos de toque de pelo menos 48 dp.
- **FR-008**: O modo privado DEVE esconder títulos, nomes, capas e valores, também nas prévias.
- **FR-009**: Uma ação DEVE mostrar andamento, impedir repetição e só confirmar após a resposta do servidor.
- **FR-010**: O widget DEVE mostrar última atualização quando os dados estiverem antigos, falha e um botão de atualizar.
- **FR-011**: Mudança feita em outro lugar DEVE chegar aos widgets sem abrir o app, quando houver internet.
- **FR-012**: Toda ação que grava DEVE ter Desfazer no widget por 60 segundos e em "Feito pelos widgets" por 7 dias.
- **FR-013**: Desfazer NÃO DEVE sobrescrever mudança posterior.
- **FR-014**: Sair da conta DEVE apagar dados, ações pendentes e histórico dos widgets.
- **FR-015**: DEVEM existir os widgets Meu dia, Captura rápida e Agora, e Tarefas, Agenda e Hábitos DEVEM ganhar criar no contexto, ordem escolhida e modo compacto. Captura rápida DEVE ter texto e, quando a voz da spec 099 estiver no ar, também falar.
- **FR-016**: DEVEM existir os widgets Foco, Continuar, Estudar e Nota adesiva, e o da Nami DEVE começar com valores ocultos.
- **FR-017**: DEVEM existir os widgets Agente e Favoritos.
- **FR-018**: Dados de saúde e do diário NUNCA DEVEM aparecer em widget. Violet e Maomao são só atalho.
- **FR-019**: Os widgets DEVEM seguir as regras do Hoje: até três prioridades, sem contagem de atraso e sem sequências.
- **FR-020**: O tempo de foco DEVE ser calculado pela sessão real, sem consultar o servidor a cada segundo.

### Key Entities

- **Modelo de widget**: tipo oferecido na galeria, com finalidade, tamanhos, ações e o que mostra em modo privado.
- **Instância**: um widget na tela inicial, com a configuração própria.
- **Ação do widget**: o que foi feito, quando, em qual item e como desfazer.

## Success Criteria *(mandatory)*

- **SC-001**: Adicionar um widget configurado leva até quatro toques a partir da galeria, em celular compatível.
- **SC-002**: Concluir, marcar hábito ou avançar episódio exige um toque.
- **SC-003**: Mudança feita no computador aparece no widget em até 2 minutos em 9 de 10 tentativas.
- **SC-004**: Todos os widgets instalados antes da atualização continuam funcionando depois dela.
- **SC-005**: Nenhum título de saúde, diário ou valor oculto aparece nos testes de tela inicial, prévia e saída da conta.
- **SC-006**: O gasto de bateria em repouso, em 24 horas, não aumenta de forma perceptível na tela de bateria do Android.

## Assumptions

- Só o Gustavo usa. Os testes usam o celular dele e, se houver, uma segunda tela inicial.
- Recursos que dependem da versão do Android têm alternativa, e não bloqueiam a entrega.

## Fora do escopo

Widget de conversa com resposta dentro dele, widgets na tela de bloqueio, relógio (spec 104) e widgets do Windows (spec 093).
