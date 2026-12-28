// Peças da linha do dia usadas pelo Hoje e pelos blocos de cada modo.

import { useState, type ReactNode } from 'react'
import { Button, Icon } from '../../../design'

/** Quantas linhas um bloco compacto mostra antes do "Ver mais". */
export const SHORT = 3

/** Um ponto da linha do dia. Com `onToggle`, tocar no nome abre ou recolhe o bloco. */
export function Stop({ name, now, open = true, onToggle, children }: { name: string; now?: boolean; open?: boolean; onToggle?: () => void; children: ReactNode }) {
  return (
    <li className="mk-stop" data-now={now || undefined}>
      <h2>{onToggle ? <button type="button" aria-expanded={open} onClick={onToggle}>{name}<Icon name={open ? 'up' : 'down'} size={16} /></button> : name}</h2>
      {open && children}
    </li>
  )
}

/** Lista curta: mostra as primeiras linhas e guarda o resto atrás de "Ver mais". */
export function Rows({ items, limit = SHORT }: { items: ReactNode[]; limit?: number }) {
  const [all, setAll] = useState(false)
  if (!items.length) return null
  return <>
    <ul className="mk-rows">{all ? items : items.slice(0, limit)}</ul>
    {items.length > limit && <button type="button" className="mk-more" aria-expanded={all} onClick={() => setAll(!all)}>{all ? 'Mostrar menos' : `Ver mais (${items.length - limit})`}</button>}
  </>
}

/** Aviso de um bloco que não carregou. Os outros seguem normais. */
export function Failed({ text, onRetry }: { text: string; onRetry: () => void }) {
  return <p className="mk-stale" role="status"><span>{text}</span><Button variant="ghost" size="sm" onClick={onRetry}>Tentar de novo</Button></p>
}
