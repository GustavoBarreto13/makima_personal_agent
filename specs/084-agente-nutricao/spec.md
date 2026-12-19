# Feature Specification: Maomao — Agente de Nutrição & Cuidado Alimentar

**Feature Branch**: `084-agente-nutricao` (a criar no planejamento)
**Created**: 2026-12-18
**Status**: Ready for planning
**Input**: Agente de nutrição e cuidado alimentar (**Maomao**) pensado para **Doença de Crohn e subalimentação (comer pouco)**, com planejamento em 4 blocos consciente da fase do intestino, registro rápido por foto (Webapp e Hermes), sintomas intestinais independentes, lembretes de suplementação, marmitas modulares com estoque leve de freezer, compras integradas à Nami, experimentos semanais na Kaguya e padrões multifatoriais sem fobia alimentar.

> Requisito transversal: [`AGENTS.md` § Acessibilidade cognitiva](../../AGENTS.md) (TDAH, depressão, baixa fricção em até 2 passos, zero culpa ou streaks). Pesquisa, referências e retorno da nutricionista: [`plan.md`](plan.md).

## Identidade e Princípio Central

- **Personagem**: **Maomao** (*Kusuriya no Hitorigoto*) — olhar calmo de boticária/investigadora sobre como ingredientes, preparos e o estado do corpo reagem; curiosidade cuidadosa, zero julgamento moral.
- **Paleta (Design System v3)**: Verde Sálvia / Matcha (`hue: 145, chroma: 0.13`) em `AppShell` padrão.
- **Princípio ("Nutrir com Segurança, Sem Pressão")**: "Comer bem" depende da fase do corpo. Num dia sensível ou de crise, comer um caldo, arroz bem cozido ou poucas garfadas é 100% sucesso. Zero barras vermelhas (`--ds-danger`), zero streaks, zero contagem de falhas.

---

## User Scenarios & Testing *(mandatory)*

### Fatia 1 — Núcleo Diário (MVP)

#### User Story 1 — Planejar e registrar os 4 blocos conforme a fase do corpo (Priority: P1)

Quero marcar como meu intestino está hoje (`Estável`, `Sensível`, `Crise`) e registrar cada um dos 4 blocos do dia (`Café da manhã`, `Almoço`, `Café da tarde`, `Janta`, mais pequenas doses extras) em até 2 toques, sem pressão para raspar o prato.

**Why this priority** — É o núcleo diário que reduz a fadiga de decisão na hora de comer e adapta o dia à fase do Crohn.

**Independent Test** — Alternar o Estado do Dia entre `Estável`, `Sensível` e `Crise` no Webapp, registrar refeições nos 4 blocos com diferentes proporções consumidas e verificar a adaptação imediata das sugestões.

**Acceptance Scenarios**

1. No topo do dia há um seletor de 1 toque para o Estado do Dia: `Dia Bom / Estável` · `Intestino Sensível` · `Em Crise / Flare`.
2. Quando o dia está `Sensível` ou `Crise`, o planejador oculta sugestões pesadas/fibrosas (cruas, gordurosas) e destaca opções leves/macias e o *Resgate de Apetite Zero*.
3. Cada bloco do dia oferece ações rápidas de 1 toque: `Comi o planejado`, `Registrar com foto`, `Tá difícil comer` e suporte a `Pequena Dose / Lanche Extra`.
4. Ao registrar consumo, o usuário pode indicar a proporção sem culpa (`Comi tudo` · `Boa parte / Metade` · `Só umas garfadas`), e qualquer quantidade conta como bloco nutrido (sem alertas vermelhos).

#### User Story 2 — Registrar refeição por foto no Hermes ou Webapp com Gemini Vision (Priority: P1)

Quero tirar uma foto do prato (mandando no WhatsApp/Telegram pelo Hermes ou direto pelo Webapp) e a Maomao identificar automaticamente os alimentos, a textura/preparo visível e os grupos nutritivos, poupando energia nos dias de cansaço.

