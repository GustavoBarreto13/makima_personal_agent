# Modelo de dados: Widgets

Nenhuma tabela nova no servidor. Tudo abaixo fica no aparelho, em `WidgetStore`.

## Configuração da instância (`cfg_<id>`, existente, ampliada)

| Campo | Valores | Padrão para quem já existe |
|---|---|---|
| `theme` | `auto`, `light`, `dark` | `auto` |
| `transparency` | 0 a 60 | 0 |
| `private` | sim ou não | valor atual de "modo discreto" |
| `sort` | `manual`, `priority`, `time` | ordem atual |
| `filters` | lista, etiqueta, filtro salvo, prioridade, data, espaço | a fonte já escolhida |
| `view` | Tarefas: `day`, `list`. Agenda: `list`, `month` | `list` |
| `buttons` | Captura: até 4 | texto, tarefa, gasto, nota |
| `target` | obra fixada | vazio |
| `open` | grupos abertos em Tarefas | só o primeiro |

Campo ausente recebe o padrão. A opção antiga de mostrar atrasadas na Agenda deixa de ter efeito. Nenhuma configuração antiga é regravada na atualização.

## Ação do widget (`actions`, até 50 já enviadas, por 7 dias; as que esperam envio não têm limite)

| Campo | O que é |
|---|---|
| `id` | Também é a chave de reenvio. A volta usa `<id>-undo` |
| `kind`, `ref` | O que foi feito (`task`, `habit`, `habit_off`) e em qual item. O endereço de ida e o de volta saem daqui |
| `label` | Nome do item; vazio se a instância é privada |
| `day`, `at` | Dia (São Paulo) e instante do toque |
| `state` | `sending`, `done`, `failed`, `undone` |
| `tried` | O pedido já saiu alguma vez. Sem isto, desfazer só cancela, sem mandar a volta |
| `undoWaiting` | A volta ainda espera envio |
| `touchedAt`, `settledAt` | Último toque e hora da resposta. Definem os 60 segundos do Desfazer e se o dado guardado já inclui a ação |
| `message` | O motivo, quando o servidor recusa |

**A resposta do servidor nunca é alterada.** As ações são aplicadas por cima dela na hora de desenhar (`applyActions`), por isso desfazer ou receber uma recusa não precisa de cópia do estado anterior. O código está em `WidgetLog.kt`; a configuração, em `WidgetConfig.kt`.

```text
toque ──▶ sending ──ok──▶ done ──desfazer──▶ undone
             ├──sem internet──▶ continua em sending e tenta depois
             └──recusado──▶ failed (a ação deixa de ser aplicada e o item volta)
```

O widget já mostra o resultado em `sending`. Desfazer nesse estado cancela o envio ou, se ele já saiu, envia a volta em seguida. Ações do mesmo item saem na ordem em que foram feitas.

## Modelo (`webapp/frontend/src/widgets/catalog.ts`)

`id`, `name`, `purpose`, `group` (`organizar`, `lazer`, `agente`), `agent`, `sizes`, `actions`, `minVersion` do app. O `id` é o mesmo em `WidgetCatalog.kt`.

## Conteúdo por agente (widget Agente, em espera)

| Agente | Mostra | Em modo privado |
|---|---|---|
| Komi | Próximos aniversários ou pessoas escolhidas | Quantidade |
| Lucy | Quantidade de importantes | Igual |
| Yato | Dias até a viagem ou próxima atividade | "Viagem em breve" |
| Akane | Próxima sessão de cinema | "Sessão marcada" |
| Marin, Mai | Próximo episódio ou lançamento | Quantidade |
| Frieren, Futaba | Leitura ou jogo atual | "Continuar" |
| Personagem | Retrato que já existe no app | Igual |

## Widget da Maomao

| Campo | Valores |
|---|---|
| `blocks[]` | `{ block, state }`, com `block` igual ao da Maomao (`cafe_manha`, `almoco`, `cafe_tarde`, `janta`) e `state` `open`, `planned` ou `noted` |
| `water_ml` | Total do dia, sem meta |
| `bottles[]` | `{ id, volume_ml }`. Sem garrafa cadastrada, o botão abre "Outro volume" no app |
| `asking` | Só no aparelho: refeição com a pergunta aberta, até 30 segundos |

As opções são `tudo`, `metade` ("Boa parte") e `poucas_garfadas` ("Umas garfadas"). `cafe_tarde` aparece como "Lanche".

A Violet não tem conteúdo em widget: é só um botão da Captura rápida.
