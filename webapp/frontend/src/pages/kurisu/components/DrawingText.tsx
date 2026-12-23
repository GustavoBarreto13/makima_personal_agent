// O texto escrito acima dos dados de um desenho, com a mesma aparência de uma nota: links, listas e imagens funcionam.
// Só leitura: quem grava a nota de desenho é o canvas, e ele devolve este texto como estava.

import { EditorState, Prec } from '@codemirror/state'
import { EditorView } from '@codemirror/view'
import { NoteEditor, type EditorSetup, type NoteEditorProps } from '../../../design/ui/note-editor'

const READ_ONLY: EditorSetup = {
  extensions: [
    EditorState.readOnly.of(true),
    // Marcar uma tarefa ou trocar a linguagem de um bloco também muda o texto: aqui nada muda.
    EditorState.changeFilter.of(() => false),
    Prec.highest(EditorView.contentAttributes.of({ 'aria-label': 'Texto do desenho' })),
  ],
}
const ignore = () => {}

export function DrawingText({ noteId, text, ...props }: { noteId: string; text: string } & Pick<NoteEditorProps, 'data' | 'preview' | 'font'>) {
  // Outro texto (veio do servidor, ou foi desfeito) abre de novo.
  return <NoteEditor key={text} className="kr-drawing-text" noteId={`desenho:${noteId}`} initialText={text} onChange={ignore} setup={READ_ONLY} selectionMenu={false} {...props} />
}
