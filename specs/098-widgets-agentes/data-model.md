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

`id`, `label` (vazio se a instância é privada), `kind`, `ref`, `undoPath`, `undoBody`, `before`, `day` e `doneAt` (dia e hora do toque, em São Paulo), `state` (`sending`, `done`, `failed`, `undone`).

```text
toque ──▶ sending ──ok──▶ done ──desfazer──▶ undone
             ├──sem internet──▶ continua em sending e tenta depois
             └──recusado──▶ failed (o item volta ao estado de `before`)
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
