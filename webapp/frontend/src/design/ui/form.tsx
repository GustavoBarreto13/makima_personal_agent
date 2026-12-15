// Formulários do padrão: Field, Input, Textarea, Select, NumberInput, Slider, MoneyInput, TagInput,
// DatePicker (+ MiniCalendar), TimePicker e PersonPicker.
// Regras: nunca <input type="date|time"> (o popup do sistema ignora os tokens); validação inline
// embaixo do campo, nunca em alert; toda mensagem de erro diz o que fazer.

import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type InputHTMLAttributes, type KeyboardEvent, type ReactNode, type Ref, type SelectHTMLAttributes, type TextareaHTMLAttributes } from 'react'
import { TimepickerUI } from 'timepicker-ui'
import 'timepicker-ui/main.css'
import { fmtDate, fmtNumber, isoDate, MONTHS_LONG, parseISODate, todayISO, WEEKDAYS_SHORT } from '../core/format'
import { useDismissable } from '../headless/overlay'
import { usePresence } from '../headless/motion'
import { Avatar, cx, useFieldId } from './primitives'
import { Icon } from './Icon'

// ── Field ────────────────────────────────────────────────────────────────────

export interface FieldControlProps {
  id: string
  'aria-describedby'?: string
  'aria-invalid'?: boolean
}

export interface FieldProps {
  label: string
  hint?: ReactNode
  /** Mensagem de erro. Aparece embaixo do campo, em vermelho. */
  error?: string | null
  className?: string
  children: (control: FieldControlProps) => ReactNode
}

export function Field({ label, hint, error, className, children }: FieldProps) {
  const id = useFieldId()
  const descId = `${id}-d`
  const control: FieldControlProps = { id, 'aria-describedby': error || hint ? descId : undefined, 'aria-invalid': error ? true : undefined }
  return (
    <div className={cx('ds-field', error && 'ds-err', className)}>
      <label htmlFor={id}>{label}</label>
      {children(control)}
      {error ? (
        <span id={descId} className="ds-errmsg" role="alert">{error}</span>
      ) : hint ? (
        <span id={descId} className="ds-hint">{hint}</span>
      ) : null}
    </div>
  )
}

export function Input({ className, ...rest }: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={cx('ds-input', className)} {...rest} />
}

