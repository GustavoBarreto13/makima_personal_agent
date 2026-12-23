// Textos e ações sobre os cards de um baralho, usados na tela de cards e no menu da tela inicial.
import { fmtNumber, pluralize } from '../../../design'
import type { BulkAction } from './api/cardsApi'
import type { Action } from './undo'

export type CardAction = 'off' | 'on' | 'forget'
interface Recipe { label: string; hint: string; body: BulkAction; undo: Action['kind']; done: (changed: number) => string }

/** Desativar é suspender: o card sai da revisão, mas continua guardado com todo o progresso. */
export const cardActions: Record<CardAction, Recipe> = {
  off: { label: 'Desativar', hint: 'Tira estes cards da revisão até você reativar.', body: { action: 'suspend', suspended: true }, undo: 'bulk_off',
    done: n => pluralize(n, 'card desativado', 'cards desativados') + '.' },
  on: { label: 'Reativar', hint: 'Coloca estes cards de volta na revisão.', body: { action: 'suspend', suspended: false }, undo: 'bulk_resume',
    done: n => pluralize(n, 'card reativado', 'cards reativados') + '.' },
  forget: { label: 'Esquecer progresso', hint: 'Estes cards recomeçam do zero, como novos.', body: { action: 'forget' }, undo: 'bulk_forget',
    done: n => `${pluralize(n, 'card recomeça', 'cards recomeçam')} do zero.` },
}
/** Diz também quantos já estavam do jeito pedido: eles não mudam, nem ao desfazer. */
export function doneText(kind: CardAction, asked: number) {
  return (changed: number) => cardActions[kind].done(changed) + (kind !== 'forget' && asked > changed
    ? ` ${fmtNumber(asked - changed)} já ${asked - changed === 1 ? 'estava' : 'estavam'} assim.` : '')
}
