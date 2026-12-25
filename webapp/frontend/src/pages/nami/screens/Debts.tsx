// Minhas dívidas (spec 092, US 10): cartões, empréstimos e pessoas num lugar só, com UMA coisa para fazer agora.
// Ordem: próximo marco → o passo de agora → o plano → a lista (3 à vista) → ajuda recolhida.
// A data final e o ritmo ficam nos detalhes (FR-073): o destaque é o próximo ponto de chegada, que está perto.

import { useLayoutEffect, useRef, useState, type CSSProperties } from 'react'
import { fmtDate, todayISO } from '../../../design/core/format'
import { confirm } from '../../../design/headless/confirm'
import { toast } from '../../../design/headless/toast'
import { Button, EmptyState, ErrorState, Hero, Icon, LoadingState, Page, SectionHeader } from '../../../design'
import { DebtCheerCard } from '../components/DebtCheer'
import { InvoicePlanForm, OfferForm } from '../components/DebtForms'
import { DebtHelp } from '../components/DebtHelp'
import { DebtPlan } from '../components/DebtPlan'
import { useNami } from '../context'
import { categoryHue } from '../lib/categories'
import { debtDetail, lateText, monthName, nextStep, type Step } from '../lib/debts'
import { friendly } from '../lib/errors'
import { useKeep } from '../lib/useKeep'
import { useTapLock } from '../lib/useTapLock'
import { namiApi } from '../namiApi'
import type { Debt } from '../types'

/** Quantas dívidas aparecem antes de "Ver todas" (poucas escolhas por vez). */
const VISIBLE = 3
const ICON = { cartao: 'card', emprestimo: 'loan', pessoa: 'person' } as const

