# Feature Specification: Futaba — Agente Tracker de Games

**Feature Branch**: `083-futaba-games`  
**Created**: 2026-12-11  
**Status**: Draft  
**Input**: Tracker pessoal de games comandado por **Futaba Sakura** (*Oracle / Navi* de *Persona 5*), com direção de arte inspirada em *Persona 5* dentro do Design System Makima, catálogo unificado enriquecido com capas, metadados e estimativas de duração (HowLongToBeat), sincronização automática com **Steam** e **Xbox Network** (console + PC Game Pass: horas, conquistas e Gamerscore), modelo de status enxuto com selo `100% / 1000G` independente, suporte a múltiplas Runs / New Game+, Cofre de links (builds/guias/wikis), cálculo de Custo por Hora (`R$/h` e selo Game Pass), destravador/roleta de Backlog, estatísticas/Rewind anual e integração completa com Kurisu (Caderno), Komi (Co-op e recomendações), Kaguya (Calendar Hub, espelho Google Calendar e lembretes), Hermes (chat multicanal) e Hub Makima.

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 — Catalogar jogos, registrar sessões/runs e navegar na estética Persona 5 (Priority: P1 — MVP)

Quero gerenciar minha jogoteca pessoal comandada pela Futaba: buscar e adicionar jogos com capa, arte de fundo, estúdios, gêneros e plataformas; organizar por status enxutos (`jogando`, `backlog`, `zerado`, `continuo`, `pausado`, `abandonado`, `wishlist`, mais `biblioteca` para jogos ainda nunca abertos) com selo independente `100% / 1000G`; avaliar de 0.5 a 5.0 estrelas (meia estrela), marcar favorito (`liked`) e manter minha vitrine de 4 favoritos; registrar sessões rapidamente por linha de texto ou formulário completo com Desfazer; acompanhar múltiplas Runs (New Game+); guardar links de builds, guias e wikis no Cofre do jogo; ver o custo por hora (`R$/h`) ou selo Game Pass; tudo tanto na página `/games` (desktop e celular, claro e escuro, com o retrato da Futaba e estética inspirada em *Persona 5*) quanto conversando com a Futaba nos canais de chat.

**Why this priority**: É a fundação do domínio e já entrega valor completo de uso diário no webapp e no chat, servindo de base para os syncs automáticos e integrações.

**Independent Test**: Abrir `/games`, buscar um título, adicionar ao catálogo, registrar uma sessão pela linha rápida (`Elden Ring 2h30 ontem @steam ★5 zerado R$ 199,90`), abrir o detalhe do jogo para conferir horas, custo por hora e Cofre, iniciar uma Run 2 (NG+), abrir pelo chat e validar a persistência em claro/escuro e celular `< 640px`.

**Acceptance Scenarios**:

1. **Given** o catálogo sem o jogo desejado, **When** busco pelo título e adiciono ao catálogo, **Then** o jogo é salvo com capa vertical, backdrop, desenvolvedoras, gêneros, plataformas e duração estimada (quando disponível), evitando duplicação caso já exista no catálogo.
2. **Given** a linha de captura rápida em `/games`, **When** digito `Doom The Dark Ages 2h30 ontem @gamepass #fps` e confirmo, **Then** uma sessão de 150 minutos é registrada na data local de ontem (fuso `America/Sao_Paulo`), marcada como Game Pass com a etiqueta `fps`, atualizando o total de horas e oferecendo opção de Desfazer.
3. **Given** a linha rápida com conclusão e valor pago (`Elden Ring ★5 zerado 100% R$ 199,90 @steam`), **When** salvo, **Then** o jogo passa para `zerado`, ativa o selo `100% / 1000G` com data local, grava nota `5.0`, valor pago `R$ 199,90` e exibe o custo por hora calculado (`R$/h`).
4. **Given** um jogo já marcado como `zerado`, **When** aciono "Iniciar nova Run (NG+)" e registro novas sessões, **Then** o jogo permanece como `zerado` preservando a `date_finished` original, incrementa o ciclo ativo (`current_cycle`), mantém o histórico separado por Run e permite cancelar ou concluir a Run atual.
5. **Given** a página de detalhe de um jogo, **When** adiciono um link no Cofre (`build`, `guia`, `wiki`, `video` ou `mod`), **Then** o item aparece categorizado no Cofre do jogo e pode ser aberto ou removido sem perder os dados da ficha.
6. **Given** um jogo no status `continuo` (ex.: competitivo ou live-service), **When** registro sessões frequentes nele, **Then** ele aparece destacado para log rápido sem ser contabilizado como "pendente de zerar" nem inflar a taxa de abandono.
7. **Given** a escolha de direção de arte inspirada em *Persona 5* (`phantom`) e o retrato `/futaba.png`, **When** navego por `/games` em tema claro, tema escuro e celular `< 640px`, **Then** a identidade visual reflete os contrastes, tipografia de impacto e cantos angulares sem comprometer legibilidade nem estrutura padrão do painel.
8. **Given** uma conversa no chat multicanal pedindo "adiciona Clair Obscur no backlog" ou "joguei 2h de Balatro hoje no Xbox", **When** a Futaba executa a ação, **Then** responde em português com sua personalidade *navigator* e os dados aparecem imediatamente no mesmo catálogo de `/games`.

