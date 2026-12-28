// Escolher até 4 séries favoritas para o Início.

import { useState } from 'react'
import { Button, Icon, Input, Modal } from '../../../design'
import { toast } from '../../../design/headless/toast'
import { useMai } from '../context'
import { searchSeries } from '../lib/log'
import { maiApi } from '../maiApi'
import type { Series } from '../types'

const MAX = 4

export function FavoritesPicker({ current, onClose }: { current: Series[]; onClose: () => void }) {
  const mai = useMai()
  const before = current.map((s) => s.id)
  const [picked, setPicked] = useState(before)
  const [q, setQ] = useState('')
  const [saving, setSaving] = useState(false)
  // No limite, só dá para desmarcar.
  const toggle = (id: string) => setPicked((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : cur.length < MAX ? [...cur, id] : cur))

  const save = async () => {
    setSaving(true)
    try {
      const { previous = [] } = await maiApi.setFavorites(picked)
      mai.reload()
      toast('Favoritas atualizadas', { tone: 'success', undo: () => { void maiApi.setFavorites(previous).then(mai.reload).catch(() => toast('Não foi possível desfazer.', { tone: 'error' })) } })
      onClose()
    } catch { toast('Não foi possível salvar as favoritas.', { tone: 'error' }); setSaving(false) }
  }

  return (
    <Modal title="Escolher favoritas" onClose={onClose} dirty={picked.join() !== before.join()}
      footer={<><Button onClick={onClose}>Cancelar</Button><Button variant="primary" icon="check" disabled={saving} onClick={() => void save()}>Salvar</Button></>}>
      <div className="ds-stack">
        <p className="ds-hint">{picked.length} de {MAX} escolhidas.</p>
        <Input aria-label="Buscar entre as séries" placeholder="Buscar pelo título" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="ds-list">
          {searchSeries(q, mai.series).map((s) => {
            const on = picked.includes(s.id)
            return (
              <button key={s.id} type="button" className="ds-lrow" aria-pressed={on} disabled={!on && picked.length >= MAX} onClick={() => toggle(s.id)}>
                <span className="ds-lead"><Icon name={on ? 'check' : 'series'} size={18} /></span>
                <span className="ds-t"><b>{s.title}</b><span>{s.network}</span></span>
              </button>
            )
          })}
        </div>
      </div>
    </Modal>
  )
}
