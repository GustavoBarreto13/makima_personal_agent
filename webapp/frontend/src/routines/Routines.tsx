// Rotinas (spec 093, história 14): lista, editor, prévia e painel de execução. Só existe no programa do Windows.
// Montado em todo AppShell (MobileBar.tsx); abre pela paleta (Ctrl+K) ou por Preferências.

import { useEffect, useMemo, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Button, Field, IconButton, Input, Modal, SettingRow, toast, useCommandProvider } from '../design'
import { addProgram, getRoutines, removeProgram, saveRoutines, type DesktopApp, type Routine, type RoutineStep } from '../native/desktop'
import { useDesktopFeature } from '../native/DesktopKeys'
import { newId } from '../quick/actions'
import { MINIS, PRESETS, SCREENS, stepLabel } from './presets'
import { closeRun, currentRun, nextStep, skipStep, startRun, stopRun, undoRun, useRun, type StepState } from './run'
import './routines.css'

const SHOW = 'makima:routines'
/** Abre a lista de rotinas, de qualquer tela. */
export const openRoutines = () => window.dispatchEvent(new Event(SHOW))

const ERRORS: Record<string, string> = { formato: 'Escolha um programa ou um atalho.', limite: 'Já há 30 programas. Remova um para pôr outro.' }
const failed = (e: unknown) => toast(ERRORS[String(e)] ?? 'Não deu certo. Nada mudou.', { tone: 'error' })

export function Routines() {
  const has = useDesktopFeature('routines')
  return has ? <RoutineLayer /> : null
}

function RoutineLayer() {
  const [book, setBook] = useState<{ programs: DesktopApp[]; routines: Routine[] } | null>(null)
  const [view, setView] = useState<'closed' | 'list' | { edit: Routine } | { preview: Routine }>('closed')
  const load = () => getRoutines().then((b) => setBook({ programs: b.programs, routines: b.routines ?? PRESETS }), () => {})
  useEffect(() => {
    void load()
    const show = () => { void load(); setView('list') }
    const back = () => void load() // depois do bloqueio, ou de mudar as rotinas em outra janela
    window.addEventListener(SHOW, show)
    window.addEventListener('focus', back)
    return () => { window.removeEventListener(SHOW, show); window.removeEventListener('focus', back) }
  }, [])
  const routines = book?.routines
  useCommandProvider(useMemo(() => ({ id: 'routines', commands: [
    { id: 'routines.list', label: 'Rotinas', icon: 'list' as const, keywords: 'sequencia programas automatizar', run: () => setView('list') },
    ...(routines ?? []).map((r) => ({ id: `routines.${r.id}`, label: `Rotina: ${r.name}`, icon: 'play' as const, keywords: 'começar rotina', run: () => setView({ preview: r }) })),
  ] }), [routines]))

  /** Guarda a lista e oferece a volta. */
  const save = async (next: Routine[], message: string) => {
    if (!book) return
    const before = book.routines
    const put = async (list: Routine[]) => { await saveRoutines(list); setBook((b) => b && { ...b, routines: list }) }
    try {
      await put(next)
      toast(message, { tone: 'success', undo: () => void put(before).catch(failed) })
    } catch (e) { failed(e) }
  }
  const forget = async (p: DesktopApp) => {
    try {
      await removeProgram(p.id, true)
      await load()
      toast(`${p.name} saiu do cadastro`, { undo: () => void removeProgram(p.id, false).then(load).catch(failed) })
    } catch (e) { failed(e) }
  }

  if (!book) return null
  return <>
    <RunPanel />
    {view === 'list' && (
      <Modal title="Rotinas" size="sm" onClose={() => setView('closed')}
        footer={<Button icon="add" onClick={() => setView({ edit: { id: newId(), name: '', steps: [] } })}>Nova rotina</Button>}>
        {book.routines.map((r) => (
          <SettingRow key={r.id} title={r.name} help={r.steps.length === 1 ? '1 passo' : `${r.steps.length} passos`}>
            <Button size="sm" icon="play" aria-label={`Ver e começar ${r.name}`} onClick={() => setView({ preview: r })}>Começar</Button>
            <IconButton icon="edit" label={`Mudar ${r.name}`} onClick={() => setView({ edit: r })} />
            <IconButton icon="delete" label={`Apagar ${r.name}`} onClick={() => void save(book.routines.filter((x) => x.id !== r.id), `${r.name} apagada`)} />
          </SettingRow>
        ))}
        {book.programs.length > 0 && <h3 className="rt-label">Programas cadastrados</h3>}
        {book.programs.map((p) => (
          <SettingRow key={p.id} title={p.name}><Button size="sm" variant="ghost" aria-label={`Tirar ${p.name} do cadastro`} onClick={() => void forget(p)}>Tirar</Button></SettingRow>
        ))}
      </Modal>
    )}
    {typeof view === 'object' && 'preview' in view && <Preview routine={view.preview} programs={book.programs} onClose={() => setView('closed')} />}
    {typeof view === 'object' && 'edit' in view && (
      <Editor initial={view.edit} programs={book.programs} onProgram={(p) => setBook((b) => b && { ...b, programs: [...b.programs.filter((x) => x.id !== p.id), p] })}
        onClose={() => setView('list')}
        onSave={(r) => {
          const known = book.routines.some((x) => x.id === r.id)
          void save(known ? book.routines.map((x) => (x.id === r.id ? r : x)) : [...book.routines, r], `${r.name} guardada`)
          setView('list')
        }} />
    )}
  </>
}