---

### User Story 2 — Destravar o Backlog com tempo estimado (HLTB) e acompanhar Lançamentos (Priority: P1)

Quero consultar quanto tempo cada jogo do meu Backlog leva para zerar (História Principal, Principal + Extras e 100%), filtrar o que cabe no meu tempo livre do momento (`< 10h`, `10–25h`, `25h+`, plataforma ou Game Pass/Steam), usar um sorteador *"Escolher por mim / Sortear missão"* quando estiver indeciso, e acompanhar em uma tela de Lançamentos a contagem regressiva dos jogos da minha `wishlist`.

**Why this priority**: Transforma a lista passiva de "quero jogar" em ferramenta prática de decisão diária, aproveitando diretamente os metadados de duração e datas de lançamento já capturados na P1.

**Independent Test**: Ter ao menos 4 jogos no Backlog com durações diferentes (curto `< 10h`, médio e longo) e 2 jogos em `wishlist` com data futura; aplicar filtro `< 10h`, acionar "Sortear missão" 3 vezes confirmando respeito ao filtro ativo, e abrir Lançamentos verificando ordenação cronológica e contagem regressiva em dias locais (`America/Sao_Paulo`).

**Acceptance Scenarios**:

1. **Given** jogos no catálogo com estimativa de duração preenchida, **When** abro o detalhe de um jogo ou os cards em andamento, **Then** vejo minhas horas jogadas comparadas às faixas *Principal*, *Principal + Extras* e *100%*.
2. **Given** a tela de Backlog ou o painel "O que jogar hoje?" no Início, **When** aplico filtro de duração (`< 10h`, `10–25h`, `25h+`), plataforma ou serviço (`Game Pass` / `Steam`), **Then** apenas os jogos compatíveis são listados e permanecem elegíveis para o sorteio.
3. **Given** um subconjunto filtrado do Backlog, **When** clico em "Sortear missão", **Then** um jogo elegível é destacado com suas horas estimadas e botões rápidos para iniciar (`Jogando`) ou sortear outro.
4. **Given** jogos em `wishlist` com data de lançamento futura ou janela definida, **When** abro a tela Lançamentos, **Then** vejo os títulos ordenados do mais próximo ao mais distante com dias restantes calculados no fuso `America/Sao_Paulo`.

---

### User Story 3 — Sincronizar automaticamente Steam e Xbox / PC Game Pass sem duplicar jogos (Priority: P2)

Quero conectar minhas contas **Steam** e **Xbox Network** (cobrindo console Xbox e PC Game Pass) para que o sistema atualize periodicamente e sob demanda meu histórico recente de jogos, tempo jogado por plataforma, conquistas e Gamerscore — fundindo títulos jogados nas duas plataformas em um único registro, sem poluir meu Backlog curado com jogos nunca abertos da Steam e sem ressuscitar jogos que excluí.

**Why this priority**: Elimina o atrito de registrar manualmente horas e conquistas da Steam e do Xbox, mantendo o diário sempre vivo após o MVP funcional estar pronto.

