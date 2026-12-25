# Feature Specification: Catálogo de ferramentas da Makima por intenção

**Feature Branch**: `081-hermes-catalogo-tools`

**Created**: 2026-12-08

**Status**: Draft (não implementada; trazida para a master em 25/12/2026). Os números de ferramentas são de 08/12/2026: recontar antes de planejar.

**Input**: A Makima (o bot do chat) enxerga hoje 374 ferramentas (Kaguya 111, Nami 67, Komi 35, Journal 42, Marin 32, Yato 26, Mai 18, Frieren 17, Akane 16, Kurisu 7, Lucy 3), quase todas nomeadas pela tela ou pela tabela do banco que as originou. O resultado: o bot gasta uma consulta só para descobrir qual ferramenta usar ("tool_describe" antes de quase toda ação), erra argumentos, devolve respostas enormes, tem nomes repetidos entre domínios (`log_watch`, `get_stats`) e deixa ações que apagam sem nenhuma trava. A meta é um catálogo menor (cerca de 150), pensado pela **intenção** de quem fala ("o que tenho hoje?", "lança um gasto", "acabei de ver um filme") e não pela tela. Parte 2 do pente fino de dez/2026 (`ROADMAP.md`). Decisão do dono: **nenhuma capacidade some** — o que é só de tela sai do chat, o resto é reagrupado.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Pedir uma coisa e o bot acertar a ação de primeira (Priority: P1)

Peço "o que tenho hoje?", "lança 30 de almoço no crédito" ou "terminei o capítulo 12" e o bot executa a ação certa sem consultas intermediárias, sem errar o nome de um campo e sem me perguntar o que já está claro. A resposta é curta e cabe numa mensagem.

**Why this priority**: é a razão de existir da spec. Hoje o bot erra e demora justamente na primeira tentativa, e é isso que faz o uso dele no dia a dia ser fraco (~20 mensagens por mês). Cada ganho aqui aparece em toda conversa.

**Independent Test**: com o catálogo novo de **um** domínio (Kaguya), repetir 20 pedidos do dia a dia (ver a agenda, criar tarefa com data, concluir, adiar, marcar hábito, iniciar foco…) e medir quantos são resolvidos na primeira tentativa e em quantas etapas, comparando com o catálogo atual.

**Acceptance Scenarios**:

1. **Given** um pedido comum ("o que tenho hoje?"), **When** o bot responde, **Then** usa uma única ferramenta de leitura e a resposta traz o que importa (agenda, vencidas, hábitos) sem despejar tudo.
2. **Given** um pedido de criação ("anota: ligar pro dentista sexta 15h"), **When** o bot executa, **Then** cria uma tarefa/evento com os campos certos na primeira chamada.
3. **Given** a mesma criação pedida duas vezes por engano (reenvio da mensagem), **When** o bot repete a chamada, **Then** não nasce item duplicado.
4. **Given** um campo opcional que o bot não preenche, **When** a ferramenta roda, **Then** usa um padrão sensato, sem erro.
5. **Given** um erro (item não encontrado, valor inválido), **When** a ferramenta falha, **Then** a resposta diz o que corrigir ("não achei a tarefa X; achei estas parecidas…") e o bot corrige sozinho na tentativa seguinte.

---

### User Story 2 - Ações que apagam ou mudam muita coisa pedem confirmação (Priority: P1)

Quando peço algo destrutivo ou em massa ("apaga a lista Trabalho com as tarefas", "marca todas as atrasadas como feitas", "apaga o parcelamento"), o bot mostra o que vai acontecer e só executa depois do meu "sim". Posso desfazer o que o sistema já sabe desfazer.

**Why this priority**: é a única parte da spec que protege dado. Sem a trava, uma frase mal interpretada apaga ou altera dezenas de itens. Vale entregar junto com a P1 porque as duas mexem nas mesmas ferramentas.

**Independent Test**: pedir cada ação destrutiva da lista (apagar lista com tarefas, edição em massa que apaga, apagar meta, apagar grupo de parcelas, apagar evento do calendário, limpar entrada do diário) e verificar que **nenhuma** executa na primeira chamada: todas devolvem um resumo do impacto e esperam a confirmação.

**Acceptance Scenarios**:

