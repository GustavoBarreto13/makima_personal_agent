# Feature Specification: Mobile Rework, uso diário

**Feature Branch**: `097-mobile-rework`

**Created**: 2026-12-25

**Status**: Draft

**Input**: Proposta de produto em [`docs/planos/097-mobile-rework/spec.md`](../../docs/planos/097-mobile-rework/spec.md), etapas 1 a 5 (padrão mobile, navegação, Hoje, captura rápida e busca). Tarefa "Mobile Rework" (#1159) na Kaguya.

## Resumo

Usar a Makima no celular com uma mão: registrar algo de qualquer tela em poucos toques, chegar a qualquer agente pela mesma barra, saber o próximo passo ao abrir o app e achar as coisas sem lembrar em qual agente elas estão. Nada do que foi digitado ou aberto se perde no caminho, e tudo que foi feito pode ser desfeito, inclusive depois.

### Decisões já tomadas

- **Escopo "uso diário":** só as etapas 1 a 5 da proposta. As etapas 6 a 16 viram outras specs.
- **Captura primeiro:** o registro rápido é a primeira entrega e funciona antes de a barra nova existir.
- **Barra igual no app inteiro:** Hoje, Buscar, Registrar, Chat e Apps. As abas de cada agente passam para uma faixa deslizante logo abaixo do título.

## Clarifications

### Session 2026-12-25

- Q: Dentro de um agente, o que acontece com o botão flutuante "+"? → A: Sai. O Registrar da barra é o único botão e mostra primeiro a ação principal do agente aberto.
- Q: O que fazer com Mai e Yato, que ainda usam o layout antigo? → A: Recebem só a barra nova. A migração completa vira tarefa na Kaguya para depois.
- Q: A fileira de retratos dos agentes favoritos continua no Hoje? → A: Sai do Hoje e fica no topo de Apps.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Registrar de qualquer tela (Priority: P1)

Estou lendo uma nota no celular e lembro que gastei 32 reais no almoço. Toco em registrar, um painel sobe por cima da tela em que estou, escrevo "32 almoço Nubank", confiro o que a Makima entendeu e salvo. O painel fecha e continuo na mesma nota, no mesmo ponto.

**Why this priority**: É a ação mais frequente. Hoje a entrada em linha única só existe na tela inicial, não cria nota, e o texto se perde ao sair dela.

**Independent Test**: Com a navegação atual, abrir o painel a partir de três telas de agentes diferentes, salvar uma tarefa, uma despesa e uma nota, e conferir que cada registro aparece no agente certo e que a tela de origem não mudou.

**Acceptance Scenarios**:

1. **Given** uma nota aberta no meio do texto, **When** abro o painel, salvo uma despesa e o painel fecha, **Then** volto à mesma nota, na mesma posição.
2. **Given** o painel aberto, **When** escrevo "32 almoço Nubank", **Then** vejo uma prévia editável com valor, descrição, conta e categoria sugeridas, e nada foi gravado ainda.
3. **Given** o painel aberto, **When** escrevo "comprar arroz amanhã" e salvo, **Then** a tarefa vai para a Inbox com a data de amanhã no horário de São Paulo, sem exigir projeto, prioridade ou duração.
4. **Given** o painel aberto, **When** escolho Nota e escrevo uma ideia, **Then** a nota é criada no Caderno da Kurisu sem exigir pasta nem título.
5. **Given** um texto que pode ser tarefa ou nota ("ler artigo sobre React"), **When** peço a prévia, **Then** a Makima pergunta qual das duas é, com um toque para escolher.
6. **Given** um registro em envio, **When** toco em Salvar duas vezes ou a conexão cai e reenvio, **Then** existe um único registro.
7. **Given** falha ao salvar, **When** o erro aparece, **Then** o texto e os campos continuam no painel e posso tentar de novo.
8. **Given** um pedido livre que não vira registro ("como está minha semana?"), **When** peço a prévia, **Then** a Makima oferece levar o texto ao Chat, e ele só é enviado se eu tocar em enviar.

---

### User Story 2 - Corrigir e desfazer depois (Priority: P1)

Salvei uma despesa com o valor errado e só percebi à noite. Abro os registros recentes no painel, vejo o que registrei, corrijo o valor ou desfaço.

**Why this priority**: O Desfazer atual dura poucos segundos. A regra do projeto é que tudo pode ser desfeito, e a confiança em registrar rápido depende disso.

**Independent Test**: Salvar três registros, fechar e reabrir o app, desfazer um pelo histórico e corrigir outro, conferindo o resultado em cada agente.

**Acceptance Scenarios**:

1. **Given** um registro salvo ontem, **When** abro os recentes, **Then** vejo horário local, agente, resumo e situação, com Editar e Desfazer.
2. **Given** um registro desfeito, **When** ele aparece nos recentes, **Then** posso refazê-lo.
3. **Given** um registro alterado depois em outro lugar, **When** toco em Desfazer, **Then** a Makima avisa que houve mudança e pede para eu revisar antes de sobrescrever.
4. **Given** um erro, um conflito ou uma recarga depois de salvar, **When** volto aos recentes, **Then** o Desfazer do registro anterior continua disponível.
5. **Given** que abri o diário ou a Maomao pelo painel e escrevi lá, **When** olho os recentes, **Then** nada do que escrevi nessas áreas aparece.

---

### User Story 3 - Mesma barra em todo o app (Priority: P2)

De qualquer agente, a barra de baixo é sempre a mesma. Toco em Apps para trocar de agente, em Chat para falar com a Makima, em Hoje para voltar ao início. As abas do agente ficam no topo.

**Why this priority**: Hoje cada agente tem uma barra diferente e trocar de agente passa pela gaveta. Depende menos da captura do que a captura dela, por isso vem depois.

**Independent Test**: Percorrer todos os agentes no celular e conferir que a barra é idêntica, que as abas próprias estão no topo e que todas as telas de antes continuam alcançáveis.

**Acceptance Scenarios**:

1. **Given** qualquer agente aberto no celular, **When** olho a barra de baixo, **Then** vejo Hoje, Buscar, Registrar, Chat e Apps, na mesma ordem.
2. **Given** um agente com mais abas do que cabem na largura, **When** deslizo a faixa do topo, **Then** alcanço todas, e a aba ativa fica visível.
3. **Given** a biblioteca de Apps, **When** busco por nome ("Nami") ou por ação ("despesa"), **Then** encontro o agente ou a ação e abro com um toque.
4. **Given** um agente na biblioteca, **When** abro o menu dele pelo botão visível ou pelo toque longo, **Then** vejo as mesmas ações rápidas.
5. **Given** uma nota aberta, **When** vou à Nami pela barra e depois volto à Kurisu, **Then** encontro a mesma nota no mesmo trecho.
6. **Given** leitura, edição ou estudo em tela cheia, **When** estou nesse modo, **Then** a barra se recolhe e volta ao sair.
7. **Given** a Akane aberta, **When** toco em Registrar, **Then** o painel abre com "Logar filme" em primeiro lugar e não há outro botão "+" na tela.
8. **Given** Mai ou Yato abertos no celular, **When** olho a tela, **Then** a barra de baixo é a mesma dos outros agentes, o visual deles não mudou e todas as seções continuam alcançáveis.

---

### User Story 4 - Não perder o que estava fazendo (Priority: P2)

Estou escrevendo uma tarefa, atendo uma ligação e o Android fecha o app. Quando volto, o rascunho está lá.

**Why this priority**: Interrupção é a situação normal no celular, e perder texto faz desistir de registrar.

**Independent Test**: Em tarefa, despesa e nota, começar um registro, fechar o app à força, reabrir e recuperar o rascunho. Repetir com o botão Voltar.

**Acceptance Scenarios**:

1. **Given** um rascunho de tarefa, despesa ou nota, **When** o app é encerrado e reaberto, **Then** a Makima oferece continuar o rascunho.
2. **Given** o teclado aberto dentro de um painel, **When** uso o Voltar do Android, **Then** fecha primeiro o teclado, depois o painel, e só então a tela, sem apagar o rascunho.
3. **Given** uma lista rolada e filtrada, **When** abro um item e volto, **Then** a posição e os filtros são os mesmos.
4. **Given** fonte ampliada e tela estreita com teclado aberto, **When** preencho um formulário curto, **Then** o botão de salvar continua visível e alcançável.
5. **Given** dados antigos por falta de rede, **When** abro uma tela, **Then** vejo os dados com a indicação de que estão desatualizados, diferente de "vazio" e de "erro".

---

### User Story 5 - Abrir o app e saber o próximo passo (Priority: P3)

Abro a Makima e vejo uma coisa leve para começar, até três prioridades e o que eu estava lendo ou assistindo. O resto está recolhido.

**Why this priority**: O Hoje atual já funciona. Aqui ele ganha foco e ações diretas, com mais valor quando captura e barra estão prontas.

**Independent Test**: Abrir o Hoje em um dia vazio, em um dia cheio e depois de dias sem usar, conferir o limite de prioridades e retomar uma atividade com um toque.

**Acceptance Scenarios**:

1. **Given** um dia com vinte tarefas, **When** abro o Hoje, **Then** vejo no máximo três prioridades, contando a que está em destaque, e o resto sob demanda.
2. **Given** a sugestão em destaque, **When** ela não serve, **Then** posso começar por 15 minutos, dividir, trocar por outra ou adiar, e cada ação que grava pode ser desfeita.
3. **Given** uma sessão de foco ativa, **When** abro o Hoje, **Then** a retomada dela ocupa o destaque.
4. **Given** um episódio ou uma leitura em Continuar, **When** toco na ação direta, **Then** o progresso avança sem sair do Hoje e posso desfazer.
5. **Given** vários dias sem abrir o app, **When** volto, **Then** a mensagem é curta e acolhedora, sem contar dias nem atrasos.
6. **Given** uma fonte fora do ar, **When** o Hoje carrega, **Then** só o bloco dela mostra a falha, e a captura continua funcionando.
7. **Given** que marquei "dia leve", **When** vejo o Hoje, **Then** aparece uma ação pequena, uma alternativa e a captura, até o fim do dia.
8. **Given** blocos reordenados, ocultos ou recolhidos, **When** peço para restaurar, **Then** volta a organização padrão, e posso desfazer.

---

### User Story 6 - Achar sem lembrar onde está (Priority: P3)

Escrevo "Japão" e vejo a viagem, a nota e o livro, separados por agente. Escrevo "despesa" e o primeiro resultado é registrar uma.

**Why this priority**: A busca global hoje só existe na tela inicial e mostra poucos resultados. Melhora muito com a barra pronta.

**Independent Test**: De dentro de um agente, buscar um termo presente em vários agentes e uma ação, filtrar, abrir um resultado, fixar outro e desfazer.

**Acceptance Scenarios**:

1. **Given** qualquer tela, **When** abro Buscar e escrevo "Japão", **Then** os resultados vêm agrupados por agente, incluindo notas e viagens.
2. **Given** a busca por "despesa", **When** vejo os resultados, **Then** aparecem também ações como registrar despesa e abrir orçamento.
3. **Given** muitos resultados, **When** filtro por agente, tipo ou período, **Then** a lista se restringe sem perder o texto.
4. **Given** um agente fora do ar, **When** busco, **Then** vejo os outros resultados e o aviso de qual parte faltou.
5. **Given** um projeto, uma lista ou uma obra, **When** fixo o item, **Then** ele aparece no Hoje e em Apps, e removê-lo pode ser desfeito.
6. **Given** um item fixado que foi apagado, **When** toco nele, **Then** a Makima explica e oferece retirar o atalho, sem afetar os demais.

### Edge Cases

- Valor sem conta conhecida: a despesa pede só o dado que falta, com a última conta usada como sugestão editável.
- Texto muito longo no painel: oferece virar nota, sem cortar o conteúdo.
- Sem internet: o registro entra na fila que já existe, aparece como "aguardando envio" e não como salvo. O Desfazer de um item ainda na fila cancela o envio.
- Resposta perdida depois de salvar: ao reconectar, a Makima confere se o registro já existe antes de enviar de novo.
- Registro já apagado no agente quando toco em Desfazer: informa que não há mais nada a desfazer.
- Sair da conta ou trocar de conta: rascunhos, recentes, buscas recentes e fixados da conta anterior somem do aparelho.
- App bloqueado por biometria ao chegar por atalho: nada aparece antes do desbloqueio, e o destino pedido abre em seguida.
- Links diretos, avisos, atalhos do ícone e widgets já instalados: continuam abrindo o mesmo destino.
- Versão antiga do aplicativo Android com o site novo: tudo desta spec funciona ou se esconde sem erro.
- Navegador no computador: a barra inferior não aparece, e a navegação lateral continua como está.
- Texto sobre sintoma, refeição ou remédio, sem ser um pedido claro de tarefa: a Makima oferece abrir a Maomao, e não sugere o Chat.

## Requirements *(mandatory)*

### Functional Requirements

**Registro rápido**

- **FR-001**: O painel de registro DEVE abrir por cima de qualquer tela da Makima e, ao fechar, devolver a mesma tela na mesma posição.
- **FR-002**: O painel DEVE criar tarefa, despesa, receita e nota sem sair dele.
- **FR-003**: O painel DEVE oferecer até seis atalhos favoritos editáveis. No primeiro uso: tarefa, despesa, nota, foco, assistir e diário. Foco, assistir e diário abrem o registro que já existe no agente.
- **FR-004**: O painel DEVE dar acesso à lista de todas as ações de registro dos agentes.
- **FR-005**: O sistema DEVE mostrar uma prévia editável antes de gravar, e digitar NUNCA grava. A prévia aparece sozinha quando a digitação para, sem um toque a mais.
- **FR-006**: O sistema DEVE reconhecer valor seguido de descrição como despesa, mesmo sem verbo, e sugerir conta e categoria a partir do histórico.
- **FR-007**: O sistema DEVE entender datas em português, incluindo dias da semana ("sábado"), sempre no horário de São Paulo, e mostrar a data resolvida.
- **FR-008**: Quando a intenção for incerta, o sistema DEVE perguntar com no máximo três opções. Quando faltar um dado obrigatório, DEVE pedir só esse dado.
- **FR-009**: Uma intenção DEVE gerar no máximo um registro, mesmo com toque duplo, reenvio ou resposta perdida.
- **FR-010**: Pedidos livres DEVEM poder ir ao Chat somente com envio explícito.
- **FR-011**: Textos sobre sintoma, refeição ou remédio DEVEM oferecer a Maomao como destino e NUNCA oferecer envio ao Chat. Um pedido claro de tarefa ("comprar remédio amanhã") continua sendo tarefa.

**Histórico e Desfazer**

- **FR-012**: O sistema DEVE guardar os registros feitos pelo painel por 30 dias, com horário local, agente, resumo, situação e referência ao item criado.
- **FR-013**: Cada registro do histórico DEVE oferecer Editar, Desfazer e, depois de desfeito, Refazer.
- **FR-014**: Se o item mudou depois do registro, o sistema DEVE pedir revisão antes de desfazer ou sobrescrever.
- **FR-015**: Erro, conflito ou recarga NÃO DEVEM remover o Desfazer de ações anteriores.
- **FR-016**: Diário e saúde são registrados no próprio agente e NÃO DEVEM entrar no histórico do painel. No modo discreto, valores em dinheiro ficam ocultos nos recentes.

**Navegação e Apps**

- **FR-017**: No celular, a barra inferior DEVE ser idêntica em todos os agentes: Hoje, Buscar, Registrar, Chat e Apps.
- **FR-018**: As seções de cada agente DEVEM ficar em uma faixa deslizante abaixo do título, e nenhuma tela hoje acessível pode ficar inalcançável.
- **FR-019**: A barra DEVE se recolher em leitura, edição e estudo em tela cheia, e quando o teclado estiver aberto.
- **FR-020**: Apps DEVE mostrar favoritos e categorias, busca por nome ou ação, lista ou grade e ordem editável dos favoritos. Os favoritos ficam no topo de Apps e saem do Hoje, mantendo a escolha já feita.
- **FR-021**: Cada agente DEVE ter um menu de ações rápidas acessível por botão visível, além do toque longo.
- **FR-022**: Ao voltar a um agente, o usuário DEVE encontrar a última tela e posição dele.
- **FR-023**: O usuário DEVE poder escolher a página inicial do app. O padrão é Hoje.
- **FR-024**: Links, avisos, atalhos do ícone e widgets existentes DEVEM continuar abrindo seus destinos.

- **FR-045**: Registrar DEVE ser o único botão de registro no celular. O botão flutuante sai quando a barra nova entra, e o painel mostra em primeiro lugar a ação principal do agente aberto.
- **FR-046**: Mai e Yato DEVEM receber a barra nova sem mudança no visual das telas, com as seções próprias alcançáveis pela faixa do topo.

**Padrão de uso com uma mão**

- **FR-025**: Tarefa, despesa e nota DEVEM manter rascunho por conta até serem salvas ou descartadas. Descartar pode ser desfeito.
- **FR-026**: O Voltar do Android DEVE fechar, nesta ordem, teclado, painel e detalhe, antes de sair da tela.
- **FR-027**: As ações principais DEVEM continuar visíveis com teclado aberto, tela estreita e fonte ampliada.
- **FR-028**: Todo gesto DEVE ter um botão equivalente, e todo controle DEVE ter rótulo para leitor de tela e área de toque confortável.
- **FR-029**: As telas DEVEM distinguir carregando, vazio, desatualizado, aguardando envio, falhou e salvo.

**Hoje**

- **FR-030**: O Hoje DEVE mostrar no máximo três prioridades, contando a em destaque, com o restante recolhido.
- **FR-031**: O destaque DEVE retomar uma sessão ativa, se houver, ou sugerir um passo leve considerando prazo, esforço, tempo até o próximo compromisso e "dia leve".
- **FR-032**: O destaque DEVE oferecer começar por 15 minutos, dividir, trocar e adiar.
- **FR-033**: Continuar DEVE reunir leitura, anime, série, jogo, nota, foco e viagem, com ação direta e Desfazer onde houver progresso a avançar.
- **FR-034**: O usuário DEVE poder ordenar, ocultar, recolher e restaurar blocos.
- **FR-035**: Finanças no Hoje DEVEM ser opcionais e respeitar o modo discreto. Dados de saúde NÃO DEVEM aparecer no Hoje.
- **FR-036**: A falha de um bloco NÃO DEVE afetar os demais.
- **FR-037**: "Dia leve" DEVE ser ligado e desligado à mão, valer só para o dia e não alterar tarefas nem prazos.
- **FR-038**: Nenhum texto DEVE contar dias de ausência, adiamentos ou sequências, nem comparar com um ideal.

**Busca e fixados**

- **FR-039**: A busca DEVE abrir de qualquer tela e agrupar resultados por agente, incluindo notas e viagens, com filtros de agente, tipo e período.
- **FR-040**: A busca DEVE misturar ações pertinentes aos resultados.
- **FR-041**: A busca DEVE usar busca por significado onde ela já existe e textual nos demais.
- **FR-042**: Diário e saúde NÃO DEVEM aparecer em resultados, contagens, sugestões ou buscas recentes.
- **FR-043**: O usuário DEVE poder fixar projetos, listas, contas, cadernos, baralhos, obras, viagens e pessoas, e desfazer a remoção.
- **FR-044**: Buscas recentes DEVEM poder ser apagadas e desligadas.

### Key Entities

- **Registro rápido**: uma intenção salva pelo painel. Tem identificador único, tipo, agente, resumo permitido, situação (aguardando, salvo, desfeito, falhou), horário e referência ao item criado.
- **Rascunho**: texto e campos ainda não salvos, por conta, tipo e aparelho.
- **Fixado**: atalho para um item que já existe em um agente, com ordem. Não copia o conteúdo.
- **Preferências do aparelho**: atalhos do painel, organização do Hoje, favoritos e modo da biblioteca, página inicial, "dia leve" da data.
- **Bloco do Hoje**: unidade independente com fonte, estado, posição e visibilidade.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Tarefa, despesa ou nota clara é registrada em até dois toques além da digitação, a partir de qualquer agente.
- **SC-002**: Em 20 frases de exemplo do dia a dia, pelo menos 18 chegam à prévia com tipo e campos corretos ou com uma única pergunta.
- **SC-003**: Em testes de toque duplo, queda de rede e reenvio, 100% das intenções geram um único registro.
- **SC-004**: 100% dos registros feitos pelo painel podem ser desfeitos depois de fechar e reabrir o app, por 30 dias.
- **SC-005**: Todas as telas alcançáveis hoje no celular continuam alcançáveis, com no máximo três toques a partir de qualquer agente.
- **SC-006**: Nenhum rascunho de tarefa, despesa ou nota se perde ao encerrar o app nos cenários de teste.
- **SC-007**: O Hoje nunca mostra mais de três prioridades abertas por padrão.
- **SC-008**: Uma atividade em andamento é retomada com um toque a partir do Hoje.
- **SC-009**: Um item existente é encontrado com uma única busca, sem escolher o agente antes.
- **SC-010**: Nenhum conteúdo de diário ou saúde aparece em recentes, busca, fixados ou no Hoje.
- **SC-011**: Os fluxos principais são concluídos em tela de 360 px, com fonte ampliada, nos dois temas e com leitor de tela.

## Assumptions

- Há um único usuário, com uma conta. "Trocar de conta" cobre sair e entrar de novo.
- Quase tudo chega por atualização do site, sem exigir nova versão do aplicativo Android.
- A fila de envio sem internet que já existe é suficiente aqui. A central de pendências é a etapa 14.
- Preferências visuais ficam no aparelho. Fixados e histórico acompanham a conta.
- "Redimensionar" blocos do Hoje fica reduzido a recolher e expandir.
- A voz que já existe na captura é mantida, sem ampliação.
- O bloqueio por biometria continua valendo para o app inteiro. Bloqueio por agente é a etapa 12.
- O diário continua fora da busca global, por privacidade.
- As entregas saem uma história por vez, na ordem de prioridade.

### Fora do escopo

Migração completa de Mai e Yato para o Design System (tarefa própria na Kaguya), widgets e galeria (6 e 7), caixa de entrada de compartilhamento (8), câmera (9), ampliação da voz (10), avisos (11), painel rápido do Android e biometria por agente (12), modos completos (13), central offline (14), continuidade com o Windows (15) e experimentos (16).
