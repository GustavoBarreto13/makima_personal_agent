// Estado compartilhado do shell da Nami: contas, cartões, categorias e as ações que toda tela usa
// (lançar, pagar, recarregar). Telas leem daqui em vez de receber 10 props.

import { createContext, useContext } from 'react'
import type { CaptureResult } from '../../design/core/capture'
import type { EntryDraft, EntryKind, Source } from './lib/entry'
import type { PartId, Spot } from './lib/guide'
import type { UndoAction } from './lib/undo'
import type { Tour } from './lib/useTour'
import type { Account, Card, Category, NextDebt, PayDebtBody, Transaction } from './types'

export type ViewId = 'home' | 'transactions' | 'cards' | 'recurring' | 'summary' | 'accounts' | 'installments' | 'loans' | 'debts' | 'goals' | 'budgets' | 'shopping' | 'notices' | 'import' | 'rules'

/** O que abrir no formulário de lançamento. */
export interface OpenEntry {
  kind?: EntryKind
  /** Rascunho já preenchido (ex.: vindo da captura rápida). */
  draft?: EntryDraft
  /** Editar um lançamento existente. */
  edit?: Transaction
}

/** Uma dívida que acabou de zerar: o que ela liberou por mês e qual é a próxima (FR-057). */
export interface DebtCheer { name: string; freed: number; next: NextDebt | null }

/** Pedido de pagamento: conta fixa/assinatura (confirmar valor real), fatura de cartão ou parte do mês de uma dívida. */
export type PayRequest =
  | { kind: 'conta' | 'assinatura' | 'renda'; id: string; name: string; valor: number; /** Vencimento atual: permite desfazer o "Pular este mês". */ due?: string; /** O vencimento mostrado, que é o que se paga. */ vencimento?: string }
  | { kind: 'fatura'; cardId: string; name: string; valor: number; invoice?: string }
  | { kind: 'divida'; tipo: PayDebtBody['tipo']; id: string; name: string; valor: number; vencimento?: string }

export interface NamiCtx {
  accounts: Account[]
  cards: Card[]
  categories: Category[]
  /** Contas ativas e cartões, no formato das listas de escolha. */
  sources: Source[]
  /** Origem usada quando o lançamento não diz de onde saiu (a última escolhida, senão a 1ª conta). */
  defaultSource: Source | null
  /** Sobe a cada gravação: telas refazem suas consultas quando muda. */
  rev: number
  reload: () => void
  /** Mostra o aviso com "Desfazer" de uma ação já gravada (sobrevive a erro, 409 e recarga da página). */
  offerUndo: (message: string, action: UndoAction, joins?: string[]) => void
  /** Chamar quando dá certo uma ação que não tem Desfazer: desliga só o Ctrl+Z, para ele não atingir uma mais antiga. */
  noUndo: () => void
  /** A ação deste recibo já foi desfeita por outro caminho: tira da fila e recolhe o aviso. */
  undoSettled: (token: string) => void
  /** A ação mais recente que ainda dá para desfazer (vale 10 min), ou null. */
  /** `stuck`: o servidor recusou por enquanto; dá para tentar de novo ou deixar para lá. */
  lastUndo: { id: number; message: string; stuck?: boolean } | null
  undoLatest: () => void
  /** Tira da fila a ação que não deu para desfazer, para chegar na anterior. */
  letGoUndo: () => void
  /** Modo privacidade: esconde os valores. */
  hide: boolean
  money: (value: number) => string
  goto: (view: ViewId) => void
  /** O passeio de boas-vindas e o convite para ele. */
  tour: Tour
  /** Abre "Como funciona"; sem dizer a parte, abre a da tela atual. */
  openGuide: (part?: PartId) => void
  /** Lugar do Início que o guia pediu para mostrar, ou null; `spotDone` avisa que já mostrou. */
  spot: Spot | null
  spotDone: () => void
  openEntry: (open?: OpenEntry) => void
  openPay: (req: PayRequest) => void
  /** Paga a parte do mês de uma dívida, oferece Desfazer e comemora se ela zerou. */
  payDebt: (body: PayDebtBody & { valor: number }, name: string) => Promise<void>
  /** A dívida zerada que ainda não foi comemorada na tela, ou null. */
  cheer: DebtCheer | null
  clearCheer: () => void
  /** Captura rápida: salva direto se deu para entender tudo; senão abre o formulário preenchido. */
  quickCapture: (r: CaptureResult, forceForm?: boolean) => boolean
  /** Grava um rascunho (ou edita) com aviso e "Desfazer". Lança erro com mensagem pronta para o usuário. */
  save: (draft: EntryDraft, editing?: Transaction | null) => Promise<void>
  /**
   * Exclui com confirmação e "Desfazer". Devolve true só se excluiu (false = o usuário cancelou).
   * Transferência apaga o par; `siblings` ajuda a recriá-lo no Desfazer.
   */
  remove: (tx: Transaction, siblings?: Transaction[]) => Promise<boolean>
}

export const NamiContext = createContext<NamiCtx | null>(null)

export function useNami(): NamiCtx {
  const ctx = useContext(NamiContext)
  if (!ctx) throw new Error('useNami só funciona dentro do NamiShell')
  return ctx
}
