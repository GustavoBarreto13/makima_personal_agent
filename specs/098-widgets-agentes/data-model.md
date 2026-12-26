# Modelo de dados: Widgets

Nenhuma tabela nova no servidor. Tudo abaixo fica no aparelho, em `WidgetStore`.

## Configuração da instância (`cfg_<id>`, existente, ampliada)

| Campo | Valores | Padrão para quem já existe |
|---|---|---|
| `style` | `minimal`, `character`, `info` | `info` |
| `theme` | `auto`, `light`, `dark` | `auto` |
| `identity` | `makima`, `agent`, `neutral` | `agent` |
| `opacity` | 0 a 100 | 100 |
| `showTitle`, `portrait` | sim ou não | sim, não |
| `private` | sim ou não | valor atual de "modo discreto" |
| `sort` | `manual`, `priority`, `time` | ordem atual |
| `target` | item ou agente escolhido | vazio |

Campo ausente recebe o padrão. Nenhuma configuração antiga é regravada na atualização.

## Ação do widget (`actions`, até 50, 7 dias)

`id`, `label` (vazio se a instância é privada), `kind`, `ref`, `undoPath`, `undoBody`, `before`, `doneAt`, `state` (`sending`, `done`, `failed`, `undone`).

```text
sending ──ok──▶ done ──desfazer──▶ undone
   └──erro──▶ failed ──tentar de novo──▶ sending
```

## Modelo (`webapp/frontend/src/widgets/catalog.ts`)

`id`, `name`, `purpose`, `group` (`organizar`, `lazer`, `agente`), `agent`, `sizes`, `actions`, `minVersion` do app. O `id` é o mesmo em `WidgetCatalog.kt`.

## Conteúdo por agente (widget Agente)

| Agente | Mostra | Em modo privado |
|---|---|---|
| Komi | Próximos aniversários ou pessoas escolhidas | Quantidade |
| Lucy | Quantidade de importantes | Igual |
| Yato | Dias até a viagem ou próxima atividade | "Viagem em breve" |
| Akane | Próxima sessão de cinema | "Sessão marcada" |
| Marin, Mai | Próximo episódio ou lançamento | Quantidade |
| Frieren, Futaba | Leitura ou jogo atual | "Continuar" |
| Violet, Maomao | Só o atalho neutro | Igual |
| Personagem | Retrato que já existe no app | Igual |
