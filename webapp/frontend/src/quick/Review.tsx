// "O que vai ser salvo": uma frase curta e etiquetas. Tocar em qualquer parte corrige só ela, ali mesmo.
// Usada ao registrar e ao corrigir um registro antigo.

import type { KeyboardEvent, ReactNode } from 'react'
import { Icon, Input, MoneyInput, cx, fmtMoney, fmtRelative, todayISO, addDaysISO, type IconName } from '../design'
import { isMoney, type Draft, type Hand } from './model'
import type { Kind, Preview } from './types'
import type { EditField } from './useCapture'

export const KINDS: { value: Kind; label: string; icon: IconName }[] = [
  { value: 'expense', label: 'Gasto', icon: 'expense' }, { value: 'income', label: 'Receita', icon: 'income' },
  { value: 'task', label: 'Tarefa', icon: 'task' }, { value: 'note', label: 'Nota', icon: 'notebook' },
]
export const kindOf = (k: Kind) => KINDS.find((x) => x.value === k)!

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

interface ReviewProps {
  draft: Draft
  patch: (p: Hand) => void
  options: Preview['options']
  editing: EditField | null
  setEditing: (f: EditField | null) => void
  /** Item já salvo: o tipo não muda mais. */
  lockKind?: boolean
  /** Devolve o foco ao texto depois de escolher ou apertar Enter. */
  onDone?: () => void
}

/** Etiqueta que abre a correção de uma informação. */
export function Pill({ icon, on, open, children, ...rest }: { icon?: IconName; on?: boolean; open?: boolean; children: ReactNode; onClick: () => void; 'aria-label'?: string; 'aria-pressed'?: boolean; disabled?: boolean }) {
  return (
    // Segurar o foco no texto mantém o teclado do celular aberto ao tocar numa etiqueta.
    <button type="button" className={cx('qk-pill', on && 'qk-on')} aria-expanded={open} onMouseDown={(e) => e.preventDefault()} {...rest}>
      {icon && <Icon name={icon} size={16} />}{children}
      {open !== undefined && <Icon name="down" size={14} className="qk-caret" />}
    </button>
  )
}

export function Review({ draft, patch, options, editing, setEditing, lockKind, onDone }: ReviewProps) {
  const money = isMoney(draft.kind)
  const kind = kindOf(draft.kind)
  const today = todayISO()
  const day = draft.data || (money ? today : '')
  const source = options.accounts.find((a) => `${a.type}:${a.id}` === draft.source)
  const toggle = (f: EditField) => () => setEditing(editing === f ? null : f)
  const choose = (p: Hand) => () => { patch(p); setEditing(null); onDone?.() }
  // Enter dentro da correção confirma a correção, não o registro inteiro.
  const enter = (e: KeyboardEvent) => { if (e.key === 'Enter') { e.preventDefault(); setEditing(null); onDone?.() } }

  /** Parte da frase que se toca para corrigir. */
  const word = (f: 'title' | 'valor', value: string, empty: string, label: string) => (
    <button type="button" className={cx('qk-word', !value && 'qk-miss')} aria-expanded={editing === f} aria-label={`${label}: ${value || 'falta preencher'}`} onClick={toggle(f)}>{value || empty}</button>
  )

  return (
    <div className="qk-review">
      <p className="qk-say">
        {money && <><span>{kind.label} de</span>{word('valor', draft.valor ? fmtMoney(draft.valor) : '', 'quanto?', 'Valor')}<span>{draft.kind === 'income' ? 'de' : 'em'}</span>{word('title', draft.title, 'quê?', 'Descrição')}</>}
        {draft.kind === 'task' && <><span>Tarefa:</span>{word('title', draft.title, 'o que fazer?', 'O que fazer')}</>}
        {draft.kind === 'note' && <><span>Nota:</span><b className="qk-note">{draft.body.split('\n', 1)[0] || 'escreva abaixo'}</b></>}
      </p>

      <div className="qk-pills">
        {!lockKind && <Pill icon={kind.icon} open={editing === 'kind'} aria-label={`Tipo: ${kind.label}`} onClick={toggle('kind')}>{kind.label}</Pill>}
        {draft.kind === 'expense' && options.categories.length > 0 && (
          <Pill icon="tag" open={editing === 'categoria'} aria-label={`Categoria: ${draft.categoria}`} onClick={toggle('categoria')}>{draft.categoria === 'Inbox' ? 'Categoria' : draft.categoria}</Pill>
        )}
        {money && options.accounts.length > 0 && (
          <Pill icon={source?.type === 'card' ? 'card' : 'institution'} open={editing === 'source'} aria-label={`Conta: ${source?.name ?? 'não escolhida'}`} onClick={toggle('source')}>{source?.name ?? 'Conta'}</Pill>
        )}
        {draft.kind !== 'note' && <Pill icon="calendar" open={editing === 'data'} aria-label={`Quando: ${day ? fmtRelative(day) : 'sem data'}`} onClick={toggle('data')}>{day ? cap(fmtRelative(day)) : 'Sem data'}</Pill>}
      </div>

      {editing && (
        <div className="qk-edit" key={editing}>
          {editing === 'kind' && KINDS.map((k) => <Pill key={k.value} icon={k.icon} on={k.value === draft.kind} aria-pressed={k.value === draft.kind} onClick={choose({ kind: k.value })}>{k.label}</Pill>)}
          {editing === 'categoria' && options.categories.map((c) => <Pill key={c} on={c === draft.categoria} aria-pressed={c === draft.categoria} onClick={choose({ categoria: c })}>{c === 'Inbox' ? 'Sem categoria' : c}</Pill>)}
          {editing === 'source' && options.accounts.map((a) => {
            const id = `${a.type}:${a.id}`
            // Conta e cartão do mesmo banco costumam ter o mesmo nome: o ícone e a palavra "cartão" separam os dois.
            return <Pill key={id} icon={a.type === 'card' ? 'card' : 'institution'} on={id === draft.source} aria-pressed={id === draft.source} onClick={choose({ source: id })}>{a.name}{a.type === 'card' && <small>cartão</small>}</Pill>
          })}
          {editing === 'data' && <>
            {(money ? [today, addDaysISO(today, -1)] : [today, addDaysISO(today, 1), '']).map((d) => <Pill key={d || 'none'} on={d === day} aria-pressed={d === day} onClick={choose({ data: d })}>{d ? cap(fmtRelative(d)) : 'Sem data'}</Pill>)}
            <Input type="date" className="qk-date" aria-label="Outra data" value={draft.data} onChange={(e) => patch({ data: e.target.value })} onKeyDown={enter} />
          </>}
          {editing === 'title' && <Input autoFocus aria-label={draft.kind === 'task' ? 'O que fazer' : 'Descrição'} autoComplete="off" enterKeyHint="done" value={draft.title} onChange={(e) => patch({ title: e.target.value })} onKeyDown={enter} />}
          {editing === 'valor' && <div className="qk-money" onKeyDown={enter} ref={(el) => { if (el && !el.contains(document.activeElement)) el.querySelector('input')?.focus() }}><MoneyInput aria-label="Valor" value={draft.valor} onChange={(valor) => patch({ valor })} /></div>}
        </div>
      )}
    </div>
  )
}

/** Ícone com a cor do agente dono do registro. */
export function Lead({ icon, agent, size = 18 }: { icon: IconName; agent?: string; size?: number }) {
  return <span className="qk-lead" data-agent={agent}><Icon name={icon} size={size} /></span>
}
