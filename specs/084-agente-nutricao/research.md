# Research & Discovery — Maomao (Spec 084)

**Feature**: Maomao — Agente de Nutrição & Cuidado Alimentar (`084-agente-nutricao`)  
**Date**: 2026-12-18  
**Status**: Complete (Phase 0)

---

## 1. Descoberta Clínica & Psicogastroenterologia (Crohn + Subalimentação)

Quase todos os aplicativos de nutrição assumem restrição/emagrecimento. Para **Doença de Crohn + subalimentação (comer pouco)**, a psicogastroenterologia aponta 4 mecanismos centrais que guiam o produto:

1. **Medo Condicionado da Comida (*Food Fear*):** dor/urgência prévia faz o cérebro registrar o ato de comer como ameaça, gerando ansiedade antecipatória que desliga o apetite.
2. **Falta de Apetite e Fadiga Autoimune:** citocinas inflamatórias suprimem a fome e drenam energia; se decidir e cozinhar exigir esforço na hora da refeição, ela é pulada.
3. **Armadilha da Lista Cada Vez Menor (*Safe Foods* encolhendo):** cortar alimentos por medo aumenta monotonia, desnutrição e culpa.
4. **Risco de Hipervigilância em Trackers Tradicionais:** culpar um alimento isolado por um sintoma ignora que estresse, sono ruim ou fase inflamatória disparam sintomas até com comida segura.

### Referências Combinadas

| Referência | O que aproveitamos | Adaptação na Maomao |
|---|---|---|
| **My IBD Care / FlareCare** | Consciência de fase (`Estável` / `Sensível` / `Crise`) | Adapta sugestões e expectativas ao estado do intestino sem criar fobia alimentar. |
| **Ate Food Journal** | Foto em 3 segundos, sem contagem obsessiva | Poupa energia nos dias de fadiga e constrói galeria positiva do que deu certo. |
| **Recovery Record (TCC)** | Check-in emocional, ansiedade antes/depois, acolhimento | Fluxo "Tá difícil comer agora", respiração 60s e "Regra das 3 colheradas". |
| **Plan to Eat / Paprika** | Planejamento em blocos, *meal prep* modular e lista de compras | Marmitas modulares congeladas em formas de silicone + integração direta com a Nami. |

### Retorno Validado pela Nutricionista (2026-12-18)

- **Sintomas independentes das refeições:** registrar `gases`, `distensão`, `dor`, `frequência` e `consistência` de forma avulsa/diária.
- **Análise multifatorial:** cruzar sintomas com `estresse`, `sono`, `cansaço` e `regularidade alimentar`, sem atribuir desconforto automaticamente a um alimento.
- **Lembrete de suplementação:** consumo de suplementos como lembrete leve (sem streaks).
- **Metadados sensoriais e de congelamento nas receitas:** `sabor`, `textura` e `aceitação pós-descongelamento`.
- **Experimentos semanais (*Tiny Experiments*):** testar estratégias semanalmente e avaliar o que funcionou ou precisa ser adaptado.
- **Base inicial de marmitas modulares (formas de silicone):**
  - *Carboidratos*: arroz, macarrão, purê de batata, batata-doce, mandioca, polenta, farofa (complemento).
  - *Proteínas*: frango (variações), carne de panela, carne moída, feijão carioca.
  - *Verduras/legumes incorporados*: arroz com brócolis, carne de panela com cenoura, purê de batata com abóbora, frango cozido com legumes + saladas habituais.

---

## 2. Decisões Técnicas & Padrões do Repositório

### D1 — Arquitetura do Pacote e Exposição MCP/Webapp
- **Decision:** Criar pacote autocontido `agents/maomao/` seguindo exatamente o padrão de `agents/futaba/` (`__init__.py`, `AGENTS.md` + symlinks `CLAUDE.md`/`GEMINI.md`, `schema_pg.sql`, `models_pure.py`, `tools.py`, `tools_stats.py`, `toolset.py`, `vision.py`, `attachments.py`, `bridges.py`). Registrar `maomao` em `mcp_servers/makima/registry.py` e expor fachada fina FastAPI em `webapp/backend/routers/nutrition.py` (`/api/maomao/*`).
- **Rationale:** Alinhado aos Princípios I, III e V da Constitution (`psycopg2-binary` síncrono via `agents/db.py`, sem container próprio para o agente, tools reutilizadas tanto pelo Hermes via `makima-mcp` quanto pelo Webapp).
- **Alternatives considered:** Criar serviço separado ou colocar tools dentro de `agents/journal/` — rejeitados por violarem especialização de domínio (Princípio I) e minimal footprint (Princípio V).

