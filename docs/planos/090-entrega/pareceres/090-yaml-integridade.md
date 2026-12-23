# Spec 090 · Ataque de Integridade do Frontmatter YAML

- **Alvo:** `/home/gusstavo/makima-front2/webapp/frontend/src/pages/kurisu/lib/frontmatter.ts`
- **Commit:** `5b4f59372d2864c45351f911d593ac3b6b7fe561` (`feat/090-yaml`, `yaml@2.9.1`)
- **Escopo:** fuzzing e ataques de integridade (sem alteração no repositório alvo; scripts executados em `/tmp/fuzz-090/`).
- **Cobertura executada:** suíte direcionada (CRLF/LF/misto, BOM UTF-8, multilinha `|`/`>`, comentários inline/bloco/lista vazia, listas fluxo e bloco, chaves com aspas/dois-pontos, emojis e combining marks, documento só com `---`, delimitador `...`, injeção de delimitadores/âncoras/controle, proteção de campos técnicos) + fuzzer property-based com **3.000 documentos**, **7.570 operações** (**4.240** aceitas) e **2.159 cadeias de desfazer** (1 a 4 operações sucessivas invertidas passo a passo).

---

## Resumo executivo

| Critério | Resultado |
| --- | --- |
| Edição cirúrgica (muda só o intervalo do campo, byte a byte) | **Passou** (0 vazamentos de intervalo nas 4.240 operações aceitas) |
| Desfazer (inversão de `TextEdit[]` restaura byte a byte) | **Passou** (0 falhas nas 2.159 cadeias; todos os `TextEdit[]` ordenados, disjuntos e dentro dos limites) |
| Integridade estrutural e semântica do Markdown/YAML | **9 falhas reproduzíveis** (4 altas, 3 médias, 2 baixas) |

---

## Falhas reproduzíveis

### [ALTA-1] Delimitador `...` não reconhecido sequestra e oculta o corpo Markdown
- **Local:** `frontmatter.ts:27` (`closing`) e `bounds()` (`frontmatter.ts:34-41`).
- **Causa:** `closing` só reconhece `---` (`/^---[ \t]*(?:\r?\n|$)/gm`), ignorando o marcador de fim de documento YAML 1.2 `...`.
- **Reprodução A (sequestro silencioso do corpo):**
  ```ts
  const md = '---\na: 1\n...\n# Título\n\n---\nTexto\n'
  readFrontmatter(md)     // status: 'ready', block: { from: 0, to: 27 }
  withoutFrontmatter(md)  // 'Texto\n'  <-- '# Título\n\n---\n' sumiu do corpo
  ```
  Como `# Título` começa com `#`, o `yaml@2.9.1` trata o título Markdown após `...` como comentário YAML e devolve `status: 'ready'` sem erro. Na projeção do editor (`frontmatterProjection`), `# Título` fica oculto como parte do cabeçalho. Remover `a` gera `'---\n...\n# Título\n\n---\nTexto\n'` (`status: 'source'`), e `add` falha com erro de YAML inválido por tentar inserir após `...`.
- **Reprodução B (frontmatter YAML 1.2 válido recusado):**
  ```ts
  readFrontmatter('---\na: 1\n...\n# Título\n')
  // { status: 'invalid', error: 'O YAML inicial está sem delimitador de fechamento.' }
  ```

### [ALTA-2] Remover a última propriedade quando o corpo começa com régua `---` converte o corpo em frontmatter
- **Local:** `editFrontmatter` (`remove`, `frontmatter.ts:296-304`) e `validateFrontmatterSource` (`frontmatter.ts:352-368`).
- **Causa:** quando a última propriedade é removida (`removeBlock === true`), `meta.block` é apagado sem verificar se o corpo restante começa com `---`.
- **Reprodução A (corpo vira frontmatter `ready`):**
  ```ts
  const md = '---\na: 1\n---\n---\ntitulo_do_corpo: valor\n---\nTexto\n'
  const after = applyTextEdits(md, editFrontmatter(md, { type: 'remove', key: 'a' }))
  // after === '---\ntitulo_do_corpo: valor\n---\nTexto\n'
  // readFrontmatter(after) => status: 'ready', entries: [['titulo_do_corpo', 'valor']]
  // withoutFrontmatter(after) => 'Texto\n'
  ```
- **Reprodução B (corpo vira `source` e some da projeção):**
  ```ts
  const md = '---\na: 1\n---\n---\nParágrafo entre réguas\n---\n'
  const after = applyTextEdits(md, editFrontmatter(md, { type: 'remove', key: 'a' }))
  // readFrontmatter(after).status === 'source', withoutFrontmatter(after) === ''
  ```
  `validateFrontmatterSource` não bloqueia porque só barra `next.status === 'invalid'`.
