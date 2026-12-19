# Data Model — Maomao (Spec 084)

**Database**: PostgreSQL (driver síncrono `psycopg2-binary` via `agents/db.py`)  
**Schema file**: `agents/maomao/schema_pg.sql`  
**Migration script**: `scripts/migrate_maomao.py` (idempotente com `CREATE TABLE IF NOT EXISTS`)

---

## 1. Fatia 1 — Núcleo Diário

### `maomao_daily_state`
Estado diário do intestino e fallback opcional de contexto (quando não houver entrada na Violet).

| Coluna | Tipo | Constraints / Default | Descrição |
|---|---|---|---|
| `day` | `DATE` | `PRIMARY KEY` | Data local (`America/Sao_Paulo`) |
| `gut_state` | `TEXT` | `NOT NULL DEFAULT 'estavel' CHECK (gut_state IN ('estavel', 'sensivel', 'crise'))` | Fase do intestino no dia |
| `sleep_quality` | `SMALLINT` | `CHECK (sleep_quality BETWEEN 1 AND 3)` | Fallback opcional se ausente na Violet (`1=ruim, 2=ok, 3=bom`) |
| `stress_level` | `SMALLINT` | `CHECK (stress_level BETWEEN 1 AND 3)` | Fallback opcional (`1=baixo, 2=medio, 3=alto`) |
| `fatigue_level` | `SMALLINT` | `CHECK (fatigue_level BETWEEN 1 AND 3)` | Fallback opcional (`1=baixo, 2=medio, 3=alto`) |
| `notes` | `TEXT` | `DEFAULT ''` | Observação livre opcional |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | Última atualização |

### `maomao_photos`
Metadados de fotos privadas armazenadas no GCS (padrão de `kurisu_attachments`, sem URL pública).

| Coluna | Tipo | Constraints / Default | Descrição |
|---|---|---|---|
| `id` | `UUID` | `PRIMARY KEY DEFAULT gen_random_uuid()` | Identificador usado em `GET /api/maomao/photos/{id}` |
| `sha256` | `TEXT` | `NOT NULL UNIQUE` | Deduplicação de conteúdo binário |
| `gcs_path` | `TEXT` | `NOT NULL` | Caminho no bucket (`maomao/fotos/YYYY/MM/<uuid>.<ext>`) |
| `mime_type` | `TEXT` | `NOT NULL` | Validado por magic bytes (`image/jpeg`, `image/png`, `image/webp`, `image/avif`) |
| `size_bytes` | `INTEGER` | `NOT NULL` | Tamanho em bytes (máx. 20 MB) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | Data de upload |

### `maomao_meals`
Blocos planejados e refeições registradas (Webapp ou Hermes).

| Coluna | Tipo | Constraints / Default | Descrição |
|---|---|---|---|
| `id` | `SERIAL` | `PRIMARY KEY` | ID da refeição/bloco |
| `day` | `DATE` | `NOT NULL` | Data local |
| `block` | `TEXT` | `NOT NULL CHECK (block IN ('cafe_manha', 'almoco', 'cafe_tarde', 'janta', 'pequena_dose'))` | Bloco do dia |
| `status` | `TEXT` | `NOT NULL DEFAULT 'planejado' CHECK (status IN ('planejado', 'consumido', 'resgate', 'pulado'))` | Estado do bloco |
| `title` | `TEXT` | `NOT NULL DEFAULT ''` | Nome curto do prato ou combinação |
| `portion_eaten` | `TEXT` | `CHECK (portion_eaten IN ('tudo', 'metade', 'poucas_garfadas', 'nao_consegui'))` | Proporção consumida sem culpa |
| `source` | `TEXT` | `NOT NULL DEFAULT 'webapp' CHECK (source IN ('webapp', 'hermes'))` | Canal de origem |
| `photo_id` | `UUID` | `REFERENCES maomao_photos(id) ON DELETE SET NULL` | Foto opcional do prato |
| `vision_json` | `JSONB` | `DEFAULT '{}'::jsonb` | Leitura Gemini Vision (`foods`, `texture_prep`, `nutrient_groups`, `confidence`, `summary`) |
| `emotion_chips` | `TEXT[]` | `NOT NULL DEFAULT '{}'` | Chips opcionais de apetite/emoção |
| `digestive_feedback` | `TEXT` | `CHECK (digestive_feedback IN ('caiu_bem', 'desconforto_leve', 'dor'))` | Retorno opcional horas depois |
| `recipe_ids` | `INTEGER[]` | `NOT NULL DEFAULT '{}'` | (Fatia 2) Referências opcionais às receitas/blocos usados |
| `notes` | `TEXT` | `DEFAULT ''` | Nota livre opcional |
| `eaten_at` | `TIMESTAMPTZ` | `DEFAULT NOW()` | Horário real da refeição (usado na Janela de Apetite) |
| `deleted` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Soft delete |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | Criação |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | Atualização |