**Why this priority** — Nos dias de fadiga autoimune ou baixo apetite, digitar refeições faz o usuário abandonar o registro; foto em 2 segundos garante histórico real.

**Independent Test** — Enviar foto de prato pelo Hermes e fazer upload pelo Webapp; conferir persistência da imagem no GCS privado, leitura estruturada via Gemini Vision e associação ao bloco do dia.

**Acceptance Scenarios**

1. Uma foto enviada pelo Webapp ou pelo Hermes é analisada via Gemini Flash Vision (`response_schema`), extraindo: alimentos identificados, textura/preparo visível (ex.: cozido/macio vs. cru/frito) e grupos nutritivos presentes (proteína, carboidrato/energia, vegetal cozido/hidratação).
2. O registro inclui seletor opcional de 1 toque para proporção consumida e chips leves de estado emocional/apetite (`Tranquilo`, `Sem fome, mas me cuidei`, `Tenso/com medo`, `Enjoado`, `Exausto`, `Com prazer`), todos recolhíveis/opcionais.
3. A imagem é armazenada no GCS privado seguindo o padrão existente de anexos do projeto, e aparece na linha do tempo do Diário Visual no Webapp.
4. O usuário pode corrigir ou complementar a leitura da IA com 1 toque/edição simples, sem travar o salvamento.

#### User Story 3 — Registrar sintomas intestinais independentes das refeições (Priority: P1)

Quero registrar sintomas intestinais (`gases`, `distensão`, `dor`, `frequência` e `consistência`) sob demanda em até 2 passos, independentemente de uma refeição específica, considerando também sono, estresse e cansaço.

**Why this priority** — Ajuste central validado pela nutricionista para refletir a realidade clínica do Crohn sem induzir culpa ou hipervigilância alimentar.

**Independent Test** — Registrar um evento de sintoma avulso pelo Webapp e pelo Hermes; verificar armazenamento desvinculado de refeição e leitura automática do contexto de sono/estresse/cansaço da Violet (com fallback na Maomao).

**Acceptance Scenarios**

1. O usuário aciona `Registrar sintoma` sob demanda (no Webapp ou por mensagem natural no Hermes) e marca apenas o que se aplica entre: `gases`, `distensão`, `dor`, `frequência` e `consistência` (intensidade simples/escala leve).
2. O registro de sintoma **não exige** vincular a um prato ou alimento específico.
3. Para o contexto do dia (`sono`, `estresse`, `cansaço`), a Maomao lê automaticamente os registros existentes da **Violet** quando disponíveis, oferecendo um fallback rápido opcional (1 toque) na própria Maomao caso não haja entrada na Violet.
4. Opcionalmente, um prato registrado ainda permite um retorno rápido posterior (`Caiu super bem` · `Desconforto leve` · `Deu dor`), mas nunca rotula automaticamente um ingrediente como "proibido".

#### User Story 4 — Receber lembrete leve e registrar suplementação (Priority: P1)

Quero cadastrar meus suplementos com horário/bloco sugerido, receber um lembrete gentil pelo Hermes e marcar "tomei" em 1 toque, sem sequências (streaks) nem cobrança.

**Why this priority** — Requisito direto da nutricionista e de alta utilidade diária com baixíssima complexidade.

**Independent Test** — Cadastrar 2 suplementos na Maomao, disparar o lembrete pelo Hermes, marcar 1 como tomado (pelo chat ou Webapp) e verificar que pular o outro não gera alerta vermelho nem contador de falhas.

**Acceptance Scenarios**

1. O usuário mantém uma lista configurável de suplementos (nome, dose/observação opcional e horário ou bloco sugerido).
2. No dia, os suplementos aparecem em um bloco discreto com check de 1 toque (`Tomei`).
3. O Hermes envia lembrete leve no horário configurado (respeitando tom acolhedor) e permite confirmar pelo próprio chat.
4. Não há streaks, nem mensagens de "você esqueceu N dias".

