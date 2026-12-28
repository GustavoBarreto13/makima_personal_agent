// Guardados (spec 099, história 2): o que ficou para depois. Sem contador e sem cobrança: é uma gaveta, não uma fila.

import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, EmptyState, ErrorState, Field, Icon, IconButton, Input, LoadingState, Modal, SegmentedControl, Select, confirm, toast } from '../design'
import { ApiError } from '../lib/api'
import { onOfflineSynced } from '../lib/offlineWrites'
import { kaguyaApi } from '../pages/kaguya/api'
import { kurisuApi } from '../pages/kurisu/kurisuApi'
import { openSend } from '../handoff/store'
import { announce, friendly } from '../quick/actions'
import { carry } from './carry'
import { inboxApi, type InboxItem, type InboxStatus, type SendTo } from './inboxApi'
import type { Incoming } from './incoming'
import { Bank, Preview } from './parts'
import { closeInbox } from './store'
import { DESTINATIONS, suggest, type Destination } from './suggest'
import './incoming.css'

const ICON = { link: 'link', text: 'notebook', pdf: 'files', image: 'image', bank: 'money' } as const
const failed = (e: unknown) => toast(friendly(e, 'Não deu certo agora. Tente de novo.'), { tone: 'error' })
const day = new Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Sao_Paulo', day: 'numeric', month: 'short' })
/** Destinos que valem para um item guardado; os outros só existem na hora de receber. */
const SENDABLE: Destination[] = ['note', 'task', 'book', 'movie', 'series', 'anime', 'game', 'place', 'card', 'meal']

/** Volta o último passo. Se o que foi criado mudou depois, pergunta antes de apagar. */
async function undo(id: string, done: () => void) {
  try {
    await inboxApi.undo(id)
  } catch (e) {
    if (!(e instanceof ApiError && e.status === 409 && e.detail)) { toast(friendly(e, 'Não deu para desfazer agora.'), { tone: 'error', undo: () => void undo(id, done) }); return }
    const ok = await confirm({ title: 'O item mudou depois', body: 'O que você encaminhou foi editado. Desfazer apaga essa versão.', confirmLabel: 'Desfazer mesmo assim', cancelLabel: 'Manter assim' })
    if (!ok) return
    try { await inboxApi.undo(id, true) } catch (again) { failed(again); return }
  }
  announce()
  done()
  toast('Voltou para os Guardados.')
}

export function Inbox({ focus, open }: { focus?: string; open?: boolean }) {
  const [status, setStatus] = useState<InboxStatus>('open')
  const [items, setItems] = useState<InboxItem[] | null>()
  const [hasMore, setHasMore] = useState(false)
  const [opened, setOpened] = useState<InboxItem | null>(null)

  // Veio de outro aparelho e a pessoa tocou em Abrir: começa dentro do item.
  useEffect(() => { if (open && focus) inboxApi.get(focus).then(setOpened, failed) }, [open, focus])

  const load = useCallback(() => {
    inboxApi.list(status).then((r) => { setItems(r.items); setHasMore(r.has_more) }, () => setItems((old) => old ?? null))
  }, [status])
  useEffect(() => { setItems(undefined); load() }, [load])
  useEffect(() => onOfflineSynced(load), [load])
  const next = () => void inboxApi.list(status, items!.at(-1)!.created_at).then((r) => { setItems([...items!, ...r.items]); setHasMore(r.has_more) }, failed)

  const act = async (item: InboxItem, run: () => Promise<unknown>, message: string) => {
    try {
      await run()
      setOpened(null)
      load()
      toast(message, { tone: 'success', undo: () => void undo(item.id, load) })
    } catch (e) { failed(e) }
  }

  if (opened) return <Opened item={opened} onBack={() => setOpened(null)} onChanged={load} act={act} />
  return (
    <Modal title="Guardados" onClose={closeInbox}>
      <SegmentedControl label="Mostrar" value={status} onChange={(v) => setStatus(v as InboxStatus)}
        options={[{ value: 'open', label: 'Para ver' }, { value: 'sent', label: 'Encaminhados' }, { value: 'archived', label: 'Arquivados' }]} />
      {items === undefined && <LoadingState variant="row" count={3} />}
      {items === null && <ErrorState title="Não consegui abrir os Guardados" onRetry={load} />}
      {items?.length === 0 && <EmptyState icon="inbox" title="Nada por aqui" hint={status === 'open' ? 'Em qualquer app, toque em Compartilhar e escolha Makima.' : undefined} />}
      {!!items?.length && <div className="in-list">
        {items.map((i) => (
          <div className="in-item" key={i.id} data-new={i.id === focus || undefined}>
            <Icon name={i.private ? 'blocked' : ICON[i.kind]} size={18} />
            <button type="button" className="in-open" onClick={() => setOpened(i)}>
              <b>{i.title || i.url || i.text || 'Sem nome'}</b>
              <small>{[i.source, i.sent_to && DESTINATIONS[i.sent_to as Destination]?.label, day.format(new Date(i.created_at))].filter(Boolean).join(' · ')}</small>
            </button>
            {status === 'open'
              ? <IconButton icon="archive" label={`Arquivar ${i.title}`} onClick={() => void act(i, () => inboxApi.archive(i.id), 'Arquivado')} />
              : <IconButton icon="undo" label={`Voltar ${i.title} para os Guardados`} onClick={() => void undo(i.id, load)} />}
          </div>
        ))}
        {hasMore && <Button variant="ghost" onClick={next}>Ver mais</Button>}
      </div>}
    </Modal>
  )
}