**Índices**: `idx_maomao_meals_day` em `(day, block) WHERE NOT deleted`; `idx_maomao_meals_eaten_at` em `(eaten_at DESC) WHERE NOT deleted`.

### `maomao_symptoms`
Registro independente de sintomas intestinais (desvinculado de refeições, conforme orientação da nutricionista).

| Coluna | Tipo | Constraints / Default | Descrição |
|---|---|---|---|
| `id` | `SERIAL` | `PRIMARY KEY` | ID do registro |
| `day` | `DATE` | `NOT NULL` | Data local |
| `recorded_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | Momento do sintoma |
| `gases` | `SMALLINT` | `CHECK (gases BETWEEN 0 AND 3)` | `0=ausente, 1=leve, 2=moderado, 3=intenso` |
| `distensao` | `SMALLINT` | `CHECK (distensao BETWEEN 0 AND 3)` | Distensão abdominal (`0..3`) |
| `dor` | `SMALLINT` | `CHECK (dor BETWEEN 0 AND 3)` | Dor abdominal (`0..3`) |
| `frequencia` | `SMALLINT` | `CHECK (frequencia >= 0)` | Número de evacuações / idas ao banheiro |
| `consistencia` | `TEXT` | `CHECK (consistencia IN ('dura', 'normal', 'pastosa', 'liquida'))` | Consistência simplificada |
| `source` | `TEXT` | `NOT NULL DEFAULT 'webapp' CHECK (source IN ('webapp', 'hermes'))` | Canal de origem |
| `notes` | `TEXT` | `DEFAULT ''` | Observação livre |
| `deleted` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Soft delete |

**Índice**: `idx_maomao_symptoms_day` em `(day DESC, recorded_at DESC) WHERE NOT deleted`.

### `maomao_supplements` & `maomao_supplement_logs`
Lista configurável de suplementação + histórico de tomadas (sem streaks).

| Tabela / Coluna | Tipo | Constraints / Default | Descrição |
|---|---|---|---|
| `maomao_supplements.id` | `SERIAL` | `PRIMARY KEY` | ID do suplemento |
| `maomao_supplements.name` | `TEXT` | `NOT NULL` | Ex.: "Vitamina D", "B12", "Modulen" |
| `maomao_supplements.dose_note` | `TEXT` | `DEFAULT ''` | Ex.: "1 cápsula", "200ml" |
| `maomao_supplements.suggested_block` | `TEXT` | `CHECK (suggested_block IN ('cafe_manha', 'almoco', 'cafe_tarde', 'janta', 'qualquer'))` | Bloco sugerido |
| `maomao_supplements.reminder_time` | `TIME` | `NULL` | Horário opcional de lembrete pelo Hermes |
| `maomao_supplements.active` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | Ativo/arquivado |
| `maomao_supplement_logs.id` | `SERIAL` | `PRIMARY KEY` | ID do log |
| `maomao_supplement_logs.supplement_id` | `INTEGER` | `NOT NULL REFERENCES maomao_supplements(id) ON DELETE CASCADE` | FK suplemento |
| `maomao_supplement_logs.day` | `DATE` | `NOT NULL` | Data local |
| `maomao_supplement_logs.taken_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | Horário da confirmação |
| `maomao_supplement_reminders` | tabela | `PRIMARY KEY (supplement_id, day)` + `sent_at TIMESTAMPTZ` | Controle anti-duplicação do scheduler (separado do log de "tomei": uma linha no log significa que tomou) |