1. **Given** um pedido que apagaria vários itens, **When** o bot chama a ferramenta, **Then** recebe só uma prévia ("vai apagar 12 tarefas da lista Trabalho") e nada é apagado.
2. **Given** a prévia mostrada a mim, **When** confirmo, **Then** a ação executa uma vez e informa o que fez.
3. **Given** que não confirmo (ou ignoro), **When** passa o tempo, **Then** nada acontece e a prévia expira.
4. **Given** uma ação que o sistema sabe desfazer, **When** eu peço "desfaz", **Then** volta ao estado anterior.
5. **Given** um pedido de apagar **um** item comum e claro, **When** o bot executa, **Then** não exige confirmação extra (a trava é só para ações grandes ou irreversíveis).

---

### User Story 3 - O bot escolhe a ferramenta sem consultar o manual a cada vez (Priority: P2)

O bot sabe o que cada ferramenta faz pelo nome e por uma descrição curta, sem uma consulta extra de "o que essa ferramenta aceita?" antes da ação. Os nomes são distintos entre domínios (não há duas ferramentas iguais para filme e anime) e todo argumento tem tipo, valores permitidos e uma explicação.

**Why this priority**: reduz tempo e custo de cada resposta e erros de escolha, mas depende de a P1 ter fechado o desenho (o que existe, com que nome). Vem logo depois.

**Independent Test**: medir, numa bateria de 50 pedidos reais, quantas consultas de descoberta o bot faz por ação (hoje: cerca de uma por ação) e quantas vezes escolhe a ferramenta errada.

**Acceptance Scenarios**:

1. **Given** a lista de ferramentas do domínio, **When** o bot lê, **Then** cada ferramenta tem nome claro por intenção e uma descrição de uma frase; nenhum nome se repete entre domínios.
2. **Given** um argumento com poucas opções (status, tipo, ordenação), **When** o bot o preenche, **Then** só aceita as opções válidas e a lista aparece na descrição.
3. **Given** o catálogo completo carregado, **When** o bot decide a ferramenta, **Then** consegue acertar sem consultar a descrição detalhada na grande maioria dos pedidos.

---

### User Story 4 - O que é só de tela sai do chat, sem perder nada do app (Priority: P2)

As ferramentas que só existem para alimentar uma tela (estatísticas prontas para gráfico, listas de configuração, atalhos de arrastar e soltar) deixam de aparecer para o bot. O app continua com todas elas, e o chat ganha uma versão "resumo" quando a informação interessa a quem conversa.

**Why this priority**: tira ruído do catálogo e é o que leva de 374 para cerca de 150, mas só pode ser feito com segurança depois de saber o que o chat realmente usa (P1/P3).

**Independent Test**: comparar a lista de ferramentas do chat antes e depois e conferir (a) que o app continua funcionando em todas as telas e (b) que cada pedido da lista de uso real do dono continua tendo uma ferramenta que o atende.

**Acceptance Scenarios**:

1. **Given** uma ferramenta usada só por uma tela, **When** o chat é reconfigurado, **Then** ela some do chat e continua disponível ao app.
2. **Given** a lista de pedidos reais do dono (gastos, tarefas, hábitos, filmes, livros, diário, pessoas, viagens, e-mails), **When** cada um é tentado, **Then** continua existindo um caminho no catálogo novo.
3. **Given** uma estatística útil no chat ("quanto gastei no mês?"), **When** pergunto, **Then** o bot responde com um resumo em frases, não com a estrutura de um gráfico.

---

### User Story 5 - Respostas com formato previsível (Priority: P3)

Todas as ferramentas respondem no mesmo formato: sucesso com o resultado, ou erro com a causa e a sugestão de correção. Listas vêm com limite e dizem quando há mais. Textos de livros (HTML) viram texto simples.

**Why this priority**: é a base que faz as outras histórias valerem sempre e não só nos domínios já tratados, mas é um refinamento — cada domínio já pode funcionar melhor antes dele.

**Independent Test**: percorrer todas as ferramentas do catálogo com uma verificação automática de contrato (nome, descrição, argumentos tipados, formato de retorno, limite de lista) e ver todas passarem.

**Acceptance Scenarios**:

