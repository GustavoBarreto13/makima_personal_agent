// Prévia e destinos de um item recebido (specs 093 e 099). Nada é transmitido antes de a pessoa escolher; cancelar só
// esquece o que estava na tela, e o original nunca é tocado.

import { useMemo, useState } from 'react'
import { Button, Field, Input, SettingRow, Toggle, toast } from '../design'
import { kurisuApi } from '../pages/kurisu/kurisuApi'
import { friendly } from '../pages/nami/lib/errors'
import { newId } from '../quick/actions'
import { CaptureForm } from '../quick/CaptureForm'
import { cancelOfflineWrite } from '../lib/offlineWrites'
import '../quick/quick.css'
import { carry, type CarryTo } from './carry'
import { keepFile } from './files'
import { inboxApi } from './inboxApi'
import { looksHealth, noteBlock, type Incoming } from './incoming'
import { Bank, PickNote, Preview, takeBack } from './parts'
import { openInbox } from './store'
import { DESTINATIONS, FORM_AGENT, suggest, type Destination } from './suggest'
import './incoming.css'

/** Pasta do Caderno que nunca sai da Makima (`PRIVATE_FOLDER` em agents/kurisu/notes/paths.py). */
export const PRIVATE_FOLDER = 'Privado'
/** Destinos que levam o conteúdo pela memória: só dentro do app, não entre janelas do Windows. */
const CARRIED: Partial<Record<Destination, { to: CarryTo; href: string }>> = {
  card: { to: 'card', href: '/kurisu/cards/novo' }, chat: { to: 'chat', href: '/#conversar' },
  place: { to: 'place', href: '/yato/compartilhar/lugar' }, meal: { to: 'meal', href: '/maomao?registrar=1' },
}

/** Endereço do formulário do agente, já com a busca. */
export function formHref(to: Destination, words: string): string {
  // "O Hobbit - Livros na Amazon" → "O Hobbit": o nome do site atrapalha a busca.
  const slug = words.split(/\s[-|–—]\s/)[0].normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 80)
  return `/${FORM_AGENT[to]}${slug ? `/compartilhar/${slug}` : ''}`
}

interface Props {
  item: Incoming
  /** Abre outra tela. */
  go: (href: string) => void
  onDone: () => void
  onCancel: () => void
  /** Dentro do app (e não numa janela pequena do Windows): dá para levar o conteúdo a outros formulários. */
  full?: boolean
}

