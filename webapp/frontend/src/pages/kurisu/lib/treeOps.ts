// Executa o que o arrasto (ou o menu) decidiu: grava a ordem, ou muda a pasta de lugar depois de confirmar.
// Separado do `SideNav` para o menu "Mover para…", "Subir/Descer" e o arrasto usarem exatamente o mesmo caminho.

import { confirm } from '../../../design/headless/confirm'
import { toast } from '../../../design/headless/toast'
import type { KurisuCtx } from '../context'
import { kurisuApi } from '../kurisuApi'
import type { ExplorerFile } from '../types'
import { fileLabel } from './explorer'
import { toastUndo } from './undo'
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
      const r = await kurisuApi.setTreeOrder(drop.kind, drop.parent, drop.ordered)
      k.reload()
      if (r.undo_id) toastUndo(k, drop.kind === 'tag' ? 'Ordem das tags guardada' : 'Ordem das pastas guardada', [r.undo_id])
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
    // Mover e pôr na posição são duas gravações de um gesto só: os dois ids vão juntos para o Desfazer.
    const ids: (number | null | undefined)[] = []
    const r = await k.restructure(async () => {
      const moved = await kurisuApi.renameFolder(drop.from, drop.to)
      ids.push(moved.undo_id)
      // A pasta já mudou de lugar: se só a posição falhar, o aviso (com Desfazer) da mudança ainda precisa aparecer.
      if (drop.ordered) await kurisuApi.setTreeOrder('folder', drop.into, drop.ordered).then((o) => ids.push(o.undo_id)).catch(() => toast('A pasta mudou de lugar, mas a posição não foi guardada.', { tone: 'error' }))
      return moved
    })
    const dest = drop.into ? findNode(k.tree?.folders ?? [], drop.into)?.effective_space ?? 'personal' : 'personal'
    // A pasta pode ter trocado de espaço ao mudar de mãe; se o filtro de cima não a mostra mais, o aviso evita achar que sumiu.
    const hidden = k.prefs.space !== 'all' && k.prefs.space !== dest && !findNode(k.tree?.folders ?? [], drop.from)?.space
    toastUndo(
      k,
      hidden ? `Pasta movida para o espaço ${SPACE_LABEL[dest]} (fora desta visão)`
        : r.rewritten_links > 0 ? `Pasta movida · ${r.rewritten_links} ${r.rewritten_links === 1 ? 'link atualizado' : 'links atualizados'}` : 'Pasta movida',
      ids,
    )
    const cur = k.route.filter
    k.remapExpanded(drop.from, drop.to)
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

/** Apaga a pasta. Vazia, some na hora; com notas, confirma antes, porque elas vão juntas para a lixeira. */
export async function deleteFolder(k: KurisuCtx, path: string): Promise<boolean> {
  const done = (r: { trashed?: number; undo_id?: number | null }) => {
    toastUndo(k, r.trashed ? `Pasta apagada; ${r.trashed} ${r.trashed === 1 ? 'nota foi' : 'notas foram'} para a lixeira` : 'Pasta apagada', [r.undo_id], 'info')
    return true
  }
  try {
    return done(await k.restructure(() => kurisuApi.deleteFolder(path, false)))
  } catch (e) {
    const m = e instanceof Error ? /A pasta tem (\d+) nota/.exec(e.message) : null
    if (!m) { toast(errorText(e, 'Não foi possível apagar a pasta.'), { tone: 'error' }); return false }
    const ok = await confirm({
      title: `Apagar a pasta “${nameOf(path)}”?`,
      body: `Ela tem ${m[1]} nota(s) (contando as subpastas). Elas vão para a lixeira, de onde dá para restaurar.`,
      confirmLabel: 'Apagar a pasta', danger: true,
    })
    if (!ok) return false
    try { return done(await k.restructure(() => kurisuApi.deleteFolder(path, true))) }
    catch (err) { toast(errorText(err, 'Não foi possível apagar a pasta.'), { tone: 'error' }); return false }
  }
}

/** Renomeia (ou muda o caminho de) uma pasta. Levanta em erro: o diálogo mostra a mensagem e fica aberto. */
export async function renameFolder(k: KurisuCtx, from: string, to: string): Promise<string> {
  const clean = to.replace(/^\/+|\/+$/g, '')
  const r = await k.restructure(() => kurisuApi.renameFolder(from, clean))
  k.remapExpanded(from, clean)
  toastUndo(k, r.rewritten_links > 0 ? `Pasta renomeada · ${r.rewritten_links} ${r.rewritten_links === 1 ? 'link atualizado' : 'links atualizados'}` : 'Pasta renomeada', [r.undo_id])
  return clean
}

/** Leva a nota para outra pasta (`''` = raiz). */
export async function moveFile(k: KurisuCtx, file: ExplorerFile, folder: string): Promise<void> {
  try {
    const r = await k.restructure(() => kurisuApi.move(file.id, { folder }))
    toastUndo(k, `“${fileLabel(file)}” foi para ${folder ? `“${nameOf(folder)}”` : 'a raiz'}`, [r.undo_id])
  } catch (e) { toast(errorText(e, 'Não foi possível mover a nota.'), { tone: 'error' }) }
}

/** Fixa ou solta a nota: é a mesma marca dos Favoritos da árvore e da estrela na barra da nota. */
export async function pinFile(k: KurisuCtx, file: Pick<ExplorerFile, 'id' | 'pinned'>): Promise<void> {
  try {
    const r = await k.restructure(() => kurisuApi.pin(file.id, !file.pinned))
    toastUndo(k, file.pinned ? 'Nota solta dos Favoritos' : 'Nota fixada nos Favoritos', [r.undo_id])
  } catch (e) { toast(errorText(e, 'Não foi possível fixar a nota.'), { tone: 'error' }) }
}

/** Manda a nota para a lixeira. Sem confirmação: o Desfazer do aviso traz de volta com os links religados. */
export async function trashFile(k: KurisuCtx, file: ExplorerFile): Promise<void> {
  try {
    const open = k.route.noteId === file.id
    // Grava o rascunho e só então apaga; se for a nota aberta, sai dela antes de a tela tentar relê-la.
    const r = await k.restructure(() => kurisuApi.remove(file.id), { refresh: !open })
    if (open) k.goto({ view: 'notes', filter: { kind: 'all' } })
    toastUndo(k, 'Nota na lixeira', [r.undo_id], 'info')
  } catch (e) { toast(errorText(e, 'Não foi possível apagar a nota.'), { tone: 'error' }) }
}