1. **Given** uma consulta que poderia devolver milhares de itens (gastos do ano, todas as tarefas), **When** o bot chama, **Then** recebe no máximo uma quantidade limitada e a indicação "há mais — refine por período/status".
2. **Given** uma ferramenta que hoje devolve HTML, **When** o bot chama, **Then** recebe texto limpo.
3. **Given** qualquer ferramenta, **When** falha, **Then** responde no mesmo formato de erro, com causa e sugestão.
4. **Given** uma ferramenta nova, **When** alguém a acrescenta fora do contrato, **Then** a verificação automática falha antes de ir para produção.

---

### Edge Cases

- **Pedido ambíguo** ("marca como feito") com vários itens parecidos: a ferramenta devolve os candidatos para o bot perguntar a mim, nunca escolhe um às cegas.
- **Reenvio da mesma mensagem** (Telegram duplica, o usuário reenvia): criações são idempotentes e não geram duplicatas.
- **Ferramenta renomeada ou removida** que uma habilidade (skill) do bot ainda cita: a verificação de contrato falha apontando a skill desatualizada, em vez de o bot tentar uma ferramenta inexistente.
- **Lançamento entre domínios** (pagar tarefa com despesa na Nami): continua atômico — ou tudo acontece ou nada.
- **Item compartilhado entre agentes** (pessoa citada em tarefa, livro e gasto): a ferramenta de pessoa continua achando as menções de todos os agentes.
- **Ação em massa em volume absurdo** (milhares de itens): a prévia mostra o total e exige confirmação reforçada.
- **Domínios muito pequenos** (Lucy, Kurisu): não são fundidos em outros só para reduzir número; só se ganham clareza.
- **Fuso horário**: datas relativas ("amanhã", "sexta") continuam resolvidas no horário de Brasília.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: O sistema MUST expor ao chat um catálogo organizado por **intenção do usuário** (ler a agenda, capturar uma tarefa, achar uma pessoa, lançar um gasto, registrar que assisti…), com no máximo cerca de 150 ferramentas no total, em vez das 374 de hoje.
- **FR-002**: Nenhuma capacidade que o dono usa hoje MUST desaparecer: cada ação existente tem um caminho no catálogo novo (por uma ferramenta nova, por um parâmetro ou por agrupamento), comprovado por uma lista de pedidos reais verificada ponta a ponta.
- **FR-003**: As ferramentas que só servem para telas (gráficos, configurações, arrastar e soltar) MUST sair do chat e continuar disponíveis ao app.
- **FR-004**: Todo nome de ferramenta MUST ser distinto entre domínios e dizer o que a ferramenta faz na linguagem do usuário.
- **FR-005**: Toda ferramenta MUST ter uma descrição de uma frase e argumentos com tipo, valores permitidos (quando poucos) e explicação; o catálogo MUST permitir ao bot decidir sem consulta extra na maioria dos pedidos.
- **FR-006**: Toda ferramenta MUST responder no mesmo formato: sucesso com o resultado, ou erro com a causa e a sugestão de correção.
- **FR-007**: Listas MUST vir com limite padrão e avisar quando há mais; nenhuma ferramenta devolve "tudo" por omissão.
- **FR-008**: Ações que apagam, em massa, ou de difícil reversão MUST devolver primeiro uma prévia do impacto e só executar mediante confirmação; a prévia expira sem ação se não confirmada.
- **FR-009**: Ações que o sistema sabe desfazer MUST continuar desfazíveis pelo chat.
- **FR-010**: Criações MUST ser idempotentes: repetir o mesmo pedido em curto intervalo não gera duplicata.
- **FR-011**: Pedidos ambíguos MUST devolver os candidatos em vez de escolher um; a ferramenta nunca atua sobre um item que não foi identificado com segurança.
- **FR-012**: Respostas que hoje trazem HTML (livros) MUST trazer texto simples.
- **FR-013**: As ações que cruzam domínios (pagar tarefa com despesa, lembrete de pagamento, orçamento de viagem na Nami) MUST permanecer atômicas.
- **FR-014**: Uma verificação automática MUST checar cada ferramenta do catálogo contra o contrato (nome único, descrição, argumentos tipados, formato de retorno, limite de lista, marcação de ação destrutiva) e MUST falhar quando uma ferramenta nova ou alterada o descumprir.
- **FR-015**: As habilidades (skills) do bot MUST ser atualizadas junto com o catálogo, e a verificação MUST acusar qualquer ferramenta citada numa skill que não exista mais.
- **FR-016**: O catálogo MUST ser migrado por domínio, um de cada vez, começando pela Kaguya (maior e mais usada), seguida de Nami e Komi; cada domínio só é considerado migrado quando passa na lista de pedidos reais e na verificação de contrato.
- **FR-017**: O app (site e Android) MUST continuar funcionando integralmente durante e depois da migração; nenhuma mudança de catálogo do chat pode alterar o que as telas usam.

