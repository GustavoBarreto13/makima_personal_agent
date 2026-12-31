// O Desfazer da Nami. Cada ação guarda uma receita simples de como voltar atrás (ids e, para recriar o que foi
// excluído ou editado, os dados que ele tinha), empilhada na sessão da aba. Por isso o Desfazer continua valendo depois de um erro, de um 409
// ("já resolvida") e até de recarregar a página. O aviso fica fixo na tela por alguns segundos, mesmo com a página
// rolada; depois dele, a linha "Desfazer · …" do Início e o Ctrl+Z continuam valendo até o fim do prazo.

import { useCallback, useEffect, useRef, useState } from 'react'
import { dismissToast, setUndoFallback, toast } from '../../../design/headless/toast'
import { ApiError } from '../../../lib/api'
import { goalsApi } from '../goalsApi'
import { entradasApi, type BoletoPatch } from '../entradasApi'
import type { namiApi } from '../namiApi'
import { rulesApi } from '../rulesApi'
import type { InboxPatch } from '../types'
import { friendly, isRefused } from './errors'
import { isOurs, twinKey, twins, type LookApi } from './recreate'
import { readSession, writeSession } from './session'
import { SETTLE_MS } from './useTapLock'

/** Como desfazer cada tipo de ação. */
export type UndoAction =
  // Confirmar, ignorar, "tudo certo". `ids` é texto opaco do servidor. `edits`: o que foi completado logo antes de
  // lançar e volta junto, para "Completar" + "Tá certo" ser um Desfazer só.
  | { type: 'inbox'; ids: string[]; edits?: { id: string; patch: InboxPatch }[] }
  // Trocar categoria ou corrigir: volta os valores antigos. `completing`: faz parte de um lançamento em andamento.
  | { type: 'inbox-edit'; id: string; patch: InboxPatch; completing?: boolean }
  | { type: 'pay'; id: string; transactionId: string }     // "Paguei"
  | { type: 'skip'; id: string; due: string }              // "Pular este mês": volta o vencimento
  | { type: 'transfer'; id: string }                       // pagar fatura
  | { type: 'setup'; token: string }                       // começo, pular, recomeçar
  | { type: 'debt'; token: string }                        // qualquer ação de "Minhas dívidas"
  | { type: 'goal'; token: string }                        // qualquer ação de Metas
  | { type: 'goal-purchase-deleted'; id: string }          // excluiu do extrato uma compra paga com dinheiro de meta
  | { type: 'rule'; token: string }                        // qualquer mudança em "Minhas regras"
  | { type: 'entrada'; token: string }                     // importação, conta que chegou, ignorar as antigas
  | { type: 'boleto-edit'; id: string; patch: BoletoPatch }  // corrigir um boleto: volta os valores antigos
  | { type: 'boleto'; token: string }                      // "Criar lembrete" ou ignorar um boleto

  | { type: 'tx-created'; id: string }                     // lançou: apaga
  | { type: 'tx-edited'; id: string; body: Body<'updateTransaction', 1> }          // editou: volta os dados antigos
  | { type: 'tx-deleted'; id: string; body: Body<'createTransaction'> }            // excluiu: recria
  | { type: 'transfer-deleted'; id: string; body: Body<'createTransfer'> }
  | { type: 'transfer-removed'; id: string }                // excluiu uma de um lado só: volta a mesma
  | { type: 'installment'; id: string }                    // compra parcelada: apaga o grupo
  | { type: 'installment-deleted'; id: string; body: Body<'createInstallment'> }
  | { type: 'subscription-edited'; id: string; body: Body<'updateSubscription', 1> }   // editou: volta os dados antigos
  | { type: 'subscription-deleted'; id: string; body: Body<'createSubscription'> }
  | { type: 'budget-deleted'; body: Body<'createBudget'> }
  | { type: 'loan-created'; id: string }                   // cadastrou empréstimo: apaga
  | { type: 'loan-edited'; id: string; body: Body<'updateLoan', 1> }               // editou: volta os dados antigos
  | { type: 'card-edited'; id: string; body: Body<'updateCard', 1> }
  | { type: 'shopping-item-deleted'; listId: string; name: string }

