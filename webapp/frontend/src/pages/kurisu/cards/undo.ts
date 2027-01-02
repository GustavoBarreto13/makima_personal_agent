// Histórico único do Desfazer dos flashcards: respostas da revisão e ações do editor, na ordem em que aconteceram.
import { useSyncExternalStore } from 'react'
import { dismissToast, pluralize, toast } from '../../../design'
import { ApiError } from '../../../lib/api'
import { cardsApi, type BridgeCall, type BridgeLot, type BulkBody, type CareCall, type FilteredCall, type Proposal, type ProposalAction, type Structure } from './api/cardsApi'
import { undoMedia, type MediaChange } from './core/fieldMedia'
import { equal, readDraft, writeDraft, type Draft, type Form } from './drafts'
import { mergeForm, readOcclusion, sameForm, writeOcclusion, type OcclusionForm } from './occlusionDrafts'
import { readModelDraft, writeModelDraft, type ModelDraft } from './modelDrafts'
import type { OutboxRecord } from './offline/cardsDb'
import { disconnected, offlineCards } from './offline/runtime'
import type { TemplateForm, FieldForm } from './core/models'

/** Pino de um campo: o valor a gravar e o identificador do pedido, que se repete se a rede cair. */
export interface Pin { typeId: number; field: string; sticky: boolean; client_op_id: string }

const labels = {
  create: 'Desfazer criação', update: 'Desfazer edição', delete: 'Desfazer exclusão', sticky: 'Desfazer pino', discard: 'Desfazer descarte',
  attach: 'Desfazer mídia', detach: 'Desfazer remoção', dismiss: 'Desfazer dispensa', cancel: 'Desfazer cancelamento',
  review: 'Desfazer resposta', flag: 'Desfazer bandeira', bury: 'Desfazer enterrar', suspend: 'Desfazer suspensão',
  apply: 'Desfazer aprovação', revert: 'Desfazer volta do lote', reject: 'Desfazer rejeição', reopen: 'Desfazer reabertura',
  type_create: 'Desfazer modelo novo', type_update: 'Desfazer edição do modelo', type_delete: 'Desfazer exclusão do modelo',
  type_discard: 'Desfazer descarte', type_part: 'Desfazer remoção', preset: 'Desfazer opções', preset_delete: 'Desfazer exclusão',
  mask_add: 'Desfazer máscara', mask_change: 'Desfazer ajuste', mask_remove: 'Desfazer remoção', mask_group: 'Desfazer grupo', mask_split: 'Desfazer separação',
  bulk_move: 'Desfazer mudança', bulk_tags: 'Desfazer etiquetas', bulk_suspend: 'Desfazer suspensão', bulk_resume: 'Desfazer reativação',
  bulk_flag: 'Desfazer bandeiras', bulk_delete: 'Desfazer exclusão', bulk_forget: 'Desfazer esquecimento', bulk_off: 'Desfazer desativação',
  filtered_create: 'Desfazer criação', filtered_rebuild: 'Desfazer reconstrução', filtered_empty: 'Desfazer esvaziar', filtered_delete: 'Desfazer exclusão', deck_delete: 'Desfazer exclusão',
  bridge_note: 'Desfazer cards', bridge_tutor: 'Desfazer card',
  care_fix: 'Desfazer correção', care_clean: 'Desfazer limpeza',
  offline_download: 'Desfazer download', offline_remove: 'Desfazer remoção offline', offline_discard: 'Desfazer descarte da resposta',
  mask_mode: 'Desfazer modo', mask_image: 'Desfazer imagem',
}
/** Gravação em modelo, preset ou baralho. Um preset criado não tem revisão: desfazer é apagá-lo. */
export type Step = { on: Structure; revision: number } | { createdPreset: number }
/** Uma ação já feita e como revertê-la. Só dados, sem funções: precisa caber no sessionStorage. */
export interface Action {
  kind: keyof typeof labels
  text: string // aviso mostrado junto do Desfazer
  noteId?: number
  revisions?: number[] // da mais antiga para a mais nova
  pin?: Pin
  form?: Form // texto do card criado, para devolver ao formulário
  draft?: Draft // texto descartado
  media?: MediaChange & { field: string; base: Form } // mídia que entrou ou saiu; `base` é o que estava salvo
  swapped?: boolean // texto que saiu do editor para outro voltar
  review?: { card_id: number; client_rev_id: string; offline?: boolean }
  offlineDeck?: number
  discardedReviews?: OutboxRecord[]
  flag?: { card_id: number; flag: number } // bandeira de antes
  steps?: Step[] // da mais antiga para a mais nova
  // Rascunho do modelo como estava antes. Com `part`, só o que foi tirado volta, e o texto digitado depois fica.
  model?: { id: number; draft?: ModelDraft; part?: { index: number; template?: TemplateForm; field?: FieldForm } }
  // Oclusão de imagem: o editor antes e depois da ação. `base` é o que estava salvo.
  occlusion?: { slot: number; before: OcclusionForm; after: OcclusionForm; base: OcclusionForm }
  bulk?: number // ação em massa que o servidor desfaz de uma vez
  care?: number // correção ou limpeza da coleção
  bridge?: BridgeLot // cards criados a partir do Caderno ou do Tutor
  // Pedidos cuja resposta se perdeu: podem ter sido gravados. Repetir o mesmo pedido devolve a revisão a desfazer.
  lostBulk?: BulkBody
  lostDeck?: FilteredCall
  lostCare?: CareCall
  lostBridge?: BridgeCall
  lostWeights?: { preset: number; weights: number[] }
  proposal?: string // lote de melhorias que mudou de estado
  release?: number[] // cards a devolver à fila (enterrar e suspender)
  block?: { id: string; done: number } // bloco de revisão e o progresso dele no momento da ação
}
/** Guardam um arquivo que só existe na memória desta página. */
const holdsFile = ({ kind }: Action) => kind === 'dismiss' || kind === 'cancel'
export const undoLabel = (action?: Action) => action ? labels[action.kind] : 'Desfazer'