### D2 — Upload de Fotos Privadas (Webapp e Hermes) + Gemini Flash Vision
- **Decision:** Reaproveitar o padrão de `agents/kurisu/notes/attachments.py`: validação por magic bytes (`sniff`), dedup por `sha256`, upload para bucket privado no GCS (`MAOMAO_ATTACHMENTS_BUCKET` com fallback para `KURISU_ATTACHMENTS_BUCKET`, prefixo `maomao/fotos/`), nunca URL pública; servido pelo Webapp autenticado (`GET /api/maomao/photos/{id}`). Análise de imagem via `google-genai` (`gemini-2.5-flash`) one-shot com `response_schema` estruturado (alimentos, textura/preparo visível, grupos nutritivos, nível de confiança).
- **Rationale:** Container do Webapp não tem disco persistente; dados de saúde exigem acesso autenticado; `gemini-2.5-flash` é o modelo mandatório na Constitution e já está em uso no repo.
- **Alternatives considered:** Salvar base64 no PostgreSQL (incha o banco e lentifica backups) ou URL assinada pública de longa duração (risco de vazamento de dado de saúde).

### D3 — Canal Híbrido (Hermes + Webapp)
- **Decision:** Expor tools MCP dedicadas (`log_meal_from_photo`, `log_meal`, `log_symptom`, `set_daily_state`, `log_supplement`, `get_today_summary`, `start_difficult_meal_support`) no `makima-mcp`. No Hermes (WhatsApp/Telegram), quando o usuário envia foto de prato ou mensagem natural ("tô com gases", "tomei o suplemento"), o Hermes aciona as tools da Maomao e, para fotos, persiste a mídia via helper de anexo ou registra a leitura estruturada.
- **Rationale:** Nos dias de fadiga autoimune ou TDAH, mandar foto no WhatsApp/Telegram tem fricção quase zero; planejamento semanal, freezer, receitas e `StatsPage` funcionam melhor no Webapp.
- **Alternatives considered:** Apenas Webapp (alta fricção para foto rápida) ou apenas Hermes (ruim para visualização de 4 blocos, freezer e gráficos).

### D4 — Ponte de Contexto Multifatorial com a Violet (`agents/journal/`)
- **Decision:** Leitura read-only das tabelas do diário da Violet (emoções, nível de energia/cansaço, sono/estresse quando presentes no dia ou dia anterior) encapsulada em `agents/maomao/bridges.py`. Quando não houver entrada na Violet, `maomao_daily_state` oferece fallback opcional leve (`sono`, `estresse`, `cansaco` em escala 1–3).
- **Rationale:** Evita pedir ao usuário que digite sono/estresse duas vezes (baixa fricção) e atende diretamente a recomendação da nutricionista sem duplicar o diário da Violet.
- **Alternatives considered:** Exigir check-in obrigatório completo todo dia na Maomao (aumento de fricção e risco de abandono).

### D5 — Ponte de Compras com a Nami (`agents/nami/tools_shopping.py`)
- **Decision:** Chamar `add_shopping_items` de `agents/nami/tools_shopping.py` (documentado em `agents/maomao/AGENTS.md` como integração cross-domain explícita) a partir do consolidador semanal e do *Kit Salva-Vidas*, após etapa de checagem "Já tenho em casa" no Webapp.
- **Rationale:** Reaproveita a lista `"Mercado"` e o fechamento de compra (que lança despesa Supermercado) já maduros na Nami.
- **Alternatives considered:** Criar lista de compras própria na Maomao (duplicação desnecessária — viola Princípio V).

### D6 — Ponte de Experimentos Semanais com a Kaguya (`agents/kaguya/tools_experiments.py`)
- **Decision:** Usar `create_experiment`, `list_experiments`, `log_experiment` e `review_experiment` de `agents/kaguya/tools_experiments.py` identificados pelo projeto Kaguya "Nutrição" (`project_id`; `create_experiment` da Kaguya não tem campo de tag — T037 confirma o filtro por projeto), expondo na Maomao um card discreto de "1 experimento semanal ativo".
- **Rationale:** A Kaguya já possui infraestrutura completa de *Tiny Experiments* (spec 029); integrar evita dois motores paralelos e mantém a visão unificada da semana.
- **Alternatives considered:** Criar tabela `maomao_experiments` isolada (rejeitada pelo usuário no alinhamento `/grill-me`).

### D7 — Lembretes Leves de Suplementação (`scheduler/`)
- **Decision:** Adicionar job leve no `scheduler/` (`maomao_supplement_reminders`) que verifica suplementos ativos próximos do horário configurado e envia lembrete gentil via `scheduler/notify.py` / Hermes, com zero linguagem de cobrança ou streaks.
- **Rationale:** Segue o Princípio II (Hybrid Batch + Agentic): lembretes agendados vivem no `makima-scheduler`, não no loop conversacional.
- **Alternatives considered:** Criar cron separado dentro do Hermes (menos rastreável que o `scheduler/registry.py` central).

### D8 — Frontend & Design System v3
- **Decision:** Criar `webapp/frontend/src/pages/maomao/` usando `AppShell`, tokens `--ds-*`, paleta Verde Sálvia / Matcha (`hue: 145, chroma: 0.13`) registrada em `webapp/frontend/src/design/agents.json`, e `StatsPage` para Padrões & Consulta. Seguir `makima-design-system` na fase de implementação de UI.
- **Rationale:** Consistência visual com todo o ecossistema Makima e respeito rigoroso às regras de acessibilidade cognitiva (sem `--ds-danger` para metas/refeições, divulgação progressiva).