/** O corpo que uma função da API recebe (o argumento de número `N`). */
type Body<K extends keyof typeof namiApi, N extends number = 0> = Parameters<(typeof namiApi)[K]>[N]

export type UndoApi = Pick<typeof namiApi, 'restoreInbox' | 'updateInbox' | 'undoPaySubscription' | 'updateSubscription' | 'deleteTransfer' | 'restoreTransfer' | 'undoSetup' | 'undoDebt'
  | 'deleteTransaction' | 'updateTransaction' | 'createTransaction' | 'createTransfer' | 'deleteInstallment' | 'createInstallment' | 'createSubscription'
  | 'createBudget' | 'addShoppingItems' | 'deleteLoan' | 'updateLoan' | 'updateCard'> & LookApi

/** O que voltou de uma exclusão ganha um id novo: ações mais antigas que citam o id velho precisam saber. */
export type Swap = { from: string; to: string }

/** `quiet`: a pessoa fechou o aviso no ✕; ele não volta sozinho, só a linha do Início continua oferecendo. */
interface Entry {
  /** O servidor recusou por enquanto (409): fica na linha para tentar de novo, mas não tranca as de baixo. */
  stuck?: boolean
  id: number; message: string; action: UndoAction; quiet?: boolean
  /** Para o que recria algo: os iguais que já existiam logo depois da exclusão. O que surgir além deles é novo. */
  known?: string[]
  /** Já mandamos recriar uma vez e não soubemos se gravou. */
  tried?: boolean
  /** Iguais que o próprio Desfazer já trouxe de volta, de outras exclusões: não são novidade para esta. */
  ours?: string[]
  /** Quantos desses voltaram sem o servidor dizer o id. */
  blind?: number
}

/** O aviso da pilha que está na tela. Fica fora do shell porque o aviso continua à vista ao sair da Nami. */
let toastId: number | null = null

const KEY = 'nami:desfazer'
/** true = a última ação feita não tem Desfazer, então o Ctrl+Z está desligado. */
const NO_HOTKEY = 'nami:desfazer-sem-atalho'
/** Quantas ações dá para desfazer em sequência. */
const MAX = 10
/** Por quanto tempo (ms) uma ação ainda pode ser desfeita, inclusive depois de recarregar a página. */
export const UNDO_WINDOW_MS = 10 * 60_000
/** Quanto tempo (ms) o aviso fica na tela: mais que o padrão, para dar tempo de ler sem pressa. */
const SHOW_MS = 15_000

// `id` é o instante da ação: serve de identidade e para saber se ainda está no prazo.
const read = () => readSession<Entry[]>(KEY, []).filter((e) => Date.now() - e.id < UNDO_WINDOW_MS)
/** A mais recente que não está presa. */
const nextFree = () => read().filter((e) => !e.stuck).at(-1)
const change = (id: number, patch: Partial<Entry>) => writeSession(KEY, read().map((e) => (e.id === id ? { ...e, ...patch } : e)))
const remove = (id: number) => writeSession(KEY, read().filter((e) => e.id !== id))

/** O Ctrl+Z não diz o que vai desfazer: só vale quando a última ação feita é mesmo a do topo da pilha. */
// Com uma janela ou um formulário aberto ele também não age: mudaria, por trás, algo que a pessoa não está vendo.
const OPEN_FORM = '[role="dialog"], [role="alertdialog"], form.nm-pend-panel, form.nm-setup'
const hotkeyOn = () => !readSession(NO_HOTKEY, false) && document.querySelector(OPEN_FORM) === null

/** Troca o id velho pelo novo nas ações mais antigas. Sem id novo (na fila do aparelho), elas não dão mais para desfazer. */
const swapId = ({ from, to }: Swap) => writeSession(KEY, read().flatMap((e) => {
  if (!('id' in e.action) || e.action.id !== from) return [e]
  return to ? [{ ...e, action: { ...e.action, id: to } }] : []
}))

