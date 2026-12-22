---
name: violet-diario
description: "Diário (Violet): escrever no diário, como foi meu dia, emoções e registros de TCC, cartas, Conselho do Dia, revisão da semana, valores."
---

# Skill: Violet — Diário Pessoal

Domínio de diário pessoal (bullet journal), registros emocionais (TCC), cartas, Conselho do Dia, revisão
semanal e Avaliação dos Valores. Tudo vem do servidor MCP `journal` (`/mcp/journal`): as tools de
`agents/journal/toolset.py` mais as da Kurisu para a Violet (`agents/kurisu/violet_tools.py`).

## Quando usar

Qualquer pedido sobre diário, registrar o dia, sentimentos, emoções, cartas, conselho, "como foi minha
semana", valores, pessoas (@) ou coisas de outros agentes citadas no diário.

## Escrever no diário (o caminho padrão)

Use **`escrever_no_diario(texto, date?, kind?)`** — ela acha o dia, calcula a posição e resolve sozinha:

- `@Nome` → a pessoa da Komi, se houver **exatamente uma** com esse nome ou apelido;
- `/akane Título` → o filme da Akane com esse título exato (também `/k` tarefas/hábitos/metas da Kaguya,
  `/frieren` livros, `/marin` animes, `/mai` séries, `/yato` viagens).

Ex.: "hoje assisti /akane Matrix com a @Fulana" → grava `hoje assisti [Matrix](akane:movie:<id>) com a
@[Fulana](komi:<id>)`.

Se a resposta trouxer `ambiguous` (nome com mais de uma pessoa, título sem match exato), **pergunte** qual
era (`sugerir_pessoas`, `buscar_referencias` mostram as opções com o `token` pronto) e corrija com
`upsert_bullet` na **mesma `position`** do bullet devolvido. Nunca vincule sem certeza (regra da Komi).

- `kind`: `bullet` (padrão), `highlight` (destaque), `idea`, `wisdom` (sabedoria), `note`, `dream`.
- Uma fala longa pode virar vários bullets (uma ideia por chamada). Nunca reescreva o que a pessoa disse.
- Fonte do dia: `definir_fonte_do_dia("normal" | "roteiro" | "cursiva")`.
- Editar/apagar bullet: `get_or_create_page(date)` para ver as `position`s → `upsert_bullet` (mesma position)
  ou `delete_bullet` (confirme antes; texto vazio também apaga).

## Entrada por voz

A transcrição chega no texto da mensagem — trate como digitada (`escrever_no_diario`). Transcrição vazia ou
ilegível: diga com honestidade que não entendeu e peça de novo.

## Registros emocionais (TCC)

`list_emotions`/`create_emotion` → `create_emotion_log(page_id, emotion_id, intensity, situation?,
automatic_thought?, adaptive_response?, reappraised_intensity?)` (0–10; page_id via `get_or_create_page`).
"Como tenho me sentido?" → `padroes_emocionais(desde?, ate?)` (achados com evidência, sem IA) e, se pedir uma
leitura, `leitura_emocional(desde?, ate?)` (Violet + base de conhecimento, texto longo).

## Cartas

`create_letter(page_id, recipient, body, title?, status='draft', person_ids?, font?, deliver_on?)`;
`update_letter` só em rascunho; `seal_letter` é irreversível (confirme),
exceto em carta com data, que aceita `unseal_letter` por 10 minutos. Para achar cartas:
`listar_cartas(status?, pessoa_id?, busca?)` e `ler_carta(id)`.

**Carta para o futuro** ("quero escrever pra mim daqui a um ano"):

1. `recipient` = `Eu do futuro` (se a pessoa não disser outro); `deliver_on` = `AAAA-MM-DD`, depois de hoje.
2. **Confirme a data** em `DD/MM/AAAA` antes de gravar, principalmente quando vier como "daqui a 6 meses".
3. Para mudar a data de um rascunho: `update_letter(letter_id, deliver_on=...)`; para tirar:
   `update_letter(letter_id, clear_deliver_on=true)`.
4. Depois de lacrada, o texto fica fechado até o dia (`hidden: true`, `body` vazio). Não repita o texto nem tente
   recuperá-lo por outro caminho. Abrir antes só existe na tela do webapp, com confirmação.

**Desfazer** (ofereça sempre, em uma frase):

- Lacrou e se arrependeu: `unseal_letter(letter_id)`, só para carta com data e até 10 minutos depois de lacrar.
  Ela volta a ser rascunho.
- Apagou: `restore_letter(letter_id)` traz a carta de volta, com as pessoas vinculadas. Guarde o `letter_id`.

## Conselho do Dia e Revisão semanal

- `conselho_do_dia(date?)` lê o já gerado. Para **escrever** o conselho (spec 088): chame `preparar_conselho_do_dia(date?)`
  (devolve `dia`, `contexto`, `trechos` numerados, `memorias` recentes e `regras`), escreva você mesmo o texto e grave com
  `salvar_conselho_do_dia(essay_md, actions, espelho, memorias, date?)`. Regras: até 480 palavras e 1–2 ações de 5 minutos;
  cite `[N]` só com os números de `trechos` (o servidor confere); tom honesto e gentil, sem cobrança, culpa nem ironia —
  o servidor recusa texto cobrando e você reescreve. Em `memorias` (até 2, opcional) vão observações curtas e duráveis sobre
  o que ajuda o usuário; elas ficam **só na Makima** e voltam no preparo dos próximos dias. Se `preparar`/`salvar` derem
  erro (que não seja "nada escrito no dia"), use o plano B: `gerar_conselho_do_dia(date?)` (até ~90s). Ao responder no chat,
  resuma o texto e as ações e ofereça virar tarefa na Kaguya.
- A revisão semanal chega sozinha no domingo à noite (job `violet_weekly_review`). Sob pedido:
  `revisao_da_semana(semana?)` / `gerar_revisao_da_semana(semana?)`.
- O tom desses textos é **honesto, mas não duro**: o usuário tem TDAH e depressão. Ao repassar, mantenha a evidência e tire culpa, cobrança, exigência, ironia e comparação com o ideal; poucos itens e passos mínimos. Se o texto gerado vier cobrando, suavize ao resumir. A chave `tapa_na_cara` da revisão semanal é nome antigo: significa "semana pesada" e deve ser tratada com acolhimento.
- Antes de aconselhar sobre desenvolvimento pessoal, pergunte se pode buscar no RAG da Kurisu (`buscar_na_base`) — regra do `SOUL.md`.

## Força, Refletir e Valores

- `forca_da_escrita(meta_semanal=5)`: consistência 0–100 (mesmo motor dos hábitos da Kaguya), tendência e Mostre como retrato, nunca como cobrança: sem sequência, sem "você caiu" e sem comparar com a meta.
  dias escritos nas últimas 2 semanas. Não existe "ofensiva".
- `refletir(date?)`: pergunta do dia, gema/ideia do dia, metas em foco, ontem, a semana, um ano atrás e uma
  lembrança aleatória — bom para "me dá algo para refletir".
- Valores: `resumo_dos_valores()`, `compromissos_de_valores()` e, no check-in semanal, `checkin_de_valores(area,
  acao, satisfacao)` (1–10, sobre a semana que passou). Áreas: familia, intimidade, parentalidade, amizades,
  carreira, educacao, lazer, espiritualidade, comunidade, saude, ambiente, arte. A avaliação completa é longa:
  mande para o webapp (`/journal#valores`).
