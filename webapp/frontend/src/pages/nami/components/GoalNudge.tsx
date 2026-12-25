// Início: "Separar R$ X para <meta>" com "Separei" (FR-037). No máximo 3, e nada aparece quando não há o que separar.
// O valor já saiu do livre; tocar só confirma, por isso o número de cima não muda.

import { useRef, useState, type CSSProperties } from 'react'
import { Button, Icon, SectionHeader, type IconName } from '../../../design'
import { useNami } from '../context'
import { goalsApi, newRequestId } from '../goalsApi'
import { categoryHue } from '../lib/categories'
import { friendly } from '../lib/errors'
import { useTapLock } from '../lib/useTapLock'
import type { Plan } from '../types'

const MAX = 3

export function GoalNudge({ items }: { items: Plan['metas_semana'] }) {
  const nami = useNami()
  const shown = (items ?? []).slice(0, MAX)
  const { busy, run } = useTapLock(shown.map((m) => m.id).join())
  const [note, setNote] = useState('')
  const pending = useRef(new Map<string, string>())   // o mesmo pedido até dar certo: reenviar não separa em dobro
  if (shown.length === 0) return null
  const save = (id: string, name: string, valor: number) => void run([id], async () => {
    setNote('')
    const key = `${id}:${valor}`
    const request = pending.current.get(key) ?? newRequestId()
    pending.current.set(key, request)
    try {
      const r = await goalsApi.save(id, valor, request)
      pending.current.delete(key)
      nami.offerUndo(`${nami.money(valor)} separados para ${name}`, { type: 'goal', token: r.undo_token })
      nami.reload()
    } catch (e) { setNote(friendly(e, 'Não consegui guardar agora. Confira a internet e tente de novo.')) }
  })
  return (
    <section aria-labelledby="nm-metas">
      <SectionHeader title="Metas desta semana" id="nm-metas" action={<Button variant="ghost" size="sm" iconRight="right" onClick={() => nami.goto('goals')}>Ver metas</Button>} />
      <div className="ds-list">
        {shown.map((m) => (
          <div key={m.id} className="ds-lrow nm-act" style={{ '--ds-ch': categoryHue(m.icon) } as CSSProperties}>
            <span className="ds-lead"><Icon name={m.icon as IconName} size={18} /></span>
            <span className="ds-t"><b className="nm-wrap">Separar {nami.money(m.valor)} para {m.name}</b><span>Já está fora do livre</span></span>
            <Button size="sm" disabled={busy.has(m.id)} aria-label={`Separei ${nami.money(m.valor)} para ${m.name}`} onClick={() => save(m.id, m.name, m.valor)}>{busy.has(m.id) ? 'Enviando…' : 'Separei'}</Button>
          </div>
        ))}
      </div>
      {note && <p className="nm-pend-note" role="alert">{note}</p>}
    </section>
  )
}