export function Review({ item, go, onDone, onCancel, full = false }: Props) {
  const [way, setWay] = useState<Destination | null>(null)
  const [title, setTitle] = useState(item.title)
  const [health, setHealth] = useState(() => looksHealth(`${item.title} ${item.text}`))
  const [more, setMore] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const bank = item.kind === 'bank'
  const hasFile = item.kind === 'pdf' || item.kind === 'image'
  const idea = useMemo(() => suggest(item, health), [item, health])
  const allowed = (list: Destination[]) => list.filter((d) => full || !CARRIED[d])

  const run = async (action: () => Promise<void>) => {
    if (busy) return // toque duplo
    setBusy(true)
    setError('')
    try { await action() } catch (e) { setError(friendly(e, 'Não consegui enviar agora. O que você escolheu continua aqui: confira a internet e tente de novo.')) } finally { setBusy(false) }
  }
  const name = title.trim() || item.title
  /** Sobe o arquivo (se for o caso) e devolve o texto que entra na nota. */
  const block = async () => noteBlock(item, hasFile ? (await kurisuApi.uploadAttachment(item.file, health)).path : undefined)

  const create = () => run(async () => {
    const { note } = await kurisuApi.create({ title: name, folder: health ? PRIVATE_FOLDER : '', body: `# ${name}\n\n${await block()}\n` })
    onDone()
    toast(health ? 'Nota criada na pasta Privado' : 'Nota criada', {
      tone: 'success',
      undo: () => void kurisuApi.remove(note.id).then(() => toast('A nota foi para a lixeira.'), () => toast('Não deu para desfazer agora. A nota está no Caderno.', { tone: 'error' })),
    })
  })

  const append = (id: string) => run(async () => {
    const before = await kurisuApi.get(id)
    const body = `${before.body_md.trimEnd()}\n\n${await block()}\n`
    const r = await kurisuApi.saveText(id, body, before.content_hash)
    if (!r.queued && r.data.status === 'conflict') {
      onDone()
      toast(`A nota mudou enquanto eu enviava. Nada foi trocado: o texto novo está em “${r.data.copy.title}”.`, { tone: 'error' })
      return
    }
    const saved = r.queued ? null : r.data.note
    onDone()
    toast(saved ? `Entrou em “${before.title}”` : 'Sem internet: envio quando voltar.', { tone: 'success', undo: saved ? () => void takeBack(before, saved) : undefined })
  })

  /** Guarda na caixa. Sem internet, o arquivo e o pedido esperam no aparelho com a mesma chave. */
  const later = () => run(async () => {
    const id = newId()
    if (hasFile) await keepFile(id, item.file, health)
    const r = await inboxApi.add(id, {
      kind: item.kind, title: name, url: item.url, body: hasFile ? undefined : item.text || undefined, source: item.source ?? '', private: health, ...(hasFile ? { has_file: true as const } : {}),
    })
    onDone()
    if (!r.queued && r.data.existing) { toast('Isso já estava guardado.'); openInbox(r.data.existing.id); return }
    const failed = () => toast('Não deu para desfazer agora. O item está nos Guardados.', { tone: 'error' })
    toast(r.queued ? 'Guardado no aparelho. Envio quando a internet voltar.' : 'Guardado', {
      tone: 'success',
      // Se a fila já enviou, quem desfaz é o servidor.
      undo: () => void (async () => { if (!r.queued || !(await cancelOfflineWrite(id))) await inboxApi.remove(id) })().then(() => toast('Desfeito.'), failed),
    })
  })

  const pick = (to: Destination) => {
    if (to === 'note') return void create()
    if (to === 'later') return void later()
    if (FORM_AGENT[to]) { onDone(); go(formHref(to, idea.search || name)); return }
    const carried = CARRIED[to]
    if (carried) {
      carry({ to: carried.to, title: name, text: item.text.trim(), url: item.url, files: item.kind === 'image' ? [item.file] : undefined })
      onDone()
      go(carried.href)
      return
    }
    setWay(to)
  }

  if (way === 'register' || way === 'task') {
    const text = way === 'task' && item.kind === 'link' ? `${name} ${item.url}` : item.text.trim()
    return <div className="in-review">
      <Button size="sm" variant="ghost" icon="back" onClick={() => setWay(null)}>Voltar</Button>
      <CaptureForm name="import" seed={{ text, ...(way === 'task' ? { kind: 'task' as const } : {}) }} onLeave={go} onSaved={onDone} />
    </div>
  }
  const button = (to: Destination, main = false) => {
    const { label, icon } = DESTINATIONS[to]
    return <Button key={to} variant={main ? 'primary' : undefined} className={main ? 'in-main' : undefined} icon={icon} disabled={busy} onClick={() => pick(to)}>{main && busy ? 'Enviando…' : label}</Button>
  }
  const extra = allowed(idea.more)
  const others = allowed(idea.others)
  return (
    <div className="in-review">
      <Preview item={item} />
      {!way && !bank && <>
        <Field label="Nome">{(a) => <Input {...a} value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />}</Field>
        <SettingRow title="É assunto de saúde" help="Fica na pasta Privado. Não vai para o GitHub, o chat nem a busca geral.">
          <Toggle label="É assunto de saúde" checked={health} onChange={setHealth} />
        </SettingRow>
      </>}
      {error && <p className="in-error" role="alert">{error}</p>}
      {way === 'append' && <PickNote disabled={busy} onPick={(id) => void append(id)} />}
      {way === 'bank' && <Bank file={item.file} onDone={onDone} />}
      {way
        ? <div className="in-row">
            <Button variant="ghost" icon="back" disabled={busy} onClick={() => setWay(null)}>Voltar</Button>
            <Button variant="ghost" disabled={busy} onClick={onCancel}>Cancelar</Button>
          </div>
        : <>
            {button(allowed([idea.main])[0] ?? 'note', true)}
            <div className="in-row">
              {others.map((d) => button(d))}
              {idea.main !== 'later' && button('later')}
            </div>
            <div className="in-row">
              {extra.length > 0 && (more ? extra.map((d) => button(d)) : <Button variant="ghost" icon="more" disabled={busy} onClick={() => setMore(true)}>Mais destinos</Button>)}
              <Button variant="ghost" disabled={busy} onClick={onCancel}>Cancelar</Button>
            </div>
          </>}
    </div>
  )
}