/** Um item aberto: o conteúdo, para onde ele pode ir e as ações. */
function Opened({ item, onBack, onChanged, act }: {
  item: InboxItem; onBack: () => void; onChanged: () => void; act: (item: InboxItem, run: () => Promise<unknown>, message: string) => Promise<void>
}) {
  const navigate = useNavigate()
  const [full, setFull] = useState<Incoming | null>()
  const [title, setTitle] = useState('')
  const [project, setProject] = useState(item.project_id)
  const [projects, setProjects] = useState<{ id: number; name: string }[]>([])
  const [bank, setBank] = useState(false)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let live = true
    void (async () => {
      const all = await inboxApi.get(item.id)
      const blob = all.attachment_id ? await kurisuApi.attachmentById(all.attachment_id) : new Blob([all.text ?? ''], { type: 'text/plain' })
      if (!live) return
      setTitle(all.title)
      setFull({ kind: all.kind, file: new File([blob], all.title || 'Arquivo', { type: blob.type }), text: all.text ?? '', title: all.title, pasted: false, url: all.url ?? undefined, source: all.source || undefined })
    })().catch(() => { if (live) setFull(null) })
    kaguyaApi.sidebar().then((r) => { if (live) setProjects(r.projects) }, () => { /* sem as listas, só some o seletor */ })
    return () => { live = false }
  }, [item.id])

  /** Grava uma mudança do próprio item, com volta. */
  const edit = async (body: Parameters<typeof inboxApi.edit>[1], message: string, back: () => void) => {
    try {
      const { previous } = await inboxApi.edit(item.id, body)
      onChanged()
      toast(message, { undo: () => void inboxApi.edit(item.id, previous).then(() => { back(); onChanged() }, failed) })
    } catch (e) { back(); failed(e) }
  }
  const rename = () => { const old = full?.title ?? ''; const name = title.trim(); if (name && name !== old) { setFull((f) => f && { ...f, title: name }); void edit({ title: name }, 'Nome mudado', () => { setTitle(old); setFull((f) => f && { ...f, title: old }) }) } }

  const send = async (to: Destination) => {
    if (busy || !full) return
    setBusy(true)
    const name = title.trim() || full.title
    try {
      const { ref, href } = await inboxApi.send(item.id, to as SendTo, { title: name, search: suggest(full, item.private).search || name })
      onChanged()
      toast(ref ? `Virou ${DESTINATIONS[to].label.replace('Criar ', '').toLowerCase()}` : 'Saiu dos Guardados', { tone: 'success', undo: () => void undo(item.id, onChanged) })
      announce()
      if (ref) { onBack(); return }
      // Sem `ref`, a pessoa termina no formulário do agente.
      if (to === 'card' || to === 'place' || to === 'meal') carry({ to, title: name, text: full.text.trim(), url: full.url, files: full.kind === 'image' ? [full.file] : undefined })
      closeInbox()
      navigate(to === 'place' ? '/yato/compartilhar/lugar' : href)
    } catch (e) { failed(e) } finally { setBusy(false) }
  }

  const idea = full && suggest(full, item.private)
  const to = idea ? [idea.main, ...idea.others, ...idea.more].filter((d) => SENDABLE.includes(d)) : []
  return (
    <Modal title={item.private ? 'Item protegido' : 'Guardado'} onClose={closeInbox}>
      <div className="in-review">
        <Button size="sm" variant="ghost" icon="back" onClick={onBack}>Guardados</Button>
        {full === undefined && <LoadingState />}
        {full === null && <ErrorState title="Não consegui abrir este item" onRetry={onBack} />}
        {full && <>
          <Preview item={full} stored />
          {full.url && <a className="in-link" href={full.url} target="_blank" rel="noreferrer">Abrir o link</a>}
          {bank ? <Bank file={full.file} onDone={() => { onBack(); void inboxApi.archive(item.id).then(onChanged, () => {}) }} /> : <>
            <Field label="Nome">{(a) => <Input {...a} value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} onBlur={rename} />}</Field>
            {projects.length > 0 && !item.private && <Field label="Projeto">
              {(a) => <Select {...a} value={project ?? ''} onChange={(e) => { const old = project; const id = Number(e.target.value) || null; setProject(id); void edit({ project_id: id }, id ? 'Projeto ligado' : 'Projeto retirado', () => setProject(old)) }}>
                <option value="">Nenhum</option>
                {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </Select>}
            </Field>}
            {item.status === 'open' && <>
              {full.kind === 'bank' && <Button variant="primary" className="in-main" icon="money" onClick={() => setBank(true)}>Levar para a Nami</Button>}
              {to[0] && <Button variant="primary" className="in-main" icon={DESTINATIONS[to[0]].icon} disabled={busy} onClick={() => void send(to[0])}>{busy ? 'Enviando…' : DESTINATIONS[to[0]].label}</Button>}
              <div className="in-row">{to.slice(1, 4).map((d) => <Button key={d} icon={DESTINATIONS[d].icon} disabled={busy} onClick={() => void send(d)}>{DESTINATIONS[d].label}</Button>)}</div>
              <div className="in-row">
                <Button variant="ghost" icon="send" disabled={busy} onClick={() => { closeInbox(); openSend({ id: item.id, title: item.private ? '' : full.title }) }}>Outro aparelho</Button>
                <Button variant="ghost" icon="archive" disabled={busy} onClick={() => void act(item, () => inboxApi.archive(item.id), 'Arquivado')}>Arquivar</Button>
                <Button variant="ghost" icon="delete" disabled={busy} onClick={() => void act(item, () => inboxApi.remove(item.id), 'Apagado')}>Apagar</Button>
              </div>
            </>}
          </>}
        </>}
      </div>
    </Modal>
  )
}
