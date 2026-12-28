// Peças da tela de receber (specs 093 e 099): a prévia, a escolha de uma nota e a leitura de fatura ou extrato.
// Usadas pela janela Enviar do Windows e pelo "Compartilhar com a Makima" do celular.

import { useEffect, useState } from 'react'
import { Button, Field, Input, LoadingState, Select, toast } from '../design'
import { kurisuApi } from '../pages/kurisu/kurisuApi'
import type { Note, QuickHit } from '../pages/kurisu/types'
import { entradasApi, type ImportResult } from '../pages/nami/entradasApi'
import { friendly } from '../pages/nami/lib/errors'
import { namiApi } from '../pages/nami/namiApi'
import { leftOut, summary } from '../pages/nami/screens/Import'
import type { Incoming } from './incoming'

/** Quanto do texto cabe na prévia. */
const PREVIEW_CHARS = 1500

/** Desfaz o acréscimo. Se a nota já mudou depois, não mexe: apagaria o que a pessoa escreveu. */
export async function takeBack(before: Note, saved: Note) {
  try {
    const now = await kurisuApi.get(before.id)
    if (now.content_hash !== saved.content_hash) { toast('A nota já mudou depois. Abra o histórico dela para voltar.', { tone: 'error' }); return }
    await kurisuApi.saveText(before.id, before.body_md, now.content_hash)
    toast('Desfeito.')
  } catch { toast('Não deu para desfazer agora. O histórico da nota guarda a versão anterior.', { tone: 'error' }) }
}

/** Mostra o conteúdo como ele é, lido do próprio computador. */
export function Preview({ item, stored = false }: { item: Incoming; stored?: boolean }) {
  const [url, setUrl] = useState('')
  useEffect(() => {
    if (item.kind !== 'image' && item.kind !== 'pdf') return
    const made = URL.createObjectURL(item.file)
    setUrl(made)
    return () => URL.revokeObjectURL(made)
  }, [item])
  // Texto e link não têm arquivo de origem: o que aparece é o próprio conteúdo.
  const size = item.file.size < 1024 * 1024 ? `${Math.max(1, Math.round(item.file.size / 1024))} KB` : `${(item.file.size / 1024 / 1024).toFixed(1).replace('.', ',')} MB`
  return (
    <figure className="in-preview">
      {item.kind === 'image' && url && <img src={url} alt="Prévia da imagem" />}
      {item.kind === 'pdf' && url && <iframe src={url} title="Prévia do PDF" />}
      {(item.kind === 'text' || item.kind === 'bank') && item.text && <pre tabIndex={0}>{item.text.slice(0, PREVIEW_CHARS)}{item.text.length > PREVIEW_CHARS && '\n…'}</pre>}
      {item.kind === 'link' && <p className="in-link">{item.url}</p>}
      <figcaption>{item.source || (item.pasted && item.kind === 'text' ? 'Texto colado' : `${item.file.name}, ${size}`)}{!stored && '. Ainda não foi enviado.'}</figcaption>
    </figure>
  )
}

/** Escolhe uma nota que já existe: as recentes, ou pelo nome. */
export function PickNote({ onPick, disabled }: { onPick: (id: string) => void; disabled: boolean }) {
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
      {hits === null && <p className="in-error" role="alert">Não consegui buscar as notas agora.</p>}
      {hits?.length === 0 && <p className="qk-hint">Nenhuma nota com esse nome.</p>}
      {hits?.map((n) => <button type="button" className="qk-go" key={n.id} disabled={disabled} onClick={() => onPick(n.id)}><span className="qk-tx"><b>{n.title}</b><small>{n.path.split('/').slice(0, -1).join(' / ')}</small></span></button>)}
    </>
  )
}

/** Fatura ou extrato: a mesma leitura da tela Importar da Nami. Só grava depois da prévia. */
export function Bank({ file, onDone }: { file: File; onDone: () => void }) {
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
  if (options === null) return <p className="in-error" role="alert">Não consegui abrir a Nami agora. Volte e tente de novo.</p>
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
      {error && <p className="in-error" role="alert">{error}</p>}
      {preview && <p role="status"><b>{news ? summary(preview) : 'Tudo isso já estava na Nami.'}</b>{preview.fora > 0 && <> Fica de fora: {leftOut(preview)}.</>}</p>}
      {preview
        ? news > 0 && <Button variant="primary" disabled={busy} onClick={() => void send(true)}>{busy ? 'Importando…' : 'Pôr em Pra conferir'}</Button>
        : <Button variant="primary" disabled={busy || !source} onClick={() => void send(false)}>{busy ? 'Lendo…' : 'Ver o que vai entrar'}</Button>}
    </>
  )
}
