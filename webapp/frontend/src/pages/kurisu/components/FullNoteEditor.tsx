// A nota inteira de um item de agente, dentro da página do próprio item (spec 080, fatia 7c): tudo que está na nota —
// parágrafos soltos, seções que o agente não conhece, os cartões — fica visível e editável aqui, sem precisar abrir o
// Caderno. É o mesmo editor da nota (cartões arrastáveis incluídos); grava com o mesmo motor de gravação do Caderno.
// Vem em bloco à parte (lazy), como o SectionEditor: o editor não entra no bundle principal.

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, EmptyState, ErrorState, LoadingState } from '../../../design'
import type { CardKey } from '../../../design/core/noteBlocks'
import { toast } from '../../../design/headless/toast'
import { NoteEditor, type NoteEditorHandle } from '../../../design/ui/note-editor'
import { openInMain, windowName } from '../../../native/desktop'
import { kurisuApi } from '../kurisuApi'
import { announceItemNote, onItemNoteChanged } from '../lib/itemNoteSync'
import { validateFrontmatterSource } from '../lib/frontmatter'
import { isDrawingNote } from '../lib/excalidrawMd'
import { sha256Hex } from '../lib/hash'
import { NoteSaver } from '../lib/saver'
import type { Note } from '../types'
import { CardDialog } from './CardDialog'
import { useNoteCompletion } from './useNoteCompletion'
import './sectionEditor.css'

// Estado do salvamento mostrado ao lado do editor: salvo, salvando (há texto pendente) ou erro.
type Status = 'saved' | 'dirty' | 'error'
const LABEL: Record<Status, string> = { saved: 'Salvo no Caderno', dirty: 'Salvando…', error: 'Não salvou' }
// Identifica ESTE editor nos avisos entre editores da mesma nota, para ele não reagir ao próprio salvamento.
const ME = 'full'

