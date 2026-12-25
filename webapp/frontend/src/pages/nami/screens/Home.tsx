// Início: "quanto ainda posso gastar?" e só o que pede ação agora (spec 092). Ordem aprovada pelo dono:
//   livre esta semana → pra conferir → próximo vencimento → linha rápida → detalhes do mês (recolhidos).
// Recarregar é sempre silencioso: a tela não pisca e o que está sendo digitado não some.

import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { todayISO } from '../../../design/core/format'
import { useAutoRefresh } from '../../../design/headless/useAutoRefresh'
import { Button, Collapse, ErrorState, Hero, LoadingState, Page, SectionHeader, SegmentedControl, Swap } from '../../../design'
import { DebtCheerCard } from '../components/DebtCheer'
import { EntryCapture } from '../components/EntryCapture'
import { GoalNudge } from '../components/GoalNudge'
import { TourInvite } from '../components/Guide'
import { FETCH, Inbox, VISIBLE } from '../components/Inbox'
import { MonthDetails } from '../components/MonthDetails'
import { NextDue } from '../components/NextDue'
import { SetupWizard } from '../components/SetupWizard'
import { TipSuggestionCard } from '../components/TipSuggestionCard'
import { useNami } from '../context'
import { freeView, type Span } from '../lib/free'
import type { Spot } from '../lib/guide'
import { payableKey } from '../lib/pay'
import { useKeep } from '../lib/useKeep'
import { ScreenMoved, useScreenGuard } from '../lib/useTapLock'
import { namiApi } from '../namiApi'

/** De quanto em quanto (ms) o Início se atualiza sozinho, além de sempre que a pessoa volta para o app. */
const REFRESH_MS = 5 * 60_000
/** O destaque mostra um número por vez; a pessoa alterna entre os dois. */
const SPANS: { value: Span; label: string }[] = [{ value: 'week', label: 'Semana' }, { value: 'month', label: 'Mês' }]

/** Onde fica cada lugar que o guia mostra, e quanto esperar: os detalhes do mês levam um instante para abrir. */
const SPOTS: Record<Spot, { at: string; wait: number }> = {
  inicio: { at: '.ds-hero', wait: 0 }, conferir: { at: '.nm-focus', wait: 0 }, lancar: { at: '.nm-capture input', wait: 0 }, recomecar: { at: '#nm-recomecar', wait: 600 },
}

