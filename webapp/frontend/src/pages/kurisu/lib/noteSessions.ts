// O que o Caderno lembra de cada nota enquanto a página está aberta, por ID: estado do editor, última versão lida,
// rolagem e desenhos vivos. Mora no shell, então sobrevive a trocar de aba e a visitar outra tela.

import { createNoteEditorSession, sessionText, type NoteEditorSession } from '../../../design/ui/note-editor'
import type { DrawingHandle, DrawingView } from '../components/DrawingEditor'
import type { Note } from '../types'
import { NoteProperties } from './noteProperties'

/** Rolagem guardada: a linha que estava no topo (`pos`) e quantos px ela já tinha subido. Sem linha, vale `top`. */
export interface ScrollSpot { top: number; pos: number | null; offset: number }

export class NoteSessions {
  readonly editor: NoteEditorSession = createNoteEditorSession()
  readonly properties: NoteProperties
  readonly notes = new Map<string, Note>()
  readonly scroll = new Map<string, ScrollSpot>()
  readonly drawings = new Map<string, DrawingHandle>()
  readonly views = new Map<string, DrawingView>()

  /** @param account Dono dos rascunhos guardados na sessão do navegador; vazio = não guarda. */
  constructor(account = '') { this.properties = new NoteProperties(this.editor, account) }

  /** Texto que a pessoa vê (ou deixou) nesta nota; `null` se nada daqui pode ser mais novo que o servidor. */
  text(id: string): string | null {
    const drawing = this.drawings.get(id)
    return drawing ? drawing.getText() : sessionText(this.editor, id)
  }

  /** Esquece as notas que não estão em aba nenhuma. */
  keepOnly(ids: ReadonlySet<string>): void {
    for (const map of [this.editor.states, this.properties.panels, this.notes, this.scroll, this.views] as Map<string, unknown>[]) {
      for (const id of map.keys()) if (!ids.has(id)) map.delete(id)
    }
  }
}