// Fica fora dos componentes: fechar o editor ou sair da revisão não encerra o Desfazer.
interface State { history: readonly Action[]; running: boolean; undone: number; edits: number }
const KEY = 'makima:cards:undo'
function stored(): Action[] {
  try {
    const list: unknown = JSON.parse(sessionStorage.getItem(KEY) ?? '[]')
    return Array.isArray(list) ? list.filter(action => action?.kind in labels && !holdsFile(action)) : []
  } catch { return [] }
}
/** Recarregar a página não tira o Desfazer. */
function store(history: readonly Action[]) {
  const write = (list: readonly Action[]) => sessionStorage.setItem(KEY, JSON.stringify(list))
  try { write(history) } catch {
    // Sem espaço, os textos ficam de fora: o essencial é poder desfazer o que foi gravado.
    try { write(history.filter(a => !a.draft && !a.model?.draft && !(a.occlusion && !a.revisions)).map(action => ({ ...action, form: undefined, occlusion: undefined }))) } catch { /* sem armazenamento, vale até recarregar */ }
  }
}
const fresh = (): State => ({ history: stored(), running: false, undone: 0, edits: 0 })
let state = fresh()
let notice: { id: number; text: string; action: Action } | undefined
const views = new Set<() => void>()
type Listener = (action: Action, refused: boolean) => unknown
const listeners = new Set<Listener>()

function set(changes: Partial<State>) {
  state = { ...state, ...changes }
  if (changes.history) store(changes.history)
  views.forEach(run => run())
}
function subscribe(run: () => void) {
  views.add(run)
  return () => { views.delete(run) }
}

// Gravações ainda sem resposta do servidor. A pessoa pode sair da revisão e voltar antes do fim: buscar a
// fila cedo demais traria o mesmo card e o gravaria duas vezes.
let writes: Promise<unknown> = Promise.resolve()
/** Registra uma gravação em andamento e a devolve sem mudanças. */
export function track<T>(write: Promise<T>) {
  writes = Promise.allSettled([writes, write])
  return write
}
/** Termina quando nenhuma gravação está em andamento. */
export const settled = () => writes

let activeAction: Promise<unknown> = Promise.resolve()
/** Aguarda também o aviso final da ação, antes de limpar o histórico ao sair. */
export const whenIdle = () => activeAction

