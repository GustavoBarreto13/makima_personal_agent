// "Perguntar à Kurisu" (spec 080, fatia 6): uma pergunta sobre as próprias notas. A resposta vem só do que está nas
// notas, com citações [1] [2] que abrem a nota de origem; se nada responde, ela diz que não encontrou.

import { useState } from 'react'
import { Button, Field, Icon, LoadingState, Textarea } from '../../../design'
import { ReplyFrame } from './panel/ReplyFrame'
import { kurisuApi } from '../kurisuApi'
import { splitAnswer } from '../lib/ask'
import type { AskResult, SpaceChoice } from '../types'

/** Aparelho de toque (sem teclado físico por padrão): não mostra dicas de atalho. */
const TOUCH = typeof window !== 'undefined' && !!window.matchMedia?.('(pointer: coarse)').matches

// Mensagem de erro para o usuário: usa a do servidor quando houver, senão um texto padrão.
const errorText =(e: unknown) => (e instanceof Error && e.message ? e.message : 'Não consegui perguntar agora. Tente de novo.')

/** `space` = o espaço ativo: responde só com as notas das pastas dele (o servidor filtra; `all` = todas). */
export function AskDialog({ onClose, onOpenNote, space = 'all' }: { onClose: () => void; onOpenNote: (id: string) => void; space?: SpaceChoice }) {
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // `result` guarda a pergunta feita junto com a resposta, para mostrar os dois mesmo se o campo for editado depois.
  const [result, setResult] = useState<{ asked: string; data: AskResult } | null>(null)

  // Valida (mín. 3 letras), pergunta ao servidor e guarda a resposta; `finally` sempre libera o botão.
  const ask = async () => {
    const q = question.trim()
    if (q.length < 3) { setError('Escreva a pergunta.'); return }
    setBusy(true); setError(null)
    try { setResult({ asked: q, data: await kurisuApi.ask(q, space) }) } catch (e) { setError(errorText(e)) } finally { setBusy(false) }
  }

  // Abrir uma nota citada: fecha este diálogo antes, para a nota aparecer sem nada na frente.
  const open = (id: string) => { onClose(); onOpenNote(id) }

  return (
    <ReplyFrame title="Perguntar à Kurisu" onClose={onClose}
      footer={<><Button onClick={onClose}>Fechar</Button><Button variant="primary" icon="sparkles" disabled={busy} onClick={() => void ask()}>Perguntar</Button></>}>
      <form className="kr-ai" onSubmit={(e) => { e.preventDefault(); void ask() }}>
        <Field label="O que você quer saber das suas notas?" hint={`Ela responde só com o que você escreveu e mostra de onde tirou.${TOUCH ? '' : ' Ctrl+Enter pergunta.'}`} error={error}>
          {(c) => (
            <Textarea {...c} autoFocus rows={3} value={question} placeholder="O que escrevi sobre foco este mês?"
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); void ask() } }} />
          )}
        </Field>
      </form>
      {busy && <div className="kr-ai-wait"><LoadingState variant="row" count={2} /></div>}
      {!busy && result && (
        <section className="kr-ai-answer" aria-label="Resposta" aria-live="polite">
          <p className="ds-mono kr-ai-q">{result.asked}</p>
          {result.data.found ? (
            <>
              <p className="kr-ai-text">
                {/* A resposta vem com marcadores [1] [2]; splitAnswer separa texto e citações para cada citação virar botão. */}
                {splitAnswer(result.data.answer, result.data.sources).map((p, i) => p.kind === 'text'
                  ? <span key={i}>{p.text}</span>
                  : <button key={i} type="button" className="kr-cite" title={p.source.title} aria-label={`Abrir a nota ${p.source.title}`} onClick={() => open(p.source.note_id)}>{p.n}</button>)}
              </p>
              <ol className="kr-ai-sources" aria-label="Notas usadas">
                {result.data.sources.map((s) => (
                  <li key={s.note_id}>
                    <span className="ds-mono">{s.n}</span>
                    <button type="button" className="kr-sync-link" onClick={() => open(s.note_id)}>{s.title}</button>
                    <span className="kr-sync-muted">{s.path}</span>
                  </li>
                ))}
              </ol>
            </>
          ) : (
            <p className="kr-ai-none"><Icon name="info" size={14} /> {result.data.answer}</p>
          )}
        </section>
      )}
    </ReplyFrame>
  )
}
