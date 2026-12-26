// Aviso de "feito" com a volta. Toda gravação do Hoje passa por aqui, para nenhuma ficar sem Desfazer.

import { toast } from '../../design'
import { friendly } from '../../quick/actions'

/**
 * Mostra o que foi feito com o botão Desfazer e atualiza a tela.
 *
 * Se desfazer falhar (sem internet, por exemplo), o aviso de erro traz o botão de novo: erro nunca tira a volta.
 *
 * @param message - O que aconteceu, em poucas palavras.
 * @param undo - Leva tudo de volta ao que era. Lança se não conseguir.
 * @param refresh - Recarrega a tela sem piscar.
 */
export function saved(message: string, undo: () => Promise<unknown>, refresh: () => void): void {
  refresh()
  const back = () => void undo().then(
    () => { refresh(); toast('Desfeito') },
    (e) => toast(friendly(e, 'Não deu para desfazer agora.'), { tone: 'error', undo: back }),
  )
  toast(message, { tone: 'success', undo: back })
}

/** Aviso de que não deu, dizendo o motivo quando o servidor explica. */
export const failed = (e: unknown, fallback = 'Não deu para salvar agora.'): void => void toast(friendly(e, fallback), { tone: 'error' })
