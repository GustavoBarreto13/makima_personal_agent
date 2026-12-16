// Laboratório: LISTA + DETALHE lado a lado (estilo Mail/Notas). No computador as duas colunas rolam sozinhas e o
// item aberto aparece à direita; no celular vira duas telas (lista → detalhe, com "Voltar"). Só experimento:
// se aprovado, vira o componente `SplitView` do design/ (com a prop `selected` no ListRow).

import { useMemo, useState, type KeyboardEvent } from 'react'
import { Button, Chip, EmptyState, Icon, ProgressBar, SegmentedControl, Stars, StatusChip } from '../../../design'
import { fmtDateLong, fmtDuration, fmtRelative, todayISO } from '../../../design/core/format'
import { createWorkouts, fmtWorkoutMeta, TYPE_META, type Workout } from '../demoData'

// Filtro da lista: todos, só os feitos ou só os planejados.
type Filter = 'todos' | 'feitos' | 'planejados'

/** Protótipo lista + detalhe lado a lado (dados fictícios de treinos). */
export function LabSplit() {
  const today = useMemo(() => todayISO(), [])
  const all = useMemo(() => createWorkouts(today).slice(0, 40), [today])
  const [filter, setFilter] = useState<Filter>('todos')
  const [q, setQ] = useState('')
  const [id, setId] = useState<number | null>(null)
  // No celular são duas telas: `open` decide se mostra o detalhe (true) ou a lista (false). No desktop as duas aparecem juntas.
  const [open, setOpen] = useState(false)

  // Lista final: aplica o filtro de situação e depois a busca (título, local e tipo, sem diferenciar maiúsculas).
  const list = useMemo(() => all
    .filter((w) => (filter === 'todos' ? true : filter === 'feitos' ? w.status === 'done' : w.status === 'planned'))
    .filter((w) => `${w.title} ${w.place} ${w.type}`.toLowerCase().includes(q.trim().toLowerCase())), [all, filter, q])
  const sel = list.find((w) => w.id === id) ?? null

  // Escolher um item guarda o id e, no celular, abre o detalhe.
  const pick = (w: Workout) => { setId(w.id); setOpen(true) }
  // Setas ↑ ↓ andam pela lista sem tirar o foco dela (o detalhe acompanha).
  const onKey = (e: KeyboardEvent) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
    e.preventDefault()
    const i = list.findIndex((w) => w.id === id)
    const next = list[Math.min(list.length - 1, Math.max(0, (i < 0 ? -1 : i) + (e.key === 'ArrowDown' ? 1 : -1)))]
    if (next) setId(next.id)
  }

  return (
    <section aria-label="Lista e detalhe lado a lado">
      <header className="lab-intro">
        <h3>Lista + detalhe</h3>
        <p>No computador, abrir um item não troca de tela: ele aparece à direita e você segue navegando a lista (use as setas ↑ ↓). No celular vira duas telas, com o botão Voltar. As duas colunas rolam separadas.</p>
      </header>
      <div className="lab-split" data-open={open ? 'true' : 'false'}>
        <div className="lab-split-list" onKeyDown={onKey}>
          <div className="lab-split-tools">
            <label className="ds-search"><Icon name="search" size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar" aria-label="Buscar treinos" /></label>
            <SegmentedControl label="Filtro" value={filter} onChange={setFilter} options={[{ value: 'todos', label: 'Todos' }, { value: 'feitos', label: 'Feitos' }, { value: 'planejados', label: 'Planejados' }]} />
          </div>
          <p className="ds-mono lab-split-count">{list.length} {list.length === 1 ? 'treino' : 'treinos'}</p>
          <div className="ds-list" role="listbox" aria-label="Treinos">
            {list.map((w) => (
              <button key={w.id} type="button" role="option" aria-selected={w.id === id} aria-current={w.id === id ? 'true' : undefined} className="ds-lrow" style={{ '--ds-ch': TYPE_META[w.type].hue } as React.CSSProperties} onClick={() => pick(w)}>
                <span className="ds-lead"><Icon name={TYPE_META[w.type].icon} size={16} /></span>
                <span className="ds-t"><b>{w.title}</b><span>{w.place} · {fmtRelative(w.date, today)}</span></span>
                {w.status === 'planned' ? <StatusChip status="planned" /> : <Stars value={w.rating} />}
              </button>
            ))}
            {list.length === 0 && <EmptyState icon="search" title="Nada por aqui" hint="Tente outra busca ou outro filtro." />}
          </div>
        </div>

        <div className="lab-split-detail" aria-live="polite">
          {sel ? <Detail w={sel} today={today} onBack={() => setOpen(false)} /> : (
            <EmptyState icon="workout" title="Selecione um treino" hint="Os detalhes aparecem aqui, sem sair da lista." />
          )}
        </div>
      </div>
    </section>
  )
}

/** Painel de detalhe de um treino (com "Voltar" para a lista no celular). */
function Detail({ w, today, onBack }: { w: Workout; today: string; onBack: () => void }) {
  const meta = TYPE_META[w.type]
  return (
    <article className="lab-detail" key={w.id}>
      <button type="button" className="ds-back-l lab-back" onClick={onBack}><Icon name="left" size={16} /> Treinos</button>
      <header className="lab-detail-h">
        <span className="ds-lead" style={{ '--ds-ch': meta.hue } as React.CSSProperties}><Icon name={meta.icon} size={22} /></span>
        <div>
          <p className="ds-mono">{w.type} · {fmtDateLong(w.date)}</p>
          <h2>{w.title}</h2>
        </div>
      </header>
      <div className="lab-row">
        <StatusChip status={w.status === 'done' ? 'done' : 'planned'} />
        <Stars value={w.rating} lg />
        {w.pr && <Chip on>Recorde</Chip>}
      </div>
      <div className="lab-detail-grid ds-card">
        <div><span className="ds-mono">Duração</span><b>{fmtDuration(w.mins)}</b></div>
        <div><span className="ds-mono">Resumo</span><b>{fmtWorkoutMeta(w).split(' · ').slice(1).join(' · ') || 'Sem carga'}</b></div>
        <div><span className="ds-mono">Esforço (PSE)</span><b>{w.rpe} / 10</b><ProgressBar value={w.rpe} max={10} label="Esforço" /></div>
        <div><span className="ds-mono">Energia</span><b>{w.kcal} kcal</b></div>
      </div>
      <div className="lab-row">{w.tags.map((t) => <Chip key={t}>#{t}</Chip>)}<span className="ds-mono">{w.place} · {fmtRelative(w.date, today)}</span></div>
      <div className="lab-row">
        <Button variant="primary" icon="edit">Editar treino</Button>
        <Button icon="copy">Duplicar</Button>
        <Button variant="ghost" icon="delete">Excluir</Button>
      </div>
    </article>
  )
}