#### User Story 9 — Registrar hidratação e peso sem meta nem cobrança (Priority: P2)

Quero cadastrar as garrafas que tenho (ex.: 1 L, 600 ml), marcar quantas garrafas bebi (1 toque) e, de vez em quando, meu peso, para levar à consulta e acompanhar a recuperação nutricional, sem metas diárias, barras de progresso ou alertas.

**Why this priority** — Água/líquidos e peso foram as dúvidas levantadas à nutricionista; no Crohn com subalimentação são indicadores clínicos úteis, mas viram fonte de culpa se virarem meta.

**Independent Test** — Cadastrar 2 garrafas (1 L e 600 ml), marcar garrafas no dia pelo Webapp e pelo Hermes, registrar um peso avulso, e ver ambos no relatório de 30 dias sem nenhuma meta, percentual ou cor de alerta.

**Acceptance Scenarios**

1. Hidratação por garrafa: o usuário cadastra suas garrafas (nome opcional + tamanho em ml, ex.: "Garrafa grande" 1000 ml, "Garrafa pequena" 600 ml) uma única vez. No dia, cada garrafa tem um botão `+` de 1 toque (1 garrafa), com opção rápida de `½` e de `bebi só um pouco`/volume livre. O total aparece só como número neutro ("hoje: 1,6 L · 2 garrafas"), **sem meta, sem barra, sem comparação com o ideal**. Sem garrafa cadastrada, existe `Outro volume` em ml. Caldo/shake/Modulen contam como líquido via `Outro volume` (tipo opcional).
2. Peso: registro **opcional e avulso** (`kg`, data), nunca pedido por lembrete diário. A Maomao só sugere, no máximo 1 vez a cada 2 semanas e só se o usuário ativar, "quer anotar o peso para a consulta?".
3. O peso aparece como linha simples e neutra (sem verde/vermelho, sem "meta", sem variação em destaque) apenas na tela de Padrões e no Relatório de Consulta.
4. Ambos funcionam pelo Hermes ("bebi 1 garrafa de 1L", "meia garrafa pequena", "pesei 52,3").

---

### Fatia 2 — Marmitas Modulares, Receitas e Nami

#### User Story 5 — Montar marmitas modulares e acompanhar estoque leve do freezer (Priority: P2)

Quero organizar minha base de marmitas modulares (carboidratos, proteínas e legumes incorporados nas formas de silicone) com um estoque leve de porções congeladas para montar os 4 blocos do dia em 2 cliques.

**Why this priority** — Cozinhar 1x e congelar em porções modulares resolve a barreira da fadiga nos dias ruins, usando exatamente a estratégia combinada com a nutricionista.

**Independent Test** — Cadastrar porções congeladas da base da nutri (ex.: `4x carne de panela com cenoura`, `6x arroz com brócolis`), montar um almoço em 2 cliques, dar baixa automática ao registrar o consumo e verificar aviso gentil quando o estoque seguro ficar baixo.

**Acceptance Scenarios**

1. A Maomao já nasce com suporte a categorias modulares (`Carboidrato`, `Proteína`, `Legume/Complemento`, `Prato Completo`) e pré-cadastro opcional da base da nutricionista:
   - *Carboidratos*: arroz, macarrão, purê de batata, batata-doce, mandioca, polenta, farofa (complemento).
   - *Proteínas*: frango (variações), carne de panela, carne moída, feijão carioca.
   - *Verduras/legumes incorporados*: arroz com brócolis, carne de panela com cenoura, purê de batata com abóbora, frango cozido com legumes + saladas habituais.
2. O usuário registra quantas porções congelou (ex.: por cubos/formas de silicone) e monta um bloco do dia combinando itens disponíveis do freezer em até 2 cliques.
3. Ao marcar que consumiu o bloco planejado, o estoque do freezer é decrementado automaticamente (com opção de ajuste manual rápido).
4. Quando o estoque de itens marcados como *Comida Segura* fica baixo, a Maomao exibe um aviso suave oferecendo enviar os ingredientes para a lista da Nami.