/** Executa a receita no servidor. Devolve false se ele não desfez nada, porque a pendência já mudou depois disso. */
export async function runUndo(a: UndoAction, api: UndoApi, key?: string): Promise<boolean | Swap> {
  switch (a.type) {
    case 'inbox':
      // Recibo que já não é o da última ação volta com a lista vazia. Repetir o mesmo recibo não muda nada e traz a
      // pendência de novo: se o passo seguinte falhar, dá para tentar tudo outra vez.
      if ((await api.restoreInbox(a.ids)).restored.length === 0) return false
      for (const e of a.edits ?? []) await api.updateInbox(e.id, e.patch)
      return true
    case 'inbox-edit': await api.updateInbox(a.id, a.patch); return true
    case 'pay': await api.undoPaySubscription(a.id, a.transactionId); return true
    case 'skip': await api.updateSubscription(a.id, { next_billing: a.due }); return true
    case 'transfer': await api.deleteTransfer(a.id); return true
    case 'transfer-removed': await api.restoreTransfer(a.id); return true
    case 'setup': await api.undoSetup(a.token); return true
    case 'debt': await api.undoDebt(a.token); return true
    case 'goal': return (await goalsApi.undo(a.token)).changed
    case 'goal-purchase-deleted': return (await goalsApi.restorePurchase(a.id)).changed
    case 'rule': await rulesApi.undo(a.token); return true
    case 'entrada': return (await entradasApi.undo(a.token)).changed
    case 'boleto-edit': await entradasApi.editBoleto(a.id, a.patch); return true
    case 'boleto': return (await entradasApi.undoBoleto(a.token)).changed
    case 'tx-created': await api.deleteTransaction(a.id); return true
    case 'tx-edited': await api.updateTransaction(a.id, a.body); return true
    case 'tx-deleted': return { from: a.id, to: (await api.createTransaction(a.body, key)).id }
    case 'transfer-deleted': return { from: a.id, to: (await api.createTransfer(a.body)).transfer_id }
    case 'installment': await api.deleteInstallment(a.id); return true
    case 'installment-deleted': return { from: a.id, to: (await api.createInstallment(a.body)).group_id }
    case 'subscription-edited': await api.updateSubscription(a.id, a.body); return true
    case 'subscription-deleted': await api.createSubscription(a.body); return { from: a.id, to: '' }   // o servidor não diz o id novo
    case 'loan-created': await api.deleteLoan(a.id); return true
    case 'loan-edited': await api.updateLoan(a.id, a.body); return true
    case 'card-edited': await api.updateCard(a.id, a.body); return true
    case 'budget-deleted': await api.createBudget(a.body); return true
    case 'shopping-item-deleted': await api.addShoppingItems(a.listId, a.name); return { from: '', to: '' }   // nem aqui
  }
}

/** Conta às outras exclusões iguais que uma delas já voltou, para não confundirem esse item com um mais novo. */
function tellTwins(action: UndoAction, id: string) {
  const key = twinKey(action)
  if (key === null) return
  writeSession(KEY, read().map((e) => {
    if (twinKey(e.action) !== key) return e
    return id ? { ...e, ours: [...(e.ours ?? []), id] } : { ...e, blind: (e.blind ?? 0) + 1 }
  }))
}

