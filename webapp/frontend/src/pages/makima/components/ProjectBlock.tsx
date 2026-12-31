// Bloco do modo Trabalho: as próximas tarefas, as notas e o foco de um projeto (uma lista da Kaguya).

import { Button, LoadingState, Select } from '../../../design'
import { AgentPortrait } from '../../../design/ui/AgentPortrait'
import type { ModePrefs } from '../lib'
import { useLoad } from '../lib'
import { makimaApi } from '../makimaApi'
import { AgendaRow } from './Agenda'
import { Failed, Rows } from './Line'
import { startFocus } from './Tasks'

export interface BlockProps {
  go: (href: string) => void
  /** Modo discreto: nenhum título aparece. */
  hide: boolean
  /** Quantas linhas mostrar antes do "Ver mais". */
  limit: number
}
type Ref = NonNullable<ModePrefs['ref']>

/** Escolha do projeto ou do caderno. `gone` = o que estava escolhido foi apagado. */
export function RefSelect({ kind, value, gone, onPick }: { kind: Ref['kind']; value?: string; gone?: boolean; onPick: (ref: Ref) => void }) {
  const project = kind === 'project'
  const { state, retry } = useLoad(async () => (project ? (await makimaApi.widgetFilters()).lists : (await makimaApi.notebooks()).items))
  if (state.status === 'loading') return <LoadingState variant="row" count={1} />
  if (state.status === 'error') return <Failed text={project ? 'Os projetos não carregaram.' : 'Os cadernos não carregaram.'} onRetry={retry} />
  // Nome que parece saúde não aparece no Hoje, nem para escolher.
  const options = state.data.filter((o) => !o.private)
  return (
    <div className="mk-pick">
      {gone && <p>{project ? 'O projeto de antes não existe mais.' : 'O caderno de antes não existe mais.'}</p>}
      <Select aria-label={project ? 'Projeto deste modo' : 'Caderno deste modo'} value={value ?? ''} onChange={(e) => { const o = options.find((x) => x.id === e.target.value); if (o) onPick({ kind, id: o.id, name: o.name }) }}>
        <option value="" disabled>{project ? 'Escolher um projeto' : 'Escolher um caderno'}</option>
        {options.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
      </Select>
    </div>
  )
}

/** Notas em uma linha cada, com o rosto da Kurisu. */
export const noteRows = (notes: { id: string; title: string; href: string }[], go: (href: string) => void, hide: boolean) => notes.map((n) => (
  <li key={n.id}><AgentPortrait agent="kurisu" className="mk-avatar" /><button type="button" className="mk-t" onClick={() => go(n.href)}><b>{hide ? 'Detalhes ocultos' : n.title}</b></button></li>
))

export function ProjectBlock({ target, onPick, date, refresh, ...props }: BlockProps & { target?: Ref; onPick: (ref: Ref) => void; date: string; refresh: () => void }) {
  if (target?.kind !== 'project') return <RefSelect kind="project" onPick={onPick} />
  // Trocar de projeto começa o bloco do zero.
  return <Project key={target.id} id={target.id} {...props} date={date} refreshAll={refresh} onPick={onPick} />
}

function Project({ id, go, hide, limit, date, refreshAll, onPick }: BlockProps & { id: string; date: string; refreshAll: () => void; onPick: (ref: Ref) => void }) {
  const { state, retry, refresh } = useLoad(() => makimaApi.project(id))
  if (state.status === 'loading') return <LoadingState variant="row" count={3} />
  if (state.status === 'error') return <Failed text="O projeto não carregou agora." onRetry={retry} />
  const p = state.data
  if (!p.found) return <RefSelect kind="project" gone onPick={onPick} />
  const both = () => { refresh(); refreshAll() }
  const first = p.tasks.find((t) => t.task)
  return (
    <div className="mk-block">
      <p className="mk-block-head"><button type="button" className="mk-more" onClick={() => go(`/kaguya/lista/${p.id}`)}>{hide ? 'Detalhes ocultos' : p.name}</button></p>
      <Rows limit={limit} items={[
        ...p.tasks.map((t) => <AgendaRow key={t.id} item={t} title={hide || t.private ? 'Detalhes ocultos' : t.title} date={date} go={go} refresh={both} />),
        ...noteRows(p.notes, go, hide),
      ]} />
      {!p.tasks.length && !p.notes.length && <p>Nada aberto aqui agora.</p>}
      {p.errors.length > 0 && <Failed text="As notas não carregaram agora." onRetry={refresh} />}
      <Button size="sm" icon="focus" onClick={() => void startFocus(first?.task ?? null, both, go)}>Focar 15 min</Button>
    </div>
  )
}
