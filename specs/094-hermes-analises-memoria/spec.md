# Feature Specification: Análises da Makima com memória

Renumerada de 082 para 094 em 25/12/2026 (082 já era do Hermes pensante).

**Feature Branch**: `094-hermes-analises-memoria` (escrita no branch `082-hermes-analises-memoria`)

**Created**: 2026-12-08

**Status**: Draft, em parte atendida por outras specs (conferido no código em 25/12/2026). Já têm caminho pelo Hermes: revisão semanal (082), resumo matinal e Conselho do Dia (088). Continua no jeito antigo: a leitura emocional (US 4, `agents/kurisu/emotion_analysis.py`). Antes de planejar, revisar o que ainda vale, em especial a tela de lembranças (FR-009 a FR-011).

**Input**: Hoje as análises de IA da Kaguya (resumo matinal do dia) e da Violet (Conselho do Dia, conversa do conselho, revisão semanal e leitura emocional) são programas fixos: o prompt, a chamada ao modelo e a busca dos dados vivem juntos, sem memória e sem nada do que a Makima já sabe fazer no chat. O pedido é que essas análises passem a ser feitas pela própria Makima — a mesma que conversa no Telegram/WhatsApp/Discord e no app, com memória de longo prazo —, sem criar uma segunda personalidade, outro chat ou outro canal. O sistema só prepara os dados, confere e guarda o resultado. Parte 3 do pente fino de dez/2026 (`ROADMAP.md`); o catálogo de ferramentas da Makima é a spec 081 e não entra aqui.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A revisão semanal que lembra das semanas anteriores (Priority: P1)

No domingo à noite recebo a revisão semanal do diário, como hoje. A diferença: o texto sabe o que combinei comigo mesmo nas semanas passadas ("na semana retrasada você se comprometeu a dormir mais cedo"), reconhece o que mudou e o que se repete, e fala comigo como a Makima falaria numa conversa, não como um relatório novo a cada vez. O aviso chega nos mesmos canais e com o mesmo link de hoje.

**Why this priority**: é a análise mais isolada (roda uma vez por semana, não tem conversa associada, falhar não bloqueia ninguém) e a que mais ganha com memória, porque o valor dela é a continuidade entre semanas. É a menor entrega que prova a ideia inteira — preparar, pensar com memória, conferir, guardar, comparar com o jeito antigo — e abre caminho para as outras.

**Independent Test**: com a revisão semanal ligada no modo novo, gerar a revisão de uma semana que tem a anterior já guardada e conferir que o texto cita um compromisso ou padrão da semana anterior, que as citações do diário apontam para trechos que existem, e que rodar de novo na mesma semana não cria uma segunda revisão.

**Acceptance Scenarios**:

1. **Given** a semana anterior com compromissos registrados, **When** a revisão desta semana é gerada, **Then** o texto retoma pelo menos um deles (cumprido, esquecido ou mudado) sem eu ter pedido.
2. **Given** a revisão gerada, **When** ela cita um trecho do diário ou um conselho antigo, **Then** a citação aponta para algo que de fato existe (nenhuma citação inventada) — se não houver fonte, a frase sai sem citação.
3. **Given** uma revisão já guardada para a semana, **When** o gatilho dispara de novo (reinício do servidor, clique repetido), **Then** continua existindo uma só revisão daquela semana e nenhum aviso em duplicidade.
4. **Given** que a Makima está fora do ar no horário, **When** a revisão deveria ser gerada, **Then** o sistema usa o jeito antigo (fallback) ou tenta de novo mais tarde, e eu recebo a revisão no mesmo dia, avisado de qual caminho foi usado quando for relevante.
5. **Given** a revisão pronta, **When** a abro no app, **Then** o formato, os links e os compromissos para marcar como cumpridos são os mesmos de hoje.

---

### User Story 2 - O resumo matinal da Kaguya com memória e pelo canal que escolhi (Priority: P2)

De manhã recebo o resumo do dia (vencidas, hoje, agenda, hábitos, capacidade) com a sugestão de plano. Agora a sugestão considera o que a Makima já aprendeu sobre mim ("você costuma adiar tarefas de estudo para a noite", "às terças você tem menos energia") e minha resposta ("faz só a 1 e a 3") continua funcionando do mesmo jeito.

