// Gravação automática do texto das notas, uma fila por nota (motor sem React, testável isolado).
//
// Regras:
//   • nunca duas gravações da mesma nota ao mesmo tempo: se chega texto novo no meio, vale só o mais recente;
//   • o `base_hash` de cada envio é o hash que o servidor devolveu na gravação anterior (ou o do texto aberto);
//   • gravação que ficou na fila offline atualiza o hash PREVISTO (sha256 do texto), senão a próxima sairia com
//     hash velho e viraria uma falsa cópia de conflito;
//   • conflito: o servidor guardou o texto numa cópia e manteve a nota; o saver passa a considerar a versão do
//     servidor como a atual e avisa a tela, que decide o que mostrar;
//   • o texto que não chegou ao servidor fica em `draft` até uma gravação dar certo: trocar de aba nunca o descarta;
//   • todo texto sai com o hash da versão em que foi escrito. Quando o servidor impõe outro texto, a `version` da nota
//     muda; o que ainda chegar de uma versão anterior (um canvas que está saindo da tela, uma imagem que demorou a subir)
//     vai com o hash antigo e o servidor o guarda numa cópia, em vez de apagar a versão nova;
//   • quem abre uma nota parte de `textOf`, o texto mais novo que existe aqui: hash e texto nunca são de versões diferentes.

import type { WriteResult } from '../../../lib/offlineWrites'
import type { Note, NoteSummary, SaveResult } from '../types'

export type Outcome =
  | { kind: 'saved'; note: Note; /** Palavras escritas hoje, quando o servidor contou esta gravação. */ today?: number }
  | { kind: 'queued' }
  | { kind: 'conflict'; copy: NoteSummary; note: Note; message?: string }
  /** Um texto feito sobre uma versão que já saiu ficou numa cópia. A nota e o que está na tela não mudam. */
  | { kind: 'copied'; copy: NoteSummary }
  | { kind: 'error'; message: string }
  /** O rascunho que não salvava voltou a ser igual ao texto salvo (a pessoa desfez): nada a enviar. */
  | { kind: 'clean' }

/** Edição do painel de Propriedades, que o servidor registra para "Desfazer ações recentes". `undoId` chega quando ela é
 *  gravada; continua vazio se o texto ficou só no aparelho ou não salvou. */
export interface PropertyMark { undoId?: number | null }

export interface SaverDeps {
  save: (id: string, text: string, baseHash: string, properties: boolean) => Promise<WriteResult<SaveResult>>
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
  /** Texto que está sendo enviado agora. */
  sending: string | null
  /** Muda quando o servidor impõe outro texto. Gravações daqui não a mudam. */
  version: number
  /** Últimas versões que saíram: o hash de cada uma e o último texto dela que já está guardado no servidor. */
  past: Past[]
  /** Textos de versões que já saíram e ainda não chegaram ao servidor. */
  late: Array<{ from: Past; text: string }>
  lateDone: Promise<void> | null
  /** Edições de propriedade que ainda não chegaram ao servidor. */
  marks: PropertyMark[]
}

interface Past { version: number; hash: string; kept: string }

let versions = 0
const entry = (text: string, hash: string, rev = 0): Entry =>
  ({ text, hash, inFlight: false, next: null, draft: null, queued: false, rev, done: Promise.resolve(), sending: null, version: ++versions, past: [], late: [], lateDone: null, marks: [] })

const failure = (err: unknown): Outcome => ({ kind: 'error', message: err instanceof Error ? err.message : 'Não foi possível salvar.' })

export class NoteSaver {
  private readonly entries = new Map<string, Entry>()

  constructor(private readonly deps: SaverDeps) {}

  /** Registra a nota aberta: o que o servidor tem agora. Reabrir uma nota com gravação em andamento não a perde. */
  open(id: string, text: string, hash: string): void {
    const cur = this.entries.get(id)
    if (cur?.inFlight) return
    this.entries.set(id, entry(text, hash, (cur?.rev ?? 0) + 1))
  }

  /** O texto do servidor passa a ser a base. `kept` = o que da versão que sai já está guardado lá. */
  private rebase(e: Entry, text: string, hash: string, kept = e.text): void {
    if (text !== kept) {
      e.past = [...e.past, { version: e.version, hash: e.hash, kept }].slice(-4)
      e.version = ++versions
    }
    e.text = text
    e.hash = hash
    e.rev++
  }

  /** Versão da nota. Quem edita fora do editor de texto (o canvas) a guarda ao abrir e a devolve em `submit`. */
  version(id: string): number {
    return this.entries.get(id)?.version ?? 0
  }

  /** Texto mais novo desta nota aqui: o que espera, o que está indo, o que falhou ou o último aceito. `null` = não aberta. */
  textOf(id: string): string | null {
    const e = this.entries.get(id)
    return e ? e.next ?? e.sending ?? e.draft ?? e.text : null
  }

  /** Marca a tirar ANTES de ler a nota do servidor, para `reconcile` saber se algo foi gravado enquanto ela vinha. */
  rev(id: string): number {
    return this.entries.get(id)?.rev ?? 0
  }