#### User Story 6 — Gerenciar receitas sensoriais/digestivas e enviar compras para a Nami (Priority: P2)

Quero salvar receitas com tags de digestibilidade, sabor, textura e aceitação pós-descongelamento, usar o Modo Cozinha e enviar a lista consolidada da semana (+ Kit Salva-Vidas) para a lista `"Mercado"` da Nami.

**Why this priority** — Fecha o ciclo entre planejar, comprar e cozinhar sem atrito, respeitando as preferências sensoriais e de congelamento destacadas pela nutricionista.

**Independent Test** — Importar uma receita via texto/link, preencher digestibilidade + sabor + textura + aceitação pós-descongelamento, planejar a semana e enviar ingredientes consolidados para a Nami (`tools_shopping.py`).

**Acceptance Scenarios**

1. Cada receita suporta:
   - Tags de digestibilidade (`Segura na Crise`, `Macia / Fácil de descer`, `Alta densidade em pouco volume`, `Dias estáveis`).
   - Energia de preparo (`Zero esforço 5 min`, `Rápida 15–20 min`, `Fim de semana`).
   - Metadados sensoriais e de congelamento: **preferência de sabor**, **textura** e **aceitação após o descongelamento** (`Ótima`, `Boa`, `Melhor fresco`), além de nota opcional de **Modo Sensível** (como adaptar em dia ruim).
2. Prateleira rápida de **Resgate de Apetite Zero** (4–6 opções de 5 min que descem fácil sem fome).
3. Importação sem fricção (colar texto/link/foto estruturado por IA) e **Modo Cozinha** limpo com checkboxes e escala de porções (`0.5x`, `1x`, `2x`, `4x`).
4. Botão `Gerar lista na Nami` consolida ingredientes dos blocos planejados + reposição opcional do **Kit Salva-Vidas**, passa por uma checagem rápida ("Já tenho em casa") e envia para a lista `"Mercado"` via `agents/nami/tools_shopping.py`.

---

### Fatia 3 — Experimentos Semanais, Psicogastro e Padrões

#### User Story 7 — Rodar experimentos alimentares semanais integrados à Kaguya (Priority: P3)

Quero testar estratégias semanais (ex.: "incorporar cenoura na carne de panela", "fazer lanche leve às 16h") usando a infraestrutura de *Tiny Experiments* da Kaguya, vendo o experimento ativo tanto na Maomao quanto na Kaguya.

**Why this priority** — Validado pela nutricionista para evoluir a alimentação com leveza e aprendizado iterativo, reaproveitando o motor já existente da Kaguya sem duplicar código.

**Independent Test** — Criar um experimento semanal pela Maomao, verificar que ele existe na Kaguya vinculado ao projeto Kaguya "Nutrição", registrar logs durante a semana e concluir a revisão semanal.

**Acceptance Scenarios**

1. A Maomao permite criar, acompanhar e revisar 1 experimento semanal ativo por vez, persistindo diretamente no sistema de *Tiny Experiments* da **Kaguya** (identificado pelo projeto Kaguya "Nutrição", pois `experiments` não tem campo de tag).
2. O card do experimento ativo aparece de forma discreta na Maomao (hipótese, ação mínima do dia e 1 toque de log) e sincroniza com a Kaguya.
3. A revisão semanal registra o que funcionou ou precisa ser adaptado e alimenta o relatório da nutricionista.

#### User Story 8 — Apoio psicogastro, padrões multifatoriais e relatório para consulta (Priority: P3)

Quero ter um botão "Tá difícil comer agora" para momentos de bloqueio/ansiedade, além de uma tela de Padrões (`StatsPage`) que cruze sintomas com estresse, sono, cansaço e regularidade alimentar — sem criar fobia alimentar — e gere um resumo exportável para consultas com gastro e nutricionista.

**Why this priority** — Entrega o diferencial de psicogastroenterologia e fecha o ciclo clínico com os profissionais de saúde.