**Independent Test**: Executar o sync da Steam e o sync da Xbox Network contra contas reais ou fixtures equivalentes duas vezes seguidas: verificar que a 1ª execução cria/atualiza jogos, tempos e conquistas/Gamerscore; jogos Steam com `0 min` ficam apenas em `biblioteca`; um título presente em ambas as plataformas vira 1 único registro com soma de horas; e a 2ª execução é 100% idempotente sem duplicar jogos ou logs.

**Acceptance Scenarios**:

1. **Given** uma conta Steam configurada com jogos de `0 min` e jogos jogados, **When** o sync da Steam roda, **Then** jogos nunca abertos (`0 min`) entram apenas em `biblioteca` (nunca em `backlog`), enquanto jogos com aumento de tempo criam/atualizam o delta em minutos no dia local e atualizam `achievements_unlocked / achievements_total`.
2. **Given** uma conta Xbox autorizada via OAuth2 com histórico misto de jogos (console e PC Game Pass) e aplicativos de mídia (Netflix, YouTube), **When** o sync do Xbox roda, **Then** aplicativos não-jogos são ignorados, apenas títulos do tipo jogo são importados/atualizados com `xbox_minutes`, conquistas e Gamerscore (`atual / máximo`), mantendo tokens renovados automaticamente sem armazená-los em `.env`.
3. **Given** um mesmo jogo já cadastrado pela Steam (ou manualmente) que também foi jogado no Xbox/Game Pass, **When** o sync da outra plataforma o encontra, **Then** os metadados são fundidos em um único registro de jogo preservando os contadores independentes (`steam_minutes`, `xbox_minutes`, `manual_minutes`) e somando o total exibido sem sobrescrever horas manuais.
4. **Given** um jogo cujo total de conquistas atingiu 100% no sync (`achievements_unlocked == achievements_total > 0`), **When** o sync processa a atualização, **Then** o selo `100% / 1000G` é ativado automaticamente com a data local sem alterar indevidamente um status `continuo`.
5. **Given** um jogo marcado como excluído pelo usuário (soft delete), **When** novos ciclos de sync da Steam ou Xbox rodam, **Then** o jogo excluído não é recriado nem reativado.
6. **Given** o botão "Sincronizar agora" nas Preferências de `/games` ou pedido pelo chat, **When** acionado manualmente, **Then** executa o ciclo sob demanda, informa quantos jogos foram criados/atualizados e trata falhas de rede isolando uma plataforma da outra.

---

### User Story 4 — Refletir sobre o ano em Estatísticas & Rewind unificados (Priority: P2)

Quero visualizar uma tela unificada de Estatísticas e Rewind por ano ou mês comparando com o mesmo trecho do ano anterior: total de horas jogadas, jogos distintos, zerados, `100% / 1000G`, abandonados, nota média e `R$/hora` médio; mapa de calor de 12 meses; distribuição de notas; rankings por plataforma, gênero, estúdio, franquia e parceiros de co-op; e recordes do período (maior maratona em um dia, sequência de dias corridos jogando, mais jogado, *Relíquia do Backlog* e *Melhor Custo-Benefício*).

**Why this priority**: Fecha o ciclo "registrar rápido, refletir com prazer" no padrão único de estatísticas do Design System.

**Independent Test**: Com sessões, jogos zerados, `100%`, abandonos, valores pagos e parceiros de co-op distribuídos ao longo do ano, abrir Estatísticas para o ano atual e para um mês específico, validando deltas contra o ano anterior, contagens distintas sem inflar por múltiplos logs e precisão dos recordes.

**Acceptance Scenarios**:

1. **Given** sessões e jogos registrados em dois anos consecutivos, **When** seleciono um ano ou mês em Estatísticas, **Then** todos os KPIs exibem os valores exatos do período selecionado e o delta percentual/absoluto comparado ao mesmo trecho do ano anterior.
2. **Given** um mesmo jogo com 20 sessões no ano, **When** os rankings de gêneros, estúdios, franquias e plataformas são calculados, **Then** contam jogos distintos por categoria (múltiplas sessões ou Runs não inflam contagem de gêneros/estúdios).
3. **Given** jogos com `price_paid > 0` e ao menos 1 hora jogada, **When** consulto Estatísticas, **Then** é exibido o `R$/h` médio do período e o recorde de *Melhor Custo-Benefício* (menor valor por hora), excluindo jogos gratuitos/Game Pass do cálculo médio monetário pago.
4. **Given** um jogo que ficou meses ou anos no Backlog antes de ser marcado como `zerado` no período, **When** o Rewind calcula recordes, **Then** o destaque *Relíquia do Backlog* identifica corretamente o maior intervalo entre `backlog_added_at` e `date_finished`.

