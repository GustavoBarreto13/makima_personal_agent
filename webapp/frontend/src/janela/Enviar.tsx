// Janela Enviar do programa do Windows (spec 093, história 10): um arquivo, texto ou recorte por vez.
//
// A prévia é montada aqui, no computador. Nada é transmitido antes de a pessoa escolher o destino, e cancelar só esquece
// o que estava na tela. O arquivo original nunca é tocado.

import { useCallback, useEffect, useRef, useState } from 'react'
import { Button, EmptyState, Field, Input, LoadingState, Select, SettingRow, Toggle, toast } from '../design'
import { useDesktopFeature } from '../native/DesktopKeys'
import { captureRegion, takeImport } from '../native/desktop'
import { kurisuApi } from '../pages/kurisu/kurisuApi'
import type { Note, QuickHit } from '../pages/kurisu/types'
import { entradasApi, type ImportResult } from '../pages/nami/entradasApi'
import { friendly } from '../pages/nami/lib/errors'
import { namiApi } from '../pages/nami/namiApi'
import { leftOut, summary } from '../pages/nami/screens/Import'
import { CaptureForm } from '../quick/CaptureForm'
import '../quick/quick.css'
import { useOpenOut } from './Janela'
import { looksHealth, noteBlock, prepare, type Incoming } from './incoming'

/** Pasta do Caderno que nunca sai da Makima (`PRIVATE_FOLDER` em agents/kurisu/notes/paths.py). */
const PRIVATE_FOLDER = 'Privado'
/** Quanto do texto cabe na prévia. */
const PREVIEW_CHARS = 1500

/** Nome curto para a imagem colada, que chega sempre como "image.png". */
const clipName = () => `Recorte ${new Date().toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo', dateStyle: 'short', timeStyle: 'short' }).replace(/[/:]/g, '-').replace(',', '')}.png`