/** Mostra tudo o que vai acontecer. Desmarcar um passo vale só desta vez. */
function Preview({ routine, programs, onClose }: { routine: Routine; programs: DesktopApp[]; onClose: () => void }) {
  const navigate = useNavigate()
  const { pathname, search, hash } = useLocation()
  const [chosen, setChosen] = useState(() => routine.steps.map(() => true))
  const start = () => {
    if (currentRun() && !currentRun()?.finished) { toast('Já há uma rotina em andamento.'); return }
    let here = pathname + search + hash
    void startRun(routine, (s) => stepLabel(s, programs), chosen, { go: (to) => { here = to; navigate(to) }, here: () => here })
    onClose()
  }
  return (
    <Modal title={routine.name} size="sm" onClose={onClose}
      footer={<><Button variant="ghost" onClick={onClose}>Agora não</Button><Button variant="primary" icon="play" disabled={!chosen.some(Boolean)} onClick={start}>Começar</Button></>}>
      <p className="rt-hint">Vai acontecer nesta ordem. Desmarque o que não quer hoje.</p>
      {routine.steps.length === 0 && <p>Esta rotina ainda não tem passos.</p>}
      {routine.steps.map((s, i) => (
        <label key={i} className="rt-check">
          <input type="checkbox" checked={chosen[i]} onChange={(e) => setChosen(chosen.map((c, j) => (j === i ? e.target.checked : c)))} />
          {stepLabel(s, programs)}
        </label>
      ))}
      {routine.steps.some((s) => s.kind === 'program') && <p className="rt-hint">Os programas continuam abertos. A Makima não fecha nada.</p>}
    </Modal>
  )
}

const RESULT: Record<StepState, string> = { waiting: 'A seguir', doing: 'Fazendo…', done: 'Feito', skipped: 'Pulado', failed: 'Não deu', stopped: 'Não feito', undone: 'Desfeito' }

/** Painel no canto da tela enquanto a rotina anda. Não bloqueia o que está atrás. */
function RunPanel() {
  const run = useRun()
  if (!run) return null
  const next = run.steps.find((s) => s.state === 'waiting')
  return (
    <section className="rt-panel" aria-label={`Rotina ${run.name}`}>
      <header><strong>{run.name}</strong>{run.finished && <IconButton icon="close" label="Fechar a rotina" onClick={closeRun} />}</header>
      <ol aria-live="polite">
        {run.steps.map((s, i) => (
          <li key={i} data-state={s.state}><span>{s.label}<small>{s.note}</small></span><em>{RESULT[s.state]}</em></li>
        ))}
      </ol>
      <footer>
        {run.finished
          ? run.steps.some((s) => s.state === 'done' && s.undo) && <Button size="sm" icon="undo" onClick={() => void undoRun()}>Desfazer</Button>
          : <>
            <Button size="sm" variant="ghost" onClick={stopRun}>Parar</Button>
            {run.paused && next && <>
              <Button size="sm" variant="ghost" onClick={() => void skipStep()}>Pular próximo</Button>
              <Button size="sm" variant="primary" onClick={() => void nextStep()}>Continuar</Button>
            </>}
          </>}
      </footer>
    </section>
  )
}