---

### User Story 5 — Conectar jogos ao Caderno, Pessoas, Calendário e Hub da Makima (Priority: P2)

Quero que minhas anotações, resenhas e sessões de jogos conversem com o Caderno da Kurisu (`Jogos/<Título>.md`), que parceiros de co-op e recomendações apareçam na Memória das pessoas na Komi, que minhas sessões, conquistas de zerar/100% e datas de lançamento da `wishlist` apareçam no Calendar Hub da Kaguya (e no espelho Google Calendar), que eu possa pedir lembretes de jogatina/lançamento na Kaguya e que o Hub Central e a busca global `Ctrl+K` da Makima encontrem meus jogos.

**Why this priority**: Conecta a Futaba ao restante do ecossistema Makima sem reinventar caderno, agenda ou contatos.

**Independent Test**: Escrever anotações de build e texto de sessão em um jogo com `+Pessoa` e conferir a nota criada em `Jogos/<Título>.md` na Kurisu, o vínculo na Memória da pessoa na Komi, o evento no Calendar Hub da Kaguya e a busca global pelo Hub da Makima.

**Acceptance Scenarios**:

1. **Given** um jogo com resenha, anotações livres (builds/dicas) ou texto em uma sessão, **When** salvo no detalhe do jogo, no formulário de sessão ou via chat, **Then** a nota correspondente `Jogos/<Título>.md` no Caderno da Kurisu é criada/atualizada preservando frontmatter e as seções `## Resenha`, `## Anotações` e `## Sessões`; e editar essas seções diretamente no Caderno reflete de volta no jogo sem perder texto em edição simultânea.
2. **Given** que o sync automático da Steam ou Xbox cria sessões sem texto escrito pelo usuário, **When** o sync termina, **Then** nenhuma nota vazia é criada automaticamente no Caderno da Kurisu.
3. **Given** uma sessão registrada com co-op (`+Pessoa`) ou um jogo marcado como recomendado por alguém da Komi, **When** abro o perfil dessa pessoa na Komi, **Then** o jogo e as sessões em conjunto aparecem na aba Memória filtráveis pelo agente Futaba.
4. **Given** sessões registradas, jogos zerados/`100%` e títulos da `wishlist` com data futura, **When** abro o Calendário unificado na Kaguya (ou o calendário espelhado `Futaba — Games`), **Then** todos aparecem nos dias locais corretos e um pedido *"me lembra do lançamento de X"* cria tarefa de lembrete na Kaguya.
5. **Given** o Hub Central da Makima e o atalho global `Ctrl+K`, **When** acesso a home ou busco pelo nome de um jogo, **Then** vejo o resumo da Futaba ("Jogando agora" + horas na semana) e consigo saltar direto para `/games#jogo/{id}`.

---

### User Story 6 — Importar histórico anterior por CSV (Priority: P3)

Quero importar meu histórico existente de jogos (exportação do Backloggd, Playnite ou CSV padronizado) de forma segura e idempotente para não perder avaliações, status e datas anteriores.

**Why this priority**: Facilita a carga inicial de histórico antigo, mas não bloqueia o uso diário nem os syncs automáticos da Steam e do Xbox.

**Independent Test**: Rodar o importador com `--dry-run`, depois aplicar em uma lista de teste com jogos novos e já existentes (inclusive por título/ano), rodar uma segunda vez e confirmar `0` duplicatas na 2ª execução.

**Acceptance Scenarios**:

1. **Given** um arquivo CSV exportado (Backloggd / Playnite / formato padrão), **When** executo o script de importação em modo `--dry-run`, **Then** ele reporta quantos jogos seriam criados, fundidos ou ignorados sem gravar nada no banco.
2. **Given** a mesma exportação executada duas vezes em modo real, **When** a segunda execução termina, **Then** a contagem total de jogos e sessões permanece idêntica sem criar registros duplicados.

