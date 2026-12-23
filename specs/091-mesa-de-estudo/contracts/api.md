# Contratos (spec 091)

## HTTP: `/api/kurisu/estudo`

Todas as rotas exigem `require_user`. Escrita aceita `client_op_id` (UUID) e devolve `undo_id` quando dá para desfazer. Erros vêm em português: `{"status": "error", "message"}`. Conflito é `409`.

| Fase | Método e rota | Função |
|---|---|---|
| 1 | `GET /subjects` | assuntos, com o último aberto primeiro |
| 1 | `POST /subjects/suggest` | `{title}` → até 30 notas sugeridas; não grava |
| 1 | `POST /subjects` | `{title, sources[]}` → assunto criado |
| 1 | `PATCH /subjects/{id}` | renomear, arquivar ou restaurar |
| 1 | `GET /subjects/{id}/sources` · `PUT /subjects/{id}/sources` | fontes e notas resultantes |
| 1 | `GET /subjects/{id}/desk` | tudo da abertura da Mesa: ficha, sugestões, quiz aberto e pedidos ativos |
| 1 | `GET /subjects/{id}/sheet` · `PATCH /subjects/{id}/sheet` | ficha; corrigir usa `version` |
| 1 | `GET /subjects/{id}/sheet/versions` · `POST /subjects/{id}/sheet/versions/{v}/restore` | versões |
| 1 | `GET /subjects/{id}/events` · `POST /subjects/{id}/events` · `DELETE /events/{id}` | histórico |
| 1 | `POST /subjects/{id}/sessions` · `POST /sessions/{id}/end` | iniciar e encerrar |
| 1 | `GET /subjects/{id}/messages` · `DELETE /subjects/{id}/messages` | conversa |
| 1 | `POST /subjects/{id}/chat` | SSE, abaixo |
| 1 | `POST /messages/{id}/stop` · `POST /messages/{id}/save-note` · `POST /messages/{id}/cards` | parar; salvar como nota; sugerir flashcards, gravados só após aceite |
| 1 | `POST /subjects/{id}/quizzes` | `{mode, size, types, concepts?, message_id?}` → `{quiz_id, job_id}` |
| 1 | `GET /quizzes/{id}` | não envia gabarito das perguntas sem resposta |
| 1 | `POST /questions/{id}/answer` · `POST /questions/{id}/discard` | responder; pergunta ruim |
| 1 | `POST /quizzes/{id}/finish` · `POST /quizzes/{id}/repeat` | terminar; refazer |
| 1 | `POST /quizzes/{id}/cards` | `{question_ids, deck_id}` → flashcards aceitos |
| 1 | `POST /undo` | `{undo_id}` |
| 2 | `POST /subjects/{id}/plan` · `POST /subjects/{id}/plan/accept` | propor e aceitar |
| 2 | `POST /steps/{id}/done` · `POST /steps/{id}/swap` | concluir; trocar por um menor |
| 2 | `POST /subjects/{id}/explain` | `{concept, text}` → pedido |
| 2 | `POST /subjects/{id}/personal/preview` | `{message, sources: ["journal","finances"]}` → itens encontrados; nada vai à IA |
| 2 | `GET /english` · `POST /english/practice` | progresso; praticar |
| 3 | `GET /subjects/{id}/materials` · `POST /subjects/{id}/materials` | listar; gerar |
| 3 | `GET /materials/{id}` · `DELETE /materials/{id}` · `POST /materials/{id}/save-note` | abrir, apagar, salvar |
| 4 | `POST /subjects/{id}/books` · `GET /books/{id}` · `PUT /books/{id}/lessons` | enviar; ver; corrigir lições |
| 4 | `POST /lessons/{id}/prepare` · `GET /lessons/{id}` | preparar; ler |
| 4 | `GET /books/{id}/pages/{n}/image` · `POST /book-items/{id}/check` | página original; conferir |
| 5 | `GET /materials/{id}/audio/{n}` | trecho do podcast |
| 5 | `POST /subjects/{id}/imports/preview` · `POST /subjects/{id}/imports` | link ou YouTube |

### Pedidos em segundo plano: `/api/jobs` (fase 0, usado por todos os agentes)

`GET /{id}` · `POST /{id}/cancel` · `POST /{id}/retry`. Mesma autenticação.

### SSE da conversa

Pedido: `{message, note_ids?, allow_general?, personal_item_ids?, client_op_id}`. `personal_item_ids` (fase 2) aceita só itens da última prévia; o servidor lê o conteúdo de novo na origem. Nesse caso, `done` traz `personal` separado de `content`.

```text
event: meta   data: {"message_id", "session_id", "citations": [{"n","note_id","title","quote"}]}
event: delta  data: {"text"}
event: wait   data: {"reason": "limit"}
event: error  data: {"message"}
event: done   data: {"message_id", "content", "citations", "grounding"}
```

O texto de `done` é o válido: já saiu a citação que não existe. Repetir o mesmo `client_op_id` devolve a mensagem existente.

## MCP: domínio `/mcp/kurisu` (Makima no WhatsApp, Telegram, Discord e chat)

| Ferramenta | Entrada | Saída |
|---|---|---|
| `ler_ficha_estudo` | `assunto?` | ficha curta; sem assunto, o último; ambíguo, até 3 opções |
| `ler_historico_estudo` | `assunto`, `tipo?`, `limite≤20` | eventos |
| `anotar_estudo` | `assunto`, `tipo` (`duvida`, `duvida_resolvida`, `dificuldade`, `combinado`), `texto`, `conceito?` | `aviso` pronto em uma linha e `undo_id` |
| `corrigir_ficha_estudo` | `assunto`, `campo` ou `conceito`, `valor` | ficha nova e `undo_id` |
| `desfazer_estudo` | `undo_id` | resultado |
| `iniciar_quiz_estudo` | `assunto`, `quantidade≤3` | perguntas sem gabarito, ou trechos para a Makima criar |
| `salvar_perguntas_estudo` | `quiz_id`, `perguntas≤3` | valida o trecho de origem |
| `responder_quiz_estudo` | `pergunta_id`, `resposta`, `avaliacao?` | correção e próxima pergunta |

- Mais de 3 perguntas é recusado pelo servidor.
- `avaliacao` só vale para pergunta aberta; nas outras, o servidor corrige.
- Nenhuma destas ferramentas entra em `kurisu_caderno` (crons e webhooks).

## Motor: `StudyEngine`

```python
class StudyEngine(Protocol):
    def run(self, request: EngineRequest) -> EngineResult: ...
    def stream(self, request: EngineRequest) -> Iterator[EngineChunk]: ...
```

- `EngineRequest`: `instructions`, `history`, `input`, `images`, `schema`.
- Exceções: `EngineLimitReached` (vira `waiting_limit`), `EngineUnavailable` e `EngineBadOutput` (nova tentativa, depois erro).
- `HermesEngine` é a primeira. `FakeEngine` serve aos testes. Nenhuma implementação chama Gemini.
- O resultado registra o modelo que respondeu. Se não for Claude, é descartado e tratado como erro.
