// "Se precisar": o que fica recolhido no fim de "Minhas dívidas". Uma coisa aberta por vez.
//   - Mês apertado: o que pagar primeiro (FR-058).
//   - Proposta do banco: comparar com o plano (FR-070).
//   - Entenda as palavras: rotativo, mínimo, parcelamento e as duas ordens (FR-059).

import { useState, type ReactNode } from 'react'
import { Button, Collapse, ErrorState, InfoRow, LoadingState, SectionHeader } from '../../../design'
import { useNami } from '../context'
import { DEBT_WORDS, WORDS } from '../lib/guide'
import { useKeep } from '../lib/useKeep'
import { namiApi } from '../namiApi'

type Topic = 'first' | 'guide' | null

export function DebtHelp({ onOffer }: { onOffer: () => void }) {
  const [topic, setTopic] = useState<Topic>(null)
  const item = (id: Exclude<Topic, null>, label: string, content: () => ReactNode) => {
    const open = topic === id
    return (
      <div>
        <Button block className="nm-row" iconRight={open ? 'up' : 'down'} aria-expanded={open} aria-controls={`nm-ajuda-${id}`} onClick={() => setTopic(open ? null : id)}>{label}</Button>
        <Collapse open={open} id={`nm-ajuda-${id}`}>{open && <div className="nm-help">{content()}</div>}</Collapse>
      </div>
    )
  }
  return (
    <section aria-labelledby="nm-ajuda">
      <SectionHeader title="Se precisar" id="nm-ajuda" />
      <div className="nm-paces">
        {item('first', 'Mês apertado: o que pago primeiro?', () => <PayFirstList />)}
        <Button block className="nm-row" iconRight="right" onClick={onOffer}>O banco me fez uma proposta</Button>
        {item('guide', 'Entenda as palavras', () => (
          <dl className="ds-card nm-pend nm-guide">{DEBT_WORDS.map((id) => <div key={id}><dt>{WORDS[id].title}</dt><dd>{WORDS[id].text}</dd></div>)}</dl>
        ))}
      </div>
    </section>
  )
}

/** As três primeiras pela ordem do que custa mais atrasar; sem cobrança pelo resto. */
function PayFirstList() {
  const nami = useNami()
  const [all, setAll] = useState(false)
  const list = useKeep(() => namiApi.getPayFirst(), 'primeiro', nami.rev)
  if (list.data === null) return list.status === 'error' ? <ErrorState onRetry={list.retry} /> : <LoadingState count={2} />
  const order = list.data.ordem
  const WHY = { cartao: 'os juros do cartão são os que mais crescem', emprestimo: 'evita multa e juros de atraso', pessoa: 'sem juros: dá para avisar e combinar outra data' }
  return (
    <>
      <p className="nm-note">Comece de cima. Se não der para tudo, o de baixo pode esperar uma conversa.</p>
      <div className="ds-list">{(all ? order : order.slice(0, 3)).map((x, i) => <InfoRow key={`${x.tipo}-${x.id}`} title={`${i + 1}. ${x.name}`} detail={WHY[x.tipo]} value={x.valor_mes > 0 ? nami.money(x.valor_mes) : 'Sem data'} />)}</div>
      {order.length > 3 && <div className="nm-pend-more nm-after"><Button variant="ghost" size="sm" iconRight={all ? 'up' : 'down'} aria-expanded={all} onClick={() => setAll(!all)}>{all ? 'Ver menos' : `Ver todas (${order.length})`}</Button></div>}
    </>
  )
}
