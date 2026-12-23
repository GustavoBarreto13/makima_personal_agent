// Editor de código do Caderno: um CodeMirror "de editor de código" (números de linha, dobrar, busca Ctrl+F, fechar
// colchetes, Tab que indenta). Serve a duas telas: o diálogo "Abrir como editor" de um bloco de uma nota e a nota de
// código inteira. O texto é só o código, sem as cercas ```: quem usa o editor cuida do Markdown em volta.

import { closeBracketsKeymap, closeBrackets } from '@codemirror/autocomplete'
import { defaultKeymap, history, historyKeymap, indentWithTab } from '@codemirror/commands'
import { bracketMatching, foldGutter, foldKeymap, indentOnInput, indentUnit } from '@codemirror/language'
import { search, searchKeymap } from '@codemirror/search'
import { Compartment, EditorState } from '@codemirror/state'
import { drawSelection, EditorView, highlightActiveLine, highlightActiveLineGutter, keymap, lineNumbers } from '@codemirror/view'
import { useEffect, useRef, useState } from 'react'
import { Modal } from '../overlay'
import { Button } from '../primitives'
import { codeTheme, findCodeLanguage } from './codeTheme'
import { languageLabel } from './codeFence'

/** Linguagens em que 2 espaços é o recuo de costume; nas outras vale 4. */
const TWO_SPACES = new Set(['json', 'yaml', 'typescript', 'javascript', 'html', 'css', 'toml'])

// Propriedades do componente CodeEditor.
export interface CodeEditorProps {
  value: string
  /** Linguagem (`sql`, `py`…); vazia = sem cor, só a moldura de editor. */
  lang: string
  onChange?: (code: string) => void
  /** Ctrl+Enter: "salvar e fechar" no diálogo. */
  onSubmit?: () => void
  readOnly?: boolean
  autoFocus?: boolean
  /** Rótulo para leitor de tela. */
  label?: string
  className?: string
}

// Editor de código baseado em CodeMirror com realce de sintaxe sob demanda.
export function CodeEditor({ value, lang, onChange, onSubmit, readOnly, autoFocus, label = 'Editor de código', className }: CodeEditorProps) {
  const host = useRef<HTMLDivElement>(null)
  const viewRef = useRef<EditorView | null>(null)
  const language = useRef(new Compartment())
  const indent = useRef(new Compartment())
  // As funções de quem usa entram por ref: o editor monta uma vez e nunca fica com uma função velha.
  const live = useRef({ onChange, onSubmit })
  live.current = { onChange, onSubmit }

  useEffect(() => {
    const parent = host.current
    if (!parent) return
    const view = new EditorView({
      parent,
      state: EditorState.create({
        doc: value,
        extensions: [
          lineNumbers(),
          highlightActiveLineGutter(),
          foldGutter(),
          drawSelection(),
          highlightActiveLine(),
          history(),
          bracketMatching(),
          closeBrackets(),
          indentOnInput(),
          search({ top: true }),
          codeTheme,
          language.current.of([]),
          indent.current.of(indentUnit.of('    ')),
          EditorState.readOnly.of(!!readOnly),
          // `data-autofocus`: dentro de um diálogo, é aqui que o foco começa (e não no botão de fechar).
          EditorView.contentAttributes.of({ 'aria-label': label, ...(autoFocus ? { 'data-autofocus': '' } : {}), spellcheck: 'false', autocapitalize: 'off', autocorrect: 'off' }),
          keymap.of([
            { key: 'Mod-Enter', run: () => { live.current.onSubmit?.(); return !!live.current.onSubmit } },
            ...closeBracketsKeymap, ...defaultKeymap, ...searchKeymap, ...historyKeymap, ...foldKeymap, indentWithTab,
          ]),
          EditorView.updateListener.of((u) => { if (u.docChanged) live.current.onChange?.(u.state.doc.toString()) }),
        ],
      }),
    })
    viewRef.current = view
    if (autoFocus) view.focus()
    return () => { view.destroy(); viewRef.current = null }
    // O editor monta uma vez; valor e linguagem chegam pelos efeitos abaixo.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Linguagem: a gramática carrega sob demanda (não pesa no início); até chegar o texto aparece sem cor.
  useEffect(() => {
    const view = viewRef.current
    if (!view) return
    let alive = true
    const id = lang.trim().toLowerCase()
    view.dispatch({ effects: indent.current.reconfigure(indentUnit.of(TWO_SPACES.has(id) ? '  ' : '    ')) })
    const desc = findCodeLanguage(lang)
    if (!desc) { view.dispatch({ effects: language.current.reconfigure([]) }); return }
    desc.load().then((support) => {
      if (alive && viewRef.current === view) view.dispatch({ effects: language.current.reconfigure(support) })
    }).catch(() => { /* sem rede para baixar a gramática: segue sem cor */ })
    return () => { alive = false }
  }, [lang])

  // Texto trocado por fora (a nota foi recarregada): só mexe se for diferente do que o editor já tem.
  useEffect(() => {
    const view = viewRef.current
    // Pelo documento: a quebra do Windows em `value` não conta como texto diferente.
    if (!view || view.state.doc.eq(view.state.toText(value))) return
    view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: value } })
  }, [value])

  return <div ref={host} className={`ds-code-editor${className ? ` ${className}` : ''}`} />
}

// Propriedades do diálogo modal de edição de bloco de código.
export interface CodeEditorDialogProps {
  title?: string
  lang: string
  code: string
  /** Grava no bloco de origem. `false` = ele não está mais lá: a janela fica aberta com o texto. */
  onSave: (code: string) => boolean
  onClose: () => void
}

/** "Abrir como editor": o código de um bloco numa janela grande. Salvar devolve o código; o bloco da nota é atualizado. */
export function CodeEditorDialog({ title, lang, code, onSave, onClose }: CodeEditorDialogProps) {
  const text = useRef(code)
  const [dirty, setDirty] = useState(false)
  const [lost, setLost] = useState(false)
  // Persiste o código editado e fecha o diálogo.
  const save = () => { if (onSave(text.current)) { done.current = true; onClose() } else setLost(true) }

  // A tela saiu de baixo da janela (Voltar do navegador): o que foi digitado vai para o bloco de origem.
  const done = useRef(false)
  const live = useRef({ onSave, dirty })
  live.current = { onSave, dirty }
  useEffect(() => () => { queueMicrotask(() => { if (!done.current && live.current.dirty) live.current.onSave(text.current) }) }, [])
  return (
    <Modal
      title={title || `Código ${languageLabel(lang)}`}
      size="xl"
      dirty={dirty}
      onClose={() => { done.current = true; onClose() }}
      headerExtra={<span className="ds-code-hint">Ctrl+Enter salva</span>}
      footer={<><Button onClick={() => { done.current = true; onClose() }}>Cancelar</Button><Button variant="primary" onClick={save}>Salvar</Button></>}
    >
      {lost && <p className="ds-code-lost" role="alert">O bloco de origem mudou ou saiu da nota. Copie o código daqui e cole onde quiser.</p>}
      <CodeEditor
        value={code}
        lang={lang}
        autoFocus
        onChange={(c) => { text.current = c; setDirty(c !== code) }}
        onSubmit={save}
        className="ds-code-editor-dialog"
      />
    </Modal>
  )
}
