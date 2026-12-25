// Últimos registros feitos pelo painel (30 dias): corrigir, desfazer e refazer, sem procurar o item no agente.
// Os que ainda esperam internet aparecem primeiro, com Cancelar. Diário e saúde nunca passam por aqui.

import { useCallback, useEffect, useRef, useState } from 'react'
import { Button, EmptyState, ErrorState, Icon, IconButton, LoadingState, fmtMoney, fmtRelative, parseISODate, isoDate } from '../design'
import { onOfflineSynced, usePendingWrites } from '../lib/offlineWrites'
import { cancelQueued, editCapture, friendly, hidesMoney, onCaptured, redoCapture, undoCapture } from './actions'
import { draftFromItem, fieldsOf, missingOf, type Draft } from './model'
import { COMMIT_PATH, quickApi, type CommitBody } from './quickApi'
import { Lead, Review, kindOf } from './Review'
import type { CaptureItem, Preview } from './types'
import type { EditField } from './useCapture'

const FEW = 3 // o que aparece ao abrir
const MANY = 20 // cada página de "Ver todos"
const HIDDEN = 'valor oculto'

/** "hoje, 14:32", sempre no horário de São Paulo. */
function when(iso: string): string {
  const at = new Date(iso)
  const day = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Sao_Paulo' }).format(at)
  const time = new Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Sao_Paulo', hour: '2-digit', minute: '2-digit' }).format(at)
  return `${fmtRelative(isoDate(parseISODate(day)))}, ${time}`
}

export function Recents({ onLeave }: { onLeave: (href: string) => void }) {
  const [items, setItems] = useState<CaptureItem[] | null>(null)
  const [more, setMore] = useState(false)
  const [failed, setFailed] = useState(false)
  const [all, setAll] = useState(false)
  const [editing, setEditing] = useState<CaptureItem | null>(null)
  const [busy, setBusy] = useState('') // id do registro com uma ação em andamento
  const hide = hidesMoney()
  const queued = usePendingWrites().items.filter((q) => q.path === COMMIT_PATH)

  // Quantos já estão na tela: ao recarregar depois de uma ação, a lista não encolhe.
  const shown = useRef(FEW)
  const load = useCallback(async () => {
    try {
      const r = await quickApi.history(shown.current)
      setItems(r.items); setMore(r.has_more); setFailed(false)
    } catch { setFailed(true) }
  }, [])
  useEffect(() => { void load() }, [load])
  useEffect(() => onCaptured(() => void load()), [load])
  useEffect(() => onOfflineSynced(() => void load()), [load])

  const grow = () => { shown.current = all ? shown.current + MANY : MANY; setAll(true); void load() }
  const run = async (id: string, action: () => Promise<void>) => {
    if (busy) return // toque duplo
    setBusy(id)
    try { await action() } finally { setBusy('') }
  }

  if (editing) return <Edit item={editing} onDone={() => setEditing(null)} />

  return (
    <div className="qk-list">
      {queued.map((q) => {
        const body = q.body as CommitBody
        const f = body.fields
        const label = String(f.name || f.title || f.body || kindOf(body.kind).label).split('\n', 1)[0]
        return (
          <div className="qk-row" key={q.id}>
            <Lead icon={kindOf(body.kind).icon} />
            <span className="qk-tx"><b>{label}</b><small>{[typeof f.valor === 'number' && (hide ? HIDDEN : fmtMoney(f.valor)), 'esperando internet'].filter(Boolean).join(' · ')}</small></span>
            <Button size="sm" variant="ghost" disabled={busy === q.id} onClick={() => void run(q.id, () => cancelQueued(q.id, body))}>Cancelar</Button>
          </div>
        )
      })}

      {items === null && !failed && <LoadingState variant="row" count={FEW} label="Carregando seus registros…" />}
      {/* Com a lista já na tela, uma falha ao recarregar não a apaga. */}
      {items === null && failed && <ErrorState onRetry={() => void load()} />}
      {items?.length === 0 && !queued.length && <EmptyState icon="history" title="Nada registrado ainda" hint="O que você salvar por aqui aparece nesta lista por 30 dias." />}

      {items?.map((it) => {
        const undone = it.status === 'undone'
        const meta = [it.amount && (hide ? HIDDEN : it.amount), it.kind === 'task' && it.day && `para ${fmtRelative(it.day)}`, undone ? 'desfeito' : when(it.created_at)].filter(Boolean).join(' · ')
        const name = it.label || kindOf(it.kind).label
        return (
          <div className="qk-row" key={it.id} data-undone={undone || undefined}>
            <Lead icon={kindOf(it.kind).icon} agent={it.agent} />
            {undone
              ? <span className="qk-tx"><b>{name}</b><small>{meta}</small></span>
              : <button type="button" className="qk-tx" aria-label={`Abrir ${name}`} onClick={() => onLeave(it.href)}><b>{name}</b><small>{meta}</small></button>}
            {undone
              ? <Button size="sm" variant="ghost" disabled={busy === it.id} aria-label={`Refazer ${name}`} onClick={() => void run(it.id, () => redoCapture(it.id))}>Refazer</Button>
              : <>
                  {it.editable && <IconButton icon="edit" label={`Editar ${name}`} onClick={() => setEditing(it)} />}
                  <IconButton icon="undo" label={`Desfazer ${name}`} disabled={busy === it.id} onClick={() => void run(it.id, () => undoCapture(it.id))} />
                </>}
          </div>
        )
      })}
      {more && <Button variant="ghost" block onClick={grow}>{all ? 'Ver mais' : 'Ver todos'}</Button>}
    </div>
  )
}

/** Correção de um registro salvo, com as mesmas etiquetas de quem acabou de escrever. */
function Edit({ item, onDone }: { item: CaptureItem; onDone: () => void }) {
  const [draft, setDraft] = useState<Draft>(() => draftFromItem(item))
  const [options, setOptions] = useState<Preview['options']>({ categories: [], accounts: [] })
  const [field, setField] = useState<EditField | null>(null)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const lock = useRef(false)
  // A leitura vazia traz só as contas e categorias; sem ela, o resto ainda dá para corrigir.
  useEffect(() => { quickApi.parse('').then((p) => setOptions(p.options)).catch(() => {}) }, [])

  const save = async () => {
    if (lock.current) return
    const missing = missingOf(draft, options.accounts.length)
    if (missing) { setError(missing.ask); if (missing.field !== 'body') setField(missing.field); return }
    lock.current = true
    setSaving(true)
    try {
      if (await editCapture(item.id, fieldsOf(draft))) onDone()
    } catch (e) {
      setError(friendly(e, 'Não deu para salvar. Tente de novo.'))
    } finally { lock.current = false; setSaving(false) }
  }

  return (
    <form className="qk-edit-item" aria-label="Corrigir registro" noValidate onSubmit={(e) => { e.preventDefault(); void save() }}>
      <Review draft={draft} patch={(p) => { setDraft((d) => ({ ...d, ...p })); setError('') }} options={options} editing={field} setEditing={setField} lockKind />
      {error && <p className="qk-hint qk-err" role="alert"><Icon name="warning" size={14} />{error}</p>}
      <div className="qk-foot"><Button variant="ghost" onClick={onDone}>Cancelar</Button><Button type="submit" variant="primary" disabled={saving}>{saving ? 'Salvando…' : 'Salvar'}</Button></div>
    </form>
  )
}