export function Textarea({ className, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement> & { ref?: Ref<HTMLTextAreaElement> }) {
  return <textarea className={cx('ds-textarea', className)} {...rest} />
}

export function Select({ className, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select className={cx('ds-select', className)} {...rest} />
}

export function NumberInput({ className, ...rest }: Omit<InputHTMLAttributes<HTMLInputElement>, 'type'>) {
  return <input type="number" inputMode="decimal" className={cx('ds-input ds-num', className)} {...rest} />
}

// ── Slider (barra deslizante) ────────────────────────────────────────────────

export interface SliderProps {
  /** Nome do ajuste, mostrado em cima da barra e lido pelo leitor de tela. */
  label: string
  value: number
  min: number
  max: number
  /** De quanto em quanto o valor anda (setas do teclado e arraste). Padrão 1. */
  step?: number
  onChange: (value: number) => void
  /** Como mostrar o valor ao lado do rótulo (ex.: `19 px`). Sem isto, mostra o número. */
  format?: (value: number) => string
  /** Palavras nas pontas da barra (ex.: `['Estreita', 'Larga']`), para dizer o que cada lado faz. */
  ends?: [string, string]
  className?: string
}

/**
 * Barra deslizante do padrão: um `<input type="range">` nativo (teclado, toque e leitor de tela de graça) com a cara do
 * Design System. O trecho já percorrido fica na cor do agente via `--ds-range-pct`.
 */
export function Slider({ label, value, min, max, step = 1, onChange, format, ends, className }: SliderProps) {
  const id = useFieldId('sl')
  // Quanto da barra já foi percorrido (0–100%): pinta o trilho até o botão.
  const pct = max > min ? ((Math.min(max, Math.max(min, value)) - min) / (max - min)) * 100 : 0
  const shown = format ? format(value) : String(value)
  return (
    <div className={cx('ds-slider', className)}>
      <div className="ds-slider-head">
        <label htmlFor={id}>{label}</label>
        <output htmlFor={id} className="ds-slider-val">{shown}</output>
      </div>
      <input id={id} type="range" className="ds-range" min={min} max={max} step={step} value={value} aria-valuetext={shown}
        style={{ '--ds-range-pct': `${pct}%` } as CSSProperties} onChange={(e) => onChange(Number(e.target.value))} />
      {ends && <div className="ds-slider-ends" aria-hidden="true"><span>{ends[0]}</span><span>{ends[1]}</span></div>}
    </div>
  )
}

// ── MoneyInput (R$) ──────────────────────────────────────────────────────────

export interface MoneyInputProps {
  value: number | null
  onChange: (v: number | null) => void
  id?: string
  'aria-describedby'?: string
  'aria-invalid'?: boolean
  placeholder?: string
}

function parseMoney(text: string): number | null {
  const clean = text.replace(/[^\d,.-]/g, '').replace(/\./g, '').replace(',', '.')
  if (!clean || clean === '-' || clean === '.') return null
  const n = parseFloat(clean)
  return Number.isFinite(n) ? n : null
}

export function MoneyInput({ value, onChange, placeholder = '0,00', ...a11y }: MoneyInputProps) {
  const [text, setText] = useState(value === null ? '' : fmtNumber(value, 2))
  const focused = useRef(false)
  useEffect(() => {
    if (!focused.current) setText(value === null ? '' : fmtNumber(value, 2))
  }, [value])
  return (
    <div className="ds-money">
      <span aria-hidden="true">R$</span>
      <input
        {...a11y}
        inputMode="decimal"
        placeholder={placeholder}
        value={text}
        onFocus={() => { focused.current = true }}
        onChange={(e) => { setText(e.target.value); onChange(parseMoney(e.target.value)) }}
        onBlur={() => { focused.current = false; setText(value === null ? '' : fmtNumber(value, 2)) }}
      />
    </div>
  )
}

// ── TagInput ─────────────────────────────────────────────────────────────────

export interface TagInputProps {
  value: string[]
  onChange: (tags: string[]) => void
  id?: string
  placeholder?: string
}

export function TagInput({ value, onChange, id, placeholder = 'Enter para adicionar' }: TagInputProps) {
  const [draft, setDraft] = useState('')
  const add = () => {
    const t = draft.trim().replace(/^#/, '').toLowerCase()
    if (t && !value.includes(t)) onChange([...value, t])
    setDraft('')
  }
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); add() }
    else if (e.key === 'Backspace' && !draft && value.length) onChange(value.slice(0, -1))
  }
  return (
    <div className="ds-taginput">
      {value.map((t) => (
        <span key={t} className="ds-fchip">
          #{t}
          <button type="button" aria-label={`Remover ${t}`} onClick={() => onChange(value.filter((x) => x !== t))}><Icon name="close" size={10} /></button>
        </span>
      ))}
      <input id={id} value={draft} placeholder={placeholder} onChange={(e) => setDraft(e.target.value)} onKeyDown={onKey} onBlur={add} />
    </div>
  )
}

// ── MiniCalendar + DatePicker ────────────────────────────────────────────────

