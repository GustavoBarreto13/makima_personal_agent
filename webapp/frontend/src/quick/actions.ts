// O que acontece com um registro depois de salvo: desfazer, refazer, corrigir e cancelar o que ainda espera internet.
// Toda ação oferece a volta. Se uma delas falhar, o aviso de erro traz o botão de novo: erro nunca tira o Desfazer.

import { confirm } from '../design/headless/confirm'
import { toast } from '../design/headless/toast'
import { fmtDate } from '../design/core/format'
import { readJSON } from '../design/core/ports'
import { webStorage } from '../design/headless/web'
import { ApiError } from '../lib/api'
import { cancelOfflineWrite } from '../lib/offlineWrites'
import { quickApi, type CommitBody } from './quickApi'
import type { Conflict } from './types'

const CAPTURED_EVENT = 'makima:captured'
/** Conta às telas abertas que algo mudou. */
export const announce = () => window.dispatchEvent(new Event(CAPTURED_EVENT))

/** Avisa quando algo foi registrado, corrigido ou desfeito pelo painel, para a tela aberta recarregar. */
export function onCaptured(run: () => void): () => void {
  window.addEventListener(CAPTURED_EVENT, run)
  return () => window.removeEventListener(CAPTURED_EVENT, run)
}

/** Id novo de um registro. É ele que impede gravar duas vezes. */
export const newId = (): string => globalThis.crypto?.randomUUID?.() ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`

/** Os valores em dinheiro devem ficar escondidos? (modo discreto do Hub ou "esconder valores" da Nami) */
export const hidesMoney = (): boolean =>
  readJSON(webStorage, 'ds:prefs:makima', { discreet: false }).discreet || readJSON(webStorage, 'ds:prefs:nami', { hide: false }).hide

/** Mensagem para a pessoa: erro sem resposta do servidor é falta de internet. */
export function friendly(e: unknown, fallback: string): string {
  if (!(e instanceof ApiError)) return 'Sem internet agora. Nada mudou.'
  return /^HTTP \d+$/.test(e.message) ? fallback : e.message
}

// Nome de cada campo do servidor na pergunta de conflito.
const FIELD: Record<string, string> = {
  name: 'descrição', title: 'título', valor: 'valor', categoria: 'categoria', conta: 'conta', account_id: 'conta', card_id: 'conta', data: 'data',
  due_date: 'data', due_time: 'horário', description: 'anotações', notes: 'anotações', project_id: 'lista', done: 'situação', hash: 'texto',
}

/** Roda uma ação que pode bater em conflito: se o item mudou depois, mostra o que mudou e só segue com o ok da pessoa. */
async function reviewed<T>(run: (force: boolean) => Promise<T>, confirmLabel: string): Promise<T | null> {
  try {
    return await run(false)
  } catch (e) {
    if (!(e instanceof ApiError && e.status === 409 && e.detail)) throw e
    const { changed, current } = e.detail as Conflict
    const now = [current.label, hidesMoney() ? null : current.amount, current.day && fmtDate(current.day)].filter(Boolean).join(' · ')
    const what = [...new Set(changed.map((c) => FIELD[c] ?? c))].join(', ')
    const ok = await confirm({ title: 'Este item mudou depois do registro', body: `Agora está assim: ${now}${now.endsWith('.') ? '' : '.'} Mudou: ${what}.`, confirmLabel, cancelLabel: 'Manter assim' })
    return ok ? run(true) : null
  }
}

/** Desfaz um registro salvo. */
export async function undoCapture(id: string): Promise<void> {
  try {
    if (!(await reviewed((force) => quickApi.undo(id, force), 'Desfazer mesmo assim'))) return
    announce()
    toast('Registro desfeito', { undo: () => void redoCapture(id) })
  } catch (e) {
    toast(friendly(e, 'Não deu para desfazer agora.'), { tone: 'error', undo: () => void undoCapture(id) })
  }
}

/** Traz de volta um registro desfeito. */
export async function redoCapture(id: string): Promise<void> {
  try {
    await quickApi.redo(id)
    announce()
    toast('Registro refeito', { tone: 'success', undo: () => void undoCapture(id) })
  } catch (e) {
    toast(friendly(e, 'Não deu para refazer agora.'), { tone: 'error' })
  }
}

/** Corrige um registro salvo. Devolve `true` se gravou (`false` = a pessoa preferiu deixar como está). Lança se falhar. */
export async function editCapture(id: string, fields: Record<string, unknown>): Promise<boolean> {
  const r = await reviewed((force) => quickApi.edit(id, fields, force), 'Salvar mesmo assim')
  if (!r) return false
  announce()
  const back = () => void editCapture(id, r.previous).catch((e) => toast(friendly(e, 'Não deu para desfazer agora.'), { tone: 'error', undo: back }))
  toast('Registro corrigido', { tone: 'success', undo: back })
  return true
}

/** Grava um registro novo e avisa, sempre com a volta. Lança se o servidor recusar. */
export async function saveCapture(id: string, body: CommitBody): Promise<void> {
  const r = await quickApi.commit(id, body)
  if (r.queued) toast('Sem internet. Salvo no aparelho, envio quando voltar.', { undo: () => void cancelQueued(id, body) })
  else toast(r.data.summary, { tone: 'success', undo: () => void undoCapture(id) })
  announce()
}

/** Cancela um registro que espera internet. Se ele já tiver sido enviado, desfaz no servidor. */
export async function cancelQueued(id: string, body: CommitBody): Promise<void> {
  if (!(await cancelOfflineWrite(id))) return undoCapture(id)
  // A primeira tentativa pode ter gravado e só a resposta ter se perdido: o servidor precisa saber que não vale mais.
  void quickApi.dropLater(id).catch(() => {})
  announce()
  // A volta usa um id novo: o antigo acabou de ser cancelado no servidor.
  toast('Registro cancelado', { undo: () => void saveCapture(newId(), body).catch((e) => toast(friendly(e, 'Não deu para salvar agora.'), { tone: 'error' })) })
}

// ── pergunta para o Chat ─────────────────────────────────────────────────────

const ASK_EVENT = 'makima:ask'
let question = ''

/** Deixa a pergunta escrita na caixa do Chat. Não envia: isso é só com o toque da pessoa em Enviar. */
export function askInChat(text: string): void {
  question = text
  window.dispatchEvent(new Event(ASK_EVENT))
}

/** Pega a pergunta que espera o Chat abrir (uma vez só). */
export function takeQuestion(): string {
  const q = question
  question = ''
  return q
}

/** Avisa quando uma pergunta chega com o Hub já aberto. */
export function onQuestion(run: () => void): () => void {
  window.addEventListener(ASK_EVENT, run)
  return () => window.removeEventListener(ASK_EVENT, run)
}
