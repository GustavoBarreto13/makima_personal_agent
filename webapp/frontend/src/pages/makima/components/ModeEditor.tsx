// Ajustar um modo (spec 101): blocos, tamanhos, atalhos e o projeto ou caderno dele. Tudo tem Desfazer e volta ao padrão.

import { useState } from 'react'
import { Button, Chip, Field, Icon, IconButton, Input, Modal, SettingRow, toast } from '../../../design'
import { ACTIONS, MAX_PINS } from '../../../quick/catalog'
import { blockList, type ModePrefs } from '../lib'
import { CALM, MAX_OWN, createMode, dropMode, type Mode } from '../modes'
import type { Modes } from '../useModes'
import { RefSelect } from './ProjectBlock'
import { ModeWidgets } from './ModeWidgets'
import { BlockRows, WidgetRows } from './WidgetRows'

export function ModeEditor({ modes: m, id, onClose }: { modes: Modes; id: string; onClose: () => void }) {
  const mode = m.modes.find((x) => x.id === id)
  const [name, setName] = useState(mode?.name ?? '')
  // O modo foi apagado (ou a criação foi desfeita) com a folha aberta.
  if (!mode) return null
  const change = (part: ModePrefs, message: string) => { const undo = m.edit(id, part); toast(message, { undo }) }
  const shows = (block: string) => id !== CALM && blockList(mode.blocks).some((b) => b.id === block && b.mode !== 'hidden')
  const shortcuts = m.shortcuts(mode)
  const rename = () => { const next = name.trim(); if (next && next !== mode.name) change({ name: next }, 'Nome trocado'); else setName(mode.name) }

  /** Apaga o que é da pessoa ou devolve o pronto ao padrão. Os dois têm volta. */
  const drop = () => {
    const before = m.prefs
    m.setPrefs(dropMode(m.prefs, id))
    toast(mode.own ? 'Modo apagado' : `${mode.name} voltou ao padrão`, { undo: () => m.setPrefs({ modes: before.modes }) })
    if (mode.own) onClose()
  }

  return (
    <Modal title={id === 'dia' ? 'Organizar o Hoje' : `Ajustar ${mode.name}`} size="sm" onClose={onClose} footer={<Button variant="primary" onClick={onClose}>Pronto</Button>}>
      {mode.own && <Field label="Nome do modo">{(c) => <Input {...c} maxLength={24} value={name} onChange={(e) => setName(e.target.value)} onBlur={rename} onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur() }} />}</Field>}
      {id === CALM
        ? <p>Este modo mostra uma coisa pequena por vez e o Registrar. Só os atalhos mudam.</p>
        : <BlockRows mode={mode} change={change} />}
      {shows('projeto') && <><h3 className="mk-label">Projeto</h3><RefSelect kind="project" value={mode.ref?.kind === 'project' ? mode.ref.id : undefined} onPick={(ref) => change({ ref }, `Projeto: ${ref.name}`)} /></>}
      {shows('estudo') && <><h3 className="mk-label">Caderno</h3><RefSelect kind="notebook" value={mode.ref?.kind === 'notebook' ? mode.ref.id : undefined} onPick={(ref) => change({ ref }, `Caderno: ${ref.name}`)} /></>}
      <h3 className="mk-label">Atalhos do Registrar</h3>
      <div className="mk-ideas">
        {ACTIONS.map((a) => {
          const on = shortcuts.includes(a.id)
          return <Chip key={a.id} icon={a.icon} on={on} disabled={!on && shortcuts.length >= MAX_PINS}
            onClick={() => change({ shortcuts: on ? shortcuts.filter((s) => s !== a.id) : [...shortcuts, a.id] }, 'Atalhos trocados')}>{a.label}</Chip>
        })}
      </div>
      <ModeWidgets mode={mode} onChange={(widgets, message) => change({ widgets }, message)} />
      {shows('numeros') && <><h3 className="mk-label">Seus números</h3><WidgetRows prefs={m.prefs} setPrefs={m.setPrefs} /></>}
      <Button variant="ghost" size="sm" icon={mode.own ? 'delete' : 'undo'} disabled={!mode.own && !Object.keys(m.prefs.modes?.[id] ?? {}).length} onClick={drop}>{mode.own ? 'Apagar este modo' : 'Voltar ao padrão'}</Button>
    </Modal>
  )
}

/** Lista de modos em Preferências, com o botão de criar um próprio. */
export function ModeList({ modes: m }: { modes: Modes }) {
  const [editing, setEditing] = useState<string>()
  const own = m.modes.filter((x) => x.own).length
  const create = () => {
    const made = createMode(m.prefs, `Meu modo ${own + 1}`, m.mode, Date.now())
    if (!made) return
    const before = m.prefs.modes
    m.setPrefs(made.change)
    setEditing(made.id)
    toast('Modo criado', { undo: () => m.setPrefs({ modes: before }) })
  }
  return (
    <div className="mk-organize">
      {m.modes.map((x: Mode) => (
        <SettingRow key={x.id} title={<><Icon name={x.icon} size={16} /> {x.name}</>}>
          <IconButton icon="edit" label={`Ajustar ${x.name}`} size={16} onClick={() => setEditing(x.id)} />
        </SettingRow>
      ))}
      <Button variant="ghost" size="sm" icon="add" disabled={own >= MAX_OWN} onClick={create}>{own >= MAX_OWN ? `Os ${MAX_OWN} modos próprios já existem` : 'Criar um modo com o que está no Hoje'}</Button>
      {editing && <ModeEditor key={editing} modes={m} id={editing} onClose={() => setEditing(undefined)} />}
    </div>
  )
}
