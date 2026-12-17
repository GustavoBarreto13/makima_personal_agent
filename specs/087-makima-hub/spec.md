# Feature Specification: Makima — Hub pessoal e chat com especialistas

**Feature Branch**: `codex/087-makima-hub`  
**Created**: 2026-12-17  
**Status**: Draft  
**Input**: Redesenhar a entrada da Makima no desktop, na web móvel e no app Android. Quem abre o painel precisa entender o dia, falar com Hermes e chegar aos agentes rapidamente. A arte das personagens participa da navegação e muda diariamente.

## User Scenarios & Testing *(mandatory)*

### User Story 1 — Entender o dia e agir com uma mão (Priority: P1)

Quero abrir Hoje e saber o que pede atenção, mesmo quando tenho poucos segundos.

**Why this priority** — É a primeira tela e concentra decisões de vários domínios.

**Independent Test** — Abrir Hoje a 360 × 640 com quatro favoritos, agenda cheia, pendências e um hábito quantitativo.

**Acceptance Scenarios**

1. Com foco ativo, vejo a contagem e abro a sessão. Sem foco, vejo o compromisso dos próximos 60 minutos ou a pendência mais urgente. A Makima divide o destaque com a informação e os favoritos cabem na primeira tela.
2. Ao concluir uma tarefa com subtarefas, recebo a confirmação da Kaguya. Ao adiar uma recorrente, vejo a ocorrência correta na nova data. Ao marcar um hábito quantitativo, informo o valor e vejo o progresso atualizado.
3. Ao tocar num pagamento, abro o item na Nami. A navegação por si só não registra despesa. Ao escolher conversar sobre o item, reviso o contexto antes do envio.
4. Com valores ocultos e modo discreto ativo, vejo horários e contagens, inclusive na saudação. Nomes, títulos e valores ficam ocultos. O diário e os e-mails aparecem sem trechos privados em qualquer modo.

### User Story 2 — Abrir um agente (Priority: P1)

Quero reconhecer cada agente pela arte e chegar ao destino mesmo com o resumo indisponível.

**Why this priority** — O Hub é a entrada para todos os domínios.

**Independent Test** — Simular falha do resumo, reorganizar os favoritos e visitar todos os agentes.

**Acceptance Scenarios**

1. No celular, abro um favorito em um toque e qualquer agente ativo em até dois toques a partir do Hoje. No desktop, todos estão na lateral.
2. Ao pesquisar “agenda”, encontro Kaguya. Toque simples abre o domínio. Pressão prolongada, botão visível e teclado dão acesso às mesmas ações rápidas.
3. Ao reordenar favoritos, a nova ordem aparece no Hoje e no seletor das páginas internas e permanece após reabrir o app.

### User Story 3 — Conversar com Hermes e especialistas (Priority: P1)

Quero acompanhar uma operação e identificar quem confirmou cada resultado.

**Why this priority** — Uma indicação prematura de sucesso pode fazer o usuário considerar uma conta paga.

**Independent Test** — Simular pagamento conjunto bem-sucedido, reversão, término sem resultado e perda de conexão.

**Acceptance Scenarios**

1. Quando a tarefa e a despesa são confirmadas juntas, vejo um único cartão com os dois retratos, os resultados da Kaguya e da Nami e acessos aos itens disponíveis. Ao reabrir a conversa, encontro o mesmo cartão.
2. Durante a execução, vejo a atividade. Em caso de reversão, vejo a falha. Se apenas o fim da ferramenta for conhecido, recebo a resposta textual sem comprovante.
3. Se a conexão cair após enviar, consigo identificar a incerteza e consultar o histórico antes de decidir reenviar. A operação não se repete automaticamente.
4. Ao trocar de aba durante uma resposta, posso retornar e acompanhar o texto recebido. Ao ler mensagens antigas, mantenho minha posição até pedir para ir ao fim.

### User Story 4 — Continuar assuntos em sessões próprias (Priority: P1)

Quero alternar entre o chat principal, sessões por assunto e conversas sobre avisos.

**Why this priority** — O contexto e o rascunho precisam acompanhar a conversa escolhida.

**Independent Test** — Criar duas sessões, abrir um aviso, alternar entre elas e atravessar a meia-noite de São Paulo.