export function Debts() {
  const nami = useNami()
  const today = todayISO()
  const view = useKeep(() => namiApi.getDebts(), today.slice(0, 7), nami.rev)
  const [all, setAll] = useState(false)
  const [details, setDetails] = useState(false)
  const [offer, setOffer] = useState(false)
  const [split, setSplit] = useState<{ debt: Debt; invoice: string; valor: number } | null>(null)

  const last = nami.lastUndo
  // Desfez a última ação e a linha sumiu? O foco vai para o topo da tela, em vez de se perder.
  const top = useRef<HTMLDivElement>(null)
  const undid = useRef(false)
  useLayoutEffect(() => {
    if (last || !undid.current) return
    undid.current = false
    if (document.activeElement === document.body) top.current?.focus({ preventScroll: true })
  }, [last])

  if (view.data === null) return <Page>{view.status === 'error' ? <ErrorState onRetry={view.retry} /> : <LoadingState variant="stat" count={3} />}</Page>
  const o = view.data

  if (o.dividas.length === 0) {
    return (
      <Page>
        <DebtCheerCard />
        {last && <Button className="nm-undo" variant="ghost" size="sm" icon="undo" onClick={nami.undoLatest}>{`Desfazer · ${last.message}`}</Button>}
        <EmptyState icon="savings" title="Nenhuma dívida por aqui" hint="Se tiver um empréstimo ou dever a alguém, cadastre e a Nami mostra um caminho de saída. Fatura atrasada aparece sozinha." action={<Button variant="primary" icon="add" onClick={() => nami.goto('loans')}>Cadastrar</Button>} />
      </Page>
    )
  }

  const plan = o.plano_ativo
  const mark = plan?.proximo_marco ?? o.proximo_marco
  const end = plan?.data_termino ?? o.data_termino_ritmo_atual
  const step = nextStep(o, today)
  const less = plan?.quanto_ja_diminuiu ?? 0
  // O mesmo atalho do Início: depois que o aviso fecha, o Desfazer continua à mão.
  const undoLine = last && <Button className="nm-undo" variant="ghost" size="sm" icon="undo" onClick={() => { undid.current = true; nami.undoLatest() }}>{`Desfazer · ${last.message}`}</Button>

  return (
    <Page>
      <div className="nm-debts" ref={top} tabIndex={-1}>
      {view.stale && <div className="nm-stale" role="status"><span>Não consegui atualizar. Estes números são de antes.</span><Button size="sm" onClick={view.retry}>Tentar de novo</Button></div>}
      <Hero
        compact
        eyebrow={mark ? 'Próximo marco' : 'Total hoje'}
        eyebrowIcon="goal"
        title={mark ? `${mark.tipo === 'pessoa' ? 'Acertar com' : 'Zerar'} ${mark.divida_nome} em ${mark.prazo_texto}` : nami.money(o.total_devido)}
        meta={
          <div className="nm-hero-meta">
            {less > 0 && <strong>Já diminuiu {nami.money(less)}</strong>}
            <span>{mark ? `Faltam ${nami.money(o.total_devido)} no total · ` : ''}{o.total_por_mes > 0 ? `${nami.money(o.total_por_mes)} por mês` : 'nada fixo por mês ainda'}</span>
          </div>
        }
        actions={<Button variant="ghost" size="sm" aria-expanded={details} aria-controls="nm-fim" iconRight={details ? 'up' : 'down'} onClick={() => setDetails(!details)}>Quando tudo acaba</Button>}
      />
      {details && <p id="nm-fim" className="ds-card nm-pend">{end && o.cobre_juros_ritmo_atual ? `No ritmo de hoje, a última acaba em ${monthName(end)}. É uma previsão: muda conforme o que você pagar.` : 'No ritmo de hoje ainda não há uma data. Escolher um ritmo ou renegociar cria uma.'}</p>}

      {undoLine}
      <DebtCheerCard />
      {/* Um botão de destaque por vez: comemorar, depois o passo de agora, depois escolher o ritmo. */}
      <NowCard step={step} hasPlan={plan !== null} lead={!nami.cheer} onSplit={setSplit} />
      <DebtPlan active={plan} lead={!nami.cheer && !step} onOffer={() => setOffer(true)} />

      <section aria-labelledby="nm-todas">
        <SectionHeader title="Suas dívidas" id="nm-todas" />
        <div className="ds-list">{(all ? o.dividas : o.dividas.slice(0, VISIBLE)).map((d) => <DebtRow key={`${d.tipo}-${d.id}`} debt={d} today={today} hasPlan={plan !== null} />)}</div>
        <div className="nm-pend-more nm-after">
          {o.dividas.length > VISIBLE && <Button variant="ghost" size="sm" iconRight={all ? 'up' : 'down'} aria-expanded={all} onClick={() => setAll(!all)}>{all ? 'Ver menos' : `Ver todas (${o.dividas.length})`}</Button>}
          <Button variant="ghost" size="sm" icon="add" onClick={() => nami.goto('loans')}>Cadastrar outra</Button>
        </div>
      </section>

      <DebtHelp onOffer={() => setOffer(true)} />
      {offer && <OfferForm onClose={() => setOffer(false)} />}
      {split && <InvoicePlanForm cardId={split.debt.id} cardName={split.debt.name} invoiceId={split.invoice} valor={split.valor} onClose={() => setSplit(null)} />}
      </div>
    </Page>
  )
}

