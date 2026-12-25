# Feature Specification: Saúde — Galaxy Watch → Health Connect → PostgreSQL da Makima

Renumerada de 086 para 096 em 25/12/2026 (086 já era da Akane).

**Feature Branch**: `096-saude-health-connect`

**Created**: 2026-12-15

**Status**: Draft (só a spec; plano e tarefas ainda não gerados — próximo passo: `speckit-plan`)

**Input**: O Gustavo usa Galaxy Watch e quer os dados do Samsung Health (sono, frequência cardíaca, passos, treinos…) no próprio banco, para tratá-los por conta própria (SQL, pandas, planilha). A Samsung não tem API na nuvem: os dados só saem pelo celular. O caminho escolhido é o **Health Connect** (o Samsung Health espelha os dados nele), lido pelo app Android da Makima (Capacitor) e enviado ao servidor próprio. Já estava previsto em `docs/planos/app_android/etapa-8-extras.md` ("Sono (Health Connect)": opt-in, dado de saúde nunca sai do servidor próprio).

---

## User Scenarios & Testing

### User Story 1 - Meus dados do relógio chegam sozinhos ao meu banco (Priority: P1)

Uso o relógio normalmente. Sem abrir nada, sono (com estágios), frequência cardíaca, passos e treinos aparecem no PostgreSQL da Makima, atualizados cerca de uma vez por hora.

**Independent Test**: Com o Health Connect ligado no Samsung Health e as permissões concedidas, apertar "Sincronizar agora" no app e conferir no banco a noite de sono e os passos de ontem, com os mesmos totais que o app da Samsung mostra.

**Acceptance Scenarios**:
1. **Given** permissões concedidas e a primeira carga ainda não feita, **When** o app sincroniza, **Then** o histórico disponível é importado em janelas de 30 dias e depois só as mudanças (incremental), sem reler tudo.
2. **Given** o app fechado por horas, **When** o agendador do Android roda o sync em segundo plano, **Then** os registros novos chegam ao servidor sem abrir o app (exige a permissão de leitura em segundo plano).
3. **Given** o mesmo lote enviado duas vezes (rede caiu depois do envio), **When** o servidor o recebe de novo, **Then** nenhum registro é duplicado.
4. **Given** um registro apagado no Samsung Health, **When** o sync seguinte roda, **Then** ele é removido do banco.
5. **Given** um sono que atravessa a meia-noite, **When** consulto por dia, **Then** ele cai no dia local correto (America/Sao_Paulo), não no dia UTC.

---

### User Story 2 - Pegar os dados para tratar por fora (Priority: P1)

Quero baixar os dados em CSV ou consultá-los direto por SQL para analisar com minhas próprias ferramentas.

**Independent Test**: `GET /api/health/export.csv?type=sleep&from=2026-12-01&to=2026-12-14` devolve um CSV com uma linha por sessão de sono, abrindo sem ajuste no pandas.

**Acceptance Scenarios**:
1. **Given** dados sincronizados, **When** peço o resumo de um período, **Then** recebo totais por dia local (horas de sono, passos, FC média e de repouso, treinos).
2. **Given** um tipo de dado e um período, **When** exporto em CSV, **Then** os horários saem em UTC com a coluna de deslocamento (`zone_offset`) e a data local já calculada.

---

### User Story 3 - Controle e privacidade (Priority: P2)

Escolho ligar ou desligar a sincronização, vejo o que está sendo enviado e posso cortar o acesso a qualquer momento.

**Independent Test**: Em Configurações, desligar "Saúde" para o envio na hora; revogar o aparelho em "aparelhos conectados" faz o servidor recusar o envio seguinte.

**Acceptance Scenarios**:
1. **Given** o recurso desligado (padrão), **When** o app abre, **Then** nenhuma permissão de saúde é pedida e nada é enviado.
2. **Given** a tela de Saúde, **When** a abro, **Then** vejo estado das permissões, último sync e contagem por tipo, com botão "Sincronizar agora".
3. **Given** um aparelho revogado, **When** o sync tenta enviar, **Then** o servidor responde 401 e o app para de tentar.

---

### User Story 4 - Aceitar outras fontes no futuro (Priority: P3)

Se eu trocar de relógio (Polar, Oura, Whoop, Withings, Garmin), os mesmos dados entram nas mesmas tabelas, por um coletor na nuvem rodando no `scheduler/`, sem refazer o modelo.

**Independent Test**: Inserir à mão um registro com `source='polar'` e ver que o resumo e o export o tratam igual ao do Health Connect.

---

### Edge Cases

- **Health Connect ausente ou desatualizado** (Android < 14 sem o app instalado): a tela diz o que falta e oferece abrir a loja; nada quebra.
- **Permissão negada ou revogada no meio do uso**: o sync pula esse tipo e mostra o aviso na tela; os demais tipos seguem.
- **Mais de 30 dias de histórico**: só vem com a permissão de histórico (`READ_HEALTH_DATA_HISTORY`); sem ela, a primeira carga cobre os últimos 30 dias e a tela avisa.
- **Token de mudanças expirado** (o Health Connect o descarta após cerca de 30 dias sem uso): o app refaz uma carga completa em vez de falhar.
- **Mesmo dado vindo de dois apps** (Samsung Health e outro app escrevendo no Health Connect): guarda-se a origem (`source_app`) e o resumo diário usa uma só origem por tipo, para não somar passos em dobro.
- **Lote enorme ou rede lenta**: envio em lotes pequenos com repetição; um lote falho não perde os demais.
- **Fuso**: todo horário é guardado como TIMESTAMPTZ; a data local sempre sai de `AT TIME ZONE 'America/Sao_Paulo'`.
- **Sem rede**: o sync espera a rede voltar (restrição do WorkManager), sem gastar bateria à toa.

