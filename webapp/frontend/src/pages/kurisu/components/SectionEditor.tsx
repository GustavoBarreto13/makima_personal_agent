// Editor compacto de UMA seção da nota de um item de agente (spec 080, fatia 3): é o campo "Resenha" da página do livro,
// só que o texto mora na nota do Caderno. Mesmo editor do Caderno (NoteEditor), com `@` (Komi) e `/` (outros agentes);
// `[[links]]` e #tags ficam para o Caderno. Grava sozinho (um pedido por vez); se o texto mudou em outro lugar, nada é
// sobrescrito: a versão digitada fica numa cópia no Caderno e o campo mostra o texto atual.

import { useCallback, useEffect, useRef, useState } from 'react'
import { toast } from '../../../design/headless/toast'
import { NoteEditor, type NoteEditorHandle } from '../../../design/ui/note-editor'
import { kurisuApi } from '../kurisuApi'
import { announceItemNote, onItemNoteChanged } from '../lib/itemNoteSync'
import type { ItemSection } from '../types'
import { useNoteCompletion } from './useNoteCompletion'
import './sectionEditor.css'

// Estado de persistência da seção sendo editada.
type Status = 'saved' | 'dirty' | 'error'
// Rótulos de status exibidos ao usuário no rodapé do editor.
const LABEL: Record<Status, string> = { saved: 'Salvo no Caderno', dirty: 'Salvando…', error: 'Não salvou' }

// Propriedades do componente SectionEditor.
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

// Editor de uma seção específica da nota vinculada a um item de agente.
export function SectionEditor({ agent, type, id, section, date, label, placeholder, onSaved, onNote }: SectionEditorProps) {
  const editorRef = useRef<NoteEditorHandle>(null)
  const [load, setLoad] = useState<'loading' | 'ok' | 'error'>('loading')
  const [initial, setInitial] = useState('')
  const [status, setStatus] = useState<Status>('saved')
  const [empty, setEmpty] = useState(true)   // o campo está vazio agora (a dica de preenchimento depende disso, não do texto inicial)
  const [tries, setTries] = useState(0)
  const hash = useRef('')
  const latest = useRef<string | null>(null)
  const inflight = useRef(false)
  // Último texto que veio do servidor ou chegou a ele: se o editor mostra outro, há algo digitado ainda por enviar.
  const synced = useRef('')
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
        synced.current = r.text
        setInitial(r.text)
        setEmpty(!r.text.trim())
        setStatus('saved')
        setLoad('ok')
        cb.current.onNote?.(r.note_id)
      })
      .catch(() => { if (alive) setLoad('error') })
    return () => { alive = false }
  }, [agent, type, id, section, date, tries])

  // A "Nota completa" da mesma página gravou: traz o texto novo para cá, em silêncio, se aqui não há nada por enviar.
  useEffect(() => onItemNoteChanged(agent, type, id, 'section', () => {
    const busy = () => inflight.current || latest.current !== null || (editorRef.current?.getText() ?? synced.current) !== synced.current
    if (busy()) return
    kurisuApi.itemText(agent, type, id, section, date).then((r) => {
      if (busy()) return
      hash.current = r.hash
      synced.current = r.text
      if (editorRef.current?.getText() !== r.text) { editorRef.current?.replaceText(r.text); setEmpty(!r.text.trim()) }
    }).catch(() => undefined)
  }), [agent, type, id, section, date])

  // Envia a versão mais recente do texto ao servidor, um pedido por vez.
  const flush = useCallback(async () => {
    if (inflight.current) return
    inflight.current = true
    try {
      while (latest.current !== null) {
        const text = latest.current
        latest.current = null
        try {
          const r = await kurisuApi.putSection(agent, type, id, { section, date, text, base_hash: hash.current })
          if (r.status === 'conflict') {
            // Digitou mais durante o envio: vai de novo com o hash antigo, e o servidor guarda tudo em outra cópia.
            const now = editorRef.current?.getText() ?? latest.current
            if (now !== null && now !== text) { latest.current = now; continue }
            hash.current = r.hash
            synced.current = r.text
            latest.current = null
            editorRef.current?.replaceText(r.text)
            setEmpty(!r.text.trim())
            toast('O texto mudou em outro lugar. O que você escreveu ficou numa cópia no Caderno.', { tone: 'info' })
          } else {
            hash.current = r.hash
            synced.current = text
            cb.current.onNote?.(r.note_id)
            cb.current.onSaved?.(r.note_id)
            announceItemNote(agent, type, id, 'section')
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

  // Agenda a gravação do texto após debounce do editor.
  const onChange = useCallback((_: string, text: string) => { latest.current = text; setEmpty(!text.trim()); setStatus('dirty'); void flush() }, [flush])
  // Marca o editor como alterado assim que o usuário começa a digitar.
  const onType = useCallback(() => setStatus((s) => (s === 'dirty' ? s : 'dirty')), [])

  const { data, preview } = useNoteCompletion()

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
      <div
        className="kr-sec-doc" aria-label={label}
        // Clicar no vazio do cartão (abaixo da última linha) leva o cursor ao fim, como num campo de texto comum.
        onMouseDown={(e) => { if (e.target === e.currentTarget || (e.target as HTMLElement).classList.contains('ds-note-doc')) { e.preventDefault(); editorRef.current?.focus(true) } }}
      >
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
