// O texto escrito acima dos dados de um desenho, com a mesma aparência de uma nota: links, listas e imagens funcionam.
// Só leitura: quem grava a nota de desenho é o canvas, e ele devolve este texto como estava.

import { forwardRef } from 'react'
import { EditorState, Prec } from '@codemirror/state'
import { EditorView } from '@codemirror/view'
import { NoteEditor, type EditorSetup, type NoteEditorHandle, type NoteEditorProps } from '../../../design/ui/note-editor'

const READ_ONLY: EditorSetup = {
  extensions: [
    EditorState.readOnly.of(true),
    // Marcar uma tarefa ou trocar a linguagem de um bloco também muda o texto: aqui nada muda.
    EditorState.changeFilter.of(() => false),
    Prec.highest(EditorView.contentAttributes.of({ 'aria-label': 'Texto do desenho' })),
  ],
}
const ignore = () => {}

type Props = { noteId: string; text: string } & Pick<NoteEditorProps, 'data' | 'preview' | 'font'>

// O `ref` é o do editor: é por ele que o Sumário leva até um título deste texto.
export const DrawingText = forwardRef<NoteEditorHandle, Props>(function DrawingText({ noteId, text, ...props }, ref) {
  // Outro texto (veio do servidor, ou foi desfeito) abre de novo.
  return <NoteEditor ref={ref} key={text} className="kr-drawing-text" noteId={`desenho:${noteId}`} initialText={text} onChange={ignore} setup={READ_ONLY} selectionMenu={false} {...props} />
})
