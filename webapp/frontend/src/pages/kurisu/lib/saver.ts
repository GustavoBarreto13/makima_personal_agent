// Gravação automática do texto das notas, uma fila por nota (motor sem React, testável isolado).
//
// Regras:
//   • nunca duas gravações da mesma nota ao mesmo tempo: se chega texto novo no meio, vale só o mais recente;
//   • o `base_hash` de cada envio é o hash que o servidor devolveu na gravação anterior (ou o do texto aberto);
//   • gravação que ficou na fila offline atualiza o hash PREVISTO (sha256 do texto), senão a próxima sairia com
//     hash velho e viraria uma falsa cópia de conflito;
//   • conflito: o servidor guardou o texto numa cópia e manteve a nota; o saver passa a considerar a versão do
//     servidor como a atual e avisa a tela, que decide o que mostrar;
//   • o texto que não chegou ao servidor fica em `draft` até uma gravação dar certo: trocar de aba nunca o descarta.

import type { WriteResult } from '../../../lib/offlineWrites'
import type { Note, NoteSummary, SaveResult } from '../types'

export type Outcome =
  | { kind: 'saved'; note: Note; /** Palavras escritas hoje, quando o servidor contou esta gravação. */ today?: number }
  | { kind: 'queued' }
  | { kind: 'conflict'; copy: NoteSummary; note: Note; message?: string }
  | { kind: 'error'; message: string }
  /** O rascunho que não salvava voltou a ser igual ao texto salvo (a pessoa desfez): nada a enviar. */
  | { kind: 'clean' }

export interface SaverDeps {
  save: (id: string, text: string, baseHash: string) => Promise<WriteResult<SaveResult>>
  /** Hash do texto para prever o `content_hash` do servidor; `null` se o navegador não calcula. */
  hash: (text: string) => Promise<string | null>
  onOutcome: (id: string, outcome: Outcome) => void
  /** Motivo para NÃO enviar este texto (ex.: propriedades incompletas); compara com o último aceito. O texto fica no rascunho. */
  validate?: (accepted: string, text: string) => string | undefined
  /** Texto que a pessoa vê agora no editor desta nota (inclui o que o debounce ainda segura); `null` = sem editor. */
  latest?: (id: string) => string | null
}

/** Situação da gravação de uma nota, para a aba e o rodapé. */
export type SaveStatus = 'saved' | 'dirty' | 'queued' | 'error'

interface Entry {
  /** Último texto que o servidor (ou a fila) já tem. */
  text: string
  hash: string
  inFlight: boolean
  /** Texto mais novo que chegou durante um envio. */
  next: string | null
  /** Texto que falhou ao gravar e só existe aqui. */
  draft: string | null
  /** O último texto está na fila offline, ainda não no servidor. */
  queued: boolean
  /** Sobe a cada mudança: uma leitura do servidor pedida antes dela já nasce velha. */
  rev: number
  /** Termina quando não há mais envio em andamento. */
  done: Promise<void>
}

const entry = (text: string, hash: string, rev = 0): Entry =>
  ({ text, hash, inFlight: false, next: null, draft: null, queued: false, rev, done: Promise.resolve() })

export class NoteSaver {
  private readonly entries = new Map<string, Entry>()

  constructor(private readonly deps: SaverDeps) {}

  /** Registra a nota aberta: o que o servidor tem agora. Reabrir uma nota com gravação em andamento não a perde. */
  open(id: string, text: string, hash: string): void {
    const cur = this.entries.get(id)
    if (cur?.inFlight) return
    this.entries.set(id, entry(text, hash, (cur?.rev ?? 0) + 1))
  }

  /** O servidor tem outro texto (restaurou versão, resolveu conflito): passa a ser a base. */
  rebase(id: string, text: string, hash: string): void {
    this.entries.set(id, entry(text, hash, this.rev(id) + 1))
  }

  /** Marca a tirar ANTES de ler a nota do servidor, para `reconcile` saber se algo foi gravado enquanto ela vinha. */
  rev(id: string): number {
    return this.entries.get(id)?.rev ?? 0
  }

  /** Espera os envios em andamento (de uma nota, ou de todas). Nunca falha: o resultado sai em `status`. */
  async idle(id?: string): Promise<void> {
    const list = id === undefined ? [...this.entries.values()] : [this.entries.get(id)]
    await Promise.all(list.map((e) => e?.done))
  }

  status(id: string): SaveStatus {
    const e = this.entries.get(id)
    if (!e) return 'saved'
    return e.inFlight ? 'dirty' : e.draft !== null ? 'error' : e.queued ? 'queued' : 'saved'
  }

