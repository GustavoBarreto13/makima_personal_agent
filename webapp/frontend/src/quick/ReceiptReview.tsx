// Recibo (spec 099, história 4): a foto é lida no aparelho, os campos aparecem para conferir e só a pessoa salva.
// O que o leitor não teve certeza fica vazio.

import { useEffect, useRef, useState } from 'react'
import { Button, Img, SettingRow, Toggle, fmtMoney, fmtRelative, toast, todayISO } from '../design'
import { cleanImage } from '../media/prepareImage'
import { PhotoButtons } from '../media/PhotoPicker'
import { canScan, cleanShots, readText } from '../native/scanner'
import { kurisuApi } from '../pages/kurisu/kurisuApi'
import { friendly, newId, saveCapture } from './actions'
import { draftOf, fieldsOf, missingOf, type Draft, type Hand } from './model'
import { quickApi, type SimilarSpend } from './quickApi'
import { Review } from './Review'
import type { Preview } from './types'
import type { EditField } from './useCapture'
import './quick.css'

export function ReceiptReview({ onDone }: { onDone: () => void }) {
  const [photo, setPhoto] = useState<{ file: File; url: string } | null>(null)
  const [draft, setDraft] = useState<Draft | null>(null)
  const [options, setOptions] = useState<Preview['options']>({ categories: [], accounts: [] })
  const [editing, setEditing] = useState<EditField | null>(null)
  const [busy, setBusy] = useState<'' | 'reading' | 'saving'>('')
  const [error, setError] = useState('')
  const [similar, setSimilar] = useState<SimilarSpend | null>(null)
  const [keep, setKeep] = useState(false)
  const id = useRef(newId())
  // Ao salvar ou cancelar, a foto temporária da câmera sai do aparelho.
  const since = useRef(Date.now())
  useEffect(() => () => cleanShots(since.current), [])
  useEffect(() => () => { if (photo) URL.revokeObjectURL(photo.url) }, [photo])

  const read = async (file: File) => {
    setBusy('reading'); setError(''); setSimilar(null)
    try {
      const clean = await cleanImage(file)
      setPhoto({ file: clean, url: URL.createObjectURL(clean) })
      // Sem leitor, ou se ele falhar, os campos nascem vazios para digitar olhando a foto.
      const text = await readText(clean).catch(() => '')
      const found = await quickApi.receipt(text)
      // A loja passa pela mesma prévia do Registrar: ela já conhece a categoria e a conta de costume.
      const known = await quickApi.parse(`/gasto ${found.amount ? String(found.amount).replace('.', ',') : ''} ${found.store}`.trim())
      setOptions(known.options)
      setDraft({ ...draftOf(known, found.store, { kind: 'expense' }), title: found.store, valor: found.amount, data: found.date ?? '' })
    } catch (e) { setError(friendly(e, e instanceof Error ? e.message : 'Não consegui ler agora.')) } finally { setBusy('') }
  }

  const patch = (p: Hand) => { setDraft((d) => d && { ...d, ...p }); setError(''); setSimilar(null) }

  const save = async (sure = false) => {
    if (!draft || busy) return
    const missing = missingOf(draft, options.accounts.length)
    if (missing) { setError(missing.ask); if (missing.field !== 'body') setEditing(missing.field); return }
    if (!draft.title.trim()) { setError('Onde foi?'); setEditing('title'); return }
    setBusy('saving'); setError('')
    try {
      if (!sure) {
        const same = await quickApi.similar(draft.title, draft.valor!, draft.data || todayISO()).catch(() => null)
        if (same) { setSimilar(same); return }
      }
      await saveCapture(id.current, { kind: 'expense', fields: fieldsOf(draft), person_ids: [] })
      if (keep && photo) await store(photo.file, draft).catch(() => toast('O gasto foi salvo, mas a foto não. Ela pode ser enviada de novo pelo Registrar.', { tone: 'error' }))
      onDone()
    } catch (e) { setError(friendly(e, 'Não deu para salvar agora. Tente de novo.')) } finally { setBusy('') }
  }

  if (!draft) return (
    <div className="md-pick">
      <div className="md-row"><PhotoButtons disabled={!!busy} onFiles={([f]) => void read(f)} /></div>
      <p className="md-hint" role="status">{busy ? 'Lendo o recibo…' : canScan() ? 'A leitura é feita no aparelho. Nada é lançado antes de você conferir.' : 'Aqui a foto não é lida: você confere e digita os campos.'}</p>
      {error && <p className="qk-hint qk-err" role="alert">{error}</p>}
    </div>
  )
  return (
    <div className="md-pick">
      {photo && <Img src={photo.url} alt="Foto do recibo" className="md-receipt" />}
      <Review draft={draft} patch={patch} options={options} editing={editing} setEditing={setEditing} lockKind />
      {!draft.data && <p className="md-hint">Não vi a data. Se deixar assim, vale hoje.</p>}
      <SettingRow title="Guardar a foto em uma nota" help="Sem isto, a foto é apagada ao salvar."><Toggle label="Guardar a foto em uma nota" checked={keep} onChange={setKeep} /></SettingRow>
      {error && <p className="qk-hint qk-err" role="alert">{error}</p>}
      {similar ? (
        <div className="qk-ask" role="group" aria-label="Gasto parecido">
          <p className="qk-say" role="status">Já existe {similar.name}, {fmtMoney(similar.valor)}, {fmtRelative(similar.data)}. É o mesmo gasto?</p>
          <div className="md-row"><Button onClick={onDone}>É o mesmo</Button><Button variant="primary" onClick={() => void save(true)}>É outro, salvar</Button></div>
        </div>
      ) : <Button variant="primary" icon="check" disabled={!!busy} onClick={() => void save()}>{busy === 'saving' ? 'Salvando…' : 'Salvar gasto'}</Button>}
    </div>
  )
}

/** Nota com a foto do recibo, com a própria volta. */
async function store(file: File, d: Draft) {
  const { path } = await kurisuApi.uploadAttachment(file)
  const title = `Recibo ${d.title}`
  const { note } = await kurisuApi.create({ title, folder: '', body: `# ${title}\n\n![[${path}]]\n` })
  toast('Foto guardada em uma nota', { undo: () => void kurisuApi.remove(note.id).then(() => toast('A nota foi para a lixeira.'), () => toast('Não deu para desfazer agora.', { tone: 'error' })) })
}