### Key Entities

- **Ferramenta**: uma ação que o chat pode executar ou uma consulta que pode fazer. Tem nome por intenção, descrição curta, argumentos tipados e um formato de resposta; pode ser marcada como destrutiva ou em massa.
- **Domínio**: o conjunto de ferramentas de um agente (Kaguya, Nami, Komi, Violet/Journal, Marin, Yato, Mai, Frieren, Akane, Kurisu, Lucy).
- **Pedido real**: uma frase que o dono costuma dizer ao bot, com o resultado esperado; a lista deles é o que prova que nada se perdeu.
- **Prévia de ação**: o resumo do que uma ação destrutiva ou em massa vai fazer, mostrado antes da confirmação, com validade curta.
- **Contrato**: o conjunto de regras que toda ferramenta cumpre (nome, descrição, argumentos, formato de resposta, limite, marcação de risco).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: O catálogo exposto ao chat cai de 374 para no máximo 160 ferramentas (meta: ~150), com 100% dos pedidos da lista de uso real do dono ainda atendidos.
- **SC-002**: Em 50 pedidos reais, o bot resolve pelo menos 90% na primeira tentativa (hoje: a medir e registrar como linha de base antes de mudar).
- **SC-003**: As consultas de descoberta de ferramenta caem pelo menos 70% em relação à linha de base (hoje: cerca de uma por ação).
- **SC-004**: 100% das ações destrutivas ou em massa da lista de risco exigem confirmação; nenhuma executa na primeira chamada.
- **SC-005**: Zero duplicatas ao repetir 20 criações idênticas em sequência.
- **SC-006**: Nenhuma resposta de ferramenta excede o limite de tamanho do contrato; consultas amplas voltam paginadas.
- **SC-007**: Nenhum nome de ferramenta aparece em mais de um domínio.
- **SC-008**: 100% das ferramentas do catálogo passam na verificação automática de contrato e nenhuma skill cita uma ferramenta inexistente.
- **SC-009**: O app continua passando em todos os testes de tela e de API existentes após cada domínio migrado.
- **SC-010**: Tempo médio para o bot concluir um pedido comum (de ler a mensagem a responder) cai pelo menos 25% em relação à linha de base.

## Assumptions

- A Makima (Hermes) continua enxergando as ferramentas por um catálogo único com listagem curta e detalhes sob demanda; esta spec melhora o conteúdo do catálogo, não o mecanismo do Hermes.
- Decisão do dono: **nenhuma ferramenta é excluída por excluir** — o catálogo diminui por reagrupamento e por tirar o que é só de tela, nunca por perder uma capacidade.
- O app usa uma camada própria de acesso aos dados (não passa pelo catálogo do chat), então tirar ferramentas do chat não afeta as telas; isso será verificado domínio a domínio.
- A linha de base (acertos na primeira tentativa, consultas de descoberta, tempo por pedido) ainda não foi medida e é a primeira tarefa da implementação.
- A lista de "pedidos reais" nasce do histórico de conversas do bot e do que o dono descreve como uso cotidiano; ela é a referência de aceitação, e o dono a revisa.
- Confirmação de ações destrutivas acontece pelo chat (o bot mostra a prévia e espera o "sim"), sem tela nova.
- Mudanças de skills e de SOUL do Hermes acompanham o catálogo; a spec 082 (análises com memória) usa o catálogo novo mas não depende dele para começar.
- Fora desta spec: as análises com memória (082), interface nova do chat, perfis ou delegação do Hermes, e qualquer mudança de comportamento do app.