export function Enviar() {
  const [item, setItem] = useState<Incoming | null>(null)
  const [waiting, setWaiting] = useState(0)
  const [loading, setLoading] = useState(true)
  const [over, setOver] = useState(false)
  const [cut, setCut] = useState(false) // o recorte está pronto, esperando o Ctrl+V
  const input = useRef<HTMLInputElement>(null)
  const queue = useRef<{ file: File; pasted: boolean }[]>([]) // soltos na janela, ainda não mostrados
  const busy = useRef(false) // há algo na tela ou sendo aberto
  const canCut = useDesktopFeature('imports')

  /** Mostra o próximo da fila. Um arquivo recusado é explicado, e o seguinte entra no lugar dele. */
  const next = useCallback(async () => {
    if (busy.current) return
    busy.current = true
    setLoading(true)
    let shown: Incoming | null = null
    for (let more = true; more && !shown;) {
      try {
        const local = queue.current.shift()
        const native = local ? null : await takeImport()
        if (native) setWaiting(native.left)
        const file = local?.file ?? native?.file
        more = !!file
        if (file) shown = await prepare(file, local?.pasted)
      } catch (e) { toast((e as Error).message, { tone: 'error' }) }
    }
    busy.current = !!shown
    setItem(shown)
    setLoading(false)
  }, [])

  const add = useCallback((files: File[], pasted = false) => {
    if (!files.length) return
    queue.current.push(...files.slice(0, 10).map((file) => ({ file, pasted })))
    setCut(false)
    if (busy.current) toast('Guardei para depois deste.')
    void next()
  }, [next])

  useEffect(() => {
    void next()
    const more = () => { if (busy.current) toast('Chegou mais um arquivo. Ele aparece depois deste.'); else void next() }
    const paste = (e: ClipboardEvent) => {
      // Colar dentro de um campo é escrever, não enviar
      if ((e.target as HTMLElement | null)?.closest?.('input, textarea')) return
      const files = [...(e.clipboardData?.files ?? [])].map((f) => (f.name === 'image.png' ? new File([f], clipName(), { type: f.type }) : f))
      const text = e.clipboardData?.getData('text/plain') ?? ''
      if (files.length) add(files, true)
      else if (text.trim()) add([new File([text], 'Texto colado.txt', { type: 'text/plain' })], true)
    }
    window.addEventListener('makima:import', more)
    window.addEventListener('paste', paste)
    return () => { window.removeEventListener('makima:import', more); window.removeEventListener('paste', paste) }
  }, [next, add])

  /** Tira o que está na tela e chama o próximo. */
  const done = () => { busy.current = false; setItem(null); void next() }
  const cancel = () => {
    const back = item!
    done()
    toast('Cancelado. Nada foi enviado.', { undo: () => { queue.current.unshift({ file: back.file, pasted: back.pasted }); void next() } })
  }
  const cutScreen = async () => {
    try { setCut(await captureRegion()) } catch { toast('Não consegui abrir o recorte. Use Windows + Shift + S e cole aqui com Ctrl + V.', { tone: 'error' }) }
  }

  const left = waiting + queue.current.length
  return (
    <div className="jn-send" data-over={over || undefined}
      onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault()
        setOver(false)
        const text = e.dataTransfer.getData('text/plain')
        if (e.dataTransfer.files.length) add([...e.dataTransfer.files])
        else if (text.trim()) add([new File([text], 'Texto.txt', { type: 'text/plain' })], true)
      }}>
      {loading ? <LoadingState />
        : item ? <Review key={`${item.file.name}${item.file.size}`} item={item} onDone={done} onCancel={cancel} />
        : <EmptyState icon="import" title={cut ? 'Recorte pronto' : 'Solte um arquivo aqui'}
            hint={cut ? 'Cole com Ctrl + V para ver a prévia.' : 'Ou cole com Ctrl + V. Você vê tudo antes de enviar.'}
            action={<div className="jn-row">
              <Button variant="primary" icon="import" onClick={() => input.current?.click()}>Escolher arquivo</Button>
              {canCut && <Button icon="camera" onClick={() => void cutScreen()}>Recortar a tela</Button>}
            </div>} />}
      {item && left > 0 && <p className="qk-hint" role="status">{left === 1 ? 'Mais 1 espera depois deste.' : `Mais ${left} esperam depois deste.`}</p>}
      <input ref={input} type="file" hidden multiple aria-label="Arquivo" accept=".pdf,.png,.jpg,.jpeg,.gif,.webp,.avif,.txt,.md,.csv,.ofx"
        onChange={(e) => { add([...(e.target.files ?? [])]); e.target.value = '' }} />
    </div>
  )
}

type Way = 'choose' | 'note' | 'register' | 'nami'

