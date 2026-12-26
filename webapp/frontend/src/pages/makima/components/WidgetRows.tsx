// Linhas para organizar o Hoje: os blocos da linha do dia (`BlockRows`) e os "Seus números" (`WidgetRows`).
// Usadas no "Organizar o Hoje" e em Preferências.

import { Button, IconButton, Select, SettingRow, Toggle, toast } from '../../../design'
import { blockList, DEFAULT_BLOCKS, moveBlock, moveWidget, setBlockMode, visibleWidgets, WIDGETS, type BlockMode, type BlockPrefs, type HomePrefs } from '../lib'

const MODES: [BlockMode, string][] = [['open', 'Aberto'], ['collapsed', 'Recolhido'], ['hidden', 'Oculto']]

/** Ordem e estado de cada bloco do Hoje. Toda mudança tem Desfazer, e dá para voltar ao padrão. */
export function BlockRows({ prefs, setPrefs }: { prefs: HomePrefs; setPrefs: (p: Partial<HomePrefs>) => void }) {
  const list = blockList(prefs.blocks)
  const change = (blocks: BlockPrefs | undefined, message: string) => {
    const before = prefs.blocks
    setPrefs({ blocks })
    toast(message, { undo: () => setPrefs({ blocks: before }) })
  }
  return (
    <div className="mk-organize">
      {list.map(({ id, label, mode }, i) => (
        <SettingRow key={id} title={label}>
          <div className="mk-wedit">
            <IconButton icon="up" label={`Subir ${label}`} size={16} disabled={i === 0} onClick={() => change(moveBlock(prefs.blocks, id, -1), `${label} subiu`)} />
            <IconButton icon="down" label={`Descer ${label}`} size={16} disabled={i === list.length - 1} onClick={() => change(moveBlock(prefs.blocks, id, 1), `${label} desceu`)} />
            <Select aria-label={`Como mostrar ${label}`} value={mode} onChange={(e) => change(setBlockMode(prefs.blocks, id, e.target.value as BlockMode), 'Hoje organizado')}>
              {MODES.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
            </Select>
          </div>
        </SettingRow>
      ))}
      <Button variant="ghost" size="sm" icon="undo" disabled={!prefs.blocks || JSON.stringify(prefs.blocks) === JSON.stringify(DEFAULT_BLOCKS)}
        onClick={() => change(undefined, 'Hoje voltou ao padrão')}>Voltar ao padrão</Button>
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
