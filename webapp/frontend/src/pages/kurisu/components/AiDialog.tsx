// Sugestões da IA para uma nota (spec 080, fatia 6): resumir, sugerir links, sugerir tags, extrair tarefas.
// A IA só PROPÕE: nada é gravado até o usuário aceitar. O servidor revalida tudo no aceite.

import { useEffect, useState } from 'react'
import { Button, ErrorState, Field, LoadingState, Textarea } from '../../../design'
import { toast } from '../../../design/headless/toast'
import { kurisuApi } from '../kurisuApi'
import { AI_LABEL } from '../lib/ask'
import { ReplyFrame } from './panel/ReplyFrame'
import type { AiAction, AiProposal, Note } from '../types'

// Mensagem de erro amigável: usa a do servidor quando existe, senão um texto padrão.
const errorText = (e: unknown) => (e instanceof Error && e.message ? e.message : 'A IA não respondeu agora. Tente de novo.')

type Props = {
  noteId: string
  action: AiAction
  onClose: () => void
  /** A nota mudou no servidor (resumo, links ou tags aceitos): o editor recarrega o texto. */
  onApplied: (note: Note) => void
  /** Avisa o que foi feito, com o Desfazer quando o servidor registrou a volta. */
  notify: (message: string, undoId?: number | null) => void
  /** Título da nota de origem, quando ela não é mais a que está na tela. */
  from?: string
}

