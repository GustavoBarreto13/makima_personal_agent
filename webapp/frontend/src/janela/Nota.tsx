// Nota em janela pequena: o mesmo editor do Caderno, com o mesmo salvamento automático.

import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, ErrorState, Icon, LoadingState, toast } from '../design'
import { FullNoteEditor } from '../pages/kurisu/components/FullNoteEditor'
import { kurisuApi } from '../pages/kurisu/kurisuApi'
import type { NoteSummary } from '../pages/kurisu/types'
import '../pages/kurisu/kurisu.css'
import '../quick/quick.css'
import { keepPlace, lastPlace } from './lastPlace'

const FEW = 8

export function Nota({ id }: { id?: string }) {
  const navigate = useNavigate()
  // Reabrir a janela volta à última nota. O botão "Outras notas" leva à lista (e esquece a nota).
  const [last] = useState(() => (id ? null : lastPlace('nota')))
  useEffect(() => { if (id) keepPlace('nota', id); else if (last) navigate(`/janela/nota/${last}`, { replace: true }) }, [id, last, navigate])
  if (last) return <LoadingState />
  if (!id) return <Choose />
  return (
    <div className="jn-note">
      <Button size="sm" variant="ghost" icon="back" onClick={() => { keepPlace('nota', undefined); navigate('/janela/nota') }}>Outras notas</Button>
      <FullNoteEditor agent="kurisu" type="nota" id={id} only />
    </div>
  )
}

/** Últimas notas e "Nova nota". */
function Choose() {
  const navigate = useNavigate()
  const [notes, setNotes] = useState<NoteSummary[] | null>()
  const [busy, setBusy] = useState(false)
  const load = () => { setNotes(undefined); kurisuApi.list({ kind: 'all' }, FEW).then((r) => setNotes(r.items), () => setNotes(null)) }
  useEffect(load, [])
  const open = (id: string) => navigate(`/janela/nota/${id}`)
  const create = async () => {
    setBusy(true)
    try {
      const { note } = await kurisuApi.create({})
      open(note.id)
      toast('Nota criada', { undo: () => void kurisuApi.remove(note.id).then(() => { keepPlace('nota', undefined); navigate('/janela/nota') }, () => toast('Não deu para desfazer agora.', { tone: 'error' })) })
    } catch { toast('Não deu para criar a nota agora.', { tone: 'error' }) } finally { setBusy(false) }
  }
  return (
    <div className="jn-note">
      <Button variant="primary" icon="note-add" disabled={busy} onClick={() => void create()}>Nova nota</Button>
      {notes === undefined && <LoadingState variant="row" count={4} />}
      {notes === null && <ErrorState onRetry={load} />}
      {notes?.map((n) => <button type="button" className="qk-go" key={n.id} onClick={() => open(n.id)}><span className="qk-lead"><Icon name="notebook" size={18} /></span><span className="qk-tx"><b>{n.title}</b></span></button>)}
    </div>
  )
}
