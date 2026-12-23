// Ações de uma pasta ou tag que NÃO dependem de arrastar: subir/descer, "Mover para…" e o espaço (Herdar · Pessoal · Trabalho).
// É a alternativa acessível ao arrasto (teclado, celular, barra só de ícones) e vive no menu da pasta, na barra e na lista.

import { useMemo, useState } from 'react'
import { Button, Icon, Modal, type MenuItem } from '../../../design'
import { toast } from '../../../design/headless/toast'
import type { KurisuCtx } from '../context'
import { kurisuApi } from '../kurisuApi'
import { findNode, moveDrop, moveTargets, shiftDrop, type TreeKind } from '../lib/treeDnd'
import { runDrop } from '../lib/treeOps'
import { toastUndo } from '../lib/undo'
import type { NoteSpace, SpaceChoice, TreeNode } from '../types'

const SPACE_LABEL: Record<NoteSpace, string> = { personal: 'Pessoal', work: 'Trabalho' }

/** Itens de menu para a pasta/tag `path`: subir, descer, mover e (só pasta) o espaço. */
export function treeMenuItems(k: KurisuCtx, kind: TreeKind, path: string, onMove: (path: string) => void): MenuItem[] {
  const nodes = kind === 'folder' ? k.tree?.folders ?? [] : k.tree?.tags ?? []
  const up = shiftDrop(kind, nodes, path, -1)
  const down = shiftDrop(kind, nodes, path, 1)
  const items: MenuItem[] = [
    { id: 'up', label: 'Subir na barra', disabled: !up, onSelect: () => up && void runDrop(k, up) },
    { id: 'down', label: 'Descer na barra', disabled: !down, onSelect: () => down && void runDrop(k, down) },
  ]
  if (kind === 'tag') return items
  const node = findNode(nodes, path)
  items.push({ id: 'move', label: 'Mover para…', onSelect: () => onMove(path) })
  const setSpace = async (space: NoteSpace | null) => {
    try {
      const r = await kurisuApi.setFolderSpace(path, space)
      k.reload()
      if (r.undo_id) toastUndo(k, `Espaço da pasta: ${space ? SPACE_LABEL[space] : `herdado (${SPACE_LABEL[r.effective_space]})`}`, [r.undo_id])
    } catch (e) { toast(e instanceof Error && e.message ? e.message : 'Não foi possível mudar o espaço.', { tone: 'error' }) }
  }
  const inherited = node?.effective_space ?? 'personal'
  items.push(
    { id: 'space-inherit', label: `Espaço: herdar (${SPACE_LABEL[inherited]})`, checked: !node?.space, onSelect: () => void setSpace(null) },
    { id: 'space-personal', label: 'Espaço: Pessoal', checked: node?.space === 'personal', onSelect: () => void setSpace('personal') },
    { id: 'space-work', label: 'Espaço: Trabalho', checked: node?.space === 'work', onSelect: () => void setSpace('work') },
  )
  return items
}

/** Escolher uma pasta numa lista ("Mover para…", "Em qual pasta de Trabalho?"). */
export function FolderPickerDialog({ title, hint, targets, confirmLabel, onPick, onClose }: {
  title: string; hint?: string; confirmLabel: string
  targets: { path: string; label: string; depth: number; disabled: boolean }[]
  onPick: (path: string) => Promise<void> | void; onClose: () => void
}) {
  const first = targets.find((t) => !t.disabled)?.path ?? null
  const [picked, setPicked] = useState<string | null>(first)
  const [busy, setBusy] = useState(false)
  const submit = async () => {
    if (picked === null) return
    setBusy(true)
    try { await onPick(picked); onClose() } finally { setBusy(false) }
  }
  return (
    <Modal title={title} size="sm" onClose={onClose}
      footer={<><Button onClick={onClose}>Cancelar</Button><Button variant="primary" disabled={busy || picked === null} onClick={() => void submit()}>{confirmLabel}</Button></>}>
      {hint && <p className="kr-muted">{hint}</p>}
      <div className="kr-pick" role="radiogroup" aria-label={title}>
        {targets.length === 0 && <p className="kr-muted">Não há pasta para escolher.</p>}
        {targets.map((t) => (
          <button key={t.path || '/'} type="button" role="radio" aria-checked={picked === t.path} disabled={t.disabled} className="kr-pick-row"
            style={{ paddingInlineStart: 10 + t.depth * 14 }} onClick={() => setPicked(t.path)}>
            <Icon name={t.path === '' ? 'home' : 'folder'} size={16} />
            <span className="kr-pick-name">{t.label}</span>
            {t.disabled && <span className="kr-pick-note">já está aqui</span>}
          </button>
        ))}
      </div>
    </Modal>
  )
}

/** O diálogo "Mover para…" de uma pasta, já ligado ao `runDrop` (que confirma e avisa o que muda). */
export function MoveFolderDialog({ k, path, onClose }: { k: KurisuCtx; path: string; onClose: () => void }) {
  const space: NoteSpace | undefined = k.prefs.space === 'all' ? undefined : k.prefs.space
  const targets = useMemo(() => moveTargets(k.tree?.folders ?? [], path, space), [k.tree, path, space])
  return (
    <FolderPickerDialog title={`Mover “${path.split('/').pop()}” para…`} confirmLabel="Continuar" targets={targets}
      hint="Mover uma pasta muda o caminho das notas dentro dela. Antes de mover, mostro quantas notas são afetadas."
      onPick={async (into) => {
        const drop = moveDrop(k.tree?.folders ?? [], path, into)
        if (drop) await runDrop(k, drop)
      }}
      onClose={onClose} />
  )
}

/** As pastas onde uma nota nova pode nascer quando só um espaço está ativo (a raiz é sempre Pessoal). */
export function newNoteTargets(tree: TreeNode[], space: SpaceChoice) {
  return moveTargets(tree, '', space === 'all' ? undefined : space).filter((t) => t.path !== '')
}