/** Uma tarefa por vez: responder um card e desfazer não se cruzam. Devolve false se outra está em andamento. */
export async function exclusive(task: () => Promise<unknown>) {
  if (state.running) return false
  set({ running: true })
  const run = (async () => {
    try { await task() } finally { set({ running: false }) }
  })()
  activeAction = run.catch(() => undefined)
  await run
  return true
}

function hide() {
  if (notice) dismissToast(notice.id)
  notice = undefined
}
/** Mostra o aviso com Desfazer, no lugar do anterior. */
function show(text: string, action: Action) {
  hide()
  notice = { id: toast(text, { undo: () => void undo(action) }), text, action }
}

/** A ação ainda está no histórico? */
export const canUndo = (action: Action) => state.history.includes(action)
/** A ação mais recente do histórico que atende à condição. */
export const pastAction = (match: (action: Action) => boolean) => state.history.findLast(match)
/** A tentativa anterior desta mesma correção ou limpeza que ficou sem resposta, se ainda dá para desfazer. */
export const lostCare = (filenames?: string[]) =>
  state.history.findLast(a => a.lostCare && a.lostCare.filenames?.join('\n') === filenames?.join('\n'))
/**
 * Guarda a ação no histórico e oferece o Desfazer. `quiet` deixa só o botão da tela e o Ctrl+Z, sem aviso.
 * `replaces` é a versão anterior da mesma ação, de uma tentativa incompleta: um só Desfazer cobre as duas.
 */
export function offerUndo(action: Action, quiet = false, replaces?: Action) {
  set({ history: [...state.history.filter(a => a !== replaces), action] })
  if (quiet) hide()
  else show(action.text, action)
}

function drop(gone: (action: Action) => boolean) {
  if (notice && gone(notice.action)) hide()
  set({ history: state.history.filter(action => !gone(action)) })
}
/**
 * Tira do histórico as respostas de um card que mudou em outro aparelho: o servidor só desfaz a última do card, e
 * a daqui deixou de ser. Respostas do outbox ainda podem ser canceladas. Devolve se havia alguma a retirar.
 */
export function forgetReviews(cardId: number) {
  const mine = (action: Action) => action.review?.card_id === cardId && !action.review.offline
  const had = state.history.some(mine)
  drop(mine)
  return had
}

/** Mídias trocadas no texto que está no editor. As de antes de um descarte são do texto descartado. */
function mediaInEditor(noteId: number | undefined) {
  const start = state.history.map(a => a.kind === 'discard' && !a.swapped && a.noteId === noteId).lastIndexOf(true) + 1
  return new Set(state.history.slice(start).filter(a => a.noteId === noteId && (a.media || holdsFile(a))))
}
/**
 * Depois de salvar, o Desfazer do salvamento já cobre as mídias trocadas antes. No card novo isso também impede que a
 * mídia de um card entre no seguinte. As de um texto descartado ficam: ele pode voltar ao editor.
 */
export function forgetMedia(noteId?: number) {
  const gone = mediaInEditor(noteId)
  // Na edição a nota continua a mesma: o arquivo dispensado ainda pode voltar para ela.
  drop(a => gone.has(a) && (!!a.media || !noteId))
}

/** Respostas do servidor que não mudam ao repetir o pedido. */
export const isFinal = (err: unknown): err is ApiError => err instanceof ApiError && err.status >= 400 && err.status < 500 && ![401, 403, 408, 429].includes(err.status)

/** Mensagem de um erro ao gravar modelo ou opções: o servidor explica a recusa em texto pronto. */
export function explainSave(err: unknown) {
  if (!isFinal(err)) return 'Não foi possível concluir. O que você escreveu continua aqui, é só tentar de novo.'
  if (err.message.startsWith('HTTP')) return 'Não foi possível concluir. Confira o que mudou e tente de novo.'
  return err.message
}

