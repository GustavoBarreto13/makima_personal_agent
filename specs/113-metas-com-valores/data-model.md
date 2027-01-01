# Modelo de dados

Tudo em `agents/kaguya/schema_tasks_pg.sql`, podendo rodar mais de uma vez. Nenhum dado é convertido ou apagado.

## `goals` (colunas novas)

| Coluna | Tipo | Para quê |
|---|---|---|
| `value_area` | TEXT | uma das 12 chaves da Avaliação dos Valores; vazio = sem ligação |
| `about_health` | BOOLEAN | resposta a "é sobre saúde?"; vazio = não perguntado |
| `weekly_target` | SMALLINT 1–7 | dias por semana |
| `weekly_current` | SMALLINT 0–7 | quanto já faz hoje |
| `minimum_text` | TEXT | a versão mínima |
| `starter_text` | TEXT | o começo de 2 minutos |
| `obstacle_text` | TEXT | "se travar, então" |
| `deleted_at` | TIMESTAMPTZ | lixeira |

- `status` aceita também `draft` (rascunho). Só `active` entra em resumos e contagens.
- `outcome` aceita também `let_go`. Os valores antigos continuam válidos no banco, mas deixam de ser oferecidos.
- `life_area` (texto livre) continua nas metas antigas e sai do formulário novo.
- **É de saúde** quando `value_area = 'saude'` ou `about_health` é verdadeiro.

Regras: só o texto da meta é obrigatório, e é gravado exatamente como foi digitado. Área fora das 12 é recusada.

## `goal_logs` (nova)

| Coluna | Tipo | |
|---|---|---|
| `goal_id` | INTEGER | meta, apagado junto |
| `done_on` | DATE | dia em São Paulo, nunca futuro |
| `kind` | TEXT | `normal` ou `minimum` |
| `created_at` | TIMESTAMPTZ | |

Chave: `goal_id` + `done_on`. No mesmo dia, `normal` substitui `minimum`, nunca o contrário.

## `goal_weeks` (nova)

| Coluna | Tipo | |
|---|---|---|
| `goal_id` | INTEGER | meta |
| `week_start` | DATE | segunda-feira |
| `hard` | BOOLEAN | semana difícil |
| `note` | TEXT | o que atrapalhou, opcional |

Chave: `goal_id` + `week_start`. Só a semana atual e a anterior podem mudar.

## `goal_reviews` (nova)

| Coluna | Tipo | |
|---|---|---|
| `id` | SERIAL | |
| `goal_id` | INTEGER | meta |
| `feels_good` | BOOLEAN | "está te fazendo bem?", opcional |
| `note` | TEXT | opcional |
| `decision` | TEXT | `continue`, `change`, `let_go`; vazio = dispensada |
| `previous` | JSONB | situação, prazo e desfecho de antes, para o Desfazer |
| `created_at` | TIMESTAMPTZ | |

O convite aparece um mês depois da última linha (ou da criação) e quando o prazo chega. Dispensar também grava uma linha.

## `tiny_experiments` (colunas novas)

| Coluna | Tipo | Para quê |
|---|---|---|
| `about_health` | BOOLEAN | igual à meta |
| `review_surprise` | TEXT | o que surpreendeu |
| `review_compare` | TEXT | `better`, `same`, `worse` |
| `ai_reading` | JSONB | a leitura pedida, com a data |
| `closed_on` | DATE | dia do encerramento |
| `close_snapshot` | JSONB | estado de antes, para reabrir |
| `invite_dismissed_at` | TIMESTAMPTZ | convite dispensado |

- `review` continua guardando "o que aprendi" e deixa de ser obrigatório.
- `verdict` não muda no banco: `persist` = Continuar, `pivot` = Mudar, `pause` = Deixar ir.
- É de saúde quando `about_health` é verdadeiro ou a meta ligada é de saúde.

## Estados

```text
Meta:         draft → active → closed (let_go)      Desfazer volta um passo
Experimento:  active ⇄ paused → completed           reabrir volta ao que era
```

## Calculado na leitura, nunca gravado

- **Semana**: feitos, ritmo, difícil, cuidada.
- **Total feito** desde o começo.
- **Convite de revisão**: nenhum, do mês ou do prazo.
- **Análise do experimento**: vezes feitas, dias que valeram, sensação por dia, anotações, algo a observar.
