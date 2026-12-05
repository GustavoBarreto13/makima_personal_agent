// Editor compacto de UMA seção da nota de um item de agente (spec 080, fatia 3): é o campo "Resenha" da página do livro,
// só que o texto mora na nota do Caderno. Mesmo editor do Caderno (NoteEditor), com `@` (Komi) e `/` (outros agentes);
// `[[links]]` e #tags ficam para o Caderno. Grava sozinho (um pedido por vez); se o texto mudou em outro lugar, nada é
// sobrescrito: a versão digitada fica numa cópia no Caderno e o campo mostra o texto atual.

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from '../../../design/headless/toast'
import { NoteEditor, type CompletionData, type LivePreviewOptions, type NoteEditorHandle } from '../../../design/ui/note-editor'
import { refDeepLink } from '../../violet/lib/refs'
import { kurisuApi } from '../kurisuApi'
import type { ItemSection, RefProvider } from '../types'
import './sectionEditor.css'

type Status = 'saved' | 'dirty' | 'error'
const LABEL: Record<Status, string> = { saved: 'Salvo no Caderno', dirty: 'Salvando…', error: 'Não salvou' }

export interface SectionEditorProps {
  agent: string
  type: string
  id: string
  section: ItemSection
  /** AAAA-MM-DD, só para `sessao`. */
  date?: string
  label: string
  placeholder?: string
  /** A nota foi criada ou o texto gravou: a página pode recarregar o que depende dele. */
  onSaved?: (noteId: string) => void
  /** Conhece a nota (para "Abrir no Caderno") assim que ela existe. */
  onNote?: (noteId: string | null) => void
}

export function SectionEditor({ agent, type, id, section, date, label, placeholder, onSaved, onNote }: SectionEditorProps) {
  const navigate = useNavigate()
  const editorRef = useRef<NoteEditorHandle>(null)
  const [load, setLoad] = useState<'loading' | 'ok' | 'error'>('loading')
  const [initial, setInitial] = useState('')
  const [status, setStatus] = useState<Status>('saved')
  const [empty, setEmpty] = useState(true)   // o campo está vazio agora (a dica de preenchimento depende disso, não do texto inicial)
  const [tries, setTries] = useState(0)
  const hash = useRef('')
  const latest = useRef<string | null>(null)
  const inflight = useRef(false)
  const cb = useRef({ onSaved, onNote })
  cb.current = { onSaved, onNote }
  const key = `${agent}/${type}/${id}/${section}/${date ?? ''}`

  useEffect(() => {
    let alive = true
    setLoad('loading')
    kurisuApi.itemText(agent, type, id, section, date)
      .then((r) => {
        if (!alive) return
        hash.current = r.hash
        setInitial(r.text)
        setEmpty(!r.text.trim())
        setStatus('saved')
        setLoad('ok')
        cb.current.onNote?.(r.note_id)
      })
      .catch(() => { if (alive) setLoad('error') })
    return () => { alive = false }
  }, [agent, type, id, section, date, tries])

  const flush = useCallback(async () => {
    if (inflight.current) return
    inflight.current = true
    try {
      while (latest.current !== null) {
        const text = latest.current
        latest.current = null
        try {
          const r = await kurisuApi.putSection(agent, type, id, { section, date, text, base_hash: hash.current })
          hash.current = r.hash
          if (r.status === 'conflict') {
            latest.current = null
            editorRef.current?.replaceText(r.text)
            setEmpty(!r.text.trim())
            toast('O texto mudou em outro lugar. O que você escreveu ficou numa cópia no Caderno.', { tone: 'info' })
          } else {
            cb.current.onNote?.(r.note_id)
            cb.current.onSaved?.(r.note_id)
            r.warnings.forEach((w) => toast(w, { tone: 'info' }))
          }
          if (latest.current === null) setStatus('saved')
        } catch {
          latest.current = latest.current ?? text   // tenta de novo na próxima digitação
          setStatus('error')
          toast('Não foi possível salvar. Confira a conexão.', { tone: 'error' })
          break
        }
      }
    } finally { inflight.current = false }
  }, [agent, type, id, section, date])

  const onChange = useCallback((_: string, text: string) => { latest.current = text; setEmpty(!text.trim()); setStatus('dirty'); void flush() }, [flush])
  const onType = useCallback(() => setStatus((s) => (s === 'dirty' ? s : 'dirty')), [])

  // `@` e `/` com os mesmos provedores do Caderno e da Violet.
  const providers = useRef<Promise<RefProvider[]> | null>(null)
  const data = useMemo<CompletionData>(() => ({
    notes: () => [],
    tags: () => [],
    people: async (q) => (await kurisuApi.people(q)).people.map((p) => ({ id: p.id, name: p.name, hint: p.relationship ?? undefined })),
    agents: () => {
      if (!providers.current) providers.current = kurisuApi.refProviders().catch((e: unknown) => { providers.current = null; throw e })
      return providers.current
    },
    refs: async (a, q) => (await kurisuApi.refSearch(a, q)).results.map((r) => ({
      agent: r.agent, type: r.entity_type, id: r.entity_id, label: r.label, hint: r.sublabel ?? undefined,
    })),
  }), [])

  const preview = useMemo<LivePreviewOptions>(() => ({
    resolveNote: () => false,
    onOpenNote: () => toast('Abra a nota no Caderno para seguir esse link.', { tone: 'info' }),
    onTag: () => undefined,
    onOpenLink: (href) => { if (/^https?:\/\//i.test(href)) window.open(href, '_blank', 'noopener,noreferrer') },
    onOpenPerson: (pid) => navigate(`/people#pessoa/${encodeURIComponent(pid)}`),
    onOpenRef: (a, t, rid) => navigate(refDeepLink(a, t, rid)),
  }), [navigate])

  if (load === 'loading') return <div className="kr-sec" aria-busy="true"><div className="kr-sec-skel" /></div>
  if (load === 'error') {
    return (
      <div className="kr-sec kr-sec-fail" role="alert">
        <span>Não foi possível abrir o texto de “{label}”.</span>
        <button type="button" className="ds-btn ds-btn-ghost ds-btn-sm" onClick={() => setTries((n) => n + 1)}>Tentar de novo</button>
      </div>
    )
  }
  return (
    <div className="kr-sec" data-status={status}>
      <div className="kr-sec-doc" aria-label={label}>
        <NoteEditor
          ref={editorRef}
          key={key}
          noteId={key}
          initialText={initial}
          onChange={onChange}
          onType={onType}
          data={data}
          preview={preview}
          debounceMs={600}
          className="kr-sec-editor"
        />
        {empty && placeholder && status === 'saved' &&<span className="kr-sec-hint" aria-hidden="true">{placeholder}</span>}
      </div>
      <span className="kr-sec-status" role="status">{LABEL[status]}</span>
    </div>
  )
}