/** Monta a rotina: nome e passos em ordem. */
function Editor({ initial, programs, onProgram, onSave, onClose }: {
  initial: Routine; programs: DesktopApp[]; onProgram: (p: DesktopApp) => void; onSave: (r: Routine) => void; onClose: () => void
}) {
  const { pathname, search, hash } = useLocation()
  const [name, setName] = useState(initial.name)
  const [steps, setSteps] = useState<RoutineStep[]>(initial.steps)
  const add = (step: RoutineStep) => setSteps((all) => [...all, step])
  const move = (at: number, by: number) => setSteps((all) => { const next = [...all]; [next[at], next[at + by]] = [next[at + by], next[at]]; return next })
  const here = pathname + search + hash
  const title = document.title && document.title !== 'Makima' ? document.title.slice(0, 60) : 'a tela aberta agora'

  /** O valor escolhido na lista vira um passo. */
  const pick = async (value: string) => {
    const [kind, rest] = [value.slice(0, value.indexOf(':')), value.slice(value.indexOf(':') + 1)]
    if (kind === 'screen') add({ kind, path: rest, label: rest === here ? title : SCREENS.find((s) => s.path === rest)?.label ?? rest })
    if (kind === 'focus') add({ kind, minutes: Number(rest) })
    if (kind === 'mini') add({ kind, mini: rest as keyof typeof MINIS })
    if (kind === 'program') add({ kind, id: Number(rest) })
    if (kind === 'new') {
      try { const p = await addProgram(); if (p) { onProgram(p); add({ kind: 'program', id: p.id }) } } catch (e) { failed(e) }
    }
  }
  const dirty = name !== initial.name || JSON.stringify(steps) !== JSON.stringify(initial.steps)
  return (
    <Modal title={initial.name ? 'Mudar rotina' : 'Nova rotina'} size="sm" dirty={dirty} onClose={onClose}
      footer={<Button variant="primary" disabled={!name.trim() || steps.length === 0} onClick={() => onSave({ ...initial, name: name.trim(), steps })}>Guardar</Button>}>
      <Field label="Nome">{(p) => <Input {...p} value={name} maxLength={60} onChange={(e) => setName(e.target.value)} />}</Field>
      <ol className="rt-steps">
        {steps.map((s, i) => {
          const label = stepLabel(s, programs)
          return (
            <li key={i}><span>{label}</span>
              <IconButton icon="up" label={`Subir: ${label}`} disabled={i === 0} onClick={() => move(i, -1)} />
              <IconButton icon="down" label={`Descer: ${label}`} disabled={i === steps.length - 1} onClick={() => move(i, 1)} />
              <IconButton icon="close" label={`Tirar: ${label}`} onClick={() => setSteps(steps.filter((_, j) => j !== i))} />
            </li>
          )
        })}
      </ol>
      {steps.length < 12 && (
        <Field label="Acrescentar passo">{(p) => (
          <select {...p} className="ds-select" value="" onChange={(e) => void pick(e.target.value)}>
            <option value="" disabled>Escolha</option>
            <optgroup label="Tela da Makima">
              {!SCREENS.some((s) => s.path === here) && <option value={`screen:${here}`}>{title}</option>}
              {SCREENS.map((s) => <option key={s.path} value={`screen:${s.path}`}>{s.label}</option>)}
            </optgroup>
            <optgroup label="Foco">{[15, 25, 45].map((m) => <option key={m} value={`focus:${m}`}>{m} minutos</option>)}</optgroup>
            <optgroup label="Janela pequena">{Object.entries(MINIS).map(([id, label]) => <option key={id} value={`mini:${id}`}>{label}</option>)}</optgroup>
            <optgroup label="Programa do computador">
              {programs.map((x) => <option key={x.id} value={`program:${x.id}`}>{x.name}</option>)}
              <option value="new:">Escolher outro programa…</option>
            </optgroup>
          </select>
        )}</Field>
      )}
    </Modal>
  )
}
