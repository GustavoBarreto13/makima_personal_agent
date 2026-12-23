// @vitest-environment jsdom
// Marcação vazia no meio do texto (`[[Nota|]]`, `[](endereço)`…): o editor precisa abrir a nota mesmo assim.
import { ensureSyntaxTree } from '@codemirror/language'
import { markdown, markdownLanguage } from '@codemirror/lang-markdown'
import { EditorState } from '@codemirror/state'
import { EditorView } from '@codemirror/view'
import { describe, expect, it } from 'vitest'
import { livePreview, type LivePreviewOptions } from './livePreview'

const opts = { resolveNote: () => false, onTag: () => {}, onOpenNote: () => {}, onOpenLink: () => {} } as unknown as LivePreviewOptions

describe('marcação sem conteúdo', () => {
  it.each(['[[Nota|]]', '[[Nota#Parte|]]', '[[Nota| ]]', '[[]]', '[[ ]]', '![[ ]]', '[[#]]', '[[|]]', '[](https://exemplo.invalid)', '![](foto.png)', '====', '== ==', '****', '** **', '~~~~', '``', '` `',
    '- [x]', '- [x] ', '- [ ] ', '- ', '> [!NOTE]', '> [!NOTE] ', '#', '# ', '## ', '|  |\n|---|\n|  |', '<span style="color:#D44C47"></span>', '<!---->', '<!--q:-->', '$$$$', '@[](komi:1)', '[](akane:movie:1)', '```\n```'])('abre a nota com %j', (trecho) => {
    const doc = `texto\n\nantes ${trecho} depois\n\n${trecho}\n`
    const make = (anchor: number) => {
      const state = EditorState.create({ doc, selection: { anchor }, extensions: [markdown({ base: markdownLanguage }), livePreview(opts)] })
      ensureSyntaxTree(state, doc.length, 5000)
      // Trocar a seleção refaz a marcação com a árvore completa.
      return state.update({ selection: { anchor: anchor ? 0 : doc.length } }).state
    }
    for (const anchor of [0, doc.indexOf(trecho) + 1, doc.length]) expect(make(anchor).sliceDoc()).toBe(doc)
  })

  it.each([['[[Nota|]]', 'Nota'], ['[[Nota#Parte|]]', 'Nota#Parte'], ['[[Nota|apelido]]', 'apelido'], ['[[Nota]]', 'Nota'], ['[[]]', '[[]]'], ['[[ ]]', '[[ ]]'], ['[[ |]]', '[[ |]]'], ['[[|]]', '[[|]]'], ['[ ](https://exemplo.invalid)', '[ ](https://exemplo.invalid)'], ['[](https://exemplo.invalid)', '[](https://exemplo.invalid)']])('%s aparece como %s', (trecho, visivel) => {
    const view = new EditorView({ state: EditorState.create({ doc: `texto\n\n${trecho}`, extensions: [markdown({ base: markdownLanguage }), livePreview(opts)] }) })
    expect(view.contentDOM.lastElementChild?.textContent).toBe(visivel)
    view.destroy()
  })
})