/** Da mais nova para a mais antiga. Repetir após queda de rede é seguro: a já desfeita responde 200. */
export async function undoRevisions(revisions: readonly number[]) {
  for (const id of [...revisions].reverse()) await cardsApi.undoNote(id)
}
/** Desfaz a mídia no rascunho, que vale mesmo com o editor fechado. Devolve false se ela já não estava lá. */
function revertMedia({ media, noteId }: Action) {
  if (!media) return true
  const draft = readDraft(noteId) ?? { form: media.base, base: media.base, pending: [] }
  const old = draft.form.fields[media.field] ?? ''
  const text = undoMedia(old, media)
  if (text === old) return false
  const form = { ...draft.form, fields: { ...draft.form.fields, [media.field]: text } }
  writeDraft(noteId, draft.pending.length || !equal(form, draft.base) ? { ...draft, form } : undefined)
  return true
}
// Como desfazer cada decisão: o que fazer em cada estado, até chegar a um dos finais. Um estado fora da lista veio de
// outro lugar, e desfazer por cima dele apagaria uma decisão mais nova.
type Route = { end: Proposal['status'][]; steps: Partial<Record<Proposal['status'], ProposalAction>> }
const routes: Partial<Record<Action['kind'], Route>> = {
  apply: { end: ['proposed'], steps: { applied: 'undo', reverted: 'reopen' } },
  revert: { end: ['applied'], steps: { reverted: 'reopen', proposed: 'apply' } },
  reject: { end: ['proposed'], steps: { rejected: 'reopen' } },
  reopen: { end: ['rejected', 'reverted'], steps: { proposed: 'reject' } },
}
/** Parte do estado atual do servidor: se a resposta se perder no meio, tentar de novo continua de onde parou. */
async function revertProposal(id: string, { end, steps }: Route) {
  let { status } = (await cardsApi.proposal(id)).proposal
  while (!end.includes(status)) {
    const step = steps[status]
    if (!step) throw new ApiError('Esta proposta mudou em outro lugar. Nada foi alterado.', 409)
    status = (await cardsApi.decide(id, step)).proposal.status
  }
}
async function revertSteps(steps: readonly Step[]) {
  for (const step of [...steps].reverse()) {
    if ('createdPreset' in step) await cardsApi.deletePreset(step.createdPreset)
    else await cardsApi.undoStructure(step.on, step.revision)
  }
}
function revertModel({ id, draft, part }: NonNullable<Action['model']>) {
  const now = readModelDraft(id)
  if (!draft) return
  if (!part) return writeModelDraft(id, { ...draft, pending: now?.pending })
  if (!now) return writeModelDraft(id, { ...draft, pending: undefined })
  function back<T extends { key: string }>(list: T[], item?: T) {
    return !item || list.some(x => x.key === item.key) ? list : [...list.slice(0, part!.index), item, ...list.slice(part!.index)]
  }
  writeModelDraft(id, { ...now, form: { ...now.form, templates: back(now.form.templates, part.template), fields: back(now.form.fields, part.field) } })
}
/** Depois de salvar o modelo, o Desfazer do salvamento já cobre o que saiu do rascunho antes. */
export const forgetParts = (id: number) => drop(a => a.kind === 'type_part' && a.model?.id === id)

/** Depois de salvar, o Desfazer do salvamento já cobre o que mudou no desenho antes. */
export const forgetDrawing = (slot: number) => drop(a => a.kind.startsWith('mask_') && a.occlusion?.slot === slot)
/** Volta só o que a ação mudou no rascunho: o que foi desenhado ou escrito depois continua. */
function revertOcclusion({ kind, occlusion }: Action) {
  if (!occlusion) return
  const { slot, before, after, base } = occlusion
  const now = readOcclusion(slot)
  if (kind === 'create') return void (now || writeOcclusion(slot, { form: before, base, pending: [] }))
  const form = kind === 'discard' ? before : mergeForm(now?.form ?? after, after, before)
  writeOcclusion(slot, { form, base: now?.base ?? base, pending: now?.pending ?? [] })
}

