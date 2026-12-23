// Gravação automática do texto das notas, uma fila por nota (motor sem React, testável isolado).
//
// Regras:
//   • nunca duas gravações da mesma nota ao mesmo tempo: o que chega no meio espera numa fila de etapas. Texto digitado
//     ocupa uma etapa só (vale o mais recente); cada edição de propriedade tem a sua, porque o servidor registra um
//     Desfazer por gravação e juntar duas faria um Desfazer levar as duas;
//   • o `base_hash` de cada envio é o hash que o servidor devolveu na gravação anterior (ou o do texto aberto);
//   • gravação que ficou na fila offline atualiza o hash PREVISTO (sha256 do texto), senão a próxima sairia com
//     hash velho e viraria uma falsa cópia de conflito;
//   • conflito: o servidor guardou o texto numa cópia e manteve a nota; o saver passa a considerar a versão do
//     servidor como a atual e avisa a tela, que decide o que mostrar;
//   • o que não chegou ao servidor continua na fila até uma gravação dar certo: trocar de aba nunca o descarta;
//   • quando o servidor impõe outro texto, a `version` da nota muda. Ela é uma sequência, e não o hash: uma nota que vai
//     de A para R e volta para A tem o mesmo hash, mas já é outra versão. O que ainda chegar de uma versão anterior (um
//     canvas que está saindo da tela, uma imagem que demorou a subir) vai com `STALE_BASE`, que nunca coincide com um
//     hash de verdade, e o servidor só pode guardá-lo numa cópia;
//   • quem abre uma nota parte de `textOf`, o texto mais novo que existe aqui: hash e texto nunca são de versões diferentes.

import { defaultIsTransient } from '../../../design/core/offlineQueue'
import type { WriteResult } from '../../../lib/offlineWrites'
import type { Note, NoteSummary, SaveResult } from '../types'

/** Base de quem escreveu sobre uma versão que já saiu. Não é um SHA-256, então o servidor sempre responde com uma cópia. */
export const STALE_BASE = 'versao-anterior'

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
  /** O que ainda não chegou ao servidor, em ordem. Durante um envio, a primeira etapa é a que está indo. */
  queue: Step[]
  /** O último texto está na fila offline, ainda não no servidor. */
  queued: boolean
  /** Sobe a cada mudança: uma leitura do servidor pedida antes dela já nasce velha. */
  rev: number
  /** Termina quando não há mais envio em andamento. */
  done: Promise<void>
  /** Muda quando o servidor impõe outro texto. Gravações daqui não a mudam. */
  version: number
  /** Últimas versões que saíram e o último texto de cada uma que já está guardado no servidor. */
  past: Past[]
  /** Textos de versões que já saíram e ainda não chegaram ao servidor. */
  late: Array<{ from: Past; text: string }>
  lateDone: Promise<void> | null
}

/** Uma gravação a fazer. Com `mark`, é uma edição de propriedade e nunca se junta a outra. */
interface Step { text: string; mark?: PropertyMark }

interface Past { version: number; kept: string }

let versions = 0
const entry = (text: string, hash: string, rev = 0): Entry =>
  ({ text, hash, inFlight: false, queue: [], queued: false, rev, done: Promise.resolve(), version: ++versions, past: [], late: [], lateDone: null })

const failure = (err: unknown): Outcome => ({ kind: 'error', message: err instanceof Error ? err.message : 'Não foi possível salvar.' })