/** O passo de agora: no máximo um, com "Paguei". Sem nada a fazer, diz que o mês está resolvido. */
function NowCard({ step, hasPlan, lead, onSplit }: { step: Step | null; hasPlan: boolean; lead: boolean; onSplit: (s: { debt: Debt; invoice: string; valor: number }) => void }) {
  const nami = useNami()
  if (!step) {
    // Sem plano, o passo é escolher um ritmo, logo abaixo: um aviso aqui só atrapalharia.
    return hasPlan ? <p className="ds-card nm-pend" role="status">Este mês está resolvido. Nada a fazer por aqui.</p> : null
  }
  const { debt, pay, why } = step
  const invoice = debt.faturas_atrasadas?.[0]
  const text = why === 'late' ? lateText(debt.dias_atraso, debt.custo_atraso, nami.money) : why === 'installment' ? 'A parcela deste mês.' : 'A parte deste mês do plano. O livre já conta com ela.'
  return (
    <section aria-labelledby="nm-agora">
      <SectionHeader title="O passo de agora" id="nm-agora" />
      <div className="ds-card nm-pend">
        <p className="nm-pend-top"><b>{debt.name}</b><span className="nm-amt">{nami.money(pay.valor)}</span></p>
        <p className="nm-dup">{text}</p>
        {why === 'late' && <p className="nm-note">{debt.tipo === 'cartao' ? hasPlan ? 'Este valor é a parte do mês no seu plano. Parcelar com o banco também é um caminho.' : 'Pagar para os juros. Se não couber, parcelar com o banco costuma sair mais barato.' : debt.tipo === 'pessoa' ? 'Se não couber, dá para avisar e combinar outra data.' : 'Se não couber, o banco costuma aceitar conversar.'}</p>}
        <div className="nm-two">
          <Button variant={lead ? 'primary' : undefined} onClick={() => nami.openPay(pay)}>Paguei</Button>
          {invoice && <Button onClick={() => onSplit({ debt, invoice: invoice.invoice_id, valor: invoice.restante })}>Parcelei com o banco</Button>}
        </div>
      </div>
    </section>
  )
}

/** Uma dívida da lista: o nome, uma linha de detalhe e quanto falta. Pessoa pode ser marcada como acertada por fora. */
function DebtRow({ debt, today, hasPlan }: { debt: Debt; today: string; hasPlan: boolean }) {
  const nami = useNami()
  const { busy, run } = useTapLock(debt.id)
  const resolve = async () => {
    const ok = await confirm({ title: `Já está acertado com ${debt.name}?`, body: 'Sai da lista sem lançar gasto. Dá para desfazer logo depois.', confirmLabel: 'Está acertado' })
    if (!ok) return
    await run([debt.id], async () => {
      try {
        const r = await namiApi.resolvePersonalLoan(debt.id)
        nami.offerUndo(`Acertado: ${debt.name}`, { type: 'debt', token: r.undo_token })
        nami.reload()
      } catch (e) { toast(friendly(e, 'Não consegui guardar agora. Confira a internet e tente de novo.'), { tone: 'error' }) }
    })
  }
  return (
    <div className="ds-lrow nm-act" style={{ '--ds-ch': categoryHue(debt.tipo) } as CSSProperties}>
      <span className="ds-lead"><Icon name={ICON[debt.tipo]} size={18} /></span>
      <span className="ds-t"><b>{debt.name}</b><span className="nm-wrap">{debtDetail(debt, today, nami.money, hasPlan)}</span></span>
      <span className="nm-amt">{nami.money(debt.saldo)}</span>
      {/* Venceu antes de "Recomeçar de hoje": ninguém cobra, mas quem quiser pagar tem por onde. */}
      {debt.parcela_antiga && debt.tipo !== 'cartao' && (
        <Button size="sm" variant="ghost" aria-label={`Pagar a parcela antiga de ${debt.name}, de ${fmtDate(debt.parcela_antiga.vencimento)}`} onClick={() => nami.openPay({ kind: 'divida', tipo: debt.tipo, id: debt.id, name: debt.name, valor: debt.parcela_antiga!.valor, vencimento: debt.parcela_antiga!.vencimento })}>Pagar a de {fmtDate(debt.parcela_antiga.vencimento)}</Button>
      )}
      {debt.tipo === 'pessoa' && <Button size="sm" variant="ghost" disabled={busy.size > 0} aria-label={`Já acertei com ${debt.name}`} onClick={() => void resolve()}>Já acertei</Button>}
    </div>
  )
}
