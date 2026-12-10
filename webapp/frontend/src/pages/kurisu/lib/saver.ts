// Gravação automática do texto das notas, uma fila por nota (motor sem React, testável isolado).
//
// Regras:
//   • nunca duas gravações da mesma nota ao mesmo tempo: se chega texto novo no meio, vale só o mais recente;
//   • o `base_hash` de cada envio é o hash que o servidor devolveu na gravação anterior (ou o do texto aberto);
//   • gravação que ficou na fila offline atualiza o hash PREVISTO (sha256 do texto), senão a próxima sairia com
//     hash velho e viraria uma falsa cópia de conflito;
//   • conflito: o servidor guardou o texto numa cópia e manteve a nota; o saver passa a considerar a versão do
//     servidor como a atual e avisa a tela, que decide o que mostrar.

import type { WriteResult } from '../../../lib/offlineWrites'
import type { Note, NoteSummary, SaveResult } from '../types'

export type Outcome =
  | { kind: 'saved'; note: Note; /** Palavras escritas hoje, quando o servidor contou esta gravação. */ today?: number }
  | { kind: 'queued' }
  | { kind: 'conflict'; copy: NoteSummary; note: Note; message?: string }
  | { kind: 'error'; message: string }

export interface SaverDeps {
  save: (id: string, text: string, baseHash: string) => Promise<WriteResult<SaveResult>>
  /** Hash do texto para prever o `content_hash` do servidor; `null` se o navegador não calcula. */
  hash: (text: string) => Promise<string | null>
  onOutcome: (id: string, outcome: Outcome) => void
}

interface Entry {
  /** Último texto que o servidor (ou a fila) já tem. */
  text: string
  hash: string
  inFlight: boolean
  /** Texto mais novo que chegou durante um envio. */
  next: string | null
}

export class NoteSaver {
  private readonly entries = new Map<string, Entry>()

  constructor(private readonly deps: SaverDeps) {}

  /** Registra a nota aberta: o que o servidor tem agora. Reabrir uma nota com gravação em andamento não a perde. */
  open(id: string, text: string, hash: string): void {
    const cur = this.entries.get(id)
    if (cur?.inFlight) return
    this.entries.set(id, { text, hash, inFlight: false, next: null })
  }

  /** O servidor tem outro texto (restaurou versão, resolveu conflito): passa a ser a base. */
  rebase(id: string, text: string, hash: string): void {
    this.entries.set(id, { text, hash, inFlight: false, next: null })
  }

  /** Hash que o servidor tem (ou terá, se a gravação está na fila) para a nota; `null` se não foi aberta. */
  hashOf(id: string): string | null {
    return this.entries.get(id)?.hash ?? null
  }

  /** Há texto ainda não enviado (ou em envio) para esta nota? */
  isDirty(id: string, current: string): boolean {
    const e = this.entries.get(id)
    return !!e && (e.inFlight || e.text !== current)
  }

  /** Texto novo da nota (já com debounce do editor): grava se difere do que o servidor tem. */
  async submit(id: string, text: string): Promise<void> {
    const e = this.entries.get(id)
    if (!e) return
    if (e.inFlight) { e.next = text; return }
    if (text === e.text) return
    await this.run(id, e, text)
  }

  private async run(id: string, e: Entry, text: string): Promise<void> {
    e.inFlight = true
    try {
      const res = await this.deps.save(id, text, e.hash)
      if (res.queued) {
        e.text = text
        const predicted = await this.deps.hash(text)
        if (predicted) e.hash = predicted
        this.deps.onOutcome(id, { kind: 'queued' })
      } else if (res.data.status === 'conflict') {
        e.text = res.data.note.body_md
        e.hash = res.data.note.content_hash
        e.next = null
        this.deps.onOutcome(id, { kind: 'conflict', copy: res.data.copy, note: res.data.note, message: res.data.message })
      } else {
        e.text = res.data.note.body_md
        e.hash = res.data.note.content_hash
        this.deps.onOutcome(id, { kind: 'saved', note: res.data.note, today: res.data.today_words })
      }
    } catch (err) {
      this.deps.onOutcome(id, { kind: 'error', message: err instanceof Error ? err.message : 'Não foi possível salvar.' })
    } finally {
      e.inFlight = false
    }
    const next = e.next
    e.next = null
    if (next !== null && next !== e.text) await this.run(id, e, next)
  }
}
