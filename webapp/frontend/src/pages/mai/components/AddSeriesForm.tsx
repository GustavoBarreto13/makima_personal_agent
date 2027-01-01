// Adicionar série: busca no TMDB enquanto digita, com a situação inicial escolhida na mesma janela.

import { useEffect, useState } from 'react'
import { Button, Field, Icon, Img, Input, Modal, Select } from '../../../design'
import { toast } from '../../../design/headless/toast'
import { useMai } from '../context'
import { STATUS, STATUS_ORDER } from '../lib/status'
import { maiApi } from '../maiApi'
import type { MaiStatus, SearchResult } from '../types'

/** `thenLog`: veio do formulário de sessão; depois de adicionar, volta a ele com a série escolhida. */
export function AddSeriesForm({ initialTitle, thenLog, onAdded, onClose }: { initialTitle: string; thenLog: boolean; onAdded: (id: string) => void; onClose: () => void }) {
  const mai = useMai()
  const [query, setQuery] = useState(initialTitle)
  const [status, setStatus] = useState<MaiStatus>(thenLog ? 'assistindo' : 'quero_assistir')
  const [found, setFound] = useState<{ q: string; results: SearchResult[] | null }>({ q: '', results: [] })
  const [adding, setAdding] = useState(false)
  const q = query.trim()

  // Meio segundo depois da última tecla; `live` descarta a resposta de uma busca que já mudou.
  useEffect(() => {
    if (q.length < 2) return
    let live = true
    const t = setTimeout(() => {
      maiApi.search(q).then((results) => { if (live) setFound({ q, results }) }).catch(() => { if (live) setFound({ q, results: null }) })
    }, 500)
    return () => { live = false; clearTimeout(t) }
  }, [q])

  const add = async (title: string, r?: SearchResult) => {
    if (r?.in_catalog && r.catalog_id) { onAdded(r.catalog_id); return }
    setAdding(true)
    try {
      const { series_id: id, restored, already_exists: existed } = await maiApi.add({ tmdb_id: r?.tmdb_id, title, status })
      mai.reload()
      const done = existed ? `${title} já estava no catálogo` : restored ? `${title} voltou ao catálogo com o histórico` : `${title} entrou no catálogo`
      // Desfazer remove a série. Se ela já estava no catálogo, nada mudou aqui, e remover apagaria algo que a pessoa já tinha.
      toast(done, { tone: 'success', undo: id && !existed ? () => { void maiApi.remove(id).then(() => { mai.reload(); mai.goto('catalog') }).catch(() => toast('Não foi possível desfazer.', { tone: 'error' })) } : undefined })
      if (id) onAdded(id); else onClose()
    } catch (e) { toast(e instanceof Error ? e.message : 'Não foi possível adicionar a série.', { tone: 'error' }); setAdding(false) }
  }

  const results = found.q === q ? found.results : undefined // undefined = ainda buscando
  return (
    <Modal title="Adicionar série" size="lg" dirty={false} onClose={onClose} footer={<Button onClick={onClose}>Fechar</Button>}>
      <div className="ds-stack">
        <div className="ds-cols2">
          <Field label="Título">{(a) => <Input {...a} value={query} autoFocus autoComplete="off" placeholder="Ex.: Ruptura" onChange={(e) => setQuery(e.target.value)} />}</Field>
          <Field label="Situação">{(a) => <Select {...a} value={status} onChange={(e) => setStatus(e.target.value as MaiStatus)}>{STATUS_ORDER.map((s) => <option key={s} value={s}>{STATUS[s].label}</option>)}</Select>}</Field>
        </div>
        <div className="ds-list" aria-busy={q.length >= 2 && results === undefined}>
          {q.length < 2 && <p className="ds-hint">Digite pelo menos 2 letras.</p>}
          {q.length >= 2 && results === undefined && <p className="ds-hint">Buscando…</p>}
          {q.length >= 2 && results?.map((r) => (
            <button key={r.tmdb_id} type="button" className="ds-lrow" disabled={adding} onClick={() => void add(r.title, r)}>
              <Img src={r.poster_url} ratio="poster" size="mini" className="ma-mini" fallback={<Icon name="series" size={16} />} />
              <span className="ds-t"><b>{r.title}</b><span>{[r.title_original !== r.title ? r.title_original : null, r.first_air_date?.slice(0, 4), r.network].filter(Boolean).join(' · ')}</span></span>
              {r.in_catalog ? <span className="ds-hint">No catálogo</span> : <Icon name="add" size={16} />}
            </button>
          ))}
          {/* Sem resposta ou sem resultado, ainda dá para guardar só o título. */}
          {q.length >= 2 && (results === null || results?.length === 0) && (
            <>
              <p className="ds-hint">{results === null ? 'A busca não respondeu.' : 'Nada com esse título.'}</p>
              <Button icon="add" disabled={adding} onClick={() => void add(q)}>Adicionar só com o título</Button>
            </>
          )}
        </div>
      </div>
    </Modal>
  )
}
