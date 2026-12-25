// O plano de saída das dívidas: três ritmos (um já marcado), a ordem de ataque e "Este mês só o mínimo".
// Com plano ativo, tudo isso fica recolhido em uma linha: a escolha já foi feita e não precisa ser refeita.

import { useState } from 'react'
import { Button, ErrorState, Field, LoadingState, MoneyInput, SectionHeader, SegmentedControl } from '../../../design'
import { useNami } from '../context'
import { monthName } from '../lib/debts'
import { friendly } from '../lib/errors'
import { useKeep } from '../lib/useKeep'
import { useTapLock } from '../lib/useTapLock'
import { namiApi } from '../namiApi'
import type { ActiveDebtPlan, DebtOrder, DebtPace, DebtPaceOption } from '../types'
import { Word } from './Word'

const ORDERS: { value: DebtOrder; label: string }[] = [{ value: 'mais_cara', label: 'Mais cara primeiro' }, { value: 'menor_primeiro', label: 'Menor primeiro' }]
const PACE: Record<DebtPace, string> = { leve: 'Leve', equilibrado: 'Equilibrado', rapido: 'Rápido', personalizado: 'Do seu jeito' }
const OFFLINE = 'Não consegui guardar agora. Confira a internet e tente de novo.'

export function DebtPlan({ active, lead, onOffer }: { active: ActiveDebtPlan | null; lead: boolean; onOffer: () => void }) {
  const nami = useNami()
  const [open, setOpen] = useState(false)
  const { busy, run } = useTapLock('plano')
  const [note, setNote] = useState('')
  const min = active?.modo_mes_atual === 'minimo'

  // Mês difícil: fica só o mínimo e a data se ajusta. Voltar é o mesmo botão.
  const toggleMin = () => void run(['mes'], async () => {
    setNote('')
    try {
      const r = await namiApi.setDebtMonthMode(min ? 'normal' : 'minimo')
      nami.offerUndo(min ? 'Ritmo normal neste mês' : 'Este mês, só o mínimo', { type: 'debt', token: r.undo_token })
      nami.reload()
    } catch (e) { setNote(friendly(e, OFFLINE)) }
  })

  return (
    <section aria-labelledby="nm-plano">
      <SectionHeader title={active ? 'Seu plano' : 'Como sair delas'} id="nm-plano" />
      {active ? (
        <div className="ds-card nm-pend">
          <p className="nm-pend-top"><b>{PACE[active.ritmo]}</b><span className="nm-amt">{nami.money(active.parte_mes)} neste mês</span></p>
          <p className="nm-note">{min ? 'Este mês é só o mínimo. A previsão já foi ajustada, e no próximo o plano segue.' : `${active.ordem === 'mais_cara' ? 'Mais cara primeiro' : 'Menor primeiro'}. Esse valor já saiu do livre.`}{(active.pago_mes ?? 0) > 0 && ` Já pago neste mês: ${nami.money(active.pago_mes ?? 0)}.`}</p>
          <div className="nm-two">
            <Button disabled={busy.size > 0} onClick={toggleMin}>{busy.size > 0 ? 'Enviando…' : min ? 'Voltar ao ritmo' : 'Este mês só o mínimo'}</Button>
            <Button variant="ghost" aria-expanded={open} aria-controls="nm-ritmos" iconRight={open ? 'up' : 'down'} onClick={() => setOpen(!open)}>Mudar o plano</Button>
          </div>
          <Word id="minimo" ask="O que é o mínimo?" />
          {note && <p className="nm-pend-note" role="alert">{note}</p>}
          {open && <div id="nm-ritmos"><Paces lead={lead} active={active} onSaved={() => setOpen(false)} onOffer={onOffer} /></div>}
        </div>
      ) : <Paces lead={lead} active={null} onSaved={() => undefined} onOffer={onOffer} />}
    </section>
  )
}

