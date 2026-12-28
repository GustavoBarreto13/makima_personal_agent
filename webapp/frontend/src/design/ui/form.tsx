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

// O que o Field entrega ao controle filho: o id (liga o <label> ao campo) e os atributos de acessibilidade
// (aria-describedby aponta para a dica/erro; aria-invalid avisa o leitor de tela que há erro).
export interface FieldControlProps {
  id: string
  'aria-describedby'?: string
  'aria-invalid'?: boolean
}

// Propriedades do Field: rótulo, dica opcional, erro opcional e o filho como função que recebe FieldControlProps.
export interface FieldProps {
  label: string
  hint?: ReactNode
  /** Mensagem de erro. Aparece embaixo do campo, em vermelho. */
  error?: string | null
  className?: string
  children: (control: FieldControlProps) => ReactNode
}

/** Campo de formulário: rótulo + controle + dica ou erro, já ligados por id para leitores de tela. */
export function Field({ label, hint, error, className, children }: FieldProps) {
  const id = useFieldId()
  // id da linha de dica/erro; o erro tem prioridade sobre a dica (só um dos dois aparece).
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

/**
 * "Mais detalhes": recolhe os campos que quase nunca mudam, para o formulário começar curto.
 * Com `filled` (algum deles já tem valor ou erro), abre sozinho: nada preenchido fica escondido.
 */
export function MoreFields({ filled = false, label = 'Mais detalhes', children }: { filled?: boolean; label?: string; children: ReactNode }) {
  const [open, setOpen] = useState(filled)
  // Um rascunho retomado ou um erro pode preencher estes campos depois de abrir.
  useEffect(() => { if (filled) setOpen(true) }, [filled])
  return (
    <>
      <button type="button" className="ds-morefields" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name={open ? 'up' : 'down'} size={16} />{label}
      </button>
      {open && children}
    </>
  )
}

/** Campo de texto de uma linha com o estilo do Design System (aceita todas as props de <input>). */
export function Input({ className, ...rest }: InputHTMLAttributes<HTMLInputElement> & { ref?: Ref<HTMLInputElement> }) {
  return <input className={cx('ds-input', className)} {...rest} />
}

/** Caixa de texto de várias linhas com o estilo do Design System. */
export function Textarea({ className, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement> & { ref?: Ref<HTMLTextAreaElement> }) {
  return <textarea className={cx('ds-textarea', className)} {...rest} />
}

/** Lista suspensa (<select>) com o estilo do Design System. */
export function Select({ className, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select className={cx('ds-select', className)} {...rest} />
}

/** Campo numérico; `inputMode="decimal"` abre o teclado numérico no celular. */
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
  /** Solto do dedo, o botão desliza até o passo mais próximo, em vez de pular de passo em passo. */
  magnetic?: boolean
  className?: string
}

/**
 * Barra deslizante do padrão: um `<input type="range">` nativo (teclado, toque e leitor de tela de graça) com a cara do
 * Design System. O trecho já percorrido fica na cor do agente via `--ds-range-pct`.
 */
export function Slider({ label, value, min, max, step = 1, onChange, format, ends, magnetic, className }: SliderProps) {
  const id = useFieldId('sl')
  // Posição livre do botão enquanto ele está na mão (ou voltando ao passo); vazia quando está parado no valor.
  const [free, setFree] = useState<number>()
  const [held, setHeld] = useState(false)
  const frame = useRef(0)
  useEffect(() => () => cancelAnimationFrame(frame.current), [])
  const grab = () => { cancelAnimationFrame(frame.current); setHeld(true) }
  // Ao soltar, vai até o passo com desaceleração. A duração vem do token, que é zero com "Reduzir animações".
  const release = (input: HTMLInputElement) => {
    if (!held) return
    setHeld(false)
    if (free === undefined) return
    const css = getComputedStyle(input).getPropertyValue('--ds-dur-medium').trim()
    const still = input.closest('[data-ds-motion="off"]') || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    const duration = still ? 0 : (parseFloat(css) || 0) * (/\ds$/.test(css) ? 1000 : 1)
    const start = performance.now()
    const tick = (now: number) => {
      const left = duration ? Math.max(0, 1 - (now - start) / duration) ** 3 : 0
      setFree(left ? value + (free - value) * left : undefined)
      if (left) frame.current = requestAnimationFrame(tick)
    }
    tick(start + (duration ? 0 : 1))
  }
  const move = (next: number) => {
    if (!held) return onChange(next)
    setFree(next)
    const near = Number((min + Math.round((next - min) / step) * step).toFixed(6))
    if (near !== value) onChange(near)
  }
  // Quanto da barra já foi percorrido (0–100%): pinta o trilho até o botão.
  const pct = max > min ? ((Math.min(max, Math.max(min, free ?? value)) - min) / (max - min)) * 100 : 0
  const shown = format ? format(value) : String(value)
  return (
    <div className={cx('ds-slider', className)}>
      <div className="ds-slider-head">
        <label htmlFor={id}>{label}</label>
        <output htmlFor={id} className="ds-slider-val">{shown}</output>
      </div>
      <input id={id} type="range" className="ds-range" min={min} max={max} step={free !== undefined || held ? step / 100 : step} value={free ?? value} aria-valuetext={shown}
        {...(magnetic && { onPointerDown: grab, onPointerUp: (e) => release(e.currentTarget), onPointerCancel: (e) => release(e.currentTarget), onBlur: (e) => release(e.currentTarget) } satisfies InputHTMLAttributes<HTMLInputElement>)}
        style={{ '--ds-range-pct': `${pct}%` } as CSSProperties} onChange={(e) => move(Number(e.target.value))} />
      {ends && <div className="ds-slider-ends" aria-hidden="true"><span>{ends[0]}</span><span>{ends[1]}</span></div>}
    </div>
  )
}

// ── MoneyInput (R$) ──────────────────────────────────────────────────────────

// Propriedades do campo de dinheiro: o valor é número (ou null quando vazio), nunca texto.
export interface MoneyInputProps {
  value: number | null
  onChange: (v: number | null) => void
  id?: string
  /** Nome do campo quando ele aparece sem um rótulo visível. */
  'aria-label'?: string
  'aria-describedby'?: string
  'aria-invalid'?: boolean
  placeholder?: string
}

// Converte o texto digitado ("1.234,56") em número (1234.56): tira tudo que não é dígito/vírgula/ponto, remove o ponto
// de milhar e troca a vírgula decimal por ponto. Devolve null se não houver número válido.
function parseMoney(text: string): number | null {
  const clean = text.replace(/[^\d,.-]/g, '').replace(/\./g, '').replace(',', '.')
  if (!clean || clean === '-' || clean === '.') return null
  const n = parseFloat(clean)
  return Number.isFinite(n) ? n : null
}

/** Campo de dinheiro em reais: mostra "1.234,56" formatado ao sair do campo e entrega número ao pai. */
export function MoneyInput({ value, onChange, placeholder = '0,00', ...a11y }: MoneyInputProps) {
  // Texto exibido: enquanto o usuário digita guardamos o texto cru; fora do foco ele é reformatado a partir do valor.
  const [text, setText] = useState(value === null ? '' : fmtNumber(value, 2))
  const focused = useRef(false)  // true enquanto o campo está com foco (evita reformatar no meio da digitação)
  // Se o valor mudar por fora (ex.: limpar o formulário), atualiza o texto, mas só quando o campo não está sendo digitado.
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

// Propriedades do campo de tags: lista de tags (sem o #) e callback com a lista nova.
export interface TagInputProps {
  value: string[]
  onChange: (tags: string[]) => void
  id?: string
  placeholder?: string
  /** Mantém maiúsculas e minúsculas como digitadas (ex.: etiquetas do Anki, `JLPT::N5`). */
  keepCase?: boolean
}

/** Campo de etiquetas: Enter ou vírgula adiciona, Backspace no campo vazio remove a última, e o X remove uma específica. */
export function TagInput({ value, onChange, id, placeholder = 'Enter para adicionar', keepCase }: TagInputProps) {
  const [draft, setDraft] = useState('')  // texto da tag que está sendo digitada
  // Adiciona o rascunho: tira o # inicial, passa para minúsculas (salvo keepCase) e ignora vazio ou repetido.
  const add = () => {
    const text = draft.trim().replace(/^#/, '')
    const t = keepCase ? text : text.toLowerCase()
    if (t && !value.includes(t)) onChange([...value, t])
    setDraft('')
  }
  // Teclas do campo: Enter/vírgula confirmam a tag; Backspace com o campo vazio apaga a última tag.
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

/** Calendário de um mês: setas trocam o mês; destaca o dia escolhido (`value`) e hoje. Datas em AAAA-MM-DD, pelas partes locais. */
export function MiniCalendar({ value, onPick, today = todayISO() }: { value: string; onPick: (iso: string) => void; today?: string }) {
  // Mês inicialmente exibido: o da data escolhida ou, sem escolha, o de hoje.
  const base = parseISODate(value || today)
  const [view, setView] = useState({ y: base.getFullYear(), m: base.getMonth() })
  const first = new Date(view.y, view.m, 1).getDay()  // dia da semana do dia 1 (0 = domingo): quantas células vazias antes do 1
  const days = new Date(view.y, view.m + 1, 0).getDate()  // dia 0 do mês seguinte = último dia deste mês
  // Anda `d` meses (±1); virar de dezembro para janeiro (e o contrário) ajusta o ano.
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

// Propriedades do seletor de data: valor AAAA-MM-DD (vazio = nada escolhido) e os atributos de acessibilidade do Field.
export interface DatePickerProps {
  value: string
  onChange: (iso: string) => void
  id?: string
  'aria-describedby'?: string
  'aria-invalid'?: boolean
}

/** Seletor de data: botão que abre um calendário (nunca o <input type=date> nativo, que ignora os tokens do DS). */
export function DatePicker({ value, onChange, ...a11y }: DatePickerProps) {
  const [open, setOpen] = useState(false)  // calendário aberto?
  const ref = useRef<HTMLDivElement>(null)
  // Fecha ao clicar fora ou apertar Esc; `usePresence` mantém o calendário na tela durante a animação de saída.
  useDismissable(ref, () => setOpen(false), open)
  const pres = usePresence(open, ref)
  // Sem espaço embaixo do campo (fim da tela, teclado aberto): o calendário abre para cima.
  const [up, setUp] = useState(false)
  const dpRef = useRef<HTMLDivElement>(null)
  // Mede o calendário assim que ele abre; se passaria do fim da tela e houver mais espaço em cima, abre para cima.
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
export function TimePicker({ value, onChange, id, label }: { label?: string; value: string; onChange: (hhmm: string) => void; id?: string }) {
  const inputRef = useRef<HTMLInputElement>(null)
  const pickerRef = useRef<TimepickerUI | null>(null)
  // O callback da biblioteca é fixado na criação; a ref garante que ele chame sempre o onChange mais recente.
  const onChangeRef = useRef(onChange)
  onChangeRef.current = onChange

  useEffect(() => {
    const input = inputRef.current
    if (!input) return
    let clock: Element | null = null
    const picker = new TimepickerUI(input, {
      clock: { type: '24h', incrementMinutes: 5 },
      ui: { mode: 'clock', animation: true, cssClass: 'ds-tp' },
      labels: { ok: 'OK', cancel: 'Cancelar', time: 'Escolha o horário', mobileTime: 'Escolha o horário' },
      callbacks: {
        onOpen: () => {
          const agent = input.closest('[data-agent]')?.getAttribute('data-agent')
          clock = document.querySelector('.tp-ui-modal')
          if (agent) clock?.setAttribute('data-agent', agent)
        },
        onConfirm: (d) => onChangeRef.current(`${String(d.hour).padStart(2, '0')}:${String(d.minutes).padStart(2, '0')}`),
      },
    })
    picker.create()
    pickerRef.current = picker
    function dismiss(event: globalThis.KeyboardEvent) {
      if (event.key !== 'Escape' || !clock?.isConnected) return
      event.stopPropagation()
      const cancel = clock.querySelector<HTMLElement>('.tp-ui-cancel-btn')
      if (cancel) cancel.click()
      else picker.close(false)
    }
    window.addEventListener('keydown', dismiss, true)
    return () => {
      window.removeEventListener('keydown', dismiss, true)
      picker.destroy()
      pickerRef.current = null
    }
  }, [])

  // Mantém o relógio na hora que o formulário mostra.
  useEffect(() => {
    if (value) pickerRef.current?.setValue(value)
  }, [value])

  return (
    <div className="ds-anchor">
      <button type="button" id={id} aria-label={label} className="ds-input ds-datebtn" aria-haspopup="dialog" onClick={() => pickerRef.current?.open()}>
        <span className="ds-num">{value || '--:--'}</span>
        <Icon name="clock" size={16} />
      </button>
      <input ref={inputRef} className="ds-tp-input" defaultValue={value} readOnly tabIndex={-1} aria-hidden="true" />
    </div>
  )
}

// ── PersonPicker (smart-match da Komi: 0 → cadastrar; 1 → confirmar; 2+ → escolher) ─────

// Uma pessoa (da Komi) como o seletor a enxerga: id, nome, dica opcional (ex.: relacionamento) e foto.
export interface PersonOption {
  id: string
  name: string
  hint?: string
  avatar?: string | null
}

// Propriedades do seletor de pessoas: escolhidas, callback de mudança, função de busca e (opcional) cadastro de pessoa nova.
export interface PersonPickerProps {
  value: PersonOption[]
  onChange: (people: PersonOption[]) => void
  /** Busca na Komi (síncrona ou assíncrona). */
  search: (query: string) => PersonOption[] | Promise<PersonOption[]>
  /** Cadastra uma pessoa nova (a Komi é dona da identidade). */
  onCreate?: (name: string) => Promise<PersonOption> | PersonOption
  id?: string
}

/** Seletor de pessoas com busca: digita, escolhe nos resultados e as escolhidas viram chips; sem resultado, oferece cadastrar. */
export function PersonPicker({ value, onChange, search, onCreate, id }: PersonPickerProps) {
  const [q, setQ] = useState('')  // texto digitado na busca
  // Resultados da busca; null = lista fechada (nada buscado ou clicou fora).
  const [results, setResults] = useState<PersonOption[] | null>(null)
  const ref = useRef<HTMLDivElement>(null)
  useDismissable(ref, () => setResults(null), results !== null)

  // Busca a cada mudança do texto; `live` descarta respostas antigas que cheguem fora de ordem e as pessoas já escolhidas saem da lista.
  useEffect(() => {
    let live = true
    if (!q.trim()) { setResults(null); return }
    Promise.resolve(search(q.trim())).then((r) => { if (live) setResults(r.filter((p) => !value.some((v) => v.id === p.id))) })
    return () => { live = false }
  }, [q, search, value])

  // Escolhe uma pessoa: acrescenta aos chips e limpa a busca.
  const pick = (p: PersonOption) => { onChange([...value, p]); setQ(''); setResults(null) }
  // Cadastra a pessoa digitada (a Komi é a dona da identidade) e já a escolhe.
  const create = async () => { if (onCreate) pick(await onCreate(q.trim())) }
  // Frase lida pelo leitor de tela (aria-live) dizendo quantas pessoas apareceram.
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

// Uma opção do seletor de listas: id, nome, grupo (seção), glifo/emoji, cor e dica à direita.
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

// Propriedades do seletor de listas: escolhida (id), opções, callback e textos do botão.
export interface ListPickerProps {
  value: string | null
  options: ListPickerOption[]
  onChange: (id: string) => void
  id?: string
  placeholder?: string
  label?: string
}

/** Seletor de uma lista/pasta: botão que abre uma caixa com busca, grupos, cor e navegação por setas/Enter/Esc. */
export function ListPicker({ value, options, onChange, id, placeholder = 'Escolher…', label = 'Lista' }: ListPickerProps) {
  const [open, setOpen] = useState(false)  // caixa aberta?
  const [q, setQ] = useState('')            // texto do filtro dentro da caixa
  const [idx, setIdx] = useState(0)         // índice da opção realçada pelo teclado
  const ref = useRef<HTMLDivElement>(null)
  // Fecha e limpa o filtro (para a próxima abertura começar do zero).
  const close = () => { setOpen(false); setQ('') }
  useDismissable(ref, close, open)

  const current = options.find((o) => o.id === value)
  // Opções filtradas pelo texto (no nome ou no grupo, sem diferenciar maiúsculas).
  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase()
    return needle ? options.filter((o) => o.label.toLowerCase().includes(needle) || o.group?.toLowerCase().includes(needle)) : options
  }, [options, q])
  // Ao mudar o filtro ou reabrir, volta o realce para a primeira opção.
  useEffect(() => { setIdx(0) }, [q, open])

  // Escolhe a opção, avisa o pai e fecha.
  const pick = (o: ListPickerOption) => { onChange(o.id); close() }
  // Teclado: ↓/↑ movem o realce (sem passar das pontas), Enter escolhe, Esc fecha sem fechar o modal em volta.
  const onKey = (e: KeyboardEvent) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setIdx((i) => Math.min(i + 1, shown.length - 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setIdx((i) => Math.max(i - 1, 0)) }
    else if (e.key === 'Enter') { e.preventDefault(); if (shown[idx]) pick(shown[idx]) }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close() }
  }

  // Guarda o grupo da opção anterior: o cabeçalho do grupo só é desenhado quando ele muda.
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