export function MiniCalendar({ value, onPick, today = todayISO() }: { value: string; onPick: (iso: string) => void; today?: string }) {
  const base = parseISODate(value || today)
  const [view, setView] = useState({ y: base.getFullYear(), m: base.getMonth() })
  const first = new Date(view.y, view.m, 1).getDay()
  const days = new Date(view.y, view.m + 1, 0).getDate()
  const move = (d: number) => setView(({ y, m }) => {
    const n = m + d
    return n < 0 ? { y: y - 1, m: 11 } : n > 11 ? { y: y + 1, m: 0 } : { y, m: n }
  })
  const cells: ReactNode[] = []
  for (let i = 0; i < first; i++) cells.push(<span key={`b${i}`} />)
  for (let d = 1; d <= days; d++) {
    const iso = isoDate(new Date(view.y, view.m, d))
    cells.push(
      <button key={iso} type="button" className={iso === value ? 'ds-sel' : iso === today ? 'ds-td' : undefined} onClick={() => onPick(iso)} aria-pressed={iso === value}>
        {d}
      </button>,
    )
  }
  return (
    <div role="dialog" aria-label="Escolher data">
      <div className="ds-dp-h">
        <button type="button" className="ds-iconbtn" aria-label="Mês anterior" onClick={() => move(-1)}><Icon name="left" size={16} /></button>
        <span>{MONTHS_LONG[view.m]} de {view.y}</span>
        <button type="button" className="ds-iconbtn" aria-label="Próximo mês" onClick={() => move(1)}><Icon name="right" size={16} /></button>
      </div>
      <div className="ds-dp-g">
        {WEEKDAYS_SHORT.map((d) => <span key={d}>{d[0].toUpperCase()}</span>)}
        {cells}
      </div>
    </div>
  )
}

export interface DatePickerProps {
  value: string
  onChange: (iso: string) => void
  id?: string
  'aria-describedby'?: string
  'aria-invalid'?: boolean
}

export function DatePicker({ value, onChange, ...a11y }: DatePickerProps) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useDismissable(ref, () => setOpen(false), open)
  const pres = usePresence(open, ref)
  // Sem espaço embaixo do campo (fim da tela, teclado aberto): o calendário abre para cima.
  const [up, setUp] = useState(false)
  const dpRef = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const r = dpRef.current?.getBoundingClientRect()
    if (open && r) setUp(r.bottom > window.innerHeight - 8 && r.top > window.innerHeight - r.bottom)
  }, [open])
  return (
    <div className="ds-anchor" ref={ref}>
      <button type="button" className="ds-input ds-datebtn" {...a11y} aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <span>{value ? fmtDate(value) : 'Escolher data'}</span>
        <Icon name="calendar" size={16} />
      </button>
      {pres.show && (
        <div ref={dpRef} className={cx('ds-dp', up && 'ds-pop-up', pres.closing && 'ds-closing')}>
          <MiniCalendar value={value} onPick={(iso) => { onChange(iso); setOpen(false) }} />
        </div>
      )}
    </div>
  )
}

// ── TimePicker (relógio 24 h — biblioteca timepicker-ui) ─────────────────────

/**
 * Seletor de hora em 24 h: um botão-campo (igual ao DatePicker) que abre o relógio da `timepicker-ui`.
 * A biblioteca precisa de um <input> para ler/escrever; ele fica escondido e o botão abre o relógio.
 * As cores vêm dos tokens `--ds-*` (ver `.ds-tp` em extras.css), então claro/escuro e o acento já valem.
 */
export function TimePicker({ value, onChange, id }: { value: string; onChange: (hhmm: string) => void; id?: string }) {
  const inputRef = useRef<HTMLInputElement>(null)
  const pickerRef = useRef<TimepickerUI | null>(null)
  // O callback da biblioteca é fixado na criação; a ref garante que ele chame sempre o onChange mais recente.
  const onChangeRef = useRef(onChange)
  onChangeRef.current = onChange

  useEffect(() => {
    const input = inputRef.current
    if (!input) return
    const picker = new TimepickerUI(input, {
      clock: { type: '24h', incrementMinutes: 5 },
      ui: { mode: 'clock', animation: true, cssClass: 'ds-tp' },
      labels: { ok: 'OK', cancel: 'Cancelar', time: 'Escolha o horário', mobileTime: 'Escolha o horário' },
      callbacks: {
        onConfirm: (d) => onChangeRef.current(`${String(d.hour).padStart(2, '0')}:${String(d.minutes).padStart(2, '0')}`),
      },
    })
    picker.create()
    pickerRef.current = picker
    return () => { picker.destroy(); pickerRef.current = null }
  }, [])

  // Mantém o relógio na hora que o formulário mostra.
  useEffect(() => {
    if (value) pickerRef.current?.setValue(value)
  }, [value])

  return (
    <div className="ds-anchor">
      <button type="button" id={id} className="ds-input ds-datebtn" aria-haspopup="dialog" onClick={() => pickerRef.current?.open()}>
        <span className="ds-num">{value || '--:--'}</span>
        <Icon name="clock" size={16} />
      </button>
      <input ref={inputRef} className="ds-tp-input" defaultValue={value} readOnly tabIndex={-1} aria-hidden="true" />
    </div>
  )
}