/** Devolve um aviso quando parte da ação não pôde voltar. */
async function revert(action: Action): Promise<string | undefined> {
  const { kind, revisions, pin, review, flag, release, draft, noteId, proposal, steps, model } = action
  const route = routes[kind]
  if (proposal && route) await revertProposal(proposal, route)
  if (revisions) await undoRevisions(revisions)
  if (steps) await revertSteps(steps)
  if (model) revertModel(model)
  if (pin) await cardsApi.stickyField(pin.typeId, pin.field, pin.sticky, pin.client_op_id)
  if (action.offlineDeck !== undefined) {
    const { offlineDeck: id } = action
    const runtime = await offlineCards()
    await runtime.download(async media => {
      if (kind === 'offline_download') await media.remove(id)
      else {
        await runtime.engine.sync()
        if (!await runtime.db.get('decks', id)) throw new Error('Baralho indisponível.')
        const result = await media.downloadDeck(id)
        if (result.failed.length) throw new Error('Download incompleto.')
      }
    })
  }
  if (action.discardedReviews) await (await offlineCards()).engine.restore(action.discardedReviews)
  if (review?.offline) {
    const { db, engine } = await offlineCards()
    if (await engine.cancel(review.client_rev_id)) return
    if (disconnected()) throw new TypeError('Sem conexão.')
    await engine.sync()
    const pending = await db.get('revlog_outbox', review.client_rev_id)
    if (pending) {
      if (await engine.cancel(review.client_rev_id)) return
      throw new Error('A resposta ainda aguarda sincronização.')
    }
  }
  if (review) {
    await cardsApi.undo(review.card_id, review.client_rev_id)
    if (review.offline) void offlineCards().then(({ engine }) => engine.sync()).catch(() => {})
  }
  if (flag) await cardsApi.flag(flag.card_id, flag.flag)
  if (release && (kind === 'bury' || kind === 'suspend')) await Promise.all(release.map(id => cardsApi[kind]('cards', id, false)))
  revertOcclusion(action)
  // Pedidos em aberto são do editor, não do texto: os de um descarte antigo podem já ter terminado.
  if (draft) writeDraft(noteId, { ...draft, pending: readDraft(noteId)?.pending ?? [] })
  // O subbaralho criado junto sai no mesmo Desfazer, a não ser que já tenha outra coisa nele.
  const kept = 'Desfeito. Os cards voltaram, e o subbaralho ficou, porque já tem outra coisa nele.'
  if (action.bulk && (await cardsApi.undoBulk(action.bulk))?.deck_removed === false) return kept
  if (action.lostBulk) {
    const { revision_id } = await cardsApi.bulk(action.lostBulk)
    if (revision_id && (await cardsApi.undoBulk(revision_id))?.deck_removed === false) return kept
  }
  if (action.lostDeck) {
    const { revision_id } = await cardsApi.filtered(action.lostDeck)
    if (revision_id) await cardsApi.undoStructure('decks', revision_id)
  }
  if (action.lostWeights) {
    const { preset, weights } = action.lostWeights
    const { revision_id } = await cardsApi.applyWeights(preset, weights)
    if (revision_id) await cardsApi.undoStructure('presets', revision_id)
  }
  if (action.lostBridge) {
    const { lote_id, deck_revision_id } = await cardsApi.bridge(action.lostBridge)
    await cardsApi.undoBridge({ lote_id, ...(deck_revision_id && { deck_revision_id }) })
  }
  if (action.bridge) await cardsApi.undoBridge(action.bridge)
  const care = action.care ?? (action.lostCare && (await cardsApi.care(action.lostCare)).revision_id)
  if (care) {
    const { kept } = await cardsApi.undoCare(care)
    if (kept) return `Desfeito. ${pluralize(kept, 'item mudou depois e ficou como está', 'itens mudaram depois e ficaram como estão')}.`
  }
}

/** Por que o servidor recusou, sem culpa. */
function refusal({ kind }: Action, err: ApiError) {
  if (kind === 'review') return err.status === 409 ? 'Este card mudou em outro lugar, está tudo certo. Não dá mais para desfazer esta resposta por aqui.'
    : 'Não dá mais para desfazer esta resposta, está tudo certo. Vamos seguir com a fila atualizada.'
  if (kind === 'flag' || kind === 'bury' || kind === 'suspend') return 'Não dá mais para desfazer: o card mudou depois disso.'
  return err.message.startsWith('HTTP') ? 'Isto mudou depois disso. Nada foi alterado.' : err.message
}

