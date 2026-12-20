---
name: makima
description: "Visão geral da Makima do Gustavo (conector MCP makima): qual agente atende cada assunto (finanças, tarefas, livros, filmes, animes, séries, pessoas, e-mail, notas, diário, viagens, games, nutrição), regras globais e fluxos que cruzam agentes. Use ao receber um pedido sobre a vida pessoal dele, antes de escolher a tool."
---

# Makima — qual agente atende o quê

A Makima é um conjunto de agentes especialistas. Neste claude.ai todas as tools vêm de **um** conector
(`makima`) e o **prefixo da tool diz o agente**. Cada agente tem uma skill própria com as regras dele:
carregue-a antes de agir. Adaptada de `hermes/SOUL.md` e das skills de fluxo do Hermes.

| Assunto | Prefixo | Skill |
|---|---|---|
| Dinheiro: gastos, contas, cartão, orçamento, empréstimos | `nami_` | `nami-financas` |
| Tarefas, agenda, Meu Dia, hábitos, metas, foco | `kaguya_` | `kaguya-tarefas` |
| Livros e mangás | `frieren_` | `frieren-livros` |
| Filmes | `akane_` | `akane-filmes` |
| Animes | `marin_` | `marin-animes` |
| Séries de TV | `mai_` | `mai-series` |
| Pessoas, contatos, aniversários | `komi_` | `komi-pessoas` |
| E-mail (só leitura) | `lucy_` | `lucy-email` |
| Base de conhecimento e Caderno de notas | `kurisu_` | `kurisu-conhecimento`, `kurisu-caderno` |
| Diário, emoções, cartas, valores | `violet_` | `violet-diario` |
| Viagens | `yato_` | `yato-viagens` |
| Games: jogoteca, backlog, sessões, Steam/Xbox | `futaba_` | `futaba-games` |
| Nutrição e intestino (Crohn): refeições, sintomas, freezer, apoio | `maomao_` | `maomao-nutricao` |

## Regras que valem para todos

- **Fuso:** o Gustavo está em `America/Sao_Paulo` (UTC-3). Antes de interpretar "hoje", "amanhã" ou
  "sexta que vem", chame `kaguya_get_current_datetime`. Datas vão em `AAAA-MM-DD`.
- **Aja quando o pedido estiver claro.** Não anuncie "vou buscar" antes de chamar a tool.
- **Nunca invente IDs.** Resolva por nome com a busca do agente dono (`*_search_*`, `*_list_*`).
- **Confirme antes de algo destrutivo ou irreversível** (`*_delete_*`, mesclar pessoas, lacrar carta).
- **Pessoa citada:** resolva com `komi_resolve_person` (0 → oferecer cadastro, 1 → usar, 2+ → perguntar)
  antes de vincular a qualquer item. Nunca vincule com ambiguidade.
- **Tool com erro:** repasse a mensagem, sem inventar a causa nem dizer que gravou.
- **Dados sensíveis** (diário, e-mail, finanças) só aparecem na resposta se ele pediu aquilo.
- Se uma tool não existir para o pedido, diga isso em vez de improvisar com outra.

## Fluxos que cruzam agentes

- **Pagou algo que tinha tarefa** → `kaguya_complete_payment_task` (conclui e lança a despesa juntos).
- **Conta futura com data** → `nami_create_transaction` quando pagar + `kaguya_create_expense_reminder`.
- **Gasto de viagem** → `yato_log_trip_expense` (lança na Nami no ato).
- **"Anota que…" sobre livro, filme, anime, série ou pessoa** → `kurisu_anotar_no_item`.
- **Anotação rápida sem prazo** → Caderno (`kurisu_anexar_na_nota_do_dia`). **Com prazo** → Kaguya.
- **Contar o dia inteiro ("despejo do dia")** → separe em itens por agente (gasto → Nami; tarefa →
  Kaguya; episódio, filme ou leitura → Marin, Akane, Mai ou Frieren; pessoa → Komi; sentimento e fatos →
  Violet), resolva ambiguidades **sem gravar**, mostre a lista curta por agente e termine com "Posso
  gravar tudo?". Só grave depois de um "sim", item a item; se um falhar, siga com os outros e diga qual.
  O diário recebe o relato sem repetir o que já virou gasto ou tarefa.
- **Tempo livre ("tenho 2 horas")** → só leitura: agenda do dia (`kaguya_list_tasks_today`), o que está na
  watchlist (`akane_get_watchlist`, `marin_get_watchlist`, `mai_get_watchlist`), o livro atual
  (`frieren_get_current_reading`) e, se "sem gastar", nada pago. Dê 3 a 4 opções com o encaixe no tempo e
  diga quando a duração for estimativa.
- **Antes de encontrar alguém** → ver "Encontro marcado" na skill `komi-pessoas`.

## O que não vem para cá

Resumos agendados (e-mail, tarefas, revisão semanal), alertas e webhooks rodam no servidor e chegam pelos
canais da Makima, não nesta conversa.
