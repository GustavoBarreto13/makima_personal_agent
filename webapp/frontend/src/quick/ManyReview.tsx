// Vários pedidos de uma vez (spec 099, história 6): cada um tem o próprio cartão, a própria seleção e o próprio Desfazer.
// Se um falhar, os outros já salvos ficam, e "Salvar" tenta só o que falta.

import { useState } from 'react'
import { Button, Icon, IconButton } from '../design'
import { announce, friendly, newId } from './actions'
import { draftOf, fieldsOf, isKind, missingOf, type Draft, type Hand } from './model'
import { quickApi } from './quickApi'
import { kindOf, Review } from './Review'
import type { Choice, Item } from './types'
import type { EditField } from './useCapture'

type State = 'open' | 'saving' | 'saved' | 'queued' | 'undone'
interface Row { id: string; text: string; draft: Draft | null; item: Item; on: boolean; state: State; error: string }

/** O que cada estado diz à pessoa. */
const SAID: Partial<Record<State, string>> = { saving: 'Salvando…', saved: 'Salvo', queued: 'Salvo no aparelho', undone: 'Desfeito' }

export function ManyReview({ items, go, onProgress, onDone, onBack }: {
  items: Item[]
  go: (href: string) => void
  /** O que ainda falta salvar, para o rascunho não trazer de volta o que já foi. */
  onProgress: (rest: string) => void
  onDone: () => void; onBack: () => void
}) {
  const [rows, setRows] = useState<Row[]>(() => items.map((item) => ({
    id: newId(), text: item.text, item, error: '', state: 'open',
    draft: isKind(item.kind) ? draftOf(item, item.text, {}) : null,
    // Na dúvida, começa desmarcado: a pessoa olha antes.
    on: isKind(item.kind) && item.confidence === 'high',
  })))
  const [editing, setEditing] = useState<{ id: string; field: EditField } | null>(null)
  const [busy, setBusy] = useState(false)
  const set = (id: string, p: Partial<Row>) => setRows((all) => all.map((r) => (r.id === id ? { ...r, ...p } : r)))
  const patch = (r: Row, p: Hand) => set(r.id, { draft: { ...(r.draft ?? draftOf(r.item, r.text, {})), ...p }, error: '', on: true })

  const waiting = rows.filter((r) => r.on && r.draft && r.state === 'open')
  const save = async () => {
    if (busy) return
    setBusy(true)
    const left = new Map(rows.filter((r) => r.state === 'open').map((r) => [r.id, r.text]))
    for (const r of waiting) {
      const missing = missingOf(r.draft!, r.item.options.accounts.length)
      if (missing) { set(r.id, { error: missing.ask }); if (missing.field !== 'body') setEditing({ id: r.id, field: missing.field }); continue }
      set(r.id, { state: 'saving', error: '' })
      try {
        const saved = await quickApi.commit(r.id, { kind: r.draft!.kind, fields: fieldsOf(r.draft!), person_ids: r.draft!.kind === 'note' ? [] : r.item.people.map((p) => p.id) })
        set(r.id, { state: saved.queued ? 'queued' : 'saved' })
        left.delete(r.id)
        onProgress([...left.values()].join('\n'))
      } catch (e) { set(r.id, { state: 'open', error: friendly(e, 'Este não foi salvo. Os outros continuam valendo.') }) }
    }
    setBusy(false)
    announce()
  }
  const undo = async (r: Row) => {
    try {
      // Mesmo na fila do aparelho: o servidor aprende que este número não vale mais.
      await (r.state === 'queued' ? quickApi.dropQueued(r.id) : quickApi.undo(r.id))
      // Número novo: o antigo acabou de ser cancelado, e salvar de novo precisa valer.
      setRows((all) => all.map((x) => (x.id === r.id ? { ...x, id: newId(), state: 'open', on: false } : x)))
      announce()
    } catch (e) { set(r.id, { error: friendly(e, 'Não deu para desfazer agora. Toque de novo.') }) }
  }
  /** Tarefa, gasto ou nota viram rascunho aqui; o resto abre o agente dono. */
  const pick = (r: Row, c: Choice) => { if (isKind(c.kind)) patch(r, { kind: c.kind }); else if (c.href) go(c.href) }

  const saved = rows.some((r) => r.state === 'saved' || r.state === 'queued')
  return (
    <div className="qk-many">
      <p className="qk-say" role="status">Entendi {rows.length} pedidos.</p>
      <ul>
        {rows.map((r) => (
          <li key={r.id} data-state={r.state}>
            {r.state === 'open' && r.draft && <label className="qk-many-on"><input type="checkbox" checked={r.on} aria-label={`Incluir ${kindOf(r.draft.kind).label}: ${r.text}`} onChange={(e) => set(r.id, { on: e.target.checked })} /></label>}
            <div className="qk-many-body">
              {r.draft && r.state === 'open'
                ? <Review draft={r.draft} patch={(p) => patch(r, p)} options={r.item.options} editing={editing?.id === r.id ? editing.field : null} setEditing={(field) => setEditing(field && { id: r.id, field })} />
                : <p className="qk-many-text">{r.text}</p>}
              {!r.draft && <div className="qk-pills">{r.item.choices.filter((c) => isKind(c.kind) || c.href).map((c) => <Button key={c.label} size="sm" onClick={() => pick(r, c)}>{c.label}</Button>)}{!r.item.choices.some((c) => isKind(c.kind) || c.href) && <Button size="sm" onClick={() => patch(r, { kind: 'task' })}>Tarefa</Button>}</div>}
              {SAID[r.state] && <p className="qk-hint" role="status"><Icon name="check" size={14} />{SAID[r.state]}</p>}
              {r.error && <p className="qk-hint qk-err" role="alert">{r.error}</p>}
            </div>
            {(r.state === 'saved' || r.state === 'queued') && <IconButton icon="undo" label={`Desfazer: ${r.text}`} onClick={() => void undo(r)} />}
          </li>
        ))}
      </ul>
      <div className="md-row">
        {waiting.length > 0
          ? <Button type="button" variant="primary" icon="check" disabled={busy} onClick={() => void save()}>{busy ? 'Salvando…' : waiting.length === 1 ? 'Salvar 1' : `Salvar ${waiting.length}`}</Button>
          : saved && <Button type="button" variant="primary" onClick={onDone}>Pronto</Button>}
        {!saved && <Button type="button" variant="ghost" onClick={onBack}>É um pedido só</Button>}
      </div>
    </div>
  )
}