/** Diálogo da IA do Caderno: a IA propõe (resumo, links, tags ou tarefas) e o dono escolhe o que aceitar. Nada é gravado antes do aceite. */
export function AiDialog({ noteId, action, onClose, onApplied, notify, from }: Props) {
  const [proposal, setProposal] = useState<AiProposal | null>(null)
  const [error, setError] = useState<string | null>(null)
  // Contador que, ao subir, refaz a consulta à IA (botão "Tentar de novo").
  const [tries, setTries] = useState(0)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [summary, setSummary] = useState('')
  // Índices das sugestões marcadas; começam todas marcadas para aceitar com um clique.
  const [picked, setPicked] = useState<Set<number>>(new Set())
  const label = AI_LABEL[action]

  // Pede a proposta ao abrir; `alive` evita gravar estado se o diálogo fechou antes da resposta.
  useEffect(() => {
    let alive = true
    setProposal(null); setError(null)
    kurisuApi.aiPropose(noteId, action).then((p) => {
      if (!alive) return
      setProposal(p)
      if (p.action === 'summary') setSummary(p.summary)
      const n = p.action === 'links' ? p.links.length : p.action === 'tags' ? p.tags.length : p.action === 'tasks' ? p.tasks.length : 0
      setPicked(new Set(Array.from({ length: n }, (_, i) => i)))
    }).catch((e) => { if (alive) setError(errorText(e)) })
    return () => { alive = false }
  }, [noteId, action, tries])

  // Marca/desmarca uma sugestão (copia o Set para o React perceber a mudança).
  const toggle = (i: number) => setPicked((cur) => { const s = new Set(cur); if (s.has(i)) s.delete(i); else s.add(i); return s })

  // Envia só o que foi marcado. `base_hash` detecta se a nota mudou desde a proposta (conflito vira aviso). Tarefas vão para a Kaguya; o resto altera a nota.
  const accept = async () => {
    if (!proposal) return
    setBusy(true); setNotice(null)
    try {
      let r
      if (proposal.action === 'summary') r = await kurisuApi.aiAccept(noteId, 'summary', { base_hash: proposal.base_hash, text: summary })
      else if (proposal.action === 'links') r = await kurisuApi.aiAccept(noteId, 'links', { base_hash: proposal.base_hash, items: proposal.links.filter((_, i) => picked.has(i)).map((l) => l.note_id) })
      else if (proposal.action === 'tags') r = await kurisuApi.aiAccept(noteId, 'tags', { base_hash: proposal.base_hash, items: proposal.tags.filter((_, i) => picked.has(i)) })
      else r = await kurisuApi.aiAccept(noteId, 'tasks', { items: proposal.tasks.filter((_, i) => picked.has(i)) })

      if (r.status === 'conflict') { setNotice(r.message); return }
      if ('created' in r) {
        notify(r.created.length === 1 ? 'Tarefa criada na Kaguya.' : `${r.created.length} tarefas criadas na Kaguya.`, r.undo_id)
        if (r.failed.length) toast(`${r.failed.length} não foram criadas.`, { tone: 'error' })
        onClose()
        return
      }
      onApplied(r.note)
      notify(from ? `Sugestão aplicada em “${from}”.` : 'Sugestão aplicada à nota.', r.undo_id)
      onClose()
    } catch (e) { setNotice(errorText(e)) } finally { setBusy(false) }
  }

  // Aceitar só habilita com proposta não vazia e ao menos um item (ou resumo preenchido).
  const count = proposal && proposal.action !== 'summary' ? picked.size : 0
  const canAccept = !!proposal && !proposal.empty && !busy && (proposal.action === 'summary' ? summary.trim().length > 0 : count > 0)

  return (
    <ReplyFrame title={label.title} onClose={onClose}
      footer={<><Button onClick={onClose}>{proposal && !proposal.empty ? 'Descartar' : 'Fechar'}</Button>
        {proposal && !proposal.empty && <Button variant="primary" icon="sparkles" disabled={!canAccept} onClick={() => void accept()}>{label.accept}</Button>}</>}>
      {error && <ErrorState title="Não consegui sugerir" hint={error} onRetry={() => setTries((n) => n + 1)} />}
      {!error && !proposal && <div className="kr-ai-wait" role="status" aria-label="A IA está lendo a nota"><LoadingState variant="row" count={3} /></div>}
      {proposal?.empty && <p className="kr-ai-none">{label.empty}</p>}
      {proposal && !proposal.empty && (
        <div className="kr-ai">
          <p className="kr-muted">{from && `Para a nota “${from}”. `}Isto é só uma sugestão. Nada muda na nota até você aceitar.</p>

          {proposal.action === 'summary' && (
            <Field label="Resumo (você pode editar antes de aceitar)" hint="Entra no começo do texto, depois do título.">
              {(c) => <Textarea {...c} rows={6} value={summary} onChange={(e) => setSummary(e.target.value)} />}
            </Field>
          )}

          {proposal.action === 'links' && (
            <ul className="kr-ai-pick" aria-label="Notas para linkar">
              {proposal.links.map((l, i) => (
                <li key={l.note_id}>
                  <label>
                    <input type="checkbox" checked={picked.has(i)} onChange={() => toggle(i)} />
                    <span><b>{l.title}</b><span className="kr-sync-muted"> {l.path}</span>{l.reason && <span className="kr-ai-why">{l.reason}</span>}</span>
                  </label>
                </li>
              ))}
            </ul>
          )}

          {proposal.action === 'tags' && (
            <ul className="kr-ai-pick kr-ai-tags" aria-label="Tags sugeridas">
              {proposal.tags.map((t, i) => (
                <li key={t}><label><input type="checkbox" checked={picked.has(i)} onChange={() => toggle(i)} /><span className="ds-mono">#{t}</span></label></li>
              ))}
            </ul>
          )}

          {proposal.action === 'tasks' && (
            <ul className="kr-ai-pick" aria-label="Tarefas encontradas">
              {proposal.tasks.map((t, i) => (
                <li key={`${i}-${t.title}`}>
                  <label>
                    <input type="checkbox" checked={picked.has(i)} onChange={() => toggle(i)} />
                    <span><b>{t.title}</b>{t.due && <span className="kr-sync-muted ds-mono"> {t.due.split('-').reverse().join('/')}</span>}</span>
                  </label>
                </li>
              ))}
            </ul>
          )}

          {notice && <p className="kr-ai-none" role="alert">{notice}</p>}
        </div>
      )}
    </ReplyFrame>
  )
}
