# Contrato do formato do arquivo (`.md`)

O texto cru é a fonte. O mesmo conteúdo vive em `kurisu_notes.body_md` e no arquivo do espelho Git.

## Estrutura

```markdown
---
agente: frieren          # só em nota de item de agente
tipo: book
id: 5c2f…
status: Lido
nota: 4.5
---
# Título da nota        ← o primeiro "# " é o título (senão a 1ª linha com texto)

#livros/ensaio #hábitos ← tags: fora de código/URL/wikilink; aceita acento; ignora número puro

## Resenha
Texto geral…

## Marcações              (só livros)
> [!QUOTE|rosa] Pág. 27
> Texto do trecho

## Sessões                (livros, filmes, animes, séries)
### 12 de nov. · cinema
Texto daquela sessão…

## Anotações              (só pessoas)
```

## Tokens reconhecidos no texto

| Sintaxe | Significado |
|---|---|
| `[[Nota]]`, `[[Nota\|apelido]]`, `[[Nota#Título]]` | link para nota (resolvido por título; caminho completo se ambíguo) |
| `![[anexos/x.png]]`, `![[Nota]]` | embed de anexo ou de nota |
| `@[Nome](komi:id)` | pessoa da Komi (vínculo sincronizado) |
| `[Rótulo](agente:tipo:id)` | referência a item de agente (`kaguya:task:12`, `frieren:book:5`…) |
| `#tag/sub` | tag aninhada |
| `- [ ]` / `- [x]` | tarefa |
| `==texto==` | marca-texto |
| `> [!NOTE\|WARNING\|TIP\|INFO\|DANGER\|QUOTE] Título` | callout |

## Regras de seção (nota de item)

- Reconhecimento por título exato, sem acento e sem diferença de caixa: `Resenha`, `Sessões`, `Marcações`, `Anotações`.
- `### <data>[ · <onde>]`: a data aceita `02/12/2026`, `02/12`, `2 de dez.`, `2 de dezembro de 2026`, `2026-12-02`; sem ano usa o ano da nota. Data não reconhecida = trecho livre (mantido, não sincroniza).
- Seção ausente ou título editado: **nada** é apagado no agente (FR-022).
- Texto fora das seções (introdução, links) é preservado e **não** é enviado ao agente.
- Cada sincronização é idempotente: aplicar o mesmo texto N vezes dá o mesmo estado.

## Nome do arquivo no espelho

`<Pasta>/<Título>.md`. Caracteres `\ / : * ? " < > |` e controles viram `-` no nome do arquivo (o título mostrado não muda); nomes reservados e colisões ganham ` (2)`. `.obsidian/` e arquivos que não são `.md` (exceto anexos referenciados) são ignorados.