**Constraint**: `UNIQUE (supplement_id, day)` em `maomao_supplement_logs` para toggle idempotente de 1 toque.

### `maomao_bottles`, `maomao_hydration_logs` & `maomao_weight_logs`
Garrafas cadastradas pelo usuário e registros avulsos e opcionais, **sem meta** associada.

| Tabela / Coluna | Tipo | Constraints / Default | Descrição |
|---|---|---|---|
| `maomao_bottles.id` | `SERIAL` | `PRIMARY KEY` | ID da garrafa |
| `maomao_bottles.name` | `TEXT` | `NOT NULL DEFAULT ''` | Nome opcional (ex.: "Grande", "Térmica") |
| `maomao_bottles.volume_ml` | `INTEGER` | `NOT NULL CHECK (volume_ml BETWEEN 50 AND 5000)` | Tamanho (ex.: 1000, 600) |
| `maomao_bottles.active` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | Arquivar sem perder histórico |
| `maomao_hydration_logs.id` | `SERIAL` | `PRIMARY KEY` | ID |
| `maomao_hydration_logs.bottle_id` | `INTEGER` | `REFERENCES maomao_bottles(id) ON DELETE SET NULL` | Garrafa usada (NULL = volume livre) |
| `maomao_hydration_logs.quantity` | `NUMERIC(3,2)` | `NOT NULL DEFAULT 1 CHECK (quantity > 0 AND quantity <= 5)` | Nº de garrafas (1, 0.5, 2…) |
| `maomao_hydration_logs.day` | `DATE` | `NOT NULL` | Data local |
| `maomao_hydration_logs.volume_ml` | `INTEGER` | `NOT NULL CHECK (volume_ml BETWEEN 1 AND 5000)` | Volume efetivo gravado no registro (`bottle.volume_ml × quantity`, ou o volume livre); fica fixo mesmo se a garrafa for editada depois |
| `maomao_hydration_logs.kind` | `TEXT` | `NOT NULL DEFAULT 'agua' CHECK (kind IN ('agua', 'caldo', 'shake', 'cha', 'outro'))` | Tipo de líquido (nutritivos contam como hidratação) |
| `maomao_hydration_logs.source` | `TEXT` | `NOT NULL DEFAULT 'webapp' CHECK (source IN ('webapp', 'hermes'))` | Canal |
| `maomao_hydration_logs.recorded_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | Momento |
| `maomao_hydration_logs.deleted` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Soft delete (desfazer toque errado) |
| `maomao_weight_logs.id` | `SERIAL` | `PRIMARY KEY` | ID |
| `maomao_weight_logs.day` | `DATE` | `NOT NULL` | Data local |
| `maomao_weight_logs.weight_kg` | `NUMERIC(5,2)` | `NOT NULL CHECK (weight_kg BETWEEN 20 AND 400)` | Peso em kg |
| `maomao_weight_logs.source` | `TEXT` | `NOT NULL DEFAULT 'webapp' CHECK (source IN ('webapp', 'hermes'))` | Canal |
| `maomao_weight_logs.notes` | `TEXT` | `DEFAULT ''` | Observação livre |
| `maomao_weight_logs.deleted` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Soft delete |

**Índices**: `idx_maomao_bottles_active` em `(id) WHERE active`; `idx_maomao_hydration_day` em `(day) WHERE NOT deleted`; `idx_maomao_weight_day` em `(day DESC) WHERE NOT deleted`.

---

## 2. Fatia 2 — Marmitas Modulares e Receitas

### `maomao_recipes`
Catálogo de receitas, preparos modulares e opções de Resgate de Apetite Zero.

| Coluna | Tipo | Constraints / Default | Descrição |
|---|---|---|---|
| `id` | `SERIAL` | `PRIMARY KEY` | ID da receita/preparo |
| `name` | `TEXT` | `NOT NULL` | Ex.: "Carne de panela com cenoura" |
| `category` | `TEXT` | `NOT NULL CHECK (category IN ('carboidrato', 'proteina', 'legume_complemento', 'prato_completo', 'resgate'))` | Categoria modular |
| `digestibility_tags` | `TEXT[]` | `NOT NULL DEFAULT '{}'` | `segura_crise`, `macia`, `alta_densidade`, `dias_estaveis` |
| `prep_energy` | `TEXT` | `NOT NULL DEFAULT 'rapida' CHECK (prep_energy IN ('zero_esforco', 'rapida', 'fim_de_semana'))` | Energia necessária |
| `flavor_pref` | `TEXT` | `DEFAULT ''` | Preferência de sabor (retorno da nutri) |
| `texture_note` | `TEXT` | `DEFAULT ''` | Textura percebida (retorno da nutri) |
| `thaw_acceptance` | `TEXT` | `CHECK (thaw_acceptance IN ('otima', 'boa', 'melhor_fresco', 'nao_testado'))` | Aceitação pós-descongelamento |
| `sensitive_adaptation` | `TEXT` | `DEFAULT ''` | Nota de Modo Sensível |
| `is_safe_food` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Prateleira de Comida Segura |
| `is_lifesaver_kit` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Entra no Kit Salva-Vidas (Nami) |
| `ingredients` | `JSONB` | `NOT NULL DEFAULT '[]'::jsonb` | Lista estruturada `[{name, qty, unit}]` |
| `steps` | `TEXT[]` | `NOT NULL DEFAULT '{}'` | Passos para Modo Cozinha |
| `servings_base` | `NUMERIC(4,1)` | `NOT NULL DEFAULT 1.0` | Porções base (para escala 0.5x–4x) |
| `deleted` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Soft delete |

### `maomao_freezer_stock`
Estoque leve de porções/cubos congelados (formas de silicone).

| Coluna | Tipo | Constraints / Default | Descrição |
|---|---|---|---|
| `id` | `SERIAL` | `PRIMARY KEY` | ID do lote |
| `recipe_id` | `INTEGER` | `NOT NULL REFERENCES maomao_recipes(id) ON DELETE CASCADE` | Preparo modular |
| `portions_available` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (portions_available >= 0)` | Porções/cubos restantes |
| `low_threshold` | `INTEGER` | `NOT NULL DEFAULT 2` | Limiar para aviso suave |
| `prepared_at` | `DATE` | `NOT NULL DEFAULT ((NOW() AT TIME ZONE 'America/Sao_Paulo')::date)` | Data local do preparo |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | Última movimentação |

---

## 3. Regras de Validação e Transições

- **Proporção consumida**: qualquer registro com `status IN ('consumido', 'resgate')` e `portion_eaten IN ('tudo', 'metade', 'poucas_garfadas')` conta como **bloco nutrido** no Termômetro Gentil.
- **Baixa automática de freezer**: ao transicionar uma refeição `planejado` → `consumido` vinculada a `recipe_ids` com estoque positivo em `maomao_freezer_stock`, decrementa `portions_available` em 1 (piso 0, nunca bloqueia o registro).
- **Análise anti-fobia alimentar**: `models_pure.py` nunca classifica um alimento como gatilho se o sintoma ocorreu em dia `crise`/`sensivel`, ou com `estresse = 3`, `sono = 1` ou `cansaco = 3` (seja da Violet ou do fallback local).
- **Hidratação e peso**: nunca geram meta, percentual, comparação com ideal, cor de alerta ou lembrete diário; o total do dia é só um número neutro. Variação de peso não gera mensagem automática.
- **Experimentos Semanais**: não há tabela duplicada na Maomao — utiliza `experiments` da Kaguya filtrados pelo projeto Kaguya "Nutrição" (`project_id`).