/** A escolha: ordem, três ritmos e um botão. Sem ritmo que caiba, o caminho vira renegociar (FR-068 e FR-070). */
function Paces({ active, lead, onSaved, onOffer }: { active: ActiveDebtPlan | null; lead: boolean; onSaved: () => void; onOffer: () => void }) {
  const nami = useNami()
  const [order, setOrder] = useState<DebtOrder>(active?.ordem ?? 'mais_cara')
  const [daily, setDaily] = useState<number | null>(null)      // o que está sendo digitado
  const [sent, setSent] = useState<number | undefined>()       // o que já entrou na conta
  const [picked, setPicked] = useState<DebtPaceOption['id'] | null>(null)
  const [note, setNote] = useState('')
  const { busy, run } = useTapLock('ritmos')
  const plan = useKeep(() => namiApi.getDebtPlan(order, sent), `${order}:${sent ?? ''}`, nami.rev)

  if (plan.data === null) return plan.status === 'error' ? <ErrorState onRetry={plan.retry} /> : <LoadingState count={3} />
  const d = plan.data

  // Sem renda ou sem gasto do dia a dia não dá para saber o que cabe: pergunta uma coisa por vez.
  if (d.capacidade.renda <= 0) {
    return (
      <div className="ds-card nm-pend">
        <p className="nm-dup">Para montar os ritmos, a Nami precisa saber quanto entra por mês.</p>
        <Button variant={lead ? 'primary' : undefined} onClick={() => nami.goto('recurring')}>Cadastrar o que entra</Button>
      </div>
    )
  }
  if (d.precisa_gasto_dia_a_dia) {
    return (
      <form className="ds-card nm-pend" onSubmit={(e) => { e.preventDefault(); if (daily !== null) setSent(daily) }}>
        <Field label="Quanto você gasta por mês no dia a dia?" hint="Mercado, transporte, lanche. Pode ser aproximado.">{(a) => <MoneyInput {...a} value={daily} onChange={setDaily} />}</Field>
        <Button type="submit" variant={lead ? 'primary' : undefined} disabled={daily === null}>Ver os ritmos</Button>
      </form>
    )
  }
  const offerText = d.valor_possivel_oferecer > 0 ? `Dá para oferecer ao banco até ${nami.money(d.valor_possivel_oferecer)} por mês.` : 'Vale ligar para o banco e pedir uma parcela menor.'
  const minimum = d.minimo_total_mes ?? 0
  if (d.ritmos.length === 0 || d.nao_cabe_no_orcamento) {
    // Dois motivos diferentes: as parcelas já passam do que cabe, ou cabem mas não vencem os juros.
    const tight = (d.capacidade.cabe_extra ?? 0) < 0
    return (
      <div className="ds-card nm-pend">
        <p className="nm-pend-top"><b>O melhor passo agora é renegociar</b></p>
        <p className="nm-dup">{tight ? 'As parcelas de hoje passam do que cabe no mês.' : 'Hoje os juros crescem mais do que cabe no mês.'} {offerText}</p>
        {!tight && minimum > 0 && <p className="nm-note">Para a dívida começar a cair, o total por mês precisa ser de pelo menos {nami.money(minimum)}.</p>}
        <Button variant={lead ? 'primary' : undefined} onClick={onOffer}>Comparar uma proposta</Button>
      </div>
    )
  }

  const chosen = d.ritmos.find((r) => r.id === picked) ?? d.ritmos.find((r) => r.marcado) ?? d.ritmos[0]
  const saving = d.comparacao_ordens.economia_juros_mais_cara
  const save = () => void run(['salvar'], async () => {
    setNote('')
    try {
      const r = await namiApi.saveDebtPlan({ ritmo: chosen.id, ordem: order, ...(sent !== undefined ? { gasto_dia_a_dia: sent } : {}) })
      nami.offerUndo(`Plano ${chosen.nome}: ${nami.money(chosen.valor_por_mes)} por mês`, { type: 'debt', token: r.undo_token })
      onSaved()
      nami.reload()
    } catch (e) { setNote(friendly(e, OFFLINE)) }
  })

  return (
    <div className={active ? 'nm-pend-panel' : 'ds-card nm-pend nm-pend-panel'}>
      <div className="nm-paces" role="group" aria-label="Ritmo">
        {d.ritmos.map((r) => (
          <Button key={r.id} block className={r.id === chosen.id ? 'nm-opt nm-on' : 'nm-opt'} icon={r.id === chosen.id ? 'check' : undefined} aria-pressed={r.id === chosen.id} onClick={() => setPicked(r.id)}>
            <b>{r.nome} · {nami.money(r.valor_por_mes)} por mês</b>
            <span>Sobram {nami.money(r.sobra_com_folga)}{r.data_termino ? ` · acaba em ${monthName(r.data_termino)}` : ''} · {nami.money(r.juros_total)} de juros</span>
          </Button>
        ))}
      </div>
      {!!d.ritmos_bloqueados?.length && minimum > 0 && <p className="nm-note">Abaixo de {nami.money(minimum)} por mês no total, os juros crescem mais que o pagamento. Por isso há menos ritmos aqui.</p>}
      <SegmentedControl label="Qual atacar primeiro" value={order} onChange={setOrder} options={ORDERS} />
      <p className="nm-note">
        {order === 'mais_cara' ? 'O valor extra vai para a de juros maiores.' : 'O valor extra vai para a menor, que acaba antes.'}
        {saving > 0 && (order === 'mais_cara' ? ` Economiza cerca de ${nami.money(saving)} de juros.` : ` Custa cerca de ${nami.money(saving)} a mais de juros.`)}
      </p>
      <Button variant={lead ? 'primary' : undefined} block disabled={busy.size > 0} onClick={save}>{busy.size > 0 ? 'Salvando…' : active ? `Mudar para o ${chosen.nome}` : `Começar no ${chosen.nome}`}</Button>
      {note && <p className="nm-pend-note" role="alert">{note}</p>}
      {d.renegociar_recomendado && (
        <div className="nm-offer">
          <p className="nm-note">Tem dívida cara ou atrasada. {offerText}</p>
          <Button size="sm" onClick={onOffer}>Comparar uma proposta</Button>
        </div>
      )}
    </div>
  )
}
