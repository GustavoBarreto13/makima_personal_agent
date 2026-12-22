// Uma ação sobre muitos cards, com um só Desfazer para o lote inteiro.
import { useCallback, useRef } from 'react'
import { toast } from '../../../design'
import { cardsApi, type BulkAction, type BulkTarget } from './api/cardsApi'
import { canUndo, isFinal, offerUndo, track, type Action } from './undo'

/**
 * Devolve a função que grava a ação e oferece o Desfazer. Quem chama cuida do `exclusive` e do aviso de erro.
 * `done` é o texto do aviso; como função, recebe quantos cards mudaram de verdade.
 */
export function useBulk() {
  // A rede pode ter caído só na resposta: repetir usa o mesmo identificador, e `unsure` já deixa o Desfazer pronto.
  const last = useRef<{ key: string; id: string; unsure?: Action }>(undefined)
  return useCallback(async (target: BulkTarget, action: BulkAction, done: string | ((changed: number) => string), undoKind: Action['kind']) => {
    const body = { ...target, ...action, approved: true }
    const key = JSON.stringify(body)
    let op = last.current
    // Já desfeita, a tentativa anterior acabou: a próxima é um pedido novo.
    if (op?.key !== key || (op.unsure && !canUndo(op.unsure))) op = last.current = { key, id: crypto.randomUUID() }
    const request = { ...body, client_op_id: op.id }
    const { revision_id, changed_cards, avisos = [] } = await track(cardsApi.bulk(request)).catch(err => {
      if (!isFinal(err) && !op.unsure) {
        op.unsure = { kind: undoKind, text: 'A resposta não chegou, e a mudança pode ter sido feita.', lostBulk: request }
        offerUndo(op.unsure, true)
      }
      throw err
    })
    // O pedido terminou: a mesma ação, mais tarde, é um pedido novo (desativar, reativar e desativar outra vez).
    last.current = undefined
    if (!revision_id) return toast(['Já estava assim. Nada mudou.', ...avisos].join(' '))
    const text = typeof done === 'string' ? done : done(changed_cards ?? target.card_ids?.length ?? 0)
    offerUndo({ kind: undoKind, text: [text, ...avisos].join(' '), bulk: revision_id }, false, op.unsure)
  }, [])
}
