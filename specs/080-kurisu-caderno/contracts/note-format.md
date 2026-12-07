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

## Cartões dos agentes (fatia 7)

Marcações, sessões, anotações e interações **não são mais seções fixas**: são **cartões**, blocos de callout do Markdown que podem estar em qualquer ponto da nota (o Obsidian mostra como callout comum). A resenha continua uma seção de texto livre (`## Resenha`; no filme, `## Anotações`).

```markdown
> [!marcacoes] Marcações
> > [!QUOTE|rosa] Pág. 27
> > Texto do trecho
>
> > [!QUOTE|amarelo] Pág. 40
> > Outro trecho

> [!sessoes] Sessões
> ### 12 de nov. · cinema
> Texto daquela sessão…

> [!anotacoes] Anotações          (Komi)
> ### Presentes
> - livro de orquídeas

> [!interacoes] Interações        (Komi, só de ida)
> - 2026-12-02 · ligação — falamos do aniversário

> [!cofre] Cofre                  (Akane, só de ida)
> - [Análise](https://youtu.be/…) · vídeo

> [!estantes] Estantes            (Frieren, só de ida)
> - Favoritos
```

| Chave | Agentes | Direção |
|---|---|---|
| `marcacoes` | Frieren (com `<!--q:ID-->` por citação) | nota ↔ agente |
| `sessoes` | Frieren, Akane, Marin, Mai (com `· local/acompanhantes/ep./pág.`) | nota ↔ agente |
| `anotacoes` | Komi (lista por tipo) | nota ↔ agente |
| `interacoes` | Komi | **só agente → nota** |
| `cofre` | Akane (`movie_vault_items`) | **só agente → nota** |
| `estantes` | Frieren (`book_shelves`) | **só agente → nota** |

Regras:

- **Conteúdo interno** = as linhas do bloco sem o `> ` externo. Ele é **idêntico ao corpo da seção antiga** (`## Marcações` etc.), então as regras de seção abaixo valem sem mudança dentro do cartão.
- O bloco são as linhas contíguas que começam com `>`, a partir de `> [!chave] Título`. A chave é `marcacoes`, `sessoes`, `anotacoes`, `interacoes`, `cofre` ou `estantes`; outra chave de callout é callout comum. Cercas de código e o frontmatter são ignorados.
- **Um cartão por chave por nota**: se houver dois, vale o primeiro.
- **Compatibilidade:** a leitura aceita a seção antiga (`## Marcações`, `## Sessões`). Ao gravar, o texto vira cartão **no mesmo lugar**; se não existe nada, o cartão nasce no fim da nota. `scripts/migrate_kurisu_blocks.py` converte as notas existentes (dry-run por padrão, idempotente).
- **Id da marcação:** o cabeçalho de cada `[!QUOTE]` pode terminar com `<!--q:ID-->` (o id da marcação no agente). Com ele, editar o texto atualiza a mesma marcação; sem ele, vale o texto. O comentário é HTML, invisível no Obsidian, e não é página nem texto da citação.
- **Texto livre de uma seção** = o corpo sem os cartões que estiverem dentro dela. O `base_hash` da resenha é calculado sobre esse texto, então mover um cartão não gera conflito.
- **Cartão gerado** (`GENERATED_CARDS` na ponte): o agente o regenera a cada gravação e ele some quando o agente não tem nada. Editar na nota **não volta** para o agente.
- Mover um cartão pelo editor é um só desfazer (apagar + inserir numa transação do CodeMirror).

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

- Reconhecimento por título exato, sem acento e sem diferença de caixa: `Resenha`, `Sessões`, `Marcações`, `Anotações` (formato antigo; hoje as três últimas vivem em cartões — ver acima).
- `### <data>[ · <rótulo>]`: o rótulo é escrito pelo agente (Akane: local e `com @[Pessoa](komi:id)`; Marin: `ep. 11–12`; Mai: `T2 · ep. 3–5`; Frieren: `pág. 42–60`) e, junto com a data, identifica a sessão — dois registros no mesmo dia com rótulos diferentes têm um bloco cada. Título sem rótulo vale para o dia todo. A data aceita `02/12/2026`, `02/12`, `2 de dez.`, `2 de dezembro de 2026`, `2026-12-02`; sem ano usa o ano da nota. Data não reconhecida = trecho livre (mantido, não sincroniza).
- Seção ausente ou título editado: **nada** é apagado no agente (FR-022).
- Texto fora das seções (introdução, links) é preservado e **não** é enviado ao agente.
- Cada sincronização é idempotente: aplicar o mesmo texto N vezes dá o mesmo estado.

## Nome do arquivo no espelho

`<Pasta>/<Título>.md`. Caracteres `\ / : * ? " < > |` e controles viram `-` no nome do arquivo (o título mostrado não muda); nomes reservados e colisões ganham ` (2)`. `.obsidian/` e arquivos que não são `.md` (exceto anexos referenciados) são ignorados.