- **Reprodução C (remoção bloqueada com régua única):**
  ```ts
  editFrontmatter('---\na: 1\n---\n---\nParágrafo\n', { type: 'remove', key: 'a' })
  // Error: O YAML inicial está sem delimitador de fechamento.
  ```

### [ALTA-3] BOM UTF-8 (`\uFEFF`) torna o frontmatter invisível, duplica blocos em `add` e burla proteção de campos técnicos
- **Local:** `opening` (`frontmatter.ts:26`, `/^---[ \t]*\r?\n/`) e `bounds()` (`frontmatter.ts:34-41`).
- **Reprodução A (duplicação de frontmatter):**
  ```ts
  const md = '\uFEFF---\ntitulo: nota\n---\n# Corpo\n'
  readFrontmatter(md).status // 'absent'
  applyTextEdits(md, editFrontmatter(md, { type: 'add', key: 'nova', value: 'x' }))
  // '---\nnova: x\n---\n\uFEFF---\ntitulo: nota\n---\n# Corpo\n'
  ```
- **Reprodução B (corrupção de heading em nota sem frontmatter com BOM):**
  ```ts
  applyTextEdits('\uFEFF# Título\n', editFrontmatter('\uFEFF# Título\n', { type: 'add', key: 'x', value: '1' }))
  // '---\nx: 1\n---\n\uFEFF# Título\n'  (\uFEFF vai para o meio do arquivo, antes de '#')
  ```
- **Reprodução C (bypass de campos técnicos protegidos):**
  ```ts
  const md = '\uFEFF---\nagente: frieren\nid: 004\ntipo: livro\n---\n# Corpo\n'
  validateFrontmatterSource(md, md.replace('004', '999')) // undefined (permitido!)
  ```

### [ALTA-4] Crash (`TypeError`) e corrupção silenciosa em listas de bloco (`listEdits`)
- **Local:** `listEdits` (`frontmatter.ts:229-247`).
- **Reprodução A (Crash não tratado ao adicionar item):**
  Quando `!flow && values.length > atoms.length` e o prefixo do último item não casa `/^ *- +$/` (tab após `-`, valor na linha seguinte do `-`, ou item vazio `-\n`), a execução cai no ramo seguinte (`frontmatter.ts:241`), que pressupõe redução da lista e lê `atoms[values.length].from` (`undefined.from`):
  ```ts
  // Qualquer um dos três lança: TypeError: Cannot read properties of undefined (reading 'from')
  editFrontmatter('---\ntags:\n  -\ta\n  -\tb\n---\n', { type: 'value', key: 'tags', value: 'a\nb\nc' })
  editFrontmatter('---\ntags:\n  - a\n  -\n    b\n---\n', { type: 'value', key: 'tags', value: 'a\nb\nc' })
  editFrontmatter('---\ntags:\n  - a\n  -\n---\n', { type: 'value', key: 'tags', value: 'a\n\nc' })
  ```
- **Reprodução B (Corrupção silenciosa ao remover item na linha seguinte do `-`):**
  ```ts
  const md = '---\ntags:\n  - a\n  -\n    b\nordem: 1\n---\n'
  const after = applyTextEdits(md, editFrontmatter(md, { type: 'value', key: 'tags', value: 'a' }))
  // after === '---\ntags:\n  - a\n  -\nordem: 1\n---\n'  (deixa hífen órfão!)
  // readFrontmatter(after).entries[0].text === 'a\n' (2 itens, sendo o 2º vazio)
  ```
- **Reprodução C (Impossível preencher item vazio `  -\n`):**
  ```ts
  editFrontmatter('---\ntags:\n  - a\n  -\n  - b\n---\n', { type: 'value', key: 'tags', value: 'a\nx\nb' })
  // Gera '  -x' sem espaço e falha com 'Revise o YAML na fonte antes de editar as propriedades.'
  ```

### [MÉDIA-5] Injeção de comentário, quebra de linha, âncora ou tag em campo numérico
- **Local:** `scalarText` (`frontmatter.ts:189-195`).
- **Causa:** para `kind === 'number'`, valida `candidate.range?.[1] === text.length`, mas não exige `candidate.range[0] === 0`, `!candidate.tag`, `!candidate.anchor`, `!/[\r\n]/.test(text)` nem rejeita `[+-]?\.inf`.
- **Reprodução** (em `const md = '---\nn: 42\n---\n'`):
  - `{ type: 'value', key: 'n', value: '# inj\n  1' }` -> aceito; grava `'---\nn: # inj\n  1\n---\n'` (injeta comentário YAML real + quebra de linha; round-trip lê `'1'`).
  - `{ type: 'value', key: 'n', value: '&anc 1' }` ou `'!!int 1'` -> aceito; grava `'---\nn: &anc 1\n---\n'` e degrada o campo de `number` para `source` (bloqueia edição no formulário).
  - `{ type: 'value', key: 'n', value: ' 1' }` -> aceito; grava `'---\nn:  1\n---\n'` (round-trip `'1'`).
  - `{ type: 'value', key: 'n', value: '-.inf' }` / `'+.inf'` -> aceitos, enquanto `'.inf'` é rejeitado.