// ── PersonPicker (smart-match da Komi: 0 → cadastrar; 1 → confirmar; 2+ → escolher) ─────

export interface PersonOption {
  id: string
  name: string
  hint?: string
  avatar?: string | null
}

export interface PersonPickerProps {
  value: PersonOption[]
  onChange: (people: PersonOption[]) => void
  /** Busca na Komi (síncrona ou assíncrona). */
  search: (query: string) => PersonOption[] | Promise<PersonOption[]>
  /** Cadastra uma pessoa nova (a Komi é dona da identidade). */
  onCreate?: (name: string) => Promise<PersonOption> | PersonOption
  id?: string
}

export function PersonPicker({ value, onChange, search, onCreate, id }: PersonPickerProps) {
  const [q, setQ] = useState('')
  const [results, setResults] = useState<PersonOption[] | null>(null)
  const ref = useRef<HTMLDivElement>(null)
  useDismissable(ref, () => setResults(null), results !== null)

  useEffect(() => {
    let live = true
    if (!q.trim()) { setResults(null); return }
    Promise.resolve(search(q.trim())).then((r) => { if (live) setResults(r.filter((p) => !value.some((v) => v.id === p.id))) })
    return () => { live = false }
  }, [q, search, value])

  const pick = (p: PersonOption) => { onChange([...value, p]); setQ(''); setResults(null) }
  const create = async () => { if (onCreate) pick(await onCreate(q.trim())) }
  const message = useMemo(() => {
    if (results === null) return ''
    if (results.length === 0) return 'Nenhuma pessoa encontrada.'
    if (results.length === 1) return `Encontrei ${results[0].name}.`
    return `${results.length} pessoas parecidas. Escolha uma.`
  }, [results])

  return (
    <div className="ds-combo" ref={ref}>
      <div className="ds-taginput">
        {value.map((p) => (
          <span key={p.id} className="ds-fchip">
            {p.name}
            <button type="button" aria-label={`Remover ${p.name}`} onClick={() => onChange(value.filter((x) => x.id !== p.id))}><Icon name="close" size={10} /></button>
          </span>
        ))}
        <input id={id} value={q} placeholder="Buscar pessoa…" onChange={(e) => setQ(e.target.value)} autoComplete="off" aria-label="Buscar pessoa" />
      </div>
      {results !== null && (
        <div className="ds-combo-list" role="listbox" aria-label="Pessoas">
          <p className="ds-hint" aria-live="polite" style={{ padding: '4px 8px' }}>{message}</p>
          {results.map((p) => (
            <button key={p.id} type="button" role="option" aria-selected={false} className="ds-combo-item" onClick={() => pick(p)}>
              <Avatar name={p.name} src={p.avatar} size={28} />
              <span><b>{p.name}</b>{p.hint && <small>{p.hint}</small>}</span>
            </button>
          ))}
          {results.length === 0 && onCreate && (
            <button type="button" className="ds-combo-item" onClick={create}>
              <Icon name="add" size={16} />
              <span><b>Cadastrar “{q.trim()}”</b></span>
            </button>
          )}
        </div>
      )}
    </div>
  )
}