---

### Edge Cases

- **Biblioteca Steam gigante com jogos nunca iniciados**: Jogos com `playtime_forever == 0` ficam isolados em `status = 'biblioteca'`, jamais entram no `backlog` curado nem contam como abandonados/iniciados nas estatísticas.
- **Jogo jogado primeiro no Xbox/Game Pass e depois na Steam (ou vice-versa)**: A resolução de identidade casa por IDs externos e título normalizado, fundindo num único registro com `steam_minutes` e `xbox_minutes` independentes e `platform_played = 'ambos'`.
- **Jogos legados de Xbox 360 sem `MinutesPlayed`**: Quando a Xbox Live não expõe estatística de minutos, o sync atualiza conquistas, Gamerscore e `last_played_date` normalmente sem zerar `manual_minutes`.
- **Apps não-jogos no histórico do Xbox**: Aplicativos de mídia (YouTube, Netflix, Spotify, Edge etc.) retornados pelo histórico da conta são ignorados na filtragem de tipo antes da inserção.
- **Fuso horário Brasil (`America/Sao_Paulo`, UTC-3)**: Logs registrados ou sincronizados após 21h00 no horário de Brasília sempre pertencem ao dia local correto — jamais avançam para o dia seguinte em UTC.
- **Soft-delete respeitado pelos syncs**: Se o usuário excluiu um jogo localmente (`deleted = TRUE`), futuros ciclos de sync da Steam ou Xbox não o recriam nem revertem `deleted`.
- **APIs externas indisponíveis (IGDB / HLTB / Steam / Xbox)**: Se IGDB ou HLTB falharem durante criação manual ou sync, o jogo é salvo com capa tipográfica de fallback sem erro fatal e pode ser enriquecido depois por "Buscar Dados"; falha em uma loja no sync não derruba a outra.
- **Edição concorrente jogo ↔ Caderno da Kurisu**: Se o texto for alterado simultaneamente na tela do jogo e na nota do Caderno, o mecanismo de conflito preserva ambas as versões em cópia de conflito sem sobrescrita silenciosa.

