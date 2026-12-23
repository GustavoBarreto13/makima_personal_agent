import { useEffect, useId, useRef, useState } from 'react'
import { Icon, IconButton, Input } from '../../../design'
import type { Deck } from './api/cardsApi'
import { problem, suggest, type Suggestions } from './core/searchQuery'

const WAIT_MS = 400

/** Campo de busca com sugestões. Só entrega buscas completas; Enter não espera a pausa da digitação. */
export function BrowserSearch({ value, decks, tags, types, cards, refused, onSearch }: {
  value: string; decks: readonly Deck[]; tags: readonly string[]; types: readonly string[]; cards: readonly string[]; refused?: string; onSearch: (q: string) => void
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
    setHelp(suggest(q, at, { decks: decks.map(d => d.name), tags, types, cards }))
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
      placeholder="Buscar: texto, tag:, is:, prop:…" value={text} onKeyDown={keydown} onChange={e => { setText(e.target.value); look(e.target.value, e.target.selectionStart ?? e.target.value.length) }} />
    <Icon name="search" size={16} />
    {text && <IconButton icon="close" label="Limpar busca" onClick={() => { setText(''); setHelp(undefined); send(''); input.current?.focus() }} />}
    {options.length > 0 && <div className="ds-menu" role="listbox" id={id} aria-label="Sugestões">{options.map((o, i) =>
      <div key={o.insert} id={id + i} role="option" aria-selected={i === active} className={'ds-mi' + (i === active ? ' ds-on' : '')}
        onPointerDown={e => e.preventDefault()} onClick={() => accept(o.insert)}>{o.label}</div>)}</div>}
    <p className="kc-iohint" id={id + 'n'} role="status">{note && note + ' A lista mostra a busca anterior.'}</p>
  </div>
}