/** O servidor recusou este texto de vez (tentar de novo daria no mesmo)? Sessão vencida não conta. */
const refused = (err: unknown): boolean => ![401, 403].includes((err as { status?: number } | null)?.status ?? 0) && !defaultIsTransient(err)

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
      e.past = [...e.past, { version: e.version, kept }].slice(-4)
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
    return e ? e.queue.at(-1)?.text ?? e.text : null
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
    return e.inFlight || e.lateDone ? 'dirty' : e.queue.length || e.late.length ? 'error' : e.queued ? 'queued' : 'saved'
  }

  /** Alguma nota tem texto que ainda não está no servidor nem na fila do aparelho? */
  hasUnsaved(): boolean {
    return [...this.entries.values()].some((e) => e.queue.length > 0 || e.late.length > 0)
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
    if (e.rev !== rev || e.inFlight || e.queue.length || e.queued || hash === e.hash) return 'keep'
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
      const from = e.past.find((p) => p.version === version) ?? { version, kept: '' }
      if (!e.past.includes(from)) e.past = [...e.past, from]
      if (text !== from.kept && !e.late.some((l) => l.text === text)) e.late = [...e.late, { from, text }]
      return this.sendLate(id, e)
    }
    const late = this.sendLate(id, e)
    await this.save(id, e, text, mark)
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
          const res = await this.deps.save(id, text, STALE_BASE, false)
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

  private async save(id: string, e: Entry, text: string, mark?: PropertyMark): Promise<void> {
    if (!e.inFlight && text === e.text) {
      const failed = e.queue.length > 0
      e.queue = []
      if (failed) this.deps.onOutcome(id, { kind: 'clean' })
      return
    }
    this.push(e, text, mark)
    if (!e.inFlight) e.done = this.run(id, e)
    await e.done
  }

  private push(e: Entry, text: string, mark?: PropertyMark): void {
    if (mark) { e.queue.push({ text, mark }); return }
    // Voltou a um texto que já está na fila (tentou de novo, ou desfez o que veio depois dele): a fila termina ali.
    const same = e.queue.findIndex((s) => s.text === text)
    if (same >= 0) { e.queue.length = same + 1; return }
    const tail = e.queue.at(-1)
    const sending = e.inFlight && e.queue.length === 1
    if (tail && !tail.mark && !sending) tail.text = text
    else e.queue.push({ text })
  }

  /** Tira da fila o que o servidor já tem. */
  private skipKnown(e: Entry): void {
    while (e.queue.length && e.queue[0].text === e.text) e.queue.shift()
  }

  /** Próxima etapa a enviar. `null` = nada a enviar, ou o texto não pode ir como está; nos dois casos o envio acabou. */
  private nextStep(id: string, e: Entry): Step | null {
    for (;;) {
      this.skipKnown(e)
      const step = e.queue[0]
      if (!step) { e.inFlight = false; return null }
      const message = this.deps.validate?.(e.text, step.text)
      if (!message) return step
      // Uma etapa mais nova já contém o que esta tinha.
      if (e.queue.length > 1) { e.queue.shift(); continue }
      this.stop(id, e, { kind: 'error', message })
      return null
    }
  }

  /** Encerra o envio com o que sobrou na fila à espera. Fora do envio antes de avisar: quem escuta já lê o `status` certo. */
  private stop(id: string, e: Entry, outcome: Outcome): void {
    e.inFlight = false
    e.rev++
    this.deps.onOutcome(id, outcome)
  }

  private async run(id: string, e: Entry): Promise<void> {
    e.inFlight = true
    for (let step = this.nextStep(id, e); step; step = this.nextStep(id, e)) {
      e.rev++
      let outcome: Outcome
      try {
        outcome = await this.send(id, e, step)
      } catch (err) {
        // Recusado de vez com texto mais novo atrás: insistir nesta etapa prenderia o que a pessoa escreveu depois.
        if (refused(err) && e.queue.length > 1) { e.queue.shift(); continue }
        outcome = failure(err)
      }
      if (outcome.kind !== 'error') this.skipKnown(e)
      if (outcome.kind === 'error' || !e.queue.length) { this.stop(id, e, outcome); return }
      // Com mais etapas à espera, a nota continua "salvando".
      e.rev++
      this.deps.onOutcome(id, outcome)
    }
  }

  /** Envia uma etapa e, se ela foi aceita, a tira da fila. */
  private async send(id: string, e: Entry, step: Step): Promise<Outcome> {
    const res = await this.deps.save(id, step.text, e.hash, !!step.mark)
    if (res.queued) {
      const predicted = await this.deps.hash(step.text)
      e.text = step.text
      e.queued = true
      if (predicted) e.hash = predicted
      e.queue.shift()
      return { kind: 'queued' }
    }
    if (res.data.status === 'conflict') {
      // O que foi digitado durante o envio também vai para a cópia. Se não couber lá, a gravação conta como falha:
      // o texto fica na fila e o hash antigo continua, então "Tentar de novo" guarda tudo numa cópia nova.
      const newest = () => this.deps.latest?.(id) ?? e.queue.at(-1)?.text ?? step.text
      let kept = step.text
      for (let now = newest(); now !== kept; now = newest()) {
        e.queue = [{ text: now }]
        // O que não pode ir ao servidor também não pode ir à cópia: fica na tela e, corrigido, vira uma cópia inteira.
        const message = this.deps.validate?.(e.text, now)
        if (message) return { kind: 'error', message }
        const more = await this.deps.save(res.data.copy.id, now, (await this.deps.hash(kept)) ?? STALE_BASE, false)
        if (!more.queued && more.data.status === 'conflict') res.data.copy = more.data.copy
        kept = now
      }
      this.rebase(e, res.data.note.body_md, res.data.note.content_hash, kept)
      e.queue = []
      e.queued = false
      return { kind: 'conflict', copy: res.data.copy, note: res.data.note, message: res.data.message }
    }
    e.queued = false
    e.text = res.data.note.body_md
    e.hash = res.data.note.content_hash
    if (step.mark) step.mark.undoId = res.data.undo_id
    e.queue.shift()
    return { kind: 'saved', note: res.data.note, today: res.data.today_words }
  }
}