---

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001 (Identidade e Acesso)**: O agente **Futaba** deve gerenciar exclusivamente o domínio de games com rota `/games` no webapp, retrato `/futaba.png`, favicon `/favicon-futaba.png`, cor de identidade própria e personalidade *navigator* em português do Brasil nos canais de chat.
- **FR-002 (Estética Persona 5 no Design System)**: A interface de `/games` deve seguir os componentes e regras do Design System Makima, oferecendo o estilo de arte `phantom` (inspirado em *Persona 5* via custom properties `--ds-*`: tipografia display de alto impacto, cantos angulares reduzidos, textura sutil e alto contraste validado para claro e escuro) além da opção padrão, funcionando em desktop e celular (`< 640px`).
- **FR-003 (Catálogo e Enriquecimento)**: O sistema deve permitir buscar títulos em fonte externa de catálogo de games (IGDB) indicando quais já existem localmente, adicionar jogos com metadados (capa 2:3, backdrop, data/ano de lançamento, desenvolvedoras, publishers, franquia, gêneros, plataformas, modos de jogo, sinopse), editar manualmente campos de catálogo e rebuscar metadados sem sobrescrever dados pessoais (nota, status, favorito, horas, tags, notas, custo).
- **FR-004 (Estimativas HowLongToBeat)**: Ao adicionar ou atualizar metadados de um jogo, o sistema deve tentar enriquecer de forma não bloqueante as estimativas *Main*, *Main + Extras* e *100%* (em horas).
- **FR-005 (Status e Selo 100% Ortogonal)**: Cada jogo deve possuir um único status dentre `jogando`, `backlog`, `zerado`, `continuo`, `pausado`, `abandonado`, `wishlist` e `biblioteca`, além de um indicador independente `completed_100` (`100% / 1000G`) com `date_completed_100`. Entrar em `abandonado` deve registrar `date_abandoned` e aceitar motivo opcional; sair limpa `date_abandoned`.
- **FR-006 (Avaliação e Favoritos)**: O usuário deve poder atribuir nota pessoal de `0.5` a `5.0` (passo `0.5`, ou remover nota), marcar/desmarcar favorito (`liked` ❤️) e montar uma vitrine atômica de até 4 jogos favoritos exibida no Início.
- **FR-007 (Horas Híbridas e Sessões)**: O sistema deve armazenar separadamente `steam_minutes`, `xbox_minutes` e `manual_minutes`, exibindo o total combinado `GREATEST(steam_minutes + xbox_minutes, manual_minutes)`, e permitir criar, editar, excluir (com Desfazer) e filtrar sessões no Diário com data local (`America/Sao_Paulo`), duração em minutos, plataforma, nota da sessão, marco (`started`, `beaten`, `100_percent`, `abandoned`) e observações.
- **FR-008 (Captura Rápida)**: A tela deve oferecer captura em linha única (`QuickCapture`) capaz de interpretar título, duração (`2h30`, `90min`), data (`hoje`, `ontem`, `sexta`, `DD/MM`), nota (`★4.5`, `4.5/5`), plataforma/serviço (`@steam`, `@xbox`, `@gamepass`, `@pc`), status/marco (`zerado`, `100%`, `backlog`, `wishlist`, `pausado`, `abandonado`), valor pago (`R$ 199,90`), pessoas co-op (`+Nome`) e tags (`#tag`), salvando direto quando não houver ambiguidade ou abrindo o formulário pré-preenchido quando necessário.
- **FR-009 (Múltiplas Runs / New Game+)**: O sistema deve suportar múltiplas rodadas de jogatina (`current_cycle`, `is_replaying`, `replay_count`, `replay_dates`, `game_runs`) permitindo iniciar uma nova Run em jogo já `zerado` mantendo o status `zerado` e preservando a data original de conclusão, associar sessões ao ciclo ativo e dar nome/anotação de build a cada Run.
- **FR-010 (Cofre de Links)**: Cada jogo deve ter um Cofre para armazenar, listar e remover links úteis tipados (`build`, `guia`, `wiki`, `video`, `mod`, `outro`) com título, URL e observação opcional.
- **FR-011 (Custo por Hora e Game Pass)**: Cada jogo deve aceitar opcionalmente o valor pago (`price_paid`) e a marcação `via_gamepass`, exibindo o indicador `R$/hora` quando houver valor pago e tempo mínimo de 1 hora jogada (ou o selo `Game Pass` quando aplicável).
- **FR-012 (Destravar Backlog e Roleta)**: A tela Início e a tela Backlog devem oferecer filtros rápidos por faixa de duração estimada HLTB (`< 10h`, `10–25h`, `25h+`), plataforma/serviço e um sorteador ("Sortear missão") que escolhe um item elegível dentro dos filtros ativos e permite colocá-lo em `jogando` em 1 clique.
- **FR-013 (Lançamentos da Wishlist)**: A tela Lançamentos deve listar jogos em `wishlist` com data/janela de lançamento prevista, ordenados cronologicamente com contagem regressiva calculada no fuso `America/Sao_Paulo`.
- **FR-014 (Listas e Etiquetas)**: O usuário deve poder criar, editar, ordenar (`ranked`) e excluir listas personalizadas de jogos (N:M) e gerenciar etiquetas normalizadas (case/accent-insensitive) para filtro e organização.
- **FR-015 (Exclusão Segura e Desfazer)**: Excluir um jogo deve realizar soft delete (`deleted = TRUE`) preservando histórico e permitindo restauração pelo usuário ("Desfazer"); excluir uma sessão também deve permitir restauração recalculando horas e datas derivadas.
- **FR-016 (Sync Automático Steam)**: O sistema deve sincronizar jogos jogados recentemente (e biblioteca completa sob demanda) da Steam Web API, isolando jogos de `0 min` em `biblioteca`, gerando sessões de ajuste diário apenas quando o tempo subir (`>= 5 min`), atualizando `achievements_unlocked / achievements_total` e promovendo o jogo de `biblioteca`/`backlog` para `jogando` quando houver atividade nova.
- **FR-017 (Sync Automático Xbox Network)**: O sistema deve autenticar via OAuth2 da Microsoft (com bootstrap CLI one-time e tokens persistidos exclusivamente no PostgreSQL em `xbox_sync_state`), consultar `TitleHub`, `UserStats` (`MinutesPlayed`) e `Achievements` (conquistas + Gamerscore) para jogos de console Xbox e PC Game Pass, descartando aplicativos não-jogos e ativando `completed_100` quando atingir 100%.
- **FR-018 (Fusão Multi-Loja e Idempotência)**: Os fluxos de cadastro manual, sync Steam, sync Xbox e importação CSV devem usar resolução unificada de identidade (`igdb_id`, `steam_appid`, `xbox_title_id`, título normalizado + ano) para fundir títulos compartilhados entre plataformas em um único registro, garantir idempotência em execuções repetidas e jamais ressuscitar jogos com `deleted = TRUE`.
- **FR-019 (Agendamento e Controle Manual de Sync)**: O agendador do sistema deve executar ciclos periódicos para Steam e Xbox (a cada 6 horas, com isolamento de falhas entre plataformas), e o usuário deve poder disparar sincronizações manuais e ver data/hora do último sync nas Preferências de `/games` e via ferramenta conversacional.
- **FR-020 (Estatísticas & Rewind)**: O backend deve entregar o payload unificado de estatísticas por ano e mês (`StatsPayload`) com comparação contra o mesmo período do ano anterior, mapa de calor de 12 meses, distribuição de notas, rankings por contagem de jogos distintos (plataformas, gêneros, estúdios, franquias, parceiros co-op), métricas financeiras (`R$/h` médio) e recordes (maratona diária, sequência de dias corridos, mais jogado, *Relíquia do Backlog*, *Melhor Custo-Benefício*).
- **FR-021 (Ponte com Caderno da Kurisu)**: O texto de resenha (`## Resenha`), anotações de builds/dicas (`## Anotações`) e observações de sessão (`## Sessões`) de um jogo deve sincronizar bidirecionalmente com uma nota `Jogos/<Título>.md` na Kurisu, sem criar notas vazias para sessões de sync automático sem texto e com suporte ao comando conversacional de anotação em item.
- **FR-022 (Ponte com Komi)**: O usuário deve poder vincular pessoas da Komi em sessões de jogo (co-op) e na ficha do jogo (indicação/empréstimo), com resolução padrão da Komi (`0/1/2+`) e exposição automática na aba Memória do perfil da pessoa.
- **FR-023 (Ponte com Kaguya — Calendar Hub, GCal e Lembretes)**: Sessões jogadas, marcos de conclusão/`100%` e datas de lançamento de jogos em `wishlist` devem aparecer no Calendar Hub da Kaguya e no calendário espelhado `Futaba — Games`, além de existir ferramenta cross-agent para criar lembretes de jogatina/lançamento como tarefa na Kaguya.
- **FR-024 (MCP, Hermes e Hub Makima)**: Todas as ferramentas conversacionais da Futaba devem estar expostas via servidor MCP dedicado (`/mcp/futaba`, sem uso de `*args`/`**kwargs`), integradas às instruções/skills do Hermes (inclusive fluxo `despejo-do-dia`), ao card de resumo no Hub Central da Makima, à busca global `Ctrl+K`, aos widgets e ao compartilhamento rápido `#compartilhar/<busca>`.
- **FR-025 (Importação CSV)**: Deve existir ferramenta CLI idempotente para importação de histórico CSV (Backloggd / Playnite / padrão tabular) com modo `--dry-run` e relatório de criados, fundidos, ignorados e erros.

