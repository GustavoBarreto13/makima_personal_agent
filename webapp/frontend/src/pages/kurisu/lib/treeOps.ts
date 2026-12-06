// Executa o que o arrasto (ou o menu) decidiu: grava a ordem, ou muda a pasta de lugar depois de confirmar.
// Separado do `SideNav` para o menu "Mover para…", "Subir/Descer" e o arrasto usarem exatamente o mesmo caminho.

import { confirm } from '../../../design/headless/confirm'
import { toast } from '../../../design/headless/toast'
import type { KurisuCtx } from '../context'
import { kurisuApi } from '../kurisuApi'
import { findNode, nameOf, remapPath, type TreeDrop } from './treeDnd'

const errorText = (e: unknown, fallback: string) => (e instanceof Error && e.message ? e.message : fallback)
const SPACE_LABEL = { personal: 'Pessoal', work: 'Trabalho' } as const

export interface DropHooks {
  /** Mostrar já a ordem nova, antes do servidor responder. */
  optimistic?: (parent: string, ordered: string[]) => void
  /** Algo deu errado: voltar ao que o servidor tem. */
  revert?: () => void
}

/** Texto da confirmação de mover pasta: o que muda de verdade (caminho das notas e links). */
export function moveConfirmText(drop: Extract<TreeDrop, { type: 'move' }>): { title: string; body: string } {
  const name = nameOf(drop.from)
  const where = drop.into ? `para dentro de “${drop.into}”` : 'para a raiz'
  const notes = drop.notes === 1 ? '1 nota' : `${drop.notes} notas`
  return {
    title: `Mover a pasta “${name}” ${where}?`,
    body: `${drop.notes > 0 ? `Muda o caminho de ${notes} (contando as subpastas) e atualiza os [[links]] que apontam para elas.` : 'A pasta está vazia: só muda de lugar.'}`
      + `${drop.merge ? ' Já existe uma pasta com esse nome lá: o conteúdo das duas se junta.' : ''}`
      + ' O Obsidian vê o novo caminho no próximo sincronismo.',
  }
}

/** Devolve `true` se a mudança foi feita. Erros viram aviso (nunca levantam). */
export async function runDrop(k: KurisuCtx, drop: TreeDrop, hooks: DropHooks = {}): Promise<boolean> {
  if (drop.type === 'reorder') {
    hooks.optimistic?.(drop.parent, drop.ordered)
    try {
      await kurisuApi.setTreeOrder(drop.kind, drop.parent, drop.ordered)
      k.reload()
      return true
    } catch (e) {
      hooks.revert?.()
      toast(errorText(e, 'Não foi possível guardar a ordem.'), { tone: 'error' })
      return false
    }
  }

  const { title, body } = moveConfirmText(drop)
  if (!(await confirm({ title, body, confirmLabel: 'Mover a pasta' }))) { hooks.revert?.(); return false }
  try {
    const r = await kurisuApi.renameFolder(drop.from, drop.to)
    if (drop.ordered) await kurisuApi.setTreeOrder('folder', drop.into, drop.ordered)
    const dest = drop.into ? findNode(k.tree?.folders ?? [], drop.into)?.effective_space ?? 'personal' : 'personal'
    // A pasta pode ter trocado de espaço ao mudar de mãe; se o filtro de cima não a mostra mais, o aviso evita achar que sumiu.
    const hidden = k.prefs.space !== 'all' && k.prefs.space !== dest && !findNode(k.tree?.folders ?? [], drop.from)?.space
    toast(
      hidden ? `Pasta movida para o espaço ${SPACE_LABEL[dest]} (fora desta visão)`
        : r.rewritten_links > 0 ? `Pasta movida · ${r.rewritten_links} ${r.rewritten_links === 1 ? 'link atualizado' : 'links atualizados'}` : 'Pasta movida',
      { tone: 'success' },
    )
    const cur = k.route.filter
    k.reload()
    if (cur.kind === 'folder' && remapPath(cur.path, drop.from, drop.to) !== cur.path) {
      k.goto({ view: 'notes', filter: { kind: 'folder', path: remapPath(cur.path, drop.from, drop.to) }, noteId: k.route.noteId })
    }
    return true
  } catch (e) {
    hooks.revert?.()
    toast(errorText(e, 'Não foi possível mover a pasta.'), { tone: 'error' })
    return false
  }
}
