# Feature Specification: Akane — Sessões de Cinema ("quais sessões do filme X?")

**Feature Branch**: `086-akane-sessoes-cinema`
**Created**: 2026-12-15
**Status**: Planned (plano em `plan.md`; tarefas em `tasks.md`; Kaguya: **#960** e subtarefas **#961–#968**, lista "Makima Project")
**Input**: Perguntar à Akane "quais sessões do filme X?" e receber os horários nos cinemas favoritos de São Paulo (cinema, horário, sala, idioma/formato, link de compra), por chat (Hermes/claude.ai), API do webapp e CLI. Tudo dentro da Makima — **sem n8n e sem container novo**.

---

## Decisões já tomadas

| Decisão | Escolha | Por quê |
|---|---|---|
| Onde mora | `agents/akane/showtimes/` + tools MCP + rota no webapp + CLI | O repo já tem FastAPI, host MCP e scheduler; serviço separado duplicaria infraestrutura |
| Cidade | São Paulo, `city_id = 1` (confirmado na F0) | Cidade do usuário |
| Cinemas favoritos | Tabela Postgres `akane_cinemas` | Editável pelo chat ("adiciona o Cinemark Eldorado") |
| Fonte primária | API pública da Ingresso.com (sem autenticação) | Cobre as redes grandes de SP; confirmado com resposta real na F0 |
| Fallback | Interface `ShowtimeSource` + stub SerpApi desligado | Preparado, sem custo nem dependência agora |
| Tela no webapp | Fora do escopo | Fatia futura; a rota já nasce pronta |

## Resultado da F0 (reconhecimento, 15/12/2026)

- `GET https://api-content.ingresso.com/v0/states` → cidades (`id`, `name`, `timeZone`). SP = `"1"`.
- `GET /v0/theaters/city/1?partnership=home` → 49 cinemas (`id`, `name`, `corporation`, `neighborhood`, `properties.hasSession`).
- `GET /v0/sessions/city/1/theater/{id}?partnership=home&date=YYYY-MM-DD` → um dia (~54 KB). **Sem `date` devolve ~23 dias (~1 MB): sempre enviar `date`.**
- Estrutura: `[dia] → movies[] → rooms[] → sessions[]`; sessão tem `time`, `room`, `type[]` (ex.: `["3D","XD","Legendado"]`), `price`, `siteURL` (checkout), `enabled`, `blockMessage`, `realDate`.
- Pegadinhas: (1) sessão `00:01` do dia 15 é, na verdade, 16/12 — usar `realDate`; (2) `enabled=false` = lotada; (3) `originalTitle` ajuda a casar com o TMDB da watchlist.
- Fixture real enxuta: `tests/agents/akane/fixtures/ingresso_sessions.json` (Cinemark Eldorado, 15/12).

---

## User Scenarios & Testing

### User Story 1 — Perguntar as sessões de um filme (Priority: P1)

Pergunto ao Hermes ou ao claude.ai "quais sessões de Duna hoje depois das 18h?" e recebo só as sessões que batem, ordenadas por horário.

**Independent Test**: `python -m scripts.akane_sessoes --filme "duna" --depois-de 18:00 --json` devolve apenas sessões com horário ≥ 18:00 de filmes cujo título contém "duna" (sem acento/caixa), nos cinemas favoritos ativos.

**Acceptance Scenarios**:
1. **Given** o filme "Duna: Parte Dois" em cartaz, **When** busco `filme="DUNA"` ou `"dúna"`, **Then** ele é encontrado (match parcial, sem acento, sem caixa; título local e original).
2. **Given** `data` omitida, **When** busco, **Then** vale o dia de hoje em America/Sao_Paulo (nunca o do servidor UTC) e sessões que já passaram ficam de fora.
3. **Given** uma sessão `00:01` listada no dia 15 mas com `realDate` 16/12, **When** busco o dia 15, **Then** ela aparece com `data=2026-12-16` e `horario=00:01` (madrugada seguinte), nunca como 00:01 do dia 15.
4. **Given** `cinemas=["eldorado"]`, **When** busco, **Then** só esse cinema é consultado (apelido ou nome parcial); vazio = todos os favoritos ativos.
5. **Given** um cinema que falha (timeout, 5xx, schema inesperado), **When** busco, **Then** os outros respondem normalmente e `avisos` explica a falha daquele cinema.
6. **Given** uma sessão com `enabled=false`, **When** listada, **Then** vem com `disponivel=false` ("lotada") em vez de sumir.
7. **Given** a mesma busca repetida em < 30 min, **When** executo, **Then** a Ingresso.com não é chamada de novo (cache em memória).

### User Story 2 — Gerenciar cinemas favoritos pelo chat (Priority: P1)

Digo "descobre os Cinemark de SP" e "adiciona o Eldorado como `eldorado`", e a Akane cadastra.

**Independent Test**: `--descobrir "cinemark"` lista cinemas da cidade; `--adicionar 409 --alias eldorado` grava em `akane_cinemas`; `listar_cinemas_favoritos` o devolve.

**Acceptance Scenarios**:
1. **Given** a busca "cinemark", **When** descubro, **Then** vejo `id`, nome e bairro; cinemas sem sessão (`hasSession=false`) são sinalizados.
2. **Given** um cinema já cadastrado, **When** adiciono de novo, **Then** nada duplica (`UNIQUE(source, external_id)`).
3. **Given** um cinema adicionado, **When** olho `movie_watch_locations`, **Then** existe um local do tipo cinema com esse nome (o diário já sai com o lugar certo).

### User Story 3 — O que da minha watchlist está passando? (Priority: P2)

Pergunto "o que da minha lista está em cartaz?" e a Akane cruza a programação dos favoritos com os filmes em status watchlist.

**Acceptance Scenarios**:
1. **Given** um filme na watchlist (título em inglês, vindo do TMDB) que bate com o `filme` ou o `originalTitle` da Ingresso (ano com tolerância de 1), **When** peço, **Then** ele aparece com as sessões dos próximos dias.
2. **Given** `buscar_sessoes(filme=...)` de um filme que está na biblioteca, **When** respondo, **Then** a resposta indica "está na sua watchlist".

### User Story 6 — Sessões perto de onde estou (Priority: P2)

Digo "estou na região da Paulista" (ou compartilho a localização) e vejo o que passa nos cinemas por perto, mesmo os que não são favoritos.

**Acceptance Scenarios**:
1. **Given** `perto_de="região da Paulista"`, **When** busco, **Then** o centro é a Av. Paulista (casando nome/endereço dos cinemas, não o bairro "Jardim Paulista") e a resposta lista os cinemas num raio (padrão 3 km) com `distancia_km`.
2. **Given** `latitude`/`longitude`, **When** busco, **Then** elas valem direto, sem texto.
3. **Given** coordenadas erradas na fonte (longitude sem sinal, latitude de outra cidade), **When** calculo distâncias, **Then** o sinal é corrigido e o outlier é descartado, sem distorcer o centro.
4. **Given** um lugar que não existe no mapa dos cinemas, **When** busco, **Then** erro com `hint` pedindo bairro/avenida com cinema ou a localização.
5. Limite assumido: só sessões; sem trânsito, lotação ou rotas; sem geocodificador externo.

### User Story 4 — Aviso "entrou em cartaz" (Priority: P2)

Recebo um aviso na Central de Avisos quando um filme da minha watchlist ganha sessões nos meus cinemas.

**Acceptance Scenarios**:
1. **Given** o job `akane_em_cartaz` (diário ~10h SP), **When** um filme da watchlist aparece pela primeira vez nos próximos 7 dias, **Then** um aviso do tipo `akane_em_cartaz` é gravado e enviado.
2. **Given** o job roda duas vezes seguidas, **When** nada mudou, **Then** o segundo não repete o aviso (`akane_showtime_alerts`, `UNIQUE(movie_id)`).
3. **Given** o filme saiu de cartaz há mais de 30 dias e voltou, **Then** um novo aviso é permitido.

### User Story 5 — Lembrete da sessão escolhida (Priority: P3)

Digo "agenda a das 20h45 do Eldorado" e a Kaguya cria uma tarefa com data/hora, cinema, sala e link de compra.

**Acceptance Scenarios**:
1. **Given** um `sessao_ref` devolvido por `buscar_sessoes`, **When** chamo `agendar_sessao`, **Then** nasce uma tarefa `type=event` na Kaguya com o horário correto em UTC-3 e o link na descrição.
2. **Given** um `sessao_ref` expirado do cache, **When** chamo, **Then** recebo erro claro com `hint` ("busque as sessões de novo").

---

## Edge Cases

- **Resposta fora do esperado / campos ausentes**: parser usa `.get()`; sessão sem horário é descartada; cinema inteiro quebrado vira aviso.
- **Filme não encontrado**: `ok=true`, `sessoes=[]`, com `avisos` dizendo em quantos cinemas buscou.
- **Nenhum cinema favorito cadastrado**: erro amigável orientando a usar `descobrir_cinemas`.
- **Dois filmes casam com a busca** ("Duna" e "Duna: Parte Dois"): devolve ambos, agrupados pelo título oficial.
- **Data inválida / `hora_minima` inválida**: erro de validação com `hint` do formato.
- **Fuso**: nunca `date.today()`/`CURRENT_DATE`; sempre America/Sao_Paulo (regra global do repo).
- **Ingresso.com fora do ar**: avisos por cinema; nenhuma exceção sobe para o chat.

## Requirements

- **FR-001** Pacote `agents/akane/showtimes/` com motor puro (`text`, `filters`, `models`) sem rede nem banco, 100% testável.
- **FR-002** `IngressoSource` com `requests`, User-Agent de navegador, timeout 10 s, 2 retries com backoff, sempre com `date=`.
- **FR-003** Interface `ShowtimeSource` + registro de fontes; `SerpApiSource` apenas stub desligado.
- **FR-004** Cache em memória por `(fonte, cinema, data)`, TTL 30 min.
- **FR-005** Tabela `akane_cinemas` (`source`, `external_id`, `city_id`, `name`, `alias`, `chain`, `active`, `UNIQUE(source, external_id)`), schema idempotente em `schema_pg.sql`.
- **FR-006** Saída padronizada: `{ok, data, sessoes:[{cinema, filme, horario, sala, idioma_formato, link_compra, disponivel, preco, sessao_ref}], avisos:[]}`.
- **FR-007** Tools MCP em `agents/akane/toolset.py` (`buscar_sessoes`, `em_cartaz_da_watchlist`, `agendar_sessao`, `listar_cinemas_favoritos`, `descobrir_cinemas`, `adicionar_cinema_favorito`, `remover_cinema_favorito`) seguindo a regra da spec 081 (retorno enxuto, erro com `hint`).
- **FR-008** Rota `GET /api/movies/sessoes` (`require_user`) e CLI `scripts/akane_sessoes.py`.
- **FR-009** Job `akane_em_cartaz` no `scheduler/`, kind `akane_em_cartaz` na Central de Avisos, tabela `akane_showtime_alerts`.
- **FR-010** Skills do Hermes e do claude.ai atualizadas; `AGENTS.md` da Akane documenta como descobrir `city_id`/`theater_id`.
- **FR-011** Código comentado em português para iniciante, docstrings Google Style, doctest nos utilitários puros.

## Fora do escopo (futuro)

Tela de sessões no webapp · lançar o ingresso na Nami · preços/comparativo · fonte SerpApi/Playwright ativa · cinemas fora da Ingresso.com.

## Success Criteria

- **SC-001** Pergunta "sessões de X hoje depois das 18h" respondida pelo Hermes em < 5 s com cache frio e < 1 s com cache quente.
- **SC-002** `pytest tests/agents/akane -q` verde, incluindo fuso SP após 21h e sessão de madrugada.
- **SC-003** Falha simulada em 1 de 3 cinemas não impede a resposta dos outros 2.
- **SC-004** Rodar o job duas vezes não duplica avisos.
