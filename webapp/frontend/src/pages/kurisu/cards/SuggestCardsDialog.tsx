import { useEffect, useRef, useState } from 'react'
import { Button, ErrorState, Field, Icon, LoadingState, Select, pluralize, toast, usePrefs } from '../../../design'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type Deck, type Suggestion } from './api/cardsApi'
import { sendBridge } from './bridges'
import { exclusive, explainSave, isFinal } from './undo'
import './cards.css'

type Found = { cards: Suggestion[]; decks: Deck[] }

/** Sugere flashcards de uma nota do Caderno. A IA só propõe: nada é gravado antes de a pessoa escolher e aprovar. */
import { ReplyFrame } from '../components/panel/ReplyFrame'
export function SuggestCardsDialog({ noteId, onClose }: { noteId: string; onClose: () => void }) {
  const { state, retry } = useLoad(async (): Promise<Found | { problem: string }> => {
    try {
      const [{ sugestoes }, { decks }] = await Promise.all([cardsApi.suggest(noteId), cardsApi.decks()])
      return { cards: sugestoes, decks: decks.filter(d => !d.is_filtered) }
    } catch (err) {
      if (isFinal(err)) return { problem: explainSave(err) }
      throw err
    }
  }, [noteId])
  if (state.status === 'ok' && 'cards' in state.data && state.data.cards.length) return <Pick key={noteId} noteId={noteId} {...state.data} onClose={onClose} />
  return <ReplyFrame title="Sugerir flashcards" onClose={onClose} footer={<Button onClick={onClose}>Fechar</Button>}>
    {state.status === 'loading' ? <LoadingState variant="row" count={3} label="A Kurisu está lendo a nota…" />
      : state.status === 'ok' && 'cards' in state.data ? <p>Não achei nada nesta nota que renda um flashcard.</p>
      : <ErrorState title="Não consegui sugerir" hint={state.status === 'ok' && 'problem' in state.data ? state.data.problem : undefined} onRetry={retry} />}
  </ReplyFrame>
}

function Pick({ noteId, cards, decks, onClose }: Found & { noteId: string; onClose: () => void }) {
  // O baralho escolhido é o mesmo do editor de cards.
  const [prefs, setPrefs] = usePrefs('kurisu.cards.editor', { typeId: 0, deckId: 0 })
  const [deckId, setDeckId] = useState(() => (decks.find(d => d.id === prefs.deckId) ?? decks[0])?.id)
  const [off, setOff] = useState<ReadonlySet<number>>(new Set())
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const alive = useRef(false)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])
  const chosen = cards.filter((_, i) => !off.has(i))
  const toggle = (i: number) => setOff(old => { const next = new Set(old); if (!next.delete(i)) next.add(i); return next })

  async function create() {
    const ran = await exclusive(async () => {
      setBusy(true)
      setError('')
      try {
        await sendBridge({ do: 'note', noteId, body: { deck_id: deckId, cards: chosen, client_op_id: crypto.randomUUID() } },
          pluralize(chosen.length, 'card criado.', 'cards criados.'))
        setPrefs({ deckId })
        if (alive.current) onClose()
      } catch (err) {
        const text = isFinal(err) ? explainSave(err) : 'A resposta não chegou, e os cards podem ter sido criados. Tente de novo ou use o Desfazer.'
        if (alive.current) setError(text)
        else if (isFinal(err)) toast(text)
      } finally { setBusy(false) }
    })
    if (!ran) toast('Só um instante: a ação anterior está terminando.')
  }

  return <ReplyFrame title="Sugerir flashcards" onClose={onClose} footer={<>
    {error && <div className="kc-same" role="alert"><Icon name="info" size={16} /><p>{error}</p></div>}
    <Button variant="ghost" onClick={onClose}>{busy ? 'Fechar' : 'Descartar'}</Button>
    <Button variant="primary" icon="cards" disabled={busy || !chosen.length || !deckId} onClick={() => void create()}>
      {busy ? 'Criando…' : chosen.length ? 'Criar ' + pluralize(chosen.length, 'card', 'cards') : 'Criar cards'}</Button>
  </>}>
    <div className="kc-form kc-suggest">
      <p>Desmarque o que não quiser. Nada é criado até você aprovar.</p>
      <ul aria-label="Flashcards sugeridos">{cards.map((card, i) => <li key={i}><label>
        <input type="checkbox" checked={!off.has(i)} disabled={busy} onChange={() => toggle(i)} />
        <span><b>{card.frente}</b><span>{card.verso}</span></span>
      </label></li>)}</ul>
      {decks.length ? <Field label="Baralho">{control => <Select {...control} value={deckId} disabled={busy} onChange={e => setDeckId(+e.target.value)}>
        {decks.map(d => <option key={d.id} value={d.id}>{d.name.split('::').join(' / ')}</option>)}
      </Select>}</Field> : <p>Crie um baralho em Flashcards para guardar estes cards.</p>}
    </div>
  </ReplyFrame>
}