/** Prévia e destinos de um item. */
function Review({ item, onDone, onCancel }: { item: Incoming; onDone: () => void; onCancel: () => void }) {
  const [way, setWay] = useState<Way>('choose')
  const [title, setTitle] = useState(item.title)
  const [health, setHealth] = useState(() => looksHealth(`${item.title} ${item.text}`))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const openOut = useOpenOut()
  const bank = item.kind === 'bank'

  const run = async (action: () => Promise<void>) => {
    if (busy) return // toque duplo
    setBusy(true)
    setError('')
    try { await action() } catch (e) { setError(friendly(e, 'Não consegui enviar agora. O que você escolheu continua aqui: confira a internet e tente de novo.')) } finally { setBusy(false) }
  }
  /** Sobe o arquivo (se for o caso) e devolve o texto que entra na nota. */
  const block = async () => noteBlock(item, item.kind === 'text' || bank ? undefined : (await kurisuApi.uploadAttachment(item.file, health)).path)

  const create = () => run(async () => {
    const name = title.trim() || item.title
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

  if (way === 'register') {
    return <>
      <Button size="sm" variant="ghost" icon="back" onClick={() => setWay('choose')}>Voltar</Button>
      <CaptureForm name="import" seed={{ text: item.text.trim() }} onLeave={openOut} onSaved={onDone} />
    </>
  }
  return (
    <>
      <Preview item={item} />
      {way === 'choose' && !bank && <>
        <Field label="Nome da nota">{(a) => <Input {...a} value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />}</Field>
        <SettingRow title="É assunto de saúde" help="Fica na pasta Privado. Não vai para o GitHub, o chat nem a busca geral.">
          <Toggle label="É assunto de saúde" checked={health} onChange={setHealth} />
        </SettingRow>
      </>}
      {error && <p className="jn-error" role="alert">{error}</p>}
      {way === 'note' && <PickNote disabled={busy} onPick={(id) => void append(id)} />}
      {way === 'nami' && <Bank file={item.file} onDone={onDone} />}
      <div className="jn-row jn-send-actions">
        {way === 'choose' && (bank
          ? <Button variant="primary" icon="money" onClick={() => setWay('nami')}>Levar para a Nami</Button>
          : <Button variant="primary" icon="note-add" disabled={busy} onClick={() => void create()}>{busy ? 'Enviando…' : 'Criar nota'}</Button>)}
        {way === 'choose' && !bank && !health && <Button icon="notebook" disabled={busy} onClick={() => setWay('note')}>Pôr numa nota</Button>}
        {way === 'choose' && item.kind === 'text' && !health && item.text.trim().length <= 300 && <Button icon="register" disabled={busy} onClick={() => setWay('register')}>Registrar</Button>}
        {way !== 'choose' && <Button variant="ghost" icon="back" disabled={busy} onClick={() => setWay('choose')}>Voltar</Button>}
        <Button variant="ghost" disabled={busy} onClick={onCancel}>Cancelar</Button>
      </div>
    </>
  )
}

/** Desfaz o acréscimo. Se a nota já mudou depois, não mexe: apagaria o que a pessoa escreveu. */
async function takeBack(before: Note, saved: Note) {
  try {
    const now = await kurisuApi.get(before.id)
    if (now.content_hash !== saved.content_hash) { toast('A nota já mudou depois. Abra o histórico dela para voltar.', { tone: 'error' }); return }
    await kurisuApi.saveText(before.id, before.body_md, now.content_hash)
    toast('Desfeito.')
  } catch { toast('Não deu para desfazer agora. O histórico da nota guarda a versão anterior.', { tone: 'error' }) }
}

/** Mostra o conteúdo como ele é, lido do próprio computador. */
function Preview({ item }: { item: Incoming }) {
  const [url, setUrl] = useState('')
  useEffect(() => {
    if (item.kind !== 'image' && item.kind !== 'pdf') return
    const made = URL.createObjectURL(item.file)
    setUrl(made)
    return () => URL.revokeObjectURL(made)
  }, [item])
  const size = item.file.size < 1024 * 1024 ? `${Math.max(1, Math.round(item.file.size / 1024))} KB` : `${(item.file.size / 1024 / 1024).toFixed(1).replace('.', ',')} MB`
  return (
    <figure className="jn-preview">
      {item.kind === 'image' && url && <img src={url} alt="Prévia da imagem" />}
      {item.kind === 'pdf' && url && <iframe src={url} title="Prévia do PDF" />}
      {(item.kind === 'text' || item.kind === 'bank') && <pre tabIndex={0}>{item.text.slice(0, PREVIEW_CHARS)}{item.text.length > PREVIEW_CHARS && '\n…'}</pre>}
      <figcaption>{item.pasted && item.kind === 'text' ? 'Texto colado' : `${item.file.name}, ${size}`}. Ainda não foi enviado.</figcaption>
    </figure>
  )
}

/** Escolhe uma nota que já existe: as recentes, ou pelo nome. */
function PickNote({ onPick, disabled }: { onPick: (id: string) => void; disabled: boolean }) {
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<QuickHit[] | null>()
  useEffect(() => {
    let live = true
    const timer = setTimeout(() => kurisuApi.quick(q).then((r) => { if (live) setHits(r.items.slice(0, 6)) }, () => { if (live) setHits(null) }), q ? 250 : 0)
    return () => { live = false; clearTimeout(timer) }
  }, [q])
  return (
    <>
      <Field label="Qual nota?">{(a) => <Input {...a} autoFocus value={q} placeholder="Nome da nota" onChange={(e) => setQ(e.target.value)} />}</Field>
      {hits === undefined && <LoadingState variant="row" count={3} />}
      {hits === null && <p className="jn-error" role="alert">Não consegui buscar as notas agora.</p>}
      {hits?.length === 0 && <p className="qk-hint">Nenhuma nota com esse nome.</p>}
      {hits?.map((n) => <button type="button" className="qk-go" key={n.id} disabled={disabled} onClick={() => onPick(n.id)}><span className="qk-tx"><b>{n.title}</b><small>{n.path.split('/').slice(0, -1).join(' / ')}</small></span></button>)}
    </>
  )
}

/** Fatura ou extrato: a mesma leitura da tela Importar da Nami. Só grava depois da prévia. */
function Bank({ file, onDone }: { file: File; onDone: () => void }) {
  const [options, setOptions] = useState<{ value: string; label: string }[] | null>()
  const [source, setSource] = useState('')
  const [preview, setPreview] = useState<ImportResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    let live = true
    Promise.all([namiApi.getCards(), namiApi.getAccounts()]).then(([c, a]) => {
      if (!live) return
      const all = [...c.cards.map((x) => ({ value: `card_id:${x.id}`, label: `Fatura ${x.name}` })), ...a.accounts.map((x) => ({ value: `account_id:${x.id}`, label: `Extrato ${x.name}` }))]
      setOptions(all)
      if (all.length === 1) setSource(all[0].value)
    }, () => { if (live) setOptions(null) })
    return () => { live = false }
  }, [])

  const send = async (save: boolean) => {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const cut = source.indexOf(':')
      const r = await entradasApi.importar(file, { [source.slice(0, cut)]: source.slice(cut + 1) }, save)
      if (!save) { setPreview(r); return }
      const token = r.undo_token
      onDone()
      toast(`Em Pra conferir: ${summary(r)}`, {
        tone: 'success',
        undo: token ? () => void entradasApi.undo(token).then((u) => toast(u.message), () => toast('Não deu para desfazer agora. Tente pela Nami.', { tone: 'error' })) : undefined,
      })
    } catch (e) { setError(friendly(e, 'Não consegui ler o arquivo agora. Nada foi gravado.')) } finally { setBusy(false) }
  }

  if (options === undefined) return <LoadingState variant="row" count={2} />
  if (options === null) return <p className="jn-error" role="alert">Não consegui abrir a Nami agora. Volte e tente de novo.</p>
  if (!options.length) return <p className="qk-hint">Cadastre um cartão ou uma conta na Nami antes de importar.</p>
  const news = preview ? preview.novas + preview.talvez : 0
  return (
    <>
      <Field label="De onde é?">
        {(a) => <Select {...a} value={source} disabled={busy} onChange={(e) => { setSource(e.target.value); setPreview(null) }}>
          <option value="" disabled>Escolha</option>
          {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </Select>}
      </Field>
      {error && <p className="jn-error" role="alert">{error}</p>}
      {preview && <p role="status"><b>{news ? summary(preview) : 'Tudo isso já estava na Nami.'}</b>{preview.fora > 0 && <> Fica de fora: {leftOut(preview)}.</>}</p>}
      {preview
        ? news > 0 && <Button variant="primary" disabled={busy} onClick={() => void send(true)}>{busy ? 'Importando…' : 'Pôr em Pra conferir'}</Button>
        : <Button variant="primary" disabled={busy || !source} onClick={() => void send(false)}>{busy ? 'Lendo…' : 'Ver o que vai entrar'}</Button>}
    </>
  )
}
