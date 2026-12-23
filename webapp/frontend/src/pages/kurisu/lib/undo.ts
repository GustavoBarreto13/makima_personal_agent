// Desfazer das ações de organização (contrato em docs/planos/090-entrega/desfazer.md). O registro mora no servidor;
// aqui ficam só o aviso com o botão "Desfazer" e o que fazer com cada resposta.

import { toast, type ToastTone } from '../../../design/headless/toast'
import type { KurisuCtx } from '../context'
import { kurisuApi } from '../kurisuApi'

type Ids = (number | null | undefined)[]

/** Avisa que algo foi feito e, se o servidor registrou a volta (`undo_id`), oferece Desfazer. */
export function toastUndo(k: Pick<KurisuCtx, 'restructure'>, message: string, ids: Ids, tone: ToastTone = 'success'): void {
  const valid = ids.filter((id): id is number => typeof id === 'number')
  toast(message, { tone, undo: valid.length ? () => void runUndo(k, valid) : undefined })
}

/** Desfaz (ou refaz) as ações. Nunca levanta: qualquer falha vira aviso, com o Desfazer ainda à mão. */
export async function runUndo(k: Pick<KurisuCtx, 'restructure'>, ids: number[]): Promise<boolean> {
  try {
    const r = await k.restructure(() => kurisuApi.undo(ids))
    if (r.status === 'ok') {
      // O aviso do que foi desfeito também se desfaz: os `redo_ids` refazem a ação.
      toast(r.message, { tone: 'success', undo: r.redo_ids.length ? () => void runUndo(k, r.redo_ids) : undefined })
      return true
    }
    // Uma ação mais nova está no caminho: o botão passa a desfazer aquela primeiro. Sem ela, dá para tentar de novo.
    const first = r.blocked_by.map((b) => b.id)
    toast(r.message, { tone: 'error', undo: () => void (first.length ? runUndo(k, first).then((ok) => { if (ok) void runUndo(k, ids) }) : runUndo(k, ids)) })
  } catch (e) {
    toast(e instanceof Error && e.message ? e.message : 'Não foi possível desfazer. Confira a conexão.', { tone: 'error', undo: () => void runUndo(k, ids) })
  }
  return false
}