  /** Alguma nota tem texto que ainda não está no servidor nem na fila do aparelho? */
  hasUnsaved(): boolean {
    return [...this.entries.values()].some((e) => e.inFlight || e.draft !== null)
  }

  /** A fila offline foi enviada: o que estava só no aparelho já chegou. */
  synced(): void {
    this.entries.forEach((e) => { if (e.queued) { e.queued = false; e.rev++ } })
  }

  /**
   * A nota acabou de ser lida do servidor. Decide se a tela troca o texto pelo que veio.
   * `replace` = o servidor tem versão nova e aqui não há nada a perder; `keep` = vale o texto daqui (há rascunho, envio
   * recente ou edição ainda não enviada; se as versões divergirem, a próxima gravação vira cópia de conflito).
   */
  reconcile(id: string, text: string, hash: string, current: string | null, rev: number): 'replace' | 'keep' {
    const e = this.entries.get(id)
    if (!e) { this.entries.set(id, entry(text, hash)); return 'replace' }
    if (e.rev !== rev || e.inFlight || e.draft !== null || e.queued || hash === e.hash) return 'keep'
    if (current !== null && current !== e.text) return 'keep'
    this.rebase(id, text, hash)
    return 'replace'
  }

  /** Hash que o servidor tem (ou terá, se a gravação está na fila) para a nota; `null` se não foi aberta. */
  hashOf(id: string): string | null {
    return this.entries.get(id)?.hash ?? null
  }

  /** Último texto que o servidor (ou a fila) aceitou; `null` se a nota não foi aberta. */
  acceptedText(id: string): string | null {
    return this.entries.get(id)?.text ?? null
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
    if (e.inFlight) { e.next = text; return e.done }
    if (text === e.text) {
      const failed = e.draft !== null
      e.draft = null
      if (failed) this.deps.onOutcome(id, { kind: 'clean' })
      return
    }
    if (this.hold(id, e, text)) return
    e.done = this.run(id, e, text)
    await e.done
  }

  /** Texto que não pode ir ao servidor como está: fica no rascunho, com o aviso, até ser corrigido ou desfeito. */
  private hold(id: string, e: Entry, text: string): boolean {
    const message = this.deps.validate?.(e.text, text)
    if (!message) return false
    e.inFlight = false
    e.draft = text
    e.rev++
    this.deps.onOutcome(id, { kind: 'error', message })
    return true
  }

  private async run(id: string, e: Entry, text: string): Promise<void> {
    e.inFlight = true
    e.rev++
    let outcome: Outcome
    try {
      const res = await this.deps.save(id, text, e.hash)
      if (res.queued) {
        e.text = text
        e.queued = true
        const predicted = await this.deps.hash(text)
        if (predicted) e.hash = predicted
        outcome = { kind: 'queued' }
      } else if (res.data.status === 'conflict') {
        // O que foi digitado durante o envio também vai para a cópia. Se não couber lá, a gravação conta como falha:
        // o texto fica no editor e o hash antigo continua, então "Tentar de novo" guarda tudo numa cópia nova.
        let kept = text
        for (let now = this.deps.latest?.(id) ?? e.next; now !== null && now !== kept; now = this.deps.latest?.(id) ?? e.next) {
          text = now
          const more = await this.deps.save(res.data.copy.id, now, (await this.deps.hash(kept)) ?? '')
          if (!more.queued && more.data.status === 'conflict') res.data.copy = more.data.copy
          kept = now
          if (e.next === now) e.next = null
        }
        e.text = res.data.note.body_md
        e.hash = res.data.note.content_hash
        e.next = null
        e.queued = false
        outcome = { kind: 'conflict', copy: res.data.copy, note: res.data.note, message: res.data.message }
      } else {
        e.queued = false
        e.text = res.data.note.body_md
        e.hash = res.data.note.content_hash
        outcome = { kind: 'saved', note: res.data.note, today: res.data.today_words }
      }
      e.draft = null
    } catch (err) {
      e.draft = e.next ?? text
      outcome = { kind: 'error', message: err instanceof Error ? err.message : 'Não foi possível salvar.' }
    }
    // Fora do envio antes de avisar: quem escuta já lê o `status` certo. Com texto mais novo à espera, continua "salvando".
    e.inFlight = e.next !== null && e.next !== e.text
    e.rev++
    this.deps.onOutcome(id, outcome)
    const next = e.next
    e.next = null
    if (next === null || next === e.text) e.inFlight = false
    else if (!this.hold(id, e, next)) await this.run(id, e, next)
  }
}
