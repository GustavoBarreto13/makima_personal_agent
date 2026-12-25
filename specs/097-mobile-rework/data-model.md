# Modelo de dados: Mobile Rework, uso diário

Duas tabelas novas em `webapp/backend/schema_pg.sql`, aplicadas por `scripts/setup_schemas.py` e criadas sob demanda como as do chat. Horários em `TIMESTAMPTZ`; exibição em `America/Sao_Paulo`.

## `quick_captures` (registro rápido)

| Coluna | Tipo | Regra |
|---|---|---|
| `id` | TEXT, PK | Igual ao `Idempotency-Key` do aparelho. Sem cabeçalho, o servidor gera |
| `email` | TEXT, obrigatório | Dono. Toda leitura filtra por ele |
| `kind` | TEXT | `task`, `expense`, `income` ou `note` |
| `agent` | TEXT | `kaguya`, `nami` ou `kurisu` |
| `ref_id` | TEXT, nulo | Id do item criado. Nulo enquanto `pending` |
| `summary` | TEXT | Uma linha. Para nota, só o título |
| `fields` | JSONB | Últimos campos salvos, usados para editar e detectar mudança. Para nota: título e hash do texto, nunca o texto |
| `status` | TEXT | `pending`, `saved` ou `undone` |
| `created_at` | TIMESTAMPTZ | Padrão `NOW()` |
| `undone_at` | TIMESTAMPTZ, nulo | |

Índice: `(email, created_at DESC)`. Linhas com mais de 30 dias são apagadas a cada nova gravação, como em `idempotency_keys`.

### Estados

```text
pending ──item criado──▶ saved ──desfazer──▶ undone
   │                       ▲                   │
   └──falhou: linha some   └─────refazer───────┘
```

- `pending` sem `ref_id` no reenvio: procurar item igual criado desde `created_at`. Achou, adota. Não achou, cria.
- Desfazer e refazer repetidos não mudam nada e respondem com sucesso.
- Campos atuais diferentes de `fields`: responde conflito e só segue com `force`.
- "Aguardando envio" e "falhou" existem só no aparelho, a partir da fila offline.

## `hub_pins` (fixado)

| Coluna | Tipo | Regra |
|---|---|---|
| `id` | BIGSERIAL, PK | |
| `email` | TEXT, obrigatório | Dono |
| `kind` | TEXT | `project`, `task_list`, `account`, `notebook`, `deck`, `book`, `movie`, `anime`, `series`, `game`, `trip`, `person` |
| `ref_id` | TEXT | Id no agente de origem |
| `position` | INTEGER | Ordem escolhida |
| `created_at` | TIMESTAMPTZ | Padrão `NOW()` |
| `deleted_at` | TIMESTAMPTZ, nulo | Preenchido ao remover. Restaurar limpa |

Único por `(email, kind, ref_id)`. Fixar de novo um removido o restaura. Diário e saúde não têm tipo aqui.

## No aparelho

| Chave | Conteúdo | Quando some |
|---|---|---|
| `makima:draft:<conta>:<tipo>` | Texto, campos e horário do rascunho | Ao salvar, descartar ou sair da conta |
| `makima:search-recent:<conta>` | Até 10 buscas | Ao apagar, desligar ou sair |
| `makima:nav` (só na sessão) | Último endereço e rolagem por agente | Ao fechar o app ou sair |
| `ds:prefs:quick` | Até 6 atalhos do painel | Preferência do aparelho |
| `ds:prefs:makima` (existente) | Ganha `blocks` (ordem, ocultos, recolhidos), `start`, `appsView` e `lightDay` (data) | `lightDay` de outro dia é ignorado |

`favorites` e `discreet`, já existentes em `ds:prefs:makima`, são mantidos sem conversão.

## Bloco do Hoje

`id`, posição, oculto, recolhido e estado (`loading`, `empty`, `stale`, `error`, `ok`). Ids: `agora`, `prioridades`, `compromissos`, `continuar`, `fixados`, `atencao`, `numeros`. A captura fica sempre no topo e não pode ser oculta.