// ── ListPicker (escolha de uma lista/pasta: busca, grupos, ícone e cor) ──────

export interface ListPickerOption {
  id: string
  label: string
  /** Seção do grupo (ex.: nome do grupo de listas). Sem grupo = no topo. */
  group?: string
  /** Emoji ou texto curto antes do nome. */
  glyph?: string
  /** Ponto de cor (token ou cor CSS vinda de dados). */
  color?: string | null
  /** Texto à direita (ex.: contagem). */
  hint?: string
}

export interface ListPickerProps {
  value: string | null
  options: ListPickerOption[]
  onChange: (id: string) => void
  id?: string
  placeholder?: string
  label?: string
}

export function ListPicker({ value, options, onChange, id, placeholder = 'Escolher…', label = 'Lista' }: ListPickerProps) {
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const [idx, setIdx] = useState(0)
  const ref = useRef<HTMLDivElement>(null)
  const close = () => { setOpen(false); setQ('') }
  useDismissable(ref, close, open)

  const current = options.find((o) => o.id === value)
  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase()
    return needle ? options.filter((o) => o.label.toLowerCase().includes(needle) || o.group?.toLowerCase().includes(needle)) : options
  }, [options, q])
  useEffect(() => { setIdx(0) }, [q, open])

  const pick = (o: ListPickerOption) => { onChange(o.id); close() }
  const onKey = (e: KeyboardEvent) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setIdx((i) => Math.min(i + 1, shown.length - 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setIdx((i) => Math.max(i - 1, 0)) }
    else if (e.key === 'Enter') { e.preventDefault(); if (shown[idx]) pick(shown[idx]) }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close() }
  }

  let lastGroup: string | undefined | null = null
  return (
    <div className="ds-combo ds-lp" ref={ref}>
      <button type="button" id={id} className="ds-select ds-lp-btn" aria-haspopup="listbox" aria-expanded={open} aria-label={label} onClick={() => setOpen((o) => !o)}>
        {current ? (
          <>
            {current.color && <i className="ds-lp-dot" style={{ background: current.color }} />}
            {current.glyph && <span className="ds-lp-glyph" aria-hidden="true">{current.glyph}</span>}
            <span className="ds-lp-name">{current.label}</span>
          </>
        ) : <span className="ds-lp-name ds-lp-ph">{placeholder}</span>}
        <Icon name="down" size={14} />
      </button>
      {open && (
        <div className="ds-combo-list ds-lp-list">
          <input className="ds-input ds-lp-q" autoFocus value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey} placeholder="Buscar…" aria-label={`Buscar ${label.toLowerCase()}`} autoComplete="off" />
          <div role="listbox" aria-label={label}>
            {shown.map((o, i) => {
              const head = o.group !== lastGroup && o.group ? <span key={`g-${o.group}`} className="ds-lp-group ds-mono">{o.group}</span> : null
              lastGroup = o.group
              return (
                <div key={o.id} style={{ display: 'contents' }}>
                  {head}
                  <button type="button" role="option" aria-selected={o.id === value} className={cx('ds-combo-item ds-lp-item', i === idx && 'ds-on')} onMouseEnter={() => setIdx(i)} onClick={() => pick(o)}>
                    {o.color && <i className="ds-lp-dot" style={{ background: o.color }} />}
                    {o.glyph && <span className="ds-lp-glyph" aria-hidden="true">{o.glyph}</span>}
                    <span className="ds-lp-name">{o.label}</span>
                    {o.hint && <small className="ds-lp-hint">{o.hint}</small>}
                    {o.id === value && <Icon name="check" size={14} />}
                  </button>
                </div>
              )
            })}
            {shown.length === 0 && <p className="ds-hint" style={{ padding: '6px 8px' }}>Nada encontrado.</p>}
          </div>
        </div>
      )}
    </div>
  )
}
