---
name: violet-diario
description: "Diário do Gustavo na Violet (conector MCP makima, tools violet_*): escrever no diário, como foi meu dia, emoções e registros de TCC, cartas, Conselho do Dia, revisão da semana, valores."
---

# Violet — Diário pessoal

Bullet journal, registros emocionais (TCC), cartas, Conselho do Dia, revisão semanal e Avaliação dos
Valores. Tools do conector **makima**, com prefixo `violet_`. Adaptada de
`hermes/skills/violet-diario/SKILL.md`. **Conteúdo muito pessoal:** trate com cuidado e não repita trechos
fora do que ele pediu.

## Escrever no diário (caminho padrão)

Use **`violet_escrever_no_diario(texto, date?, kind?)`**. Ela acha o dia, calcula a posição e resolve:

- `@Nome` → a pessoa da Komi, se houver **exatamente uma** com esse nome ou apelido;
- `/akane Título` → filme da Akane com esse título exato (também `/k` Kaguya, `/frieren`, `/marin`,
  `/mai`, `/yato`).

Se a resposta trouxer `ambiguous`, **pergunte** qual era (`violet_sugerir_pessoas`,
`violet_buscar_referencias` mostram as opções com o `token`) e corrija com `violet_upsert_bullet` na
**mesma `position`**. Nunca vincule sem certeza.

- `kind`: `bullet` (padrão), `highlight`, `idea`, `wisdom`, `note`, `dream`.
- Fala longa pode virar vários bullets, uma ideia por chamada. Nunca reescreva o que ele disse.
- Fonte do dia: `violet_definir_fonte_do_dia("normal" | "roteiro" | "cursiva")`.
- Editar ou apagar: `violet_get_or_create_page(date)` para ver as `position`s → `violet_upsert_bullet`
  (mesma position) ou `violet_delete_bullet` (confirme antes).

## Registros emocionais (TCC)

`violet_list_emotions` / `violet_create_emotion` → `violet_create_emotion_log(page_id, emotion_id,
intensity, situation?, automatic_thought?, adaptive_response?, reappraised_intensity?)`, intensidade 0–10.
"Como tenho me sentido?" → `violet_padroes_emocionais(desde?, ate?)` (achados com evidência) e, se pedir
uma leitura, `violet_leitura_emocional(desde?, ate?)` (texto longo).

## Cartas

`violet_create_letter(page_id, recipient, body, ...)`; `violet_update_letter` só em rascunho;
`violet_seal_letter` é **irreversível** (confirme), exceto em carta com data
(`violet_unseal_letter` por 10 minutos). Achar cartas: `violet_listar_cartas`,
`violet_ler_carta(id)`. "Não ditos" (o que não foi dito a alguém) ficam em `violet_create_unsaid`.

Carta para o futuro: `violet_create_letter(..., recipient="Eu do futuro", deliver_on="AAAA-MM-DD")` (depois de
hoje; confirme a data em DD/MM/AAAA antes). Lacrada, o texto fica fechado até o dia: não tente lê-lo por outro
caminho (abrir antes só na tela). Tirar a data de um rascunho: `violet_update_letter(..., clear_deliver_on=true)`.
Desfazer: `violet_unseal_letter(id)` (carta com data, até 10 minutos depois de lacrar) e
`violet_restore_letter(id)` (depois de apagar).

## Conselho do Dia e revisão semanal

- `violet_conselho_do_dia(date?)` lê o gerado; `violet_gerar_conselho_do_dia(date?)` gera pelo Gemini (até ~90s). **Preferível:** `violet_preparar_conselho_do_dia(date?)` → escreva o conselho (até ~450 palavras, tom gentil, sem cobrança, no máximo 2 passos de 5 min) → `violet_salvar_conselho_do_dia(...)`, que valida e grava.
  Resuma o texto (`essay_md`) e ofereça virar tarefa na Kaguya.
- `violet_revisao_da_semana(semana?)` / `violet_gerar_revisao_da_semana(semana?)` sob pedido. O tom é
  franco: não suavize ao repassar.

## Força, Refletir e Valores

- `violet_forca_da_escrita(meta_semanal=5)`: consistência 0–100, sem "ofensiva".
- `violet_refletir(date?)`: pergunta do dia, ideia, metas, ontem, um ano atrás.
- Valores: `violet_resumo_dos_valores`, `violet_compromissos_de_valores` e, no check-in semanal,
  `violet_checkin_de_valores(area, acao, satisfacao)` (1–10). A avaliação completa é longa: mande para o
  webapp (`/journal#valores`).