**Why this priority**: roda todo dia (é onde mais se nota a diferença) e já tem o fluxo de resposta pelo chat funcionando; troca só quem escreve a sugestão. Depende de a P1 ter provado o mecanismo.

**Independent Test**: no modo novo, receber o resumo de um dia com tarefas vencidas e hábitos pendentes, responder "só a 1 e 3" e conferir que as duas tarefas entram no Meu Dia; rodar o resumo duas vezes no mesmo dia e conferir que há um só.

**Acceptance Scenarios**:

1. **Given** o resumo do dia, **When** ele chega, **Then** traz as mesmas seções de hoje e a sugestão de plano usa algo que a Makima lembra de mim, quando existir.
2. **Given** o resumo recebido, **When** respondo escolhendo itens, **Then** a seleção é aplicada como hoje.
3. **Given** que o resumo já foi gerado hoje, **When** o gatilho roda de novo, **Then** não aparece um segundo resumo.
4. **Given** que a geração nova falha, **When** chega a hora do resumo, **Then** recebo o resumo do jeito antigo em vez de ficar sem nada.

---

### User Story 3 - O Conselho do Dia e a conversa sobre ele (Priority: P2)

Na página da Violet, o Conselho do Dia é escrito pela Makima com o que ela sabe de mim, e quando respondo ao conselho a conversa continua com a mesma voz e a mesma memória, sem eu repetir contexto. O app mostra "pensando…" enquanto o texto é preparado (a geração leva minutos, não segundos) e a tela não trava nem dá erro de tempo esgotado.

**Why this priority**: é a análise de maior valor para o dono e a que mais sofre hoje (a geração longa bloqueia a tela), mas também a mais complexa (texto longo, citações, conversa de ida e volta). Vem depois de o mecanismo estar provado em duas análises mais simples.

**Independent Test**: abrir o Conselho do Dia do dia, ver o estado "preparando" e depois o texto com citações verdadeiras; responder ao conselho e ver a resposta chegar no mesmo fio, em linguagem coerente com o conselho; fechar a aba durante a geração e, ao voltar, encontrar o conselho pronto.

**Acceptance Scenarios**:

1. **Given** que peço o Conselho do Dia, **When** a geração demora, **Then** a tela mostra que está preparando e continua utilizável; ao terminar, o conselho aparece sem eu recarregar.
2. **Given** que fecho a aba no meio da geração, **When** volto depois, **Then** o conselho está pronto (a geração não depende da aba aberta).
3. **Given** um conselho com citações do diário, **When** clico numa citação, **Then** ela abre o trecho real do diário.
4. **Given** que respondo ao conselho, **When** a Makima responde, **Then** a resposta mantém o assunto e o tom do conselho e entra no mesmo fio.
5. **Given** que já existe o conselho do dia, **When** peço de novo sem pedir explicitamente "refazer", **Then** vejo o existente, sem gerar outro.

---

### User Story 4 - A leitura emocional que reconhece padrões ao longo do tempo (Priority: P3)

Quando registro uma emoção, a leitura emocional (pensamentos automáticos, possíveis distorções, sugestão de olhar alternativo) é feita pela Makima, que se lembra de padrões anteriores ("é a terceira vez este mês que esse pensamento aparece depois de reuniões longas") e fala com cuidado, sem diagnosticar.

**Why this priority**: é o conteúdo mais íntimo e sensível, então fica por último: só entra depois que o mecanismo, a conferência de citações e os cuidados de privacidade estiverem comprovados nas outras três.

**Independent Test**: registrar uma emoção com situação e pensamento, receber a leitura, e conferir que ela não inventa fatos, não usa texto de "Não ditos" e menciona um padrão anterior quando houver registros parecidos.

**Acceptance Scenarios**:

1. **Given** um registro emocional novo, **When** a leitura é feita, **Then** o resultado traz as mesmas partes de hoje (distorções, reavaliação sugerida) e usa só o que eu escrevi nesse registro e nos anteriores.
2. **Given** registros parecidos no passado, **When** a leitura é feita, **Then** o padrão é apontado com a data dos registros em que se baseia.
3. **Given** que a leitura falha ou demora demais, **When** salvo o registro, **Then** o registro é salvo normalmente e a leitura chega depois ou pelo jeito antigo — salvar nunca fica preso à análise.

