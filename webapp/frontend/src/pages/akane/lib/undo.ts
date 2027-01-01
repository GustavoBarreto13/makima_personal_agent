// O "Desfazer" dos avisos da Akane, igual em toda tela: desfaz, recarrega e nunca falha em silêncio.

import { toast } from '../../../design/headless/toast'
import { ApiError } from '../../../lib/api'

/**
 * Monta a função que o botão "Desfazer" chama.
 *
 * Se o servidor recusou (ex.: o item mudou depois), mostra o motivo que ele deu. Se foi a conexão, o aviso de erro
 * traz o Desfazer de novo, para a pessoa não perder a chance.
 */
export function undoWith(run: () => Promise<unknown>, reload: () => void): () => void {
  const undo = () => {
    run().then(reload).catch((e: unknown) => {
      // 4xx = o servidor entendeu e disse não: tentar de novo daria na mesma.
      const refused = e instanceof ApiError && e.status >= 400 && e.status < 500
      toast(refused ? e.message : 'Não foi possível desfazer.', { tone: 'error', undo: refused ? undefined : undo })
    })
  }
  return undo
}