  /** Espera os envios em andamento (de uma nota, ou de todas). Nunca falha: o resultado sai em `status`. */
  async idle(id?: string): Promise<void> {
    const list = id === undefined ? [...this.entries.values()] : [this.entries.get(id)]
    await Promise.all(list.flatMap((e) => [e?.done, e?.lateDone]))
  }

  status(id: string): SaveStatus {
    const e = this.entries.get(id)
    if (!e) return 'saved'
    return e.inFlight || e.lateDone ? 'dirty' : e.draft !== null || e.late.length ? 'error' : e.queued ? 'queued' : 'saved'
  }

  /** Alguma nota tem texto que ainda não está no servidor nem na fila do aparelho? */
  hasUnsaved(): boolean {
    return [...this.entries.values()].some((e) => e.inFlight || e.draft !== null || e.late.length > 0)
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
    this.rebase(e, text, hash)
    return 'replace'
  }

  /** O servidor reescreveu a nota (moveu, ligou, restaurou, aplicou a IA). Mesma regra de `reconcile`: o que está pendente aqui fica. */
  adopt(id: string, text: string, hash: string, current: string | null): 'replace' | 'keep' {
    return this.reconcile(id, text, hash, current, this.rev(id))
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

  /**
   * Texto novo da nota (já com debounce do editor): grava se difere do que o servidor tem.
   * `version` = a versão sobre a qual ele foi feito, quando quem envia pode estar atrasado em relação à tela.
   * `mark` = o texto traz uma edição do painel de Propriedades.
   */
  async submit(id: string, text: string, version?: number, mark?: PropertyMark): Promise<void> {
    const e = this.entries.get(id)
    if (!e) return
    if (version !== undefined && version !== e.version) {
      // Versão que já saiu da memória: sem hash, o servidor sempre guarda numa cópia.
      const from = e.past.find((p) => p.version === version) ?? { version, hash: '', kept: '' }
      if (text !== from.kept && !e.late.some((l) => l.text === text)) e.late = [...e.late, { from, text }]
      return this.sendLate(id, e)
    }
    if (mark) e.marks = [...e.marks, mark]
    const late = this.sendLate(id, e)
    await this.save(id, e, text)
    await late
  }

  /** Guarda em cópias o que chegou de versões que já saíram. O que falhar espera a próxima tentativa. */
  private sendLate(id: string, e: Entry): Promise<void> {
    if (e.lateDone) return e.lateDone
    if (!e.late.length) return Promise.resolve()
    const run = async () => {
      while (e.late.length) {
        const { from, text } = e.late[0]
        let outcome: Outcome = { kind: 'clean' }
        try {
          const res = await this.deps.save(id, text, from.hash, false)
          from.kept = text
          e.late = e.late.slice(1)
          if (!res.queued && res.data.status === 'conflict') outcome = { kind: 'copied', copy: res.data.copy }
        } catch (err) { outcome = failure(err) }
        if (outcome.kind === 'error' || !e.late.length) e.lateDone = null
        this.deps.onOutcome(id, outcome)
        if (outcome.kind === 'error') return
      }
    }
    e.lateDone = run()
    return e.lateDone
  }

  private async save(id: string, e: Entry, text: string): Promise<void> {
    if (e.inFlight) { e.next = text; return e.done }
    if (text === e.text) {
      const failed = e.draft !== null
      e.draft = null
      e.marks = []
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
    e.sending = null
    e.draft = text
    e.rev++
    this.deps.onOutcome(id, { kind: 'error', message })
    return true
  }

  private async run(id: string, e: Entry, text: string): Promise<void> {
    e.inFlight = true
    e.sending = text
    e.rev++
    const marks = e.marks
    e.marks = []
    let outcome: Outcome
    try {
      const res = await this.deps.save(id, text, e.hash, marks.length > 0)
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
          // O que não pode ir ao servidor também não pode ir à cópia: fica na tela e, corrigido, vira uma cópia inteira.
          if (this.deps.validate?.(e.text, now)) { e.next = null; this.hold(id, e, now); return }
          text = now
          e.sending = now
          const more = await this.deps.save(res.data.copy.id, now, (await this.deps.hash(kept)) ?? '', false)
          if (!more.queued && more.data.status === 'conflict') res.data.copy = more.data.copy
          kept = now
          if (e.next === now) e.next = null
        }
        this.rebase(e, res.data.note.body_md, res.data.note.content_hash, kept)
        e.next = null
        e.queued = false
        outcome = { kind: 'conflict', copy: res.data.copy, note: res.data.note, message: res.data.message }
      } else {
        e.queued = false
        e.text = res.data.note.body_md
        e.hash = res.data.note.content_hash
        for (const mark of marks) mark.undoId = res.data.undo_id
        outcome = { kind: 'saved', note: res.data.note, today: res.data.today_words }
      }
      e.draft = null
    } catch (err) {
      e.draft = e.next ?? text
      e.marks = [...marks, ...e.marks]
      outcome = failure(err)
    }
    e.sending = null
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
