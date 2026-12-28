// Os quatro widgets principais da spec 098, para aprovar o visual antes de escrever Kotlin (T002).
// Dados inventados e nada é gravado. O tema claro ou escuro segue o botão de tema do app.

import { useState, type CSSProperties } from 'react'
import { SegmentedControl, Slider } from '../../../../design'
import { AgendaWidget } from './Agenda'
import type { Situation } from './base'
import { CaptureScene, CaptureWidget } from './Capture'
import { CareWidget } from './Care'
import { TasksWidget } from './Tasks'
import './principais.css'

type Wall = 'soft' | 'color' | 'photo'

export function PrincipalWidgets() {
  const [wall, setWall] = useState<Wall>('photo')
  const [situation, setSituation] = useState<Situation>('normal')
  const [clear, setClear] = useState(15)
  const s = { situation }
  return (
    <section aria-label="Os quatro widgets principais">
      <div className="w4-controls">
        <SegmentedControl<Wall> label="Papel de parede" value={wall} onChange={setWall} options={[{ value: 'photo', label: 'Foto' }, { value: 'color', label: 'Cor' }, { value: 'soft', label: 'Suave' }]} />
        <SegmentedControl<Situation> label="Situação" value={situation} onChange={setSituation} options={[{ value: 'normal', label: 'Normal' }, { value: 'empty', label: 'Vazio' }, { value: 'offline', label: 'Sem internet' }, { value: 'private', label: 'Privado' }, { value: 'signedout', label: 'Sem conta' }, { value: 'first', label: 'Primeira vez' }]} />
        <Slider label="Transparência" value={clear} min={0} max={60} step={5} onChange={setClear} format={(v) => (v ? `${v}%` : 'Sem')} />
      </div>
      {/* A chave faz os widgets recomeçarem do zero quando a situação muda. */}
      <div key={situation} className="wg-wall w4-wall" data-wall={wall} data-agent="kaguya" style={{ '--w4-solid': `${100 - clear}%` } as CSSProperties}>
        <h3>Captura rápida</h3>
        <div className="w4-set">
          <div className="w4-col"><CaptureWidget cols={4} {...s} note="Largo" /><CaptureWidget cols={2} {...s} note="Pequeno" /></div>
          {situation === 'normal' && <CaptureScene />}
        </div>
        <h3>Tarefas</h3>
        <div className="w4-set">
          <TasksWidget cols={4} rows={4} {...s} note="Grande" />
          <TasksWidget cols={4} rows={3} {...s} note="Médio" />
          <TasksWidget cols={2} rows={2} {...s} note="Pequeno" />
        </div>
        <h3>Agenda</h3>
        <div className="w4-set">
          <AgendaWidget cols={4} rows={5} {...s} note="Lista" />
          <AgendaWidget cols={4} rows={4} start="month" {...s} note="Mês" />
          <AgendaWidget cols={2} rows={2} {...s} note="Pequeno" />
        </div>
        <h3>Maomao</h3>
        <div className="w4-set">
          <CareWidget cols={4} rows={3} {...s} note="Grande" />
          {situation === 'normal' && <CareWidget cols={4} rows={3} asking="almoco" {...s} note="Pergunta aberta" />}
          <CareWidget cols={4} rows={2} {...s} note="Médio" />
          <CareWidget cols={2} rows={2} {...s} note="Pequeno" />
        </div>
      </div>
    </section>
  )
}