export function Home() {
  const nami = useNami()
  // Texto "AAAA-MM-DD" recalculado a cada desenho: quem deixa o app aberto de um dia para o outro vê o dia certo.
  const today = todayISO()
  const month = today.slice(0, 7)
  const plan = useKeep(() => namiApi.getPlan(month), month, nami.rev)
  const inbox = useKeep(() => namiApi.getInbox(FETCH), 'inbox', nami.rev)
  const [open, setOpen] = useState(false)
  const [opened, setOpened] = useState(false)   // os detalhes só são buscados na primeira vez que abrem
  const [wizard, setWizard] = useState(false)   // assistente aberto de novo pela pessoa
  const [span, setSpan] = useState<Span>('week')
  const [said, setSaid] = useState('')   // o que o leitor de tela fala ao alternar; vazio até a pessoa tocar
  useAutoRefresh(nami.reload, REFRESH_MS)

  const next = plan.data?.a_pagar.find((x) => !plan.isDropped(payableKey(x)))
  // Contas que uma pendência de "Pra conferir" parece estar pagando.
  // O texto diz onde está a pergunta: só as primeiras pendências ficam à vista.
  const asked = new Map<string, string>()
  const waiting = (inbox.data?.items ?? []).filter((i) => !inbox.isDropped(i.id))
  waiting.forEach((i, n) => {
    // Conta fixa ou parcela de empréstimo: as duas viram "Paguei" no próximo vencimento, e pagar lá lançaria em dobro.
    for (const id of [i.maybe_recurrence?.id, i.maybe_loan?.id]) if (id && !asked.has(id)) asked.set(id, n < VISIBLE ? 'Confira acima' : 'Está em Pra conferir')
  })
  const setup = plan.data !== null && (plan.data.needs_setup || wizard)
  const last = nami.lastUndo
  // Quando uma seção encolhe, a de baixo sobe para debaixo do dedo: a tela inteira ignora toques por um instante.
  const { moved, guard } = useScreenGuard(plan.data === null ? null : [setup, plan.stale, next && payableKey(next), last?.id, nami.tour.invite, nami.cheer?.name, plan.data.metas_semana?.map((m) => m.id).join('+')].join())

  // Se a seção usada sumiu (última conta paga, última ação desfeita), o foco vai para a seção que ficou no lugar.
  const used = useRef<'pay' | 'undo' | null>(null)
  const capture = useRef<HTMLElement>(null)
  const review = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const gone = used.current === 'pay' ? !next : used.current === 'undo' ? !last : false
    if (!gone) return
    const target = used.current === 'pay' ? capture.current : review.current?.querySelector<HTMLElement>('.nm-focus')
    used.current = null
    if (document.activeElement === document.body) target?.focus({ preventScroll: true })
  }, [next, last])

  // Veio do guia: rola até o lugar e põe o foco nele, para o leitor de tela continuar dali.
  const { spot, spotDone } = nami
  const ready = plan.data !== null
  useEffect(() => {
    if (!spot || !ready) return
    if (setup) { spotDone(); return }   // no começo em 3 passos, esses lugares ainda não existem
    if (spot === 'recomecar') { setOpen(true); setOpened(true) }
    const t = setTimeout(() => {
      const el = review.current?.querySelector<HTMLElement>(SPOTS[spot].at)
      spotDone()
      if (!el) return
      if (el.tabIndex < 0) el.tabIndex = -1
      el.focus({ preventScroll: true })
      el.scrollIntoView?.({ block: 'center' })
    }, SPOTS[spot].wait)
    return () => clearTimeout(t)
  }, [spot, spotDone, ready, setup])

  if (plan.data === null) return <Page>{plan.status === 'error' ? <ErrorState onRetry={plan.retry} /> : <LoadingState variant="stat" count={4} />}</Page>
  const p = plan.data
  const free = freeView(p, span, today, nami.money)
  const over = p.livre < 0
  const changeSpan = (to: Span) => {
    const next = freeView(p, to, today, nami.money)
    setSpan(to)
    setSaid(`${next.label}: ${nami.money(next.value)}`)
  }
  if (setup) return <SetupWizard onDone={(saved) => { setWizard(false); if (saved) nami.tour.first() }} onClose={p.needs_setup ? undefined : () => setWizard(false)} />

  return (
    <ScreenMoved.Provider value={moved}>
      <Page>
        <div className={over ? 'nm-home nm-over' : 'nm-home'} ref={review} onClickCapture={guard}>
          {plan.stale && (
            <div className="nm-stale" role="status">
              <span>Não consegui atualizar. Estes números são de antes.</span>
              <Button size="sm" onClick={plan.retry}>Tentar de novo</Button>
            </div>
          )}
          <Hero
            eyebrow={free.label}
            eyebrowIcon={over ? 'info' : 'savings'}   // cofrinho só quando há dinheiro livre
            title={<Swap k={free.label}>{nami.money(free.value)}</Swap>}
            meta={
              <div className="nm-hero-meta">
                {p.inbox_pendente > 0 && <strong>Inclui {nami.money(p.inbox_pendente)} pra conferir</strong>}
                {free.lines.map((line) => <span key={line}>{line}</span>)}
              </div>
            }
            actions={p.renda_total === 0
              ? <Button variant="ghost" onClick={() => setWizard(true)}>Dizer quanto entra por mês</Button>
              : free.canSwitch ? <SegmentedControl label="Ver o livre de" value={span} options={SPANS} onChange={changeSpan} /> : undefined}
          />
          <span className="ds-sr-only" aria-live="polite">{said}</span>
          {last && <Button className="nm-undo" variant="ghost" size="sm" icon="undo" onClick={() => { used.current = 'undo'; nami.undoLatest() }}>{`Desfazer · ${last.message}`}</Button>}
          <TourInvite />
          <DebtCheerCard />
          <Inbox inbox={inbox} today={today} />
          {next && <NextDue item={next} itemKey={payableKey(next)} today={today} stale={plan.stale} asked={asked.get(next.id)} onTouch={() => { used.current = 'pay' }} onPaid={() => plan.drop(payableKey(next))} />}
          {/* Só aparece quando há o que ver lá (FR-059). A frase não fala em atraso como falha: só diz onde está a ajuda. */}
          {(p.tem_divida_atrasada || p.tem_parcela_divida_mes) && (
            <Button className="nm-go" block iconRight="right" onClick={() => nami.goto('debts')}>{p.tem_divida_atrasada ? 'Tem uma dívida pedindo atenção' : 'Minhas dívidas deste mês'}</Button>
          )}
          <section ref={capture} tabIndex={-1} className="nm-capture" aria-labelledby="nm-cap">
            <SectionHeader title="Lançar" id="nm-cap" />
            {nami.sources.length > 0 ? <EntryCapture /> : (
              <div className="ds-card nm-pend">
                <p>Para lançar, a Nami precisa saber de onde o dinheiro sai.</p>
                <Button icon="bank" onClick={() => nami.goto('accounts')}>Cadastrar conta</Button>
              </div>
            )}
          </section>
          {/* Depois de "Lançar": as metas não empurram o número nem as ações para fora da primeira tela do celular (FR-037). */}
          <GoalNudge items={p.metas_semana} />
          {/* Uma ideia nunca passa na frente do que pede ação: fica depois de conferir, pagar e lançar. */}
          <TipSuggestionCard />
          <div>
            <Button block iconRight={open ? 'up' : 'down'} aria-expanded={open} aria-controls="nm-detalhes" onClick={() => { setOpen(!open); setOpened(true) }}>{open ? 'Esconder detalhes do mês' : 'Ver detalhes do mês'}</Button>
            <Collapse open={open} id="nm-detalhes">{opened && <MonthDetails current={p} today={today} asked={asked} />}</Collapse>
          </div>
          <Button className="nm-ignore" variant="ghost" size="sm" icon="help" onClick={() => nami.openGuide('livre')}>Como funciona</Button>
        </div>
      </Page>
    </ScreenMoved.Provider>
  )
}