**Independent Test** — Acionar "Tá difícil comer agora" (verificar respiração 60s + regra das 3 colheradas + 2 opções de resgate), abrir `StatsPage` com 14 dias de dados simulados (incluindo dias de alto estresse/sono ruim) e exportar o relatório de 30 dias.

**Acceptance Scenarios**

1. O fluxo `Tá difícil comer agora` oferece: guia rápido de respiração diafragmática (60s), redução da montanha ("Regra das 3 colheradas") e 2 opções do *Resgate de Apetite Zero*.
2. Quando o usuário relata "comi algo que me fez mal" ou "não consegui comer", a Maomao oferece acolhimento sem culpa e um plano suave para as próximas 24h (hidratação, caldos, comida macia), entregue pelo mesmo fluxo `Tá difícil comer agora` (parâmetro `situacao`).
3. Na tela de Padrões (`StatsPage`):
   - Exibe *Top Safe Foods* (pratos mais bem tolerados), Termômetro Gentil de Nutrição (contando pequenas porções e resgates como sucesso) e Janela de Melhor Apetite.
   - A análise de sintomas **sempre apresenta fatores multifatoriais** (`estresse`, `sono`, `cansaço`, `regularidade alimentar` e `fase do Crohn`) antes de sugerir qualquer hipótese sobre alimento — nunca atribuindo automaticamente um desconforto a um ingrediente isolado.
4. O **Relatório de Consulta (30 dias)** resume fases do intestino, regularidade alimentar, sintomas independentes, contexto de sono/estresse, hidratação média e peso (linha neutra, quando registrados), *Top Safe Foods*, adesão leve à suplementação e resultados dos experimentos semanais em formato limpo (Markdown/PDF ou cópia direta).

---

### Edge Cases

- **Dia sem nenhum registro ou sumiço por vários dias**: ao voltar, retomar com frase curta e acolhedora, sem cobrança nem contagem de dias perdidos.
- **Foto escura, borrada ou parcial**: Gemini Vision devolve melhor estimativa com baixa confiança marcada suavemente, permitindo edição em 1 toque sem bloquear o salvamento.
- **Hermes fora do ar ou sem internet**: registro no Webapp continua funcionando; fotos e sintomas podem ser salvos e sincronizados normalmente.
- **Sem dados na Violet no dia**: o contexto de sono/estresse/cansaço fica vazio sem insistir, com fallback opcional de 1 toque na Maomao.
- **Marmita congelada sem estoque cadastrado**: o usuário ainda pode planejar e registrar normalmente; o controle de estoque do freezer é sempre opcional e nunca bloqueia um bloco.
- **Sintoma em dia de crise já ativa ou pós-noite mal dormida**: a análise marca o contexto como multifatorial/fase sensível e evita sinalizar alimentos daquele dia como gatilhos.