---

## Requirements

- **FR-001** Leitura pelo **Health Connect** no app Android (`androidx.health.connect:connect-client`), `minSdk` 26, dos tipos: sono (sessões + estágios), frequência cardíaca (amostras), FC de repouso, passos, treinos (sessões), SpO2 e peso. Novos tipos entram sem mudar o desenho.
- **FR-002** Recurso **opt-in**, desligado por padrão: nenhuma permissão é pedida nem dado enviado até o usuário ligar. Permissões `READ_*` por tipo, mais `READ_HEALTH_DATA_HISTORY` e `READ_HEALTH_DATA_IN_BACKGROUND`; o Manifest declara a tela de justificativa que o Health Connect exige.
- **FR-003** Sincronização por **WorkManager** (periódico, cerca de 1 h, só com rede): primeira carga em janelas de 30 dias, depois incremental por `getChangesToken`/`getChanges`; inclusive remoções. Botão "Sincronizar agora".
- **FR-004** Envio em lotes ao servidor próprio (`POST /api/health/ingest`), idempotente: chave única `(source, id do registro na fonte)`; reenvio não duplica.
- **FR-005** Autenticação do sync em segundo plano por **token próprio** (salt `makima-health`), no padrão de `webapp/backend/widget_auth.py`: vale só em `/api/health/ingest`, atrelado ao aparelho, derrubado ao revogá-lo em "aparelhos conectados".
- **FR-006** Armazenamento no PostgreSQL da Makima, tabelas `health_*` (sono + estágios, FC, FC de repouso, passos, treinos, SpO2, peso), com `source` (`health_connect`…), `source_app`, `device`, `start_time`/`end_time` TIMESTAMPTZ e `zone_offset`. Schema criado sob demanda (`ensure_schema`, padrão de `notifications/schema.py`) e documentado em `docs/referencia/POSTGRES.md`. Coberto pelo `backup_postgres` diário.
- **FR-007** Leitura para o próprio usuário: `GET /api/health/summary?from&to` (totais por dia local) e `GET /api/health/export.csv?type&from&to`, ambos só com a sessão normal do app/webapp.
- **FR-008** Tela de Saúde em Configurações (ligar/desligar, permissões, último sync, contagem por tipo, sincronizar agora), seguindo o fluxo `impeccable` + `makima-design-system`.
- **FR-009** Privacidade: dado de saúde nunca sai do servidor próprio; **não** é exposto aos agentes/LLMs, MCP, Hermes nem à Kurisu nesta spec; nunca entra em log, push ou notificação; o texto do dado não vai para serviços externos.
- **FR-010** Modelo de dados genérico por fonte, para aceitar coletores de nuvem (Polar, Oura, Whoop, Withings, Garmin) como spec futura, sem mudar as tabelas.
- **FR-011** Datas e fusos conforme a regra do repo: nunca `CURRENT_DATE`/`NOW()::date` em relatório; sempre `AT TIME ZONE 'America/Sao_Paulo'`.

### Key Entities

- **`health_sleep_sessions` / `health_sleep_stages`**: uma noite (ou cochilo) e seus estágios (acordado, leve, profundo, REM).
- **`health_heart_rate`**: amostras de frequência cardíaca; **`health_resting_hr`**: FC de repouso diária.
- **`health_steps`**: intervalos de passos.
- **`health_exercise_sessions`**: treinos (tipo, duração, calorias, distância).
- **`health_spo2`**, **`health_weight`**: medidas pontuais.
- **`health_sync_state`**: último sync por aparelho e tipo, e contagens (alimenta a tela de status).

## Success Criteria

- **SC-001** Sono, passos e treinos de ontem no banco batem com o Samsung Health (mesmos totais, tolerância de arredondamento).
- **SC-002** Reenviar o mesmo lote 2 vezes grava 0 linhas novas.
- **SC-003** Com o app fechado, registros novos chegam ao banco em até ~2 h.
- **SC-004** A primeira carga de 12 meses de histórico termina sem travar o app e sem perder tipos.
- **SC-005** Um sono de 23h às 7h aparece em um único dia local nas consultas por dia.
- **SC-006** Revogar o aparelho faz o servidor recusar o envio seguinte (401).
- **SC-007** Nenhuma rota de saúde é alcançável pelo MCP, pelo Hermes ou por token de widget/push.

## Limites conhecidos

- O Health Connect **não recebe** scores proprietários da Samsung (estresse, Energy Score, composição corporal completa) nem tudo o que o Samsung Health mostra. Para o histórico completo existe o export manual do app ("Baixar dados pessoais"), que fica **fora do escopo** desta spec.
- Sem `READ_HEALTH_DATA_HISTORY`, só os 30 dias anteriores à permissão são lidos.
- Funciona só no app Android instalado (APK); no site não há sincronização.

## Fora de escopo (nesta spec)

- Importador do export manual do Samsung Health (CSV/JSON).
- Coletores de nuvem de outras marcas (apenas o desenho genérico é preparado — FR-010).
- Consumidores dos dados: sono na capacidade do dia (`agents/kaguya/capacity.py`), leitura emocional (`agents/kurisu/violet_context.py`), gráficos e a `StatsPage` — ficam para spec própria.
- Exposição a agentes, MCP ou Hermes.
- Publicação na Play Store (uso pessoal por sideload).