---

### User Story 5 - A memória da Makima sobre mim, que eu posso ver e corrigir (Priority: P2)

Existe uma tela onde vejo o que a Makima guardou de longo prazo sobre mim e sobre as análises (compromissos assumidos, padrões percebidos, preferências de tom). Posso corrigir uma lembrança errada, apagar uma que não quero e ver de onde ela veio. A Makima também grava e consulta essa memória quando conversa comigo no chat.

**Why this priority**: sem esta tela a memória seria uma caixa-preta sobre um assunto íntimo; ver e apagar é condição para confiar nas análises. Fica em P2 porque a P1 já precisa de uma forma mínima de guardar compromissos entre semanas.

**Independent Test**: depois de duas revisões semanais, abrir a tela, achar o compromisso da primeira, editá-lo, apagar outra lembrança, e conferir que a revisão seguinte reflete a correção e não menciona a apagada.

**Acceptance Scenarios**:

1. **Given** lembranças guardadas, **When** abro a tela, **Then** vejo cada uma com data, origem (qual análise ou conversa) e o texto, e consigo filtrar por assunto.
2. **Given** uma lembrança errada, **When** a corrijo ou apago, **Then** as análises seguintes passam a usar a versão corrigida ou deixam de usá-la.
3. **Given** que peço no chat "lembra que eu não como porco" ou "o que você sabe sobre meu sono?", **When** a Makima responde, **Then** ela grava ou consulta essa mesma memória.
4. **Given** lembranças demais sobre o mesmo assunto, **When** o sistema monta o contexto de uma análise, **Then** entra só o que é relevante e recente, sem despejar tudo.

---

### User Story 6 - Trocar de volta sem perder nada (Priority: P1)

Para cada análise eu escolho se ela roda no jeito antigo, no jeito novo, ou nos dois ao mesmo tempo para comparar ("sombra"): no modo sombra eu recebo/vejo só o antigo, e o novo é guardado à parte para eu comparar e decidir. Se o jeito novo piorar alguma análise, volto ao antigo sem mexer em código e sem perder nada do que foi gerado.

**Why this priority**: é o que torna a troca segura num assunto sensível. Sem isso nenhuma das outras histórias pode ser ligada com tranquilidade. Entra no P1 junto com a revisão semanal.

**Independent Test**: com a revisão semanal em modo sombra, gerar uma semana e ver as duas versões lado a lado, com apenas a antiga entregue; trocar para o modo novo e depois voltar ao antigo e conferir que os históricos continuam intactos.

**Acceptance Scenarios**:

1. **Given** uma análise em modo sombra, **When** ela roda, **Then** só a versão antiga é entregue e a nova fica guardada, marcada como "não entregue", para eu comparar.
2. **Given** uma análise no modo novo que falhou, **When** o prazo estoura, **Then** o sistema entrega pelo jeito antigo, registrando que usou o plano B.
3. **Given** que troco o modo de uma análise, **When** ela roda de novo, **Then** vale o modo novo sem reinício manual e sem mexer nas outras análises.
4. **Given** qualquer modo, **When** olho o histórico, **Then** vejo qual caminho produziu cada resultado.

---

### Edge Cases

