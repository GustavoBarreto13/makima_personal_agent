import { useEffect, useId, useRef, useState } from 'react'
import { Button, Chip, Field, Icon, IconButton, Input, Select, Sheet } from '../../../design'
import type { Deck } from './api/cardsApi'
import { problem, setTerm, STATES, suggest, valueOf, type Suggestions } from './core/searchQuery'

const WAIT_MS = 400
const TAGS_SHOWN = 8

/** Campo de busca com sugestões. Só entrega buscas completas; Enter não espera a pausa da digitação. */
export function BrowserSearch({ value, decks, tags, refused, onSearch }: {
  value: string; decks: readonly Deck[]; tags: readonly string[]; refused?: string; onSearch: (q: string) => void
}) {
  const [text, setText] = useState(value)
  const [hint, setHint] = useState<string>()
  const [help, setHelp] = useState<Suggestions>()
  const [active, setActive] = useState(-1)
  const input = useRef<HTMLInputElement>(null)
  const caret = useRef<number>(undefined)
  const sent = useRef(value)
  const id = useId()
  // A busca também muda pelos filtros e pelo Voltar do navegador.
  useEffect(() => { if (value !== sent.current) { sent.current = value; setText(value); setHint(undefined) } }, [value])
  useEffect(() => {
    if (caret.current === undefined) return
    input.current?.setSelectionRange(caret.current, caret.current)
    caret.current = undefined
  }, [text])
  const options = help?.options ?? []

  function send(q: string) {
    const wrong = problem(q)
    setHint(wrong)
    if (wrong || q.trim() === sent.current) return
    sent.current = q.trim()
    onSearch(sent.current)
  }
  const latest = useRef(send)
  useEffect(() => { latest.current = send })
  useEffect(() => {
    const timer = setTimeout(() => latest.current(text), WAIT_MS)
    return () => clearTimeout(timer)
  }, [text])
  function look(q: string, at: number) {
    setHelp(suggest(q, at, { decks: decks.map(d => d.name), tags }))
    setActive(-1)
  }
  function accept(insert: string) {
    if (!help) return
    const next = text.slice(0, help.from) + insert + text.slice(help.to).trimStart()
    caret.current = help.from + insert.length
    setText(next)
    if (/[:=]$/.test(insert)) look(next, caret.current)
    else setHelp(undefined)
    input.current?.focus()
  }
  function keydown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.nativeEvent.isComposing) return
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      if (!options.length) return look(text, e.currentTarget.selectionStart ?? text.length)
      setActive(n => (n + (e.key === 'ArrowDown' ? 1 : n < 0 ? 0 : -1) + options.length) % options.length)
    } else if (e.key === 'Enter') {
      e.preventDefault()
      if (options[active]) return accept(options[active].insert)
      setHelp(undefined)
      send(text)
    } else if (e.key === 'Escape' && options.length) { e.preventDefault(); e.stopPropagation(); setHelp(undefined) }
  }
  const note = hint ?? refused
  return <div className="kc-find" onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) setHelp(undefined) }}>
    <Input ref={input} role="combobox" aria-label="Buscar cards" aria-expanded={!!options.length} aria-controls={id} aria-autocomplete="list" aria-describedby={id + 'n'}
      aria-activedescendant={options[active] && id + active} autoComplete="off" autoCapitalize="off" spellCheck={false} enterKeyHint="search" maxLength={1000}
      placeholder="Texto, deck:, tag:, is:…" value={text} onKeyDown={keydown} onChange={e => { setText(e.target.value); look(e.target.value, e.target.selectionStart ?? e.target.value.length) }} />
    <Icon name="search" size={16} />
    {text && <IconButton icon="close" label="Limpar busca" onClick={() => { setText(''); setHelp(undefined); send(''); input.current?.focus() }} />}
    {options.length > 0 && <div className="ds-menu" role="listbox" id={id} aria-label="Sugestões">{options.map((o, i) =>
      <div key={o.insert} id={id + i} role="option" aria-selected={i === active} className={'ds-mi' + (i === active ? ' ds-on' : '')}
        onPointerDown={e => e.preventDefault()} onClick={() => accept(o.insert)}>{o.label}</div>)}</div>}
    <p className="kc-iohint" id={id + 'n'} role="status">{note && note + ' A lista mostra a busca anterior.'}</p>
  </div>
}

/** Filtros prontos: cada um escreve o próprio termo na busca. */
export function BrowserFilters({ q, decks, tags, onSearch, onClose }: {
  q: string; decks: readonly Deck[]; tags: readonly string[]; onSearch: (q: string) => void; onClose: () => void
}) {
  const [state, deck, flag, tag] = ['is', 'deck', 'flag', 'tag'].map(key => valueOf(q, key))
  const flip = (key: string, value: string, now?: string) => onSearch(setTerm(q, key, value === now ? undefined : value))
  const shown = tag && !tags.includes(tag) ? [tag, ...tags] : tags
  return <Sheet title="Filtros" onClose={onClose} footer={<>
    <Button variant="ghost" disabled={!q} onClick={() => onSearch('')}>Limpar tudo</Button><Button variant="primary" onClick={onClose}>Ver cards</Button></>}>
    <div className="kc-form">
      <section><h3>Estado</h3><div className="kc-links">{STATES.map(([value, label]) =>
        <Chip key={value} on={state === value} onClick={() => flip('is', value, state)}>{label}</Chip>)}</div></section>
      <Field label="Baralho">{control => <Select {...control} value={deck ?? ''} onChange={e => onSearch(setTerm(q, 'deck', e.target.value || undefined))}>
        <option value="">Todos</option>
        {deck !== undefined && !decks.some(d => d.name === deck) && <option value={deck}>{deck}</option>}
        {decks.map(d => <option key={d.id} value={d.name}>{d.name.split('::').join(' / ')}</option>)}
      </Select>}</Field>
      <section><h3>Bandeira</h3><div className="kc-links">{['1', '2', '3', '4', '5', '6', '7'].map(n =>
        <Chip key={n} icon="flag" on={flag === n} aria-label={'Bandeira ' + n} onClick={() => flip('flag', n, flag)}>{n}</Chip>)}</div></section>
      {shown.length > 0 && <section><h3>Etiquetas desta lista</h3><div className="kc-links">{shown.slice(0, TAGS_SHOWN).map(name =>
        <Chip key={name} icon="tag" on={tag === name} onClick={() => flip('tag', name, tag)}>{name}</Chip>)}</div></section>}
      <details className="kc-more"><summary>Escrever a busca</summary>
        <p className="kc-hint"><code>-is:suspended</code>tira os suspensos</p>
        <p className="kc-hint"><code>gato or cachorro</code>um ou outro</p>
        <p className="kc-hint"><code>prop:lapses&gt;=3</code>esquecidos 3 vezes ou mais</p>
        <p className="kc-hint"><code>added:7</code>criados nos últimos 7 dias</p>
      </details>
    </div>
  </Sheet>
}
