# Rotas

Base `/api/tasks`. Todas exigem sessão. Erro de regra responde 400 com `message`. As rotas fixas vêm antes das que têm `{id}`.

## Valores

`GET /goals/value-areas` → as 12 áreas, só leitura:

```json
{"available": true, "areas": [{"key": "carreira", "label": "Carreira", "text": "…", "importance": 8}]}
```

`text` é a frase de direção ou, sem ela, o texto da área. Sem avaliação ou com a Violet fora do ar: `available: false`, com os nomes das áreas. Fica fora da cópia offline.

## Metas

| Rota | Muda |
|---|---|
| `POST /goals` | aceita os campos novos e `draft` |
| `PATCH /goals/{id}` | idem; devolve `previous` com os campos alterados, para o Desfazer |
| `GET /goals` e `GET /goals/{id}` | trazem `week`, `previous_week`, `total_done`, `review_invite`, `is_health` |
| `DELETE /goals/{id}` | manda para a lixeira |
| `POST /goals/{id}/restore` | nova: traz de volta |
| `POST /goals/{id}/log` `{done_on, kind}` | nova: registra; devolve `previous` |
| `DELETE /goals/{id}/log?done_on=` | nova: tira o registro |
| `PUT /goals/{id}/weeks/{segunda}` `{hard?, note?}` | nova; devolve `previous` |
| `POST /goals/{id}/review` `{decision?, feels_good?, note?, new_deadline?}` | sem `decision` = dispensar; devolve `review_id` |
| `DELETE /goals/{id}/reviews/{review_id}` | nova: desfaz a revisão |

```json
"week": {"start": "2027-01-04", "done": 1, "target": 3, "hard": false, "cared": false}
```

`previous_week` traz `note` e `empty`. Em `movements.experiments`, cada item encerrado traz a escolha e o que ele aprendeu. Nenhuma resposta traz sequência, falhas ou o que faltou.

## Experimentos

| Rota | Muda |
|---|---|
| `GET /experiments/{id}` | traz `analysis`, `ai_reading` e as respostas |
| `GET /experiments/to-review` | nova: terminados sem revisão e não dispensados |
| `POST /experiments/{id}/review` `{verdict, review?, surprise?, compare?}` | texto opcional |
| `POST /experiments/{id}/reopen` | nova: desfaz o encerramento |
| `POST /experiments/{id}/invite` `{dismissed}` | nova: dispensar e desfazer |
| `DELETE /experiments/{id}?with_task=true` | com `with_task`, leva a tarefa junto (Desfazer da criação) |

```json
"analysis": {"done": 7, "expected": 10, "enough": true,
  "feelings": [{"date": "2027-01-04", "value": 3}],
  "notes": [{"date": "2027-01-04", "text": "…"}],
  "pattern": {"kind": "weekend_feeling", "a": {"avg": 4.5, "dates": ["…"]}, "b": {"avg": 3.0, "dates": ["…"]}}}
```

## IA, sempre por toque

| Rota | Corpo |
|---|---|
| `POST /goals/compare-value` | `{title, value_area, about_health?}` |
| `POST /goals/experiment-ideas` | `{title, value_area?, about_health?}` |
| `POST /experiments/{id}/reading` | `{about_health?}` |

Situações, todas com código 200: `ok`, `needs_health_answer` (a tela pergunta e chama de novo), `health` (nada foi enviado) e `unavailable` (a tela segue sem a IA). Detalhes em [ia.md](ia.md).