---

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: O sistema MUST disponibilizar seletor diário de Estado do Dia (`estavel`, `sensivel`, `crise`) que adapta as sugestões dos 4 blocos (`cafe_manha`, `almoco`, `cafe_tarde`, `janta`) e permite `pequena_dose` extra.
- **FR-002**: O registro de refeição MUST funcionar em modo híbrido (Webapp e Hermes via WhatsApp/Telegram), suportando foto analisada por Gemini Flash Vision (`response_schema`) com extração de alimentos, textura/preparo visível e grupos nutritivos.
- **FR-003**: Fotos de refeições MUST ser persistidas em storage privado (GCS no padrão de anexos da Makima) e exibidas no Diário Visual do Webapp.
- **FR-004**: O registro de refeição MUST permitir marcar proporção consumida (`tudo`, `metade`, `poucas_garfadas`, `nao_consegui`) e chips opcionais de apetite/emoção, contando pequenas porções como bloco nutrido.
- **FR-005**: O sistema MUST suportar registro de sintomas intestinais **independente de refeições** com os campos: `gases`, `distensao`, `dor`, `frequencia` e `consistencia` (além de observação livre opcional), em até 2 passos.
- **FR-006**: A análise de sintomas MUST incorporar fatores multifatoriais (`estresse`, `sono`, `cansaco`, `regularidade_alimentar` e `estado_dia`; no banco: `stress_level`, `sleep_quality`, `fatigue_level` e `gut_state`), lendo dados da **Violet** quando disponíveis (com fallback opcional na Maomao) e MUST NOT atribuir automaticamente um sintoma a um alimento isolado.
- **FR-007**: O sistema MUST suportar cadastro configurável de suplementos com horário/bloco sugerido, check em 1 toque e lembrete leve pelo Hermes, sem streaks ou contadores de falha.
- **FR-008**: O sistema MUST suportar montagem modular de marmitas (`carboidrato`, `proteina`, `legume_complemento`, `prato_completo`) e estoque leve de porções no freezer com baixa automática ao consumir o bloco planejado.
- **FR-009**: O banco de receitas MUST armazenar tags de digestibilidade, nível de energia de preparo, nota de Modo Sensível, **preferência de sabor**, **textura** e **aceitação pós-descongelamento**, além de prateleira de *Resgate de Apetite Zero* e Modo Cozinha.
- **FR-010**: O sistema MUST integrar a lista de compras consolidada (+ *Kit Salva-Vidas*) com a lista `"Mercado"` da **Nami** via `agents/nami/tools_shopping.py`, com etapa prévia de "Já tenho em casa".
- **FR-011**: Os experimentos semanais de nutrição MUST integrar-se à infraestrutura de *Tiny Experiments* da **Kaguya** (identificados pelo projeto Kaguya "Nutrição"), sem duplicar o motor de experimentos.
- **FR-012**: O fluxo `Tá difícil comer agora` MUST oferecer regulação rápida (respiração 60s), "Regra das 3 colheradas" e sugestões imediatas de *Resgate de Apetite Zero*.
- **FR-013**: A tela de Padrões (`StatsPage`) MUST apresentar *Top Safe Foods*, Termômetro Gentil de Nutrição, Janela de Melhor Apetite, cruzamento multifatorial e exportação de **Relatório de Consulta (30 dias)**.
- **FR-014**: O sistema MUST NOT exibir streaks, contadores de falha, alertas vermelhos de meta perdida (`--ds-danger`), linguagem de culpa ou rótulos de "alimento proibido".
- **FR-015**: Dados de saúde (Crohn, sintomas, suplementação, TDAH, depressão) MUST permanecer exclusivamente na infraestrutura privada da Makima (nunca expostos publicamente).
- **FR-017**: O sistema MUST permitir cadastrar garrafas (tamanho em ml), registrar hidratação em garrafas (inteiras ou frações, com volume livre como alternativa) e registrar peso (`kg`, avulso), ambos opcionais, via Webapp e Hermes, **sem meta, sem barra de progresso, sem alertas, sem lembrete diário de peso** e sem `--ds-danger`.
- **FR-016**: A interface Webapp MUST seguir o Design System Makima v3 (`AppShell`, tokens `--ds-*`, paleta `hue: 145, chroma: 0.13`, `StatsPage`, divulgação progressiva com poucas escolhas por tela).

### Key Entities

