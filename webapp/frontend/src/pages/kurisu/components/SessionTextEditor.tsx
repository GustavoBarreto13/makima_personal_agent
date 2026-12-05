// Texto de uma sessão (leitura, episódio, exibição) dentro de um formulário dos agentes — o mesmo editor do Caderno
// (NoteEditor), com `@` (Komi) e `/` (outros agentes), no lugar do `textarea`. Diferente do SectionEditor ele NÃO grava
// sozinho: devolve o texto ao formulário, que salva com o registro do dia; o espelho na nota do item é feito pelo push
// do agente (spec 080, fatia 3). Só entra pelo SessionTextField (React.lazy) para não pesar o bundle principal.

import { useCallback, useId, useRef, useState } from 'react'
import { NoteEditor, type NoteEditorHandle } from '../../../design/ui/note-editor'
import { useNoteCompletion } from './useNoteCompletion'
import './sectionEditor.css'

export interface SessionTextEditorProps {
  /** Texto de partida. Mudanças posteriores deste valor NÃO reescrevem o editor: o formulário é dono do rascunho. */
  value: string
  onChange: (text: string) => void
  label: string
  placeholder?: string
  /** Altura mínima: `compact` (uma linha sobre a sessão) ou `roomy` (resenha de filme). */
  size?: 'compact' | 'roomy'
  /** Ctrl/Cmd+Enter: o editor (CodeMirror) engoliria o atalho de "salvar" do formulário; ele chega aqui. */
  onSubmit?: () => void
}

export function SessionTextEditor({ value, onChange, label, placeholder, size = 'compact', onSubmit }: SessionTextEditorProps) {
  const id = useId()
  const editorRef = useRef<NoteEditorHandle>(null)
  const { data, preview } = useNoteCompletion()
  const [empty, setEmpty] = useState(!value.trim())
  const initial = useRef(value)
  const submitRef = useRef(onSubmit)
  submitRef.current = onSubmit

  const handle = useCallback((_: string, text: string) => { setEmpty(!text.trim()); onChange(text) }, [onChange])
  // Mantém o "vazio" da dica em dia a cada tecla (o onChange só chega depois do debounce).
  const onType = useCallback(() => {
    const t = editorRef.current?.getText()
    if (t !== null && t !== undefined) setEmpty(!t.trim())
  }, [])

  return (
    <div className="kr-sec kr-sess" data-size={size}>
      <div
        className="kr-sec-doc" role="group" aria-label={label}
        // Clicar no vazio do cartão (abaixo da última linha) leva o cursor ao fim, como num campo de texto comum.
        onMouseDown={(e) => { if (e.target === e.currentTarget || (e.target as HTMLElement).classList.contains('ds-note-doc')) { e.preventDefault(); editorRef.current?.focus(true) } }}
        onKeyDownCapture={(e) => {
          if (!onSubmit || !(e.ctrlKey || e.metaKey) || e.key !== 'Enter') return
          e.preventDefault(); e.stopPropagation()
          const t = editorRef.current?.getText()
          if (t !== null && t !== undefined) onChange(t)   // o que ainda não passou pelo debounce
          setTimeout(() => submitRef.current?.(), 0)       // depois da renderização: o salvar lê o rascunho já atualizado
        }}
      >
        <NoteEditor
          ref={editorRef}
          noteId={`sessao-${id}`}
          initialText={initial.current}
          onChange={handle}
          onType={onType}
          data={data}
          preview={preview}
          debounceMs={80}
          className="kr-sec-editor"
        />
        {empty && placeholder && <span className="kr-sec-hint" aria-hidden="true">{placeholder}</span>}
      </div>
    </div>
  )
}
