// Botão que transforma a correção de inglês do Tutor em flashcard (spec 089, T058). Um clique cria; dá para desfazer.

import { useEffect, useRef, useState } from 'react'
import { Button, toast } from '../../../design'
import { sendBridge } from '../../kurisu/cards/bridges'
import { exclusive, explainSave, isFinal, onUndone, undo, type Action } from '../../kurisu/cards/undo'

export function TutorCard({ bulletId }: { bulletId: number }) {
  // Card criado nesta janela: enquanto existir, o botão vira o Desfazer dele.
  const [made, setMade] = useState<Action>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  // A resposta pode chegar com a janela já fechada; aí o motivo vai para um aviso.
  const alive = useRef(false)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])
  // O Desfazer também pode vir do aviso ou do Ctrl+Z.
  useEffect(() => onUndone(() => { setError(''); setMade(undefined) }), [])

  async function create() {
    const ran = await exclusive(async () => {
      setBusy(true)
      setError('')
      try {
        setMade(await sendBridge({ do: 'tutor', bullet_id: bulletId }, 'Card criado nos flashcards.', 'Esta correção já tinha virado card.'))
      } catch (err) {
        const text = isFinal(err) ? explainSave(err) : 'A resposta não chegou, e o card pode ter sido criado. Tente de novo ou use o Desfazer.'
        if (alive.current) setError(text)
        else if (isFinal(err)) toast(text)
      } finally { setBusy(false) }
    })
    if (!ran) toast('Só um instante: a ação anterior está terminando.')
  }

  return <>
    {error && <p className="vl-tutor-note" role="alert">{error}</p>}
    {made ? <Button icon="undo" onClick={() => void undo(made)}>Desfazer card</Button>
      : <Button variant="primary" icon="cards" disabled={busy} onClick={() => void create()}>{busy ? 'Criando…' : 'Criar card'}</Button>}
  </>
}
