// Início: "quanto ainda posso gastar?" e só o que pede ação agora (spec 092). Ordem aprovada pelo dono:
//   livre do mês → pra conferir → próximo vencimento → linha rápida → detalhes do mês (recolhidos).
// Recarregar é sempre silencioso: a tela não pisca e o que está sendo digitado não some.

import { useLayoutEffect, useRef, useState } from 'react'
import { fmtDate, MONTHS_LONG, todayISO } from '../../../design/core/format'
import { useAutoRefresh } from '../../../design/headless/useAutoRefresh'
import { Button, Collapse, ErrorState, Hero, LoadingState, Page, SectionHeader } from '../../../design'
import { EntryCapture } from '../components/EntryCapture'
import { FETCH, Inbox, VISIBLE } from '../components/Inbox'
import { MonthDetails } from '../components/MonthDetails'
import { NextDue } from '../components/NextDue'
import { SetupWizard } from '../components/SetupWizard'
import { useNami } from '../context'
import { payableKey } from '../lib/pay'
import { useKeep } from '../lib/useKeep'
import { ScreenMoved, useScreenGuard } from '../lib/useTapLock'
import { namiApi } from '../namiApi'
import type { Plan } from '../types'

/** De quanto em quanto (ms) o Início se atualiza sozinho, além de sempre que a pessoa volta para o app. */
const REFRESH_MS = 5 * 60_000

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
  useAutoRefresh(nami.reload, REFRESH_MS)

  const next = plan.data?.a_pagar.find((x) => !plan.isDropped(payableKey(x)))
  // Contas que uma pendência de "Pra conferir" parece estar pagando.
  // O texto diz onde está a pergunta: só as primeiras pendências ficam à vista.
  const asked = new Map<string, string>()
  const waiting = (inbox.data?.items ?? []).filter((i) => !inbox.isDropped(i.id))
  waiting.forEach((i, n) => {
    const id = i.maybe_recurrence?.id
    if (id && !asked.has(id)) asked.set(id, n < VISIBLE ? 'Confira acima' : 'Está em Pra conferir')
  })
  const setup = plan.data !== null && (plan.data.needs_setup || wizard)
  const last = nami.lastUndo
  // Quando uma seção encolhe, a de baixo sobe para debaixo do dedo: a tela inteira ignora toques por um instante.
  const { moved, guard } = useScreenGuard(plan.data === null ? null : [setup, plan.stale, next && payableKey(next), last?.id].join())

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

  if (plan.data === null) return <Page>{plan.status === 'error' ? <ErrorState onRetry={plan.retry} /> : <LoadingState variant="stat" count={4} />}</Page>
  const p = plan.data
  if (setup) return <SetupWizard onDone={() => setWizard(false)} onClose={p.needs_setup ? undefined : () => setWizard(false)} />

  return (
    <ScreenMoved.Provider value={moved}>
      <Page>
        <div className="nm-home" ref={review} onClickCapture={guard}>
          {plan.stale && (
            <div className="nm-stale" role="status">
              <span>Não consegui atualizar. Estes números são de antes.</span>
              <Button size="sm" onClick={plan.retry}>Tentar de novo</Button>
            </div>
          )}
          <Hero
            eyebrow={`Livre pra gastar em ${MONTHS_LONG[Number(p.month.slice(5, 7)) - 1]}`}
            eyebrowIcon="savings"
            title={<>{p.livre < 0 ? '− ' : ''}{nami.money(Math.abs(p.livre))}</>}
            meta={<HeroMeta plan={p} today={today} />}
            actions={p.renda_total === 0 ? <Button variant="ghost" onClick={() => setWizard(true)}>Dizer quanto entra por mês</Button> : undefined}
          />
          {last && <Button className="nm-undo" variant="ghost" size="sm" icon="undo" onClick={() => { used.current = 'undo'; nami.undoLatest() }}>{`Desfazer · ${last.message}`}</Button>}
          <Inbox inbox={inbox} today={today} />
          {next && <NextDue item={next} itemKey={payableKey(next)} today={today} stale={plan.stale} asked={asked.get(next.id)} onTouch={() => { used.current = 'pay' }} onPaid={() => plan.drop(payableKey(next))} />}
          <section ref={capture} tabIndex={-1} className="nm-capture" aria-labelledby="nm-cap">
            <SectionHeader title="Lançar" id="nm-cap" />
            {nami.sources.length > 0 ? <EntryCapture /> : (
              <div className="ds-card nm-pend">
                <p>Para lançar, a Nami precisa saber de onde o dinheiro sai.</p>
                <Button icon="bank" onClick={() => nami.goto('accounts')}>Cadastrar conta</Button>
              </div>
            )}
          </section>
          <div>
            <Button block iconRight={open ? 'up' : 'down'} aria-expanded={open} aria-controls="nm-detalhes" onClick={() => { setOpen(!open); setOpened(true) }}>{open ? 'Esconder detalhes do mês' : 'Ver detalhes do mês'}</Button>
            <Collapse open={open} id="nm-detalhes">{opened && <MonthDetails current={p} today={today} asked={asked} />}</Collapse>
          </div>
        </div>
      </Page>
    </ScreenMoved.Provider>
  )
}

/** As frases curtas embaixo do número: o que está incluído nele e como lê-lo. */
function HeroMeta({ plan, today }: { plan: Plan; today: string }) {
  const { money } = useNami()
  const since = plan.tracking_since
  const reading = plan.base === 'estimativa'
    ? `É uma estimativa até o fim do mês, contando ${since && since !== today ? `desde ${fmtDate(since)}` : 'a partir de hoje'}`
    : plan.livre < 0
      ? `Já saiu ${money(-plan.livre)} a mais do que entra neste mês`
      : plan.livre_por_dia !== null ? `≈ ${money(plan.livre_por_dia)} por dia nos próximos ${plan.dias_restantes} dias` : 'Fim do mês'
  return (
    <div className="nm-hero-meta">
      {plan.inbox_pendente > 0 && <strong>Inclui {money(plan.inbox_pendente)} pra conferir</strong>}
      <span>{reading.replace(/\.$/, '')}.</span>
    </div>
  )
}