---

### Key Entities

- **Jogo (`Game`)**: Item canônico do catálogo unificado com identificadores multi-loja (`igdb_id`, `steam_appid`, `xbox_title_id`, `xbox_scid`, `hltb_id`), metadados descritivos e estimativas HLTB, status atual, selo independente `completed_100`, contadores de tempo por origem (`steam_minutes`, `xbox_minutes`, `manual_minutes`), conquistas e Gamerscore, valor pago e flag Game Pass, avaliação (`rating`, `liked`), estado de múltiplas Runs (`current_cycle`, `is_replaying`, `replay_count`), datas no fuso local e soft delete.
- **Sessão de Jogo (`PlayLog`)**: Evento cronológico de jogatina vinculado a um `Game` e a um ciclo (`cycle`), registrando data local, duração em minutos, plataforma, marco opcional, nota da sessão, texto de observação, origem (`manual`, `steam_sync`, `xbox_sync`, `csv`) e parceiros de co-op via vínculo Komi.
- **Rodada / Run (`GameRun`)**: Descritor opcional de um ciclo específico de jogatina (`cycle`), guardando rótulo da Run (ex.: *"NG+ — Build Arcana"*), anotações específicas da run e datas de início/fim.
- **Item do Cofre (`GameVaultItem`)**: Recurso externo anexado a um jogo (build, guia, wiki, vídeo ou mod) com tipo, título, URL e nota curta.
- **Lista Personalizada (`GameList` / `GameListItem`)**: Coleção temática ou ordenada (`ranked`) agrupando jogos sem alterar seu status principal.
- **Vitrine de Favoritos (`GameFavorite`)**: Seleção ordenada de até 4 jogos exibidos em destaque na tela Início.
- **Estados de Sincronização (`SteamSyncState` / `XboxSyncState`)**: Registros singleton persistidos em banco guardando respectivamente o snapshot de minutos por `appid` da Steam e os tokens OAuth2/XUID da Xbox Network, além do timestamp do último sync bem-sucedido.

