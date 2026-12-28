// Linhas para organizar o Hoje: os blocos de um modo (`BlockRows`) e os "Seus números" (`WidgetRows`).
// Usadas no "Organizar o Hoje" e em Preferências.

import { IconButton, Select, SettingRow, Toggle } from '../../../design'
import { blockList, moveBlock, moveWidget, setBlockMode, visibleWidgets, WIDGETS, type HomePrefs, type ModePrefs } from '../lib'
import { blockSize, type Mode } from '../modes'

type Look = 'compact' | 'full' | 'collapsed' | 'hidden'
const LOOKS: [Look, string][] = [['compact', 'Compacto'], ['full', 'Completo'], ['collapsed', 'Recolhido'], ['hidden', 'Oculto']]

/** Ordem, tamanho e estado de cada bloco de um modo. `change` grava e oferece o Desfazer. */
export function BlockRows({ mode, change }: { mode: Mode; change: (part: ModePrefs, message: string) => void }) {
  const list = blockList(mode.blocks)
  return (
    <div className="mk-organize">
      {list.map(({ id, label, mode: state }, i) => (
        <SettingRow key={id} title={label}>
          <div className="mk-wedit">
            <IconButton icon="up" label={`Subir ${label}`} size={16} disabled={i === 0} onClick={() => change({ blocks: moveBlock(mode.blocks, id, -1) }, `${label} subiu`)} />
            <IconButton icon="down" label={`Descer ${label}`} size={16} disabled={i === list.length - 1} onClick={() => change({ blocks: moveBlock(mode.blocks, id, 1) }, `${label} desceu`)} />
            <Select aria-label={`Como mostrar ${label}`} value={state === 'open' ? blockSize(mode, id) : state} onChange={(e) => {
              const look = e.target.value as Look
              const size = look === 'compact' || look === 'full'
              change({ blocks: setBlockMode(mode.blocks, id, size ? 'open' : look), ...(size ? { sizes: { ...mode.sizes, [id]: look } } : {}) }, 'Hoje organizado')
            }}>
              {LOOKS.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
            </Select>
          </div>
        </SettingRow>
      ))}
    </div>
  )
}

export function WidgetRows({ prefs, setPrefs }: { prefs: HomePrefs; setPrefs: (p: Partial<HomePrefs>) => void }) {
  const shown = new Set(visibleWidgets(prefs).map((w) => w.id))
  const ordered = [...prefs.order.filter((id) => WIDGETS.some((w) => w.id === id)), ...WIDGETS.map((w) => w.id).filter((id) => !prefs.order.includes(id))]

  const toggle = (id: string, on: boolean) =>
    setPrefs({ hidden: on ? prefs.hidden.filter((x) => x !== id) : [...prefs.hidden.filter((x) => x !== id), id] })

  return (
    <div className="mk-organize">
      {ordered.map((id, i) => {
        const w = WIDGETS.find((x) => x.id === id)!
        return (
          <SettingRow key={id} title={w.label}>
            <div className="mk-wedit">
              <IconButton icon="up" label={`Subir ${w.label}`} size={16} disabled={i === 0} onClick={() => setPrefs({ order: moveWidget(prefs, id, -1) })} />
              <IconButton icon="down" label={`Descer ${w.label}`} size={16} disabled={i === ordered.length - 1} onClick={() => setPrefs({ order: moveWidget(prefs, id, 1) })} />
              <Toggle label={`Mostrar ${w.label}`} checked={shown.has(id)} onChange={(on) => toggle(id, on)} />
            </div>
          </SettingRow>
        )
      })}
    </div>
  )
}