- **A Makima fora do ar ou lenta** quando a análise deveria rodar: usa o plano B (modo antigo) ou tenta de novo dentro de uma janela, sem duplicar o resultado nem ficar em silêncio.
- **Resultado vazio, cortado ou fora do formato** vindo da Makima: é recusado na conferência, nada é guardado pela metade, e o sistema tenta de novo ou cai no plano B.
- **Citação a um trecho que não existe** (ou foi apagado entre a geração e a leitura): a frase é entregue sem a citação, nunca com uma inventada.
- **Gatilho repetido** (reinício do servidor, clique duplo, dois dispositivos): uma análise por período; a segunda chamada devolve a existente.
- **Conteúdo dos "Não ditos"** (o que escrevi e não disse a alguém): continua fora do que a Makima recebe além do que já recebe hoje — só a existência, nunca o texto.
- **Memória com lembrança conflitante** (duas versões do mesmo compromisso): a mais recente vale, a antiga fica visível como substituída.
- **Muitas análises ao mesmo tempo** (domingo à noite junta a revisão semanal e outros avisos): entram numa fila e não derrubam o chat nem as respostas do dia a dia.
- **Dados da semana muito pequenos** (semana sem diário): a análise diz que há pouco material em vez de preencher com generalidades.
- **Mudança de modo no meio de uma geração**: a geração em andamento termina no modo em que começou.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: O sistema MUST separar cada análise em três etapas independentes: **preparar** (reunir os dados que a análise precisa), **pensar** (produzir o texto) e **guardar** (conferir e gravar). A etapa de pensar pode ser feita pelo jeito antigo ou pela Makima sem mudar as outras duas.
- **FR-002**: A Makima MUST fazer a etapa de pensar usando a mesma personalidade e a mesma memória de longo prazo do chat, sem criar outro perfil, outro canal ou separar conversas por domínio.
- **FR-003**: A etapa de guardar MUST aplicar as mesmas regras de hoje: citações só a fontes reais, uma análise por período (dia ou semana), formato esperado pelas telas, e nenhum resultado parcial gravado.
- **FR-004**: O sistema MUST permitir escolher, **por análise**, entre três modos — antigo, novo e sombra — e trocar de modo sem reinício manual e sem perder histórico.
- **FR-005**: No modo sombra, o sistema MUST entregar só o resultado do jeito antigo, guardar o do jeito novo marcado como não entregue e permitir comparar os dois.
- **FR-006**: No modo novo, quando a Makima falhar ou estourar o prazo, o sistema MUST entregar pelo jeito antigo e registrar que usou o plano B.
- **FR-007**: As análises agendadas (revisão semanal, resumo matinal) e as pedidas pelo app (Conselho do Dia, conversa do conselho, leitura emocional) MUST disparar a Makima de um jeito que **preserve a memória**; o agendador interno do Hermes não serve para isso porque roda sem memória.
- **FR-008**: As análises pedidas pelo app MUST ser assíncronas: a tela mostra "preparando", continua utilizável, não depende da aba aberta e atualiza sozinha quando o resultado fica pronto.
- **FR-009**: O sistema MUST manter uma **memória do sistema** própria, visível e editável: lembranças com texto, assunto, origem (qual análise ou conversa), data e situação (ativa, corrigida, apagada, substituída).
- **FR-010**: A Makima MUST poder gravar e consultar essa memória, tanto dentro das análises quanto no chat comum ("lembra que…", "o que você sabe sobre…").
- **FR-011**: Uma tela MUST listar as lembranças, permitir filtrar por assunto, corrigir, apagar e ver a origem. Apagar uma lembrança MUST impedir que análises futuras a usem.
- **FR-012**: Ao montar o contexto de uma análise, o sistema MUST incluir só lembranças relevantes e recentes, com limite de tamanho, e priorizar compromissos ainda abertos.
- **FR-013**: O texto dos "Não ditos" MUST permanecer fora do que a Makima recebe; só a existência deles já exposta hoje continua valendo. Nenhuma nova categoria de conteúdo íntimo passa a ser enviada sem estar listada nesta spec.
- **FR-014**: Cada resultado guardado MUST registrar qual caminho o produziu (antigo, novo, plano B), quando e com quanto tempo, para eu auditar a troca.
- **FR-015**: O sistema MUST migrar as análises em ordem — revisão semanal, resumo matinal da Kaguya, Conselho do Dia com a conversa, leitura emocional — e cada uma só passa para o modo novo depois de ficar em sombra pelo menos uma rodada completa.
- **FR-016**: Uma falha em uma análise MUST NOT impedir salvar o que originou a análise (registro emocional, entrada do diário, tarefa) nem afetar as outras análises.
- **FR-017**: O sistema MUST limitar quantas análises rodam ao mesmo tempo e enfileirar o excesso, de forma que as respostas do chat do dia a dia não fiquem mais lentas.
- **FR-018**: O aviso final de cada análise MUST sair pelos mesmos canais e com as mesmas preferências da Central de Avisos de hoje, sem criar um caminho de entrega novo.

### Key Entities

