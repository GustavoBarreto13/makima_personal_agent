// Preferências > Atalhos do ícone (spec 100, FR-015): até quatro ações ao segurar o ícone da Makima.

import { useEffect, useState } from 'react'
import { Button, Chip, Modal, SettingRow, toast } from '../design'
import { directActions } from '../quick/catalog'
import { linkPath, MAX_SHORTCUTS, readLauncher, useCanPin, writeLauncher, type Shortcut } from './shortcuts'

/** Tudo o que pode virar atalho: os registros do catálogo e três telas. */
const OPTIONS: Shortcut[] = [
  ...directActions().flatMap((a) => {
    const path = a.kind ? `capturar/${a.id}` : linkPath(a.href!)
    return path ? [{ path, label: a.label, icon: a.icon }] : []
  }),
  { path: 'kaguya/hoje', label: 'Minhas tarefas', icon: 'list' },
  { path: 'kaguya/calendario', label: 'Agenda', icon: 'days' },
  { path: 'falar', label: 'Falar', icon: 'mic' },
]

export function LauncherShortcuts() {
  const canPin = useCanPin()
  const [items, setItems] = useState<Shortcut[] | null>(null)
  const [open, setOpen] = useState(false)
  useEffect(() => { void readLauncher().then(setItems) }, [])
  if (!items) return null

  const save = async (next: Shortcut[]) => {
    const before = items
    setItems(next)
    const put = (list: Shortcut[]) => writeLauncher(list).then(() => setItems(list))
    try {
      await put(next)
      toast('Atalhos mudados.', { undo: () => void put(before).catch(() => toast('Não deu para desfazer agora.', { tone: 'error' })) })
    } catch { setItems(before); toast('Não consegui mudar os atalhos.', { tone: 'error' }) }
  }
  const has = (o: Shortcut) => items.some((i) => i.path === o.path)
  return <>
    <SettingRow title="Atalhos do ícone" help={items.length ? items.map((i) => i.label).join(', ') : 'Segure o ícone da Makima na tela inicial para vê-los.'}>
      <Button size="sm" onClick={() => setOpen(true)}>Escolher</Button>
    </SettingRow>
    {open && (
      <Modal title="Atalhos do ícone" size="sm" onClose={() => setOpen(false)}
        footer={items.length > 0 && <Button variant="ghost" onClick={() => void save([])}>Voltar aos de sempre</Button>}>
        <p>Escolha até {MAX_SHORTCUTS}. Eles aparecem ao segurar o ícone da Makima.</p>
        {canPin && <p className="ds-hint">Para um item seu virar ícone na tela inicial, fixe-o pela busca e toque em Organizar fixados.</p>}
        <div className="qk-pills" role="group" aria-label="Atalhos">
          {OPTIONS.map((o) => (
            <Chip key={o.path} on={has(o)} aria-pressed={has(o)} disabled={!has(o) && items.length >= MAX_SHORTCUTS}
              onClick={() => void save(has(o) ? items.filter((i) => i.path !== o.path) : [...items, o])}>{o.label}</Chip>
          ))}
        </div>
      </Modal>
    )}
  </>
}
