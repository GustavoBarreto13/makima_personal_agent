# Contracts: QuickCapture & Nota no Caderno da Kurisu

## 1. Gramática da Linha Rápida (`QuickCapture` — `/games`)

Construída sobre `createCaptureParser` (`webapp/frontend/src/design/core/capture.ts`) com `dateDirection: 'past'` (habilita `"ontem"` e resolve `"sexta"` para a sexta mais recente):

| Token | Exemplo | Interpretação na Futaba |
|---|---|---|
| Texto livre | `Doom The Dark Ages` | Título buscado no catálogo local + IGDB |
| Duração | `2h30`, `90min`, `1h` | `duration_minutes` (ex.: `150`, `90`, `60`) |
| Data | `hoje`, `ontem`, `sexta`, `12/09` | `played_date` no fuso local (`America/Sao_Paulo`) |
| Nota | `★4.5`, `*4.5`, `4.5/5` | `rating` (`0.5–5.0`, passo `0.5`) |
| Contêiner `@` | `@steam`, `@xbox`, `@gamepass`, `@pc` | Define `platform` da sessão (`@gamepass` marca `via_gamepass = true`) |
| Pessoa `+` | `+Bia`, `+Lucas` | Vínculo Komi (`person_ids`) para sessão co-op |
| Tag `#` | `#rpg`, `#soulslike` | `tags` do jogo |
| Valor `R$` | `R$ 199,90` | `price_paid` do jogo |
| Palavras de estado/marco | `zerado`, `100%`, `1000g`, `platinado`, `continuo`, `backlog`, `wishlist`, `pausado`, `dropado` | Atualiza `status` e/ou `completed_100` + `milestone` |

**Regra de salvamento rápido vs. abertura do formulário**:
- Salva direto (com `toast` + Desfazer) se o título casa com 1 único jogo confiável (já no catálogo ou 1º resultado exato do IGDB) e todos os `+Pessoa` resolveram para 1 único match na Komi.
- Abre `LogForm` pré-preenchido (nunca perde o que foi digitado) se houver ambiguidade no jogo ou `+Pessoa` não resolvido / com 2+ candidatos.

---

## 2. Formato da Nota no Caderno da Kurisu (`Jogos/<Título>.md`)

Ponte: `agents/futaba/notes_bridge.py` → registrada em `agents/kurisu/notes/entities.py` (`("futaba", "game")`).

```markdown
---
agente: futaba
tipo: game
id: <game-uuid>
status: zerado
nota: 4.5
---

# Elden Ring

## Resenha
Resenha geral do jogo (`games.review`).

## Anotações
Anotações livres: builds, códigos, chefes, checkpoints (`games.notes`).

## Sessões
### 2026-12-10 · steam · 2h30 · Run 2 · com @[Bia](komi:<uuid>)
Texto da observação da sessão (`play_logs.notes`).
```

**Regras de sincronização**:
1. Alterar `games.review`, `games.notes` ou criar/editar `play_logs` **com texto** chama `_push_note` em best-effort; sessões de `steam_sync`/`xbox_sync` sem texto nunca criam nota vazia.
2. Editar a nota `Jogos/<Título>.md` no Caderno da Kurisu sincroniza `## Resenha` → `games.review`, `## Anotações` → `games.notes` e `### <data> ...` → `play_logs.notes` (via `session_sync.py`), sempre dentro de `SAVEPOINT` para nunca perder o texto da nota em caso de erro.
3. Editar simultaneamente em duas abas preserva a divergência em cópia de conflito (`<Título> (conflito AAAA-MM-DD HHmm).md`).
