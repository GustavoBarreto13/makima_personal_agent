// O botão "Desfazer" dos avisos da Marin, igual para todas as ações.

import { toast } from '../../../design/headless/toast'
import { ApiError } from '../../../lib/api'

/** Liga uma gravação inversa ao botão do aviso. `done` roda depois que deu certo (recarregar, sair da página…).
 *  Se a rede falhar, o novo aviso traz o botão de volta. Se o servidor recusou (o item mudou depois), mostra o motivo
 *  e não repete o botão, porque tentar de novo daria no mesmo. */
export function undoAction(undo: () => Promise<unknown>, done: () => void): () => void {
  const run = () => {
    undo().then(done).catch((e: unknown) => {
      const refused = e instanceof ApiError && e.status < 500
      toast(refused ? e.message : 'Não foi possível desfazer. Tente de novo.', { tone: 'error', undo: refused ? undefined : run })
    })
  }
  return run
}