- **Análise**: um tipo de leitura que a Makima produz (revisão semanal, resumo matinal, Conselho do Dia, conversa do conselho, leitura emocional). Tem um modo (antigo, novo, sombra), um período (dia/semana/registro) e um resultado por período.
- **Resultado de análise**: o texto entregue (ou guardado em sombra) com citações, o caminho que o produziu (antigo, novo, plano B), quando e em quanto tempo, e se foi entregue.
- **Lembrança**: um fato duradouro sobre mim ou sobre minhas análises (compromisso, padrão, preferência de tom). Tem texto, assunto, origem, data, situação e, quando substitui outra, a ligação com ela.
- **Pedido de análise**: uma solicitação em andamento (preparando, pronta, falhou), com o período ao qual pertence — é o que a tela mostra como "preparando".
- **Contexto da análise**: o pacote de dados reunido na etapa de preparar (diário do período, conselhos anteriores, tarefas e hábitos, valores, lembranças relevantes). Não inclui o texto dos "Não ditos".

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Em 90% das revisões semanais no modo novo, o texto retoma pelo menos um compromisso ou padrão de semanas anteriores, contra nenhum no jeito antigo.
- **SC-002**: 100% das citações entregues apontam para um trecho que existe (nenhuma citação inventada), medido nas rodadas em sombra.
- **SC-003**: Nenhuma análise é entregue em duplicidade para o mesmo dia ou semana, mesmo com o gatilho repetido (zero duplicatas em 4 semanas de uso).
- **SC-004**: Quando o jeito novo falha, 100% das análises ainda chegam no mesmo dia pelo plano B.
- **SC-005**: Pedir o Conselho do Dia ou a leitura emocional no app nunca deixa a tela travada: a tela responde em menos de 2 segundos e mostra o estado "preparando" até o resultado chegar.
- **SC-006**: Trocar uma análise de modo leva menos de 1 minuto, sem alterar código nem reiniciar serviços, e o histórico anterior continua inteiro.
- **SC-007**: Em 4 semanas de sombra, eu aprovo (por comparação lado a lado) a versão nova da revisão semanal em pelo menos 3 de 4 semanas antes de trocar o modo.
- **SC-008**: As respostas do chat do dia a dia não ficam mais lentas durante uma análise em andamento (nenhuma resposta comum passa de 10 segundos a mais do que sem análise rodando).
- **SC-009**: Qualquer lembrança que eu apagar na tela deixa de aparecer em qualquer análise seguinte, verificado na rodada seguinte.
- **SC-010**: Nenhum trecho dos "Não ditos" aparece nas entradas enviadas à Makima, verificado por teste automático em todas as análises.

## Assumptions

- A Makima (Hermes) já está de pé com memória própria, skills e as ferramentas de cada domínio; esta spec **usa** isso e não muda o catálogo de ferramentas (spec 081).
- Uma Makima só: nada de perfis separados por análise, nem chat dedicado, nem persona nova para a Violet ou a Kaguya. A personalidade de cada análise vem da skill do domínio, como no chat.
- A geração pela Makima pode levar minutos; tudo que o usuário pede pelo app é assíncrono. O agendador interno do Hermes não é usado porque roda sem memória (verificado no código da versão instalada).
- O jeito antigo continua existindo como plano B enquanto o novo estiver em sombra ou recém-ligado; só será removido numa spec futura, depois de meses de uso estável.
- A memória do sistema convive com a memória própria do Hermes (fatos soltos do chat) e com a memória unificada da Kurisu (spec 028): a nova guarda o que as **análises** precisam e é a que o usuário vê e edita; as outras duas seguem como estão.
- O volume de dados é de uma pessoa: dezenas de lembranças por mês, uma revisão por semana, um conselho por dia — não há requisito de escala além disso.
- Preferências de canais de aviso, horários dos agendamentos e formato das telas atuais continuam valendo; esta spec muda quem escreve o texto e acrescenta a tela de memória.
- Segurança e privacidade: o conteúdo íntimo do diário já vai ao modelo hoje; esta spec não amplia o que sai, só **quem** o lê (a Makima em vez de uma chamada fixa), e mantém os "Não ditos" de fora.
- Ficam fora desta spec: mudar o catálogo de ferramentas (081), interface nova do chat, perfis/delegação do Hermes, e aposentar o jeito antigo.