**Acceptance Scenarios**

1. Uma sessão nova começa vazia. “Continuar em nova sessão” leva a mensagem selecionada como contexto inicial. Cada conversa conserva seu histórico e rascunho ao alternar.
2. Consigo renomear, arquivar e restaurar uma sessão. Excluir exige confirmação e afeta somente a sessão escolhida. Links antigos de avisos abrem a conversa correspondente.
3. Na manhã seguinte consigo retomar o assunto recente no principal e “hoje” representa a nova data. A conversa criada por outro usuário e suas mensagens são inacessíveis.

### User Story 5 — Variar as artes das personagens (Priority: P1)

Quero adicionar ilustrações por personagem e encontrar a mesma arte do dia em todo o produto.

**Why this priority** — A identidade das personagens conecta os três destinos e as páginas internas.

**Independent Test** — Publicar um catálogo com três Makimas, duas Kaguyas e uma Violet e comparar desktop e Android por seis datas simuladas.

**Acceptance Scenarios**

1. A cada ciclo todas as variantes aparecem uma vez. Com duas ou mais, dias consecutivos têm artes diferentes, inclusive entre ciclos.
2. Ao voltar do segundo plano após meia-noite, vejo a arte do novo dia. Recarregar durante o dia conserva a seleção.
3. A Kaguya aparece com fundo transparente, laço e fios de cabelo preservados em ambos os temas. Em caso de imagem indisponível aparece o retrato original ou a silhueta padrão.

### Edge Cases

- Dia livre exibe o próximo item conhecido ou uma indicação tranquila. Falha parcial identifica a fonte e mantém os demais dados acessíveis.
- Um evento presente em várias fontes aparece uma vez. A virada de mês ou ano respeita o intervalo local de sete dias.
- Com teclado aberto, o compositor permanece visível. Mensagens longas e títulos extensos cabem na largura disponível.
- Com Hermes indisponível, informar a situação e manter acesso ao histórico carregado e aos outros destinos. Resultados antigos sem evidência de sucesso permanecem sem selo.
- Se uma arte ou agente sair do catálogo, ignorar referências obsoletas e manter acessíveis os demais.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001** — Abrir em Hoje. Oferecer Hoje, Chat e Agentes na barra inferior móvel e na lateral do desktop. Preservar links existentes, voltar/avançar, busca global, atalhos, Central de Avisos e captura universal em Registrar.
- **FR-002** — Ordenar o Hoje em Agora, Precisa de atenção, Hoje, Próximos dias, Continue de onde parou e números personalizáveis. Usar hoje e os seis dias seguintes em America/Sao_Paulo. Priorizar vencidos, depois vencimentos próximos e horário. Após foco, compromisso iminente e urgência, destacar o próximo evento conhecido. Omitir seções vazias.
- **FR-003** — Integrar agenda, hábitos, foco e tarefas da Kaguya, contas da Nami, aniversários da Komi, viagens e preparativos da Yato, cinema da Akane, episódios da Mai e Marin, registro diário da Violet e digest da Lucy via Avisos. Usar fontes disponíveis e preferências do usuário.
- **FR-004** — Mostrar até quatro atividades recentes em andamento entre leitura da Frieren, estudos e notas da Kurisu, séries, animes e jogos da Futaba quando disponíveis. Permitir dispensar sugestões até o dia seguinte. Abrir o detalhe ou, na ausência de destino específico, a página do agente.
- **FR-005** — Permitir concluir, reagendar e marcar hábitos conforme as regras do domínio. Atualizar o resumo após sucesso e distinguir falha de sincronização pendente. Direcionar ações sensíveis ao agente. Permitir preparar uma conversa contextual com envio explícito.
- **FR-006** — Aplicar a privacidade da Nami a todos os elementos do Hoje, inclusive números e saudação. Disponibilizar modo discreto em um toque e guardar a escolha no aparelho.
- **FR-007** — Oferecer até quatro favoritos ordenáveis por aparelho. Mostrar a galeria independente das estatísticas, com duas colunas no celular, grade adaptativa no desktop, retratos grandes, nome, domínio, busca, ações rápidas e Central de Avisos como utilitário. Incluir automaticamente agentes ativos.
- **FR-008** — Apresentar chat em grupo com Hermes como interlocutor principal. Identificar especialistas por nome, domínio e retrato para resultados verificáveis. Agrupar resultados da mesma operação, mostrar cada confirmação uma vez e reservar o comentário de Hermes para informação adicional. Retratos abrem os agentes e resultados levam a destinos validados.
- **FR-009** — Suportar texto progressivo, ditado, interrupção, reenvio explícito, cópia, resposta por gesto e alternativa acessível, balões agrupados, horários, separadores de dia e compositor expansível. Preservar respostas em andamento dentro do Hub. Animar envio, digitação, processamento, cartões e compositor, respeitando redução de movimento e feedback tátil do Android.
- **FR-010** — Manter o principal sempre acessível, histórico anterior paginado e sessões de aviso. Oferecer gestão das sessões pessoais pela lateral no desktop e pelo cabeçalho móvel. Restringir leitura, continuação e alterações ao proprietário.
- **FR-011** — Descobrir PNG, WebP e AVIF nas pastas por personagem em `webapp/frontend/src/design/portraits/<agentId>/` após publicação da web e do APK. Permitir inclusão apenas copiando arquivos. Preservar o JPG da Kaguya e usar seu recorte transparente.
- **FR-012** — Sortear por personagem, catálogo e data de São Paulo, respeitando os ciclos da história 5. Atualizar à meia-noite e ao retomar o app. Usar enquadramentos ajustáveis para avatar, retrato e destaque. Carregar sob demanda as artes exibidas no Hub e páginas internas. Preservar capas de conteúdo e ícones de instalação.
- **FR-013** — Usar a identidade visual compartilhada com composição própria do Hub, temas claro e escuro, navegação por teclado, foco visível, áreas seguras e controles acessíveis em telas pequenas.