// Abre (ou cria) a nota do item e a edita inteira; grava sozinho com atraso (debounce) pelo NoteSaver.
// Com `only`, `id` é uma nota comum do Caderno (mini janela do programa do Windows), e não o item de um agente.
export function FullNoteEditor({ agent, type, id, only }: { agent: string; type: string; id: string; only?: boolean }) {
  const editorRef = useRef<NoteEditorHandle>(null)
  const [note, setNote] = useState<Note | null>(null)
  const [load, setLoad] = useState<'loading' | 'ok' | 'error'>('loading')
  const [status, setStatus] = useState<Status>('saved')
  const [card, setCard] = useState<{ key: CardKey; inner: string } | null>(null)
  const [tries, setTries] = useState(0)
  // Escreveram na mesma nota em dois lugares: o que foi escrito aqui está nesta cópia.
  const [copy, setCopy] = useState<string | null>(null)
  const navigate = useNavigate()
  const { data, preview } = useNoteCompletion()
  // Cartões (callouts) abrem num diálogo próprio; useMemo mantém a mesma referência para o editor não recriar.
  const cards = useMemo(() => ({ onEdit: (key: CardKey, inner: string) => setCard({ key, inner }) }), [])

  const saver = useMemo(() => new NoteSaver({
    save: (nid, text, base) => kurisuApi.saveText(nid, text, base),
    hash: sha256Hex,
    validate: validateFrontmatterSource,
    // O que ainda está no debounce do editor também conta como texto da nota.
    latest: () => editorRef.current?.getText() ?? null,
    // Resultado de cada tentativa de salvar: ok/fila → "salvo"; conflito → mostra a versão do servidor; senão erro.
    onOutcome: (nid, o) => {
      if (o.kind === 'saved' || o.kind === 'queued') {
        setStatus('saved')
        if (o.kind === 'saved') announceItemNote(agent, type, id, ME)
      } else if (o.kind === 'conflict') {
        editorRef.current?.replaceText(o.note.body_md)
        setStatus('saved')
        setCopy(o.copy.id)
      } else if (o.kind === 'error') {
        setStatus('error')
        const text = editorRef.current?.getText()
        const problem = text ? validateFrontmatterSource(saver.acceptedText(nid) ?? '', text) : undefined
        toast(problem ?? 'Não foi possível salvar. Confira a conexão.', { tone: 'error' })
      } else setStatus('saved')
    },
  }), [agent, type, id])

  useEffect(() => {
    let alive = true
    setLoad('loading')
    ;(only ? kurisuApi.get(id).then((n) => ({ note: n })) : kurisuApi.openItemNote(agent, type, id))
      .then((r) => {
        if (!alive) return
        saver.open(r.note.id, r.note.body_md, r.note.content_hash)
        setNote(r.note)
        setLoad('ok')
      })
      .catch(() => { if (alive) setLoad('error') })
    return () => { alive = false }
  }, [agent, type, id, only, saver, tries])

  // (efeito) O campo de seção gravou: traz o texto novo para cá (se não há nada digitado aqui ainda).
  // Voltar a esta janela faz o mesmo: a nota pode ter mudado em outra janela ou no celular.
  useEffect(() => {
    if (!note) return
    const current = note
    const refresh = () => {
      const rev = saver.rev(current.id)
      void kurisuApi.get(current.id).then((fresh) => {
        // Quem digitou aqui enquanto a nota vinha fica com o próprio texto.
        if (saver.reconcile(fresh.id, fresh.body_md, fresh.content_hash, editorRef.current?.getText() ?? null, rev) === 'keep') return
        if (editorRef.current?.getText() !== fresh.body_md) editorRef.current?.replaceText(fresh.body_md)
      }).catch(() => undefined)
    }
    window.addEventListener('focus', refresh)
    const stop = onItemNoteChanged(agent, type, id, ME, refresh)
    return () => { window.removeEventListener('focus', refresh); stop() }
  }, [agent, type, id, note, saver])

  // Chamado pelo editor a cada pausa na digitação (debounce); entrega o texto ao saver.
  const onChange = useCallback((nid: string, text: string) => { void saver.submit(nid, text) }, [saver])
  // Ao digitar, marca "Salvando…" na hora, antes do debounce terminar.
  const onType = useCallback(() => setStatus((s) => (s === 'dirty' ? s : 'dirty')), [])

  if (load === 'loading') return <LoadingState />
  if (only && note && isDrawingNote(note.body_md)) return <EmptyState icon="notebook" title="Esta nota é um desenho" hint="Abra no Caderno para ver e editar." />
  if (load === 'error' || !note) return <ErrorState onRetry={() => setTries((n) => n + 1)} />
  return (
    <div className="kr-sec kr-full" data-status={status}>
      {copy && (
        <div className="kr-banner" role="alert">
          <p>A nota mudou em outro lugar. O que você escreveu está guardado numa cópia; aqui voltou a versão mais recente.</p>
          <Button size="sm" onClick={() => {
            const to = `/kurisu/nota/${copy}`
            setCopy(null)
            if (windowName().startsWith('mini-')) openInMain(to).catch(() => toast('Não consegui abrir a Makima.', { tone: 'error' }))
            else navigate(to)
          }}>Abrir a cópia</Button>
          <Button size="sm" variant="ghost" onClick={() => setCopy(null)}>Agora não</Button>
        </div>
      )}
      <div className="kr-sec-doc" aria-label="Nota completa">
        <NoteEditor
          ref={editorRef}
          noteId={note.id}
          initialText={note.body_md}
          onChange={onChange}
          onType={onType}
          data={data}
          preview={preview}
          cards={cards}
          debounceMs={900}
          className="kr-sec-editor"
        />
      </div>
      <span className="kr-sec-status" role="status">{LABEL[status]}</span>
      {card && (
        <CardDialog noteId={note.id} cardKey={card.key} inner={card.inner} data={data} preview={preview} font="sans" onClose={() => setCard(null)}
          onSave={(content) => { if (!editorRef.current?.replaceCard(card.key, content)) toast('Esse cartão não está mais na nota.', { tone: 'error' }) }} />
      )}
    </div>
  )
}