/** Desfaz conferindo antes: se o que seria recriado já está lá, não grava de novo. */
async function undoSafely(e: Entry, api: UndoApi): Promise<boolean | Swap> {
  const now = await twins(e.action, api)          // falhou? nada foi enviado, e o Desfazer continua na pilha
  if (now === null) return runUndo(e.action, api)
  const known = e.known ?? now                    // sem a foto de antes, vale a de agora
  const fresh = now.filter((id) => !known.includes(id) && !e.ours?.includes(id))
  // Dos que apareceram, alguns podem ser nossos sem sabermos quais: os que voltaram sem id e os de resposta perdida.
  // Na dúvida, recria: um repetido a pessoa vê e apaga; um item perdido, não.
  const key = twinKey(e.action)
  const unsure = key === null ? 0 : read().filter((x) => x.id !== e.id && x.tried && twinKey(x.action) === key).length
  const maybeOurs = (e.blind ?? 0) + unsure
  if (fresh.length > maybeOurs) {
    if (!e.tried || !isOurs(e.action, fresh[0])) return false                     // alguém já pôs outro no lugar
    // A tentativa anterior tinha gravado. O id só é certo quando não há outro candidato.
    return { from: 'id' in e.action ? e.action.id : '', to: maybeOurs === 0 && fresh.length === 1 ? fresh[0] : '' }
  }
  change(e.id, { known, tried: true })
  return runUndo(e.action, api, `desfazer-${e.id}-${'id' in e.action ? e.action.id : ''}`)
}

/**
 * Pilha de Desfazer do shell. `offer` registra e mostra; o aviso e a `last` são sempre da ação mais recente.
 * `joins`: ids das pendências lançadas; o que foi completado nelas passa a fazer parte deste mesmo Desfazer.
 */
