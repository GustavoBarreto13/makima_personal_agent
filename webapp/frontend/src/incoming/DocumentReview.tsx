// Documento (spec 099, história 5): várias páginas viram um PDF no próprio aparelho, com ordem, repetição e conferência.
// Saúde usa a câmera comum (nada passa pelo leitor do Google) e vai para a pasta Privado.

import { useEffect, useRef, useState } from 'react'
import { Button, Field, Input, Select, SettingRow, Toggle, toast } from '../design'
import { cleanImage } from '../media/prepareImage'
import { PhotoButtons, PhotoStrip } from '../media/PhotoPicker'
import { photosToPdf } from '../media/pdf'
import { canScan, cleanShots, scanPages } from '../native/scanner'
import { kurisuApi } from '../pages/kurisu/kurisuApi'
import type { Trip } from '../pages/yato/types'
import { isProtected } from '../native/protection'
import { yatoApi } from '../pages/yato/yatoApi'
import { friendly } from '../quick/actions'
import { looksHealth } from './incoming'
import { PRIVATE_FOLDER } from './Review'
import './incoming.css'

const MAX_PAGES = 20

export function DocumentReview({ onDone }: { onDone: () => void }) {
  const [pages, setPages] = useState<File[]>([])
  const [name, setName] = useState('')
  const [health, setHealth] = useState(false)
  const [trips, setTrips] = useState<Trip[]>([])
  const [trip, setTrip] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [size, setSize] = useState('')
  const since = useRef(Date.now())
  useEffect(() => () => cleanShots(since.current), [])
  // Sem viagens (ou sem internet), a escolha simplesmente não aparece.
  // Com o Yato protegido, a lista de viagens não aparece fora dele.
  useEffect(() => { if (!isProtected('yato')) yatoApi.listTrips({ status: 'planejando,confirmada,em_curso' }).then((r) => setTrips(r.trips), () => {}) }, [])
  const left = MAX_PAGES - pages.length
  const add = async (files: File[]) => {
    setError('')
    // JPEG sem os dados da câmera: é também o formato que o PDF aceita.
    try { const ready = await Promise.all(files.map((f) => cleanImage(f, undefined, true))); setPages((p) => [...p, ...ready].slice(0, MAX_PAGES)) }
    catch (e) { setError(e instanceof Error ? e.message : 'Não consegui preparar uma das páginas.') }
  }
  const scan = async () => { try { await add(await scanPages(left)) } catch (e) { setError(e instanceof Error ? e.message : 'O digitalizador não abriu. Use a câmera.') } }
  useEffect(() => {
    if (!pages.length) { setSize(''); return }
    const kb = pages.reduce((n, p) => n + p.size, 0) / 1024
    setSize(`${pages.length === 1 ? '1 página' : `${pages.length} páginas`}, ${kb < 1024 ? `${Math.max(1, Math.round(kb))} KB` : `${(kb / 1024).toFixed(1).replace('.', ',')} MB`}`)
  }, [pages])

  const pdf = () => photosToPdf(pages, name.trim() || 'Documento')
  const check = async () => {
    try {
      const url = URL.createObjectURL(await pdf())
      window.open(url, '_blank')
      setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (e) { setError(friendly(e, 'Não consegui montar o PDF.')) }
  }

  const save = async () => {
    if (busy) return
    setBusy(true); setError('')
    const title = name.trim() || 'Documento'
    try {
      const { path } = await kurisuApi.uploadAttachment(await pdf(), health)
      const { note } = await kurisuApi.create({ title, folder: health ? PRIVATE_FOLDER : '', body: `# ${title}\n\n![[${path}]]\n` })
      const chosen = health ? undefined : trips.find((t) => t.id === trip)
      let unlink: (() => Promise<unknown>) | undefined
      if (chosen) {
        const r = await yatoApi.updateTrip(chosen.id, { notes: [chosen.notes?.trim(), `[${title.replace(/[[\]]/g, '')}](/kurisu/nota/${note.id})`].filter(Boolean).join('\n') }).catch(() => null)
        if (r?.status === 'ok') unlink = () => yatoApi.undo(chosen.id, r.previous)
        else toast('O documento está no Caderno, mas não entrou na viagem.', { tone: 'error' })
      }
      onDone()
      toast(unlink ? 'Documento guardado na viagem' : health ? 'Documento guardado na pasta Privado' : 'Documento guardado', {
        tone: 'success',
        undo: () => void (async () => { await unlink?.(); await kurisuApi.remove(note.id) })().then(() => toast('Desfeito. A nota foi para a lixeira.'), () => toast('Não deu para desfazer agora. O documento está no Caderno.', { tone: 'error' })),
      })
    } catch (e) { setError(friendly(e, 'Não consegui guardar agora. As páginas continuam aqui.')) } finally { setBusy(false) }
  }

  return (
    <div className="md-pick">
      <SettingRow title="É assunto de saúde" help="Vai para a pasta Privado, e nada passa pelo leitor do Google.">
        <Toggle label="É assunto de saúde" checked={health} onChange={setHealth} />
      </SettingRow>
      <PhotoStrip files={pages} onChange={setPages} />
      {left > 0 && <div className="md-row">
        {canScan() && !health && <Button icon="scan" variant={pages.length ? undefined : 'primary'} disabled={busy} onClick={() => void scan()}>{pages.length ? 'Mais páginas' : 'Digitalizar'}</Button>}
        <PhotoButtons max={Math.min(10, left)} disabled={busy} onFiles={(f) => void add(f)} />
      </div>}
      {pages.length > 0 && <>
        <div className="md-row"><p className="md-hint" role="status">{size}</p><Button size="sm" variant="ghost" icon="files" onClick={() => void check()}>Ver o PDF</Button></div>
        <Field label="Nome">{(a) => <Input {...a} value={name} maxLength={200} placeholder="Documento" onChange={(e) => { setName(e.target.value); if (looksHealth(e.target.value)) setHealth(true) }} />}</Field>
        {!health && trips.length > 0 && <Field label="Viagem" hint="Opcional.">{(a) => (
          <Select {...a} value={trip} onChange={(e) => setTrip(e.target.value)}>
            <option value="">Nenhuma</option>
            {trips.map((t) => <option key={t.id} value={t.id}>{t.title || t.city}</option>)}
          </Select>
        )}</Field>}
        <Button variant="primary" icon="check" disabled={busy} onClick={() => void save()}>{busy ? 'Guardando…' : 'Guardar documento'}</Button>
      </>}
      {error && <p className="in-error" role="alert">{error}</p>}
    </div>
  )
}