### Key Entities

- **Item do Hoje** — Origem, identidade, horário ou prazo, prioridade, destino, sensibilidade e ações elegíveis.
- **Preferências do Hub** — Favoritos ordenados, números, privacidade e dispensas com data local.
- **Conversa e mensagem** — Proprietário, tipo, título, estado de arquivo, histórico ordenado, contexto inicial e rascunho.
- **Resultado de operação** — Chamada de origem, especialistas, estado verificável, resultados associados e destinos.
- **Arte de personagem** — Agente, variante, enquadramentos opcionais e retrato de reserva.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001** — A 360 × 640, identificar a prioridade e quatro favoritos sem rolar. Abrir 100% dos favoritos em um toque e dos agentes ativos em até dois, inclusive com resumo indisponível.
- **SC-002** — Em uma semana de teste com eventos duplicados e uma fonte indisponível, apresentar cada evento elegível das demais fontes uma vez e zero itens fora do intervalo na agenda semanal.
- **SC-003** — Nos cenários de pagamento, produzir exatamente um cartão conjunto por operação confirmada e zero comprovantes falsos ou reenvios automáticos.
- **SC-004** — Alternar entre principal, duas sessões e aviso, recuperar os quatro históricos e rascunhos corretos e observar zero mensagens cruzadas.
- **SC-005** — Em seis datas consecutivas, obter seleção idêntica nos dois dispositivos com o mesmo catálogo, com cobertura completa de cada ciclo e zero repetições consecutivas quando houver alternativas.
- **SC-006** — Em celular pequeno, Android com teclado aberto, tablet e desktop, concluir os fluxos das cinco histórias em ambos os temas sem controles encobertos. Em modo discreto, zero títulos, nomes ou valores privados visíveis no Hoje.

## Assumptions

- O destaque considera iminente um compromisso nos próximos 60 minutos. Os quatro favoritos iniciais são Kaguya, Nami, Violet e Kurisu.
- Adota-se continuidade recente entre dias no principal e sessão nova vazia por padrão, com opção de partir da mensagem selecionada. Essas duas preferências ficaram sem confirmação explícita.
- O chat real depende do Hermes configurado e os comprovantes dependem da disponibilidade de resultados verificáveis. Jogos entram quando a Futaba estiver ativa.
- Upload pelo painel, escolha manual de arte, anexos, busca no histórico e mensagens fixadas ficam fora desta versão.