/** O texto que está no editor e sairia para outro voltar, como ação desfazível. */
function typed({ noteId, model, occlusion }: Action): Action | undefined {
  if (occlusion) {
    const { slot } = occlusion
    const now = readOcclusion(slot)
    return now && !sameForm(now.form, now.base) ? { kind: 'discard', text: 'O desenho anterior voltou. O que estava no editor ficou guardado.', noteId, swapped: true,
      occlusion: { slot, before: now.form, after: now.base, base: now.base } } : undefined
  }
  if (model) {
    const draft = readModelDraft(model.id)
    return draft && { kind: 'type_discard', text: 'O rascunho anterior voltou. O que estava no editor ficou guardado.', model: { id: model.id, draft }, swapped: true }
  }
  const now = readDraft(noteId)
  if (!now || equal(now.form, now.base)) return
  return { kind: 'discard', text: 'O texto anterior voltou. O que estava no editor ficou guardado.', noteId, draft: now, swapped: true }
}
/**
 * Guarda o texto que saiu do editor. Desfazer a troca é o próximo passo, mas desfazer essa volta não: o texto vai
 * para o fim da fila, senão os dois se alternariam para sempre na frente das ações mais antigas. As mídias dele vão
 * junto, para não serem desfeitas no outro texto.
 */
function keep(stash: Action, undone: Action) {
  if (!undone.swapped) return offerUndo(stash)
  const last = { ...stash, swapped: undefined }
  const media = stash.model ? new Set<Action>() : mediaInEditor(stash.noteId)
  set({ history: [...media, last, ...state.history.filter(a => !media.has(a))] })
  show(last.text, last)
}

/** Desfaz a ação dada ou, sem argumento, a mais recente. */
export async function undo(action = state.history.at(-1)) {
  if (!action || !state.history.includes(action)) return
  if (state.running) {
    // Quem chamou vai fechar este aviso: mostramos outro igual para usar em seguida.
    if (notice?.action === action) show(notice.text, action)
    return
  }
  // Sem internet, a mídia apagada não teria como voltar: esperar a conexão deixa os dois caminhos abertos.
  if (action.offlineDeck !== undefined && disconnected()) {
    return show('Para desfazer, conecte-se à internet. Assim dá para baixar a mídia de novo.', action)
  }
  await exclusive(async () => {
    const text = action.draft || action.kind === 'type_discard' || (action.occlusion && action.kind === 'discard')
    const stash = text && typed(action)
    const found = revertMedia(action)
    let failure: ApiError | undefined // recusa definitiva; vazio quando a ação foi desfeita
    let note: string | undefined
    try { note = await track(revert(action)) } catch (err) {
      // A ação segue no histórico, e o aviso oferece a nova tentativa mesmo para quem já saiu da tela.
      if (!isFinal(err)) return show('Não foi possível desfazer. Tente novamente.', action)
      failure = err
    }
    hide()
    // Só esta ação sai do histórico: as anteriores continuam desfazíveis.
    drop(a => a === action)
    if (failure) {
      if (action.review && failure.status === 409) forgetReviews(action.review.card_id)
      toast(refusal(action, failure))
    } else {
      set({ undone: state.undone + 1, edits: state.edits + (action.revisions || action.steps || action.kind.startsWith('bulk_') || action.kind.startsWith('care_') || action.kind.startsWith('bridge_') || action.kind === 'apply' || action.kind === 'revert' ? 1 : 0) })
      if (stash) keep(stash, action)
      else if (!found) toast('Essa mídia já não estava no campo. Nada mudou.')
      else toast(note ?? (!text ? 'Desfeito.' : action.occlusion ? 'Desfeito. O desenho está no editor.' : 'Desfeito. O texto está no editor.'))
    }
    await Promise.all([...listeners].map(run => run(action, !!failure)))
  })
}

/** `undone` sobe a cada Desfazer concluído; `edits`, só quando o conteúdo de uma nota mudou. Use nas dependências de quem os mostra. */
export function useUndo() {
  const { history, ...rest } = useSyncExternalStore(subscribe, () => state)
  return { last: history.at(-1), ...rest }
}

/** Avisa qual ação acabou de ser desfeita (ou recusada de vez). Devolve a função que encerra a inscrição. */
export function onUndone(run: Listener) {
  listeners.add(run)
  return () => { listeners.delete(run) }
}

export function clearCardUndo() {
  hide()
  set({ history: [], running: false, undone: 0, edits: 0 })
}

/** Só para testes: volta ao estado de uma página recém-carregada. */
export function __resetUndo() {
  state = fresh()
  notice = undefined
  writes = Promise.resolve()
  activeAction = Promise.resolve()
}