---

### Success Criteria *(mandatory)*

- **SC-001**: O usuário consegue registrar uma sessão completa via linha de captura rápida ou formulário em menos de 5 segundos, com atualização imediata da tela e opção funcional de Desfazer.
- **SC-002**: 100% dos jogos importados pela Steam com tempo jogado igual a zero ficam isolados fora do Backlog curado, mantendo zero poluição na fila ativa de próximos jogos.
- **SC-003**: Executar duas vezes consecutivas a sincronização da Steam, a sincronização do Xbox ou o importador CSV produz exatamente 0 jogos ou sessões duplicadas e preserva 100% das horas registradas manualmente.
- **SC-004**: 100% dos títulos compartilhados entre Steam e Xbox/Game Pass são consolidados em um único registro de jogo no catálogo quando identificados pelos IDs externos ou título/ano correspondentes.
- **SC-005**: 100% das datas derivadas em sessões, mapa de calor, lançamentos e estatísticas entre 21h00 e 23h59 (UTC-3) refletem o dia local correto no Brasil.
- **SC-006**: 100% das telas de `/games` nos modos claro e escuro e na direção de arte `phantom` atendem aos critérios de contraste WCAG AA e funcionam em desktop e celular (`< 640px`) sem perda de ações.
- **SC-007**: A tela de Estatísticas & Rewind exibe contagens de jogos distintos (sem inflar por múltiplas sessões/Runs) e compara todos os KPIs contra o mesmo intervalo do ano anterior em menos de 1 segundo para um catálogo pessoal típico (até 1.000 jogos).
- **SC-008**: Alterações textuais de resenha, anotações ou sessões entre a página do jogo e sua nota `Jogos/<Título>.md` no Caderno da Kurisu são refletidas em ambos os lados em até 5 segundos, sem sobrescrita silenciosa em caso de conflito.
- **SC-009**: Toda funcionalidade principal (adicionar, logar, sortear backlog, consultar status/estatísticas, sincronizar, criar lembrete) responde tanto pelo webapp `/games` quanto pela Futaba no chat multicanal sobre a mesma fonte única de dados.
- **SC-010**: Falhas de disponibilidade nas APIs externas (IGDB, HLTB, Steam ou Xbox) degradam graciosamente com fallback visual ou erro amigável em português, mantendo 100% das operações locais operacionais.

---

### Assumptions

- O painel segue com modelo de uso pessoal do proprietário protegido pela autenticação Google OAuth já existente no webapp.
- O usuário disponibilizará posteriormente as credenciais de ambiente necessárias para as integrações opcionais/externas (`TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET`, `STEAM_API_KEY`, `STEAM_ID64`, `XBOX_CLIENT_ID`, `XBOX_CLIENT_SECRET`) no deploy da VPS, executando o bootstrap único do Xbox quando desejar ativar o sync automático da Xbox Network.
- Aplicações de criação de imagem/favicon não fazem parte desta spec: os arquivos `/futaba.png` e `/favicon-futaba.png` já foram fornecidos pelo usuário.