### [MÉDIA-6] Bypass da proteção de `tipo: desenho` / `tipo: codigo` via bloco escalar (`|`, `>`)
- **Local:** `technical()` (`frontmatter.ts:99`) e `protectedSignature()` (`frontmatter.ts:331-350`).
- **Causa:** `tipo: |\n  desenho\n` tem `value.value === 'desenho\n'` (com quebra final do chomping padrão), que não casa `/^(codigo|desenho)$/i`; o regex auxiliar `lines` captura apenas `|` na primeira linha.
- **Reprodução:**
  ```ts
  validateFrontmatterSource('---\na: 1\n---\n', '---\na: 1\ntipo: |\n  desenho\n---\n')
  // undefined (permitido! O mesmo ocorre com '>', '|+', '>+' e para 'codigo')
  ```
  O mesmo permite remover/alterar um `tipo: |\n  desenho` já existente sem disparar o bloqueio.

### [MÉDIA-7] Perda silenciosa de espaço/tab final em valores que começam com zero à esquerda (`leadingZero`)
- **Local:** `scalarText` (`frontmatter.ts:207`).
- **Causa:** `(node.value === text || leadingZero.test(text))` permite emitir sem aspas qualquer texto começando por `[+-]?0\d` que faça parse como escalar plain, mesmo terminando com espaço ou tab (descartados pelo parser YAML na releitura). Afeta qualquer campo de texto plain ou item plain de lista (fluxo ou bloco).
- **Reprodução:**
  ```ts
  const md = '---\na: texto\n---\n'
  const after = applyTextEdits(md, editFrontmatter(md, { type: 'value', key: 'a', value: '0008 ' }))
  // after === '---\na: 0008 \n---\n'
  // readFrontmatter(after).entries[0].text === '0008' (espaço perdido; igual com '0008\t' e em '[a, b]')
  ```

### [BAIXA-8] `add` aceita escalares multilinha entre aspas (criando campo já travado em `source`) e listas com comentário
- **Local:** `scalarText` (`frontmatter.ts:174-182`).
- **Reprodução:**
  ```ts
  const md = '---\na: 1\n---\n'
  const after = applyTextEdits(md, editFrontmatter(md, { type: 'add', key: 'novo', value: '"linha 1\n  linha 2"' }))
  // after === '---\na: 1\nnovo: "linha 1\n  linha 2"\n---\n'
  // readFrontmatter(after).entries[1].kind === 'source' (recém-criado e já bloqueado no formulário)
  ```
  Da mesma forma, `value: '[a, # com\n  b]'` injeta comentário YAML na lista durante `add`.

### [BAIXA-9] `validateKey` aceita caracteres de controle (`\u0000`, `\t`, `\u0085`, `\u2028`, `\u2029`)
- **Local:** `validateKey` (`frontmatter.ts:255-265`).
- **Reprodução:**
  ```ts
  applyTextEdits('---\na: 1\n---\n', editFrontmatter('---\na: 1\n---\n', { type: 'add', key: 'a\u0000b', value: '1' }))
  // '---\na: 1\na\u0000b: 1\n---\n'  (NUL é proibido pela gramática YAML 1.2)
  ```

---

## Pontos validados sem falhas

- **Edição mínima byte a byte:** em todas as 4.240 operações aceitas do fuzzer (incluindo CRLF/LF misto, emojis compostos `👨‍👩‍👧‍👦`, combining marks `café`, chaves com aspas e dois-pontos `"a: b"` / `'c: d'` / `a:b`, comentários inline e blocos multilinha `|`/`>` vizinhos), nenhum byte fora do intervalo do campo editado foi modificado.
- **Desfazer (Undo):** nas 2.159 cadeias de edições sucessivas, a inversão dos `TextEdit[]` restaurou o documento original byte a byte em 100% dos casos.
- **Documento só com `---`:** `---` (`absent`), `---\n` (`invalid`), `---\n---` (`ready` vazio com `add` funcional) e `---\n---\n---\n` (terceiro `---` preservado no corpo) comportaram-se corretamente.
- **Comentários em listas vazias (correção do commit `5b4f5937`):** `tags: [ # manter\n ]` e demais comentários dentro de listas fluxo/bloco foram detectados e preservados sem perda.