export function useUndo(api: UndoApi, reload: () => void) {
  const running = useRef(false)
  const undoneAt = useRef(0)
  const [last, setLast] = useState<{ id: number; message: string; stuck?: boolean } | null>(null)
  const latest = useRef({ api, reload })
  latest.current = { api, reload }

  // O aviso chama sempre a versão mais nova de `undo` (definida logo abaixo).
  const undoRef = useRef<(e: Entry) => Promise<void>>(async () => undefined)

  const show = useCallback(() => {
    if (toastId !== null) dismissToast(toastId)
    const newest = read().at(-1)
    setLast(newest ? { id: newest.id, message: newest.message, stuck: newest.stuck } : null)
    // O aviso (e o Ctrl+Z dele) é sempre de uma que dá para desfazer; a presa espera na linha do Início.
    const top = nextFree()
    toastId = top && !top.quiet
      ? toast(top.message, {
        undo: () => { void undoRef.current(top) },
        onClose: () => writeSession(KEY, read().map((e) => (e.id === top.id ? { ...e, quiet: true } : e))),
        duration: SHOW_MS,
        hotkey: hotkeyOn,
      })
      : null
  }, [])

  const undo = async (asked: Entry) => {
    if (running.current) return
    const e = read().find((x) => x.id === asked.id)   // a versão atual: a do aviso pode ser de antes
    if (!e) { show(); return }                        // já desfeita, ou fora do prazo
    // Segundo toque de um toque duplo: o botão já oferece a ação ANTERIOR, que a pessoa ainda não leu.
    if (Date.now() - undoneAt.current < SETTLE_MS) { show(); return }
    running.current = true
    try {
      const done = await undoSafely(e, latest.current.api)
      remove(e.id)
      if (typeof done === 'object') { swapId(done); tellTwins(e.action, done.to) }
      undoneAt.current = Date.now()
      if (done) toast(`Desfeito · ${e.message}`, { tone: 'success' })
      else toast('Isso já mudou em outro lugar. A lista foi atualizada.')
      latest.current.reload()
    } catch (err) {
      toast(friendly(err, 'Não deu para desfazer agora. Confira a internet e tente de novo.'), { tone: 'error' })
      // Um 409 diz o que resolver antes ("Reabra na Kaguya", "Tire a despesa"): o Desfazer fica, marcado, e sai do caminho
      // das anteriores. O começo fica com qualquer recusa. As outras são definitivas e saem da fila, como corrigir uma
      // compra ou um boleto que já foi resolvido.
      if (isRefused(err)) {
        if (e.action.type === 'setup' || (err instanceof ApiError && err.status === 409 && !e.action.type.endsWith('-edit'))) change(e.id, { stuck: true })
        else remove(e.id)
        undoneAt.current = Date.now()
      }
      latest.current.reload()   // sem resposta, pode ter gravado: a tela mostra o que existe de verdade
    } finally {
      running.current = false
      show()   // o Desfazer (este, se falhou, ou o anterior) volta para a frente
    }
  }

  undoRef.current = undo

  /** Desfaz a ação que a linha do Início mostra, a mais recente. Devolve false se não há nenhuma no prazo. */
  const undoLatest = useCallback((): boolean => {
    const top = read().at(-1)
    if (!top) { setLast(null); return false }
    void undoRef.current(top)
    return true
  }, [])

  /** Ctrl+Z: a mais recente que não está presa. */
  const undoNext = useCallback((): boolean => {
    const top = nextFree()
    if (top) void undoRef.current(top)
    return !!top
  }, [])

  /** "Deixar pra lá": tira da fila só a que está presa na linha, e a anterior aparece. */
  const letGo = useCallback(() => {
    const top = read().at(-1)
    if (top?.stuck) remove(top.id)
    show()
  }, [show])

  // Abriu ou recarregou a página: se há algo recente para desfazer, o aviso reaparece (a não ser que tenha sido fechado).
  useEffect(() => { show() }, [show])
  // Ctrl+Z continua valendo depois que o aviso sai da tela.
  useEffect(() => { setUndoFallback(() => hotkeyOn() && undoNext()); return () => setUndoFallback(null) }, [undoNext])
  // Fim do prazo: a linha sai sozinha, sem contagem na tela. A mais recente vence por último, então vencem todas.
  useEffect(() => {
    if (!last) return
    const timer = setTimeout(() => setLast(null), Math.max(0, last.id + UNDO_WINDOW_MS - Date.now()))
    return () => clearTimeout(timer)
  }, [last])

  const offer = useCallback((message: string, action: UndoAction, joins: string[] = []) => {
    let list = read()
    // max(...) garante ids crescentes mesmo com duas ações no mesmo milissegundo.
    const id = Math.max(Date.now(), (list.at(-1)?.id ?? 0) + 1)
    let full = action
    if (action.type === 'inbox') {
      const part = (e: Entry) => e.action.type === 'inbox-edit' && !!e.action.completing && joins.includes(e.action.id)
      // Da correção mais nova para a mais antiga: a última a valer é a original.
      const edits = list.filter(part).reverse().flatMap((e) => (e.action.type === 'inbox-edit' ? [{ id: e.action.id, patch: e.action.patch }] : []))
      list = list.filter((e) => !part(e))
      if (edits.length > 0) full = { ...action, edits }
    }
    writeSession(NO_HOTKEY, false)
    writeSession(KEY, [...list, { id, message, action: full }].slice(-MAX))
    show()
    // Foto do que já existe igual, para reconhecer depois o que apareceu. No orçamento só cabe um: acabou de sair.
    if (full.type === 'budget-deleted') change(id, { known: [] })
    else twins(full, latest.current.api).then((known) => { if (known && !read().find((e) => e.id === id)?.tried) change(id, { known }) }).catch(() => undefined)
  }, [show])

  /**
   * Deu certo uma ação que não tem Desfazer. A linha e o aviso continuam, porque dizem o nome da ação que desfazem.
   * Só o Ctrl+Z desliga, até a próxima ação com Desfazer: ele atingiria uma mais antiga sem avisar.
   */
  const noUndo = useCallback(() => writeSession(NO_HOTKEY, true), [])

  /**
   * Uma ação foi desfeita por outro caminho (o histórico de "Minhas regras"): ela sai da fila, e o aviso na tela se
   * recolhe para não cobrir a lista. As outras continuam na linha do Início e no Ctrl+Z.
   */
  const settled = useCallback((token: string) => {
    writeSession(KEY, read().filter((e) => !('token' in e.action && e.action.token === token)).map((e) => ({ ...e, quiet: true })))
    show()
  }, [show])

  return { offer, noUndo, settled, last, undoLatest, letGo }
}