- **Dia Alimentar (`maomao_daily_state`)**: data, `gut_state` (`estavel`/`sensivel`/`crise`; no texto, "Estado do Dia"), fallback opcional de `sleep_quality`/`stress_level`/`fatigue_level` em escala 1–3 (quando ausente na Violet), notas livres.
- **Refeição / Bloco (`maomao_meals`)**: data, bloco (`cafe_manha`/`almoco`/`cafe_tarde`/`janta`/`pequena_dose`), status (`planejado`/`consumido`/`resgate`/`pulado`), proporção consumida, origem (`webapp`/`hermes`), URL/path da foto (GCS), análise estruturada da IA (alimentos, textura/preparo, grupos nutritivos), chips emocionais/apetite, retorno digestivo opcional posterior.
- **Garrafa (`maomao_bottles`)**: nome opcional e tamanho em ml das garrafas do usuário.
- **Hidratação (`maomao_hydration_logs`)** e **Peso (`maomao_weight_logs`)**: registros avulsos (garrafa × quantidade → ml; kg), sem meta associada.
- **Foto de Prato (`maomao_photos`)**: id, `sha256` (dedup), caminho no GCS privado, tipo e tamanho; referenciada por `maomao_meals.photo_id`.
- **Sintoma Intestinal (`maomao_symptoms`)**: timestamp, `gases`, `distensao`, `dor`, `frequencia`, `consistencia`, observação opcional (desvinculado de `maomao_meals`).
- **Suplemento & Registro (`maomao_supplements`, `maomao_supplement_logs`)**: nome, dose/nota, horário/bloco sugerido, ativo; logs de tomada por data/hora.
- **Receita / Preparo (`maomao_recipes`)**: nome, categoria modular (`carboidrato`/`proteina`/`legume_complemento`/`prato_completo`/`resgate`), ingredientes, passos, tags de digestibilidade, energia de preparo, `sabor`, `textura`, `aceitacao_descongelamento`, nota de `modo_sensivel`, flag `comida_segura`.
- **Estoque de Freezer (`maomao_freezer_stock`)**: referência à receita/preparo modular, quantidade de porções/cubos disponíveis, data de preparo, limiar de aviso suave.
- **Experimento Semanal**: armazenado na **Kaguya** (`experiments` vinculados ao projeto Kaguya "Nutrição") e consumido via integração pela Maomao.

---

## Success Criteria *(mandatory)*

- **SC-001**: Registrar uma refeição por foto (Hermes ou Webapp) ou um sintoma intestinal avulso leva **no máximo 2 passos** e menos de 15 segundos.
- **SC-002**: 100% dos textos, notificações e componentes de UI passam em revisão contra streaks, linguagem de culpa, barras vermelhas (`--ds-danger`) e atribuição automática de culpa a alimentos.
- **SC-003**: Em um ciclo de 7 dias de uso real, o usuário consegue registrar fotos pelo Hermes e consultar o Diário Visual, sintomas e suplementos no Webapp sem perda de dados.
- **SC-004**: O relatório de consulta de 30 dias gera um resumo completo (fases, sintomas independentes, contexto multifatorial, *Top Safe Foods*, suplementação e experimentos) em 1 clique, pronto para levar à nutricionista ou gastro.
- **SC-005**: Montar um bloco do dia a partir do estoque de marmitas no freezer leva no máximo 2 cliques e atualiza o estoque automaticamente ao confirmar consumo.

---

## Assumptions & Open Questions

- **Fotos das formas de silicone**: a nutricionista enviará uma foto de referência das formas de silicone para ajudar a calibrar o tamanho padrão de porção/cubo no cadastro inicial do freezer (não bloqueia a Fatia 1).
- **Lista inicial de suplementos**: será configurada pelo próprio usuário diretamente na UI/chat da Maomao na Fatia 1 (sem valores fixos hardcoded).
- **Retrato e direção de arte da Maomao**: seguir o fluxo da skill `makima-design-system` ao iniciar o frontend da Fatia 1.
- **Peso e hidratação**: incluídos por decisão do usuário (US9), sempre opcionais e sem meta. A nutricionista ainda não respondeu sobre frequência ideal de pesagem nem volume de referência; por isso não há metas. **Escala de Bristol**: segue fora do escopo; `consistencia` usa a escala simplificada `dura/normal/pastosa/liquida`.
- **Adesão à suplementação**: no relatório e em `/stats` aparece só como frase descritiva ("tomou em N dos últimos 30 dias"), sem percentual, sem sequência e sem destaque de falha.
- **Ponte com a Komi (`@Pessoa`)**: vínculo opcional de refeições sociais fica como refinamento posterior na Fatia 3.
