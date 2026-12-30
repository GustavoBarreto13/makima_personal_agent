# Data Model

## Estado no navegador

| Chave | Conteúdo |
|---|---|
| `ds:collection:<tela>` | filtros, agrupar e ordenar (já existe, formato igual) |
| `ds:prefs:filters.<agente>` | `{open}`: painel aberto ou fechado |
| `kaguya:filter-extra:<tela>` | `{ rules, subs, saved }`: regras avançadas, "Mostrar subtarefas" e o filtro salvo em uso |

## Tradução do filtro rápido para filtro salvo

| Filtro | Regra salva |
|---|---|
| Lista, Grupo, Tipo | `in` / `not_in` |
| Prioridade, Vencimento, Status, Onde | grupo OU com uma condição por opção |
| Etiquetas | grupo OU de `has`; em "todas, menos", grupo E de `not_has` |
| Meu Dia, Recorrentes, Bloqueadas, Com notas, Com subtarefas | condição sim/não |
| Regras avançadas | grupo aninhado, como foi montado |

Vencimento usa datas relativas (`today`, `tomorrow`, `7d`), para o filtro salvo não envelhecer. "Sem grupo" não tem regra equivalente: a tela avisa que ficaram de fora.

## Regra do Meu Dia

`my_day = sim` passa a ser "está no Meu Dia **de hoje**" (São Paulo), no cliente e no servidor.
