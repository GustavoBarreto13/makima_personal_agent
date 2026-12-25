// A sugestão da semana no Início (spec 092, US 13): um cartão só, quando houver, com o efeito já calculado pela Nami.
// Nada muda sem o toque em "Aplicar". Se não der para carregar, o Início segue sem o cartão.

import { useState } from 'react'
import { Button } from '../../../design'
import { useNami } from '../context'
import { friendly } from '../lib/errors'
import { useLoad } from '../lib/useLoad'
import { tipsApi } from '../rulesApi'

export function TipSuggestionCard() {
  const nami = useNami()
  const { state } = useLoad(() => tipsApi.list(), [nami.rev])
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const suggestion = state.status === 'ok' ? state.data.sugestao : null
  if (!suggestion) return null

  const answer = async (apply: boolean) => {
    if (busy) return
    setBusy(true)
    setNote('')
    try {
      const r = await tipsApi.answer(suggestion.id, apply)
      if (r.undo_token) nami.offerUndo(apply ? `${suggestion.texto}: aplicado` : 'Sugestão guardada', { type: 'rule', token: r.undo_token })
      nami.reload()
    } catch (e) { setNote(friendly(e, 'Não consegui agora. Tente de novo.')) } finally { setBusy(false) }
  }
  /** O dinheiro vem dentro do texto: com "ocultar valores" ligado, ele some também. */
  const masked = (t: string) => (nami.hide ? t.replace(/R\$ [\d.,]+/g, nami.money(0)) : t)

  return (
    <section className="ds-card nm-pend" aria-labelledby="nm-sugestao">
      <b id="nm-sugestao">Uma ideia para esta semana</b>
      <span>{masked(suggestion.texto)}</span>
      {suggestion.efeito.map((line) => <span key={line} className="nm-tip-from">{masked(line)}</span>)}
      <span className="nm-tip-from">{suggestion.motivo} Da nota “{suggestion.fonte}”.</span>
      {note && <p className="nm-pend-note" role="alert">{note}</p>}
      <div className="nm-pend-more">
        <Button disabled={busy} onClick={() => void answer(true)}>Aplicar</Button>
        <Button variant="ghost" disabled={busy} onClick={() => void answer(false)}>Agora não</Button>
      </div>
    </section>
  )
}
