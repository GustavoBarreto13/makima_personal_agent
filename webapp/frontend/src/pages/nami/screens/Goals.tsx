// Metas (spec 092, US 5): juntar, comprar e quitar dívida. Lista curta → detalhe com um passo por vez.

import { useEffect, useRef, useState } from 'react'
import { fmtDate } from '../../../design/core/format'
import { Button, Collapse, EmptyState, ErrorState, Icon, InfoRow, LoadingState, Page, ProgressBar, SectionHeader, type IconName } from '../../../design'
import { ApiError } from '../../../lib/api'
import { GoalForm, GoalMoneyForm, GoalUseForm } from '../components/GoalForms'
import { useNami } from '../context'
import { goalsApi, newRequestId, type Goal, type GoalAction, type GoalPatch } from '../goalsApi'
import { friendly } from '../lib/errors'
import { dayOf, debtWay, goalLine } from '../lib/goals'
import { useKeep } from '../lib/useKeep'
import { ScreenMoved, useScreenGuard, useTapLock } from '../lib/useTapLock'

/** Quantas metas ficam à vista; o resto fica recolhido. */
const VISIBLE = 3
const MOVES = { separar: 'Separado', devolver: 'Voltou para o livre', usar: 'Usado na compra' }

export function Goals() {
  const nami = useNami()
  const view = useKeep(() => goalsApi.list(true), 'metas', nami.rev)
  const [openId, setOpenId] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [more, setMore] = useState(false)
  if (openId) return <GoalDetail id={openId} onBack={() => setOpenId(null)} />
  if (view.data === null) return <Page>{view.status === 'error' ? <ErrorState onRetry={view.retry} /> : <LoadingState count={3} />}</Page>
  const active = view.data.metas.filter((g) => !g.arquivada)
  const rest = [...active.slice(VISIBLE), ...view.data.metas.filter((g) => g.arquivada)]
  const card = (g: Goal) => <GoalCard key={g.id} goal={g} onOpen={() => setOpenId(g.id)} />
  return (
    <Page>
      <div className="nm-goals">
        {view.stale && <div className="nm-stale" role="status"><span>Não consegui atualizar. Estes números são de antes.</span><Button size="sm" onClick={view.retry}>Tentar de novo</Button></div>}
        {active.length === 0
          ? <EmptyState icon="goal" title="Um plano para o que você quer" hint="Diga o que quer juntar, comprar ou quitar. A Nami conta quanto separar por semana." action={<Button variant="primary" icon="add" onClick={() => setCreating(true)}>Criar uma meta</Button>} />
          : <>
            {active.slice(0, VISIBLE).map(card)}
            <Button block icon="add" onClick={() => setCreating(true)}>Nova meta</Button>
          </>}
        {rest.length > 0 && (
          <div>
            <Button block variant="ghost" iconRight={more ? 'up' : 'down'} aria-expanded={more} aria-controls="nm-outras" onClick={() => setMore(!more)}>{more ? 'Esconder as outras' : `Ver as outras (${rest.length})`}</Button>
            <Collapse open={more} id="nm-outras"><div className="nm-goals">{rest.map(card)}</div></Collapse>
          </div>
        )}
      </div>
      {creating && <GoalForm onClose={() => setCreating(false)} onDone={(g) => { if (g) setOpenId(g.id) }} />}
    </Page>
  )
}

function GoalCard({ goal: g, onOpen }: { goal: Goal; onOpen: () => void }) {
  const { money } = useNami()
  return (
    <button type="button" className="ds-card nm-pend nm-goal" onClick={onOpen}>
      <span className="nm-goal-top"><Icon name={g.icon as IconName} size={20} /><b>{g.name}</b><Icon name="right" size={16} /></span>
      <ProgressBar value={g.pct} label={`${g.name}: ${g.pct}%`} />
      <span className="nm-goal-nums"><span>{money(g.guardado + g.usado)} de {money(g.valor)}</span><span>{g.arquivada ? 'Arquivada' : goalLine(g, money)}</span></span>
    </button>
  )
}

function GoalDetail({ id, onBack }: { id: string; onBack: () => void }) {
  const nami = useNami()
  const { money } = nami
  // Desfazer a criação apaga a meta: em vez de mostrar uma que não existe mais, volta para a lista.
  const view = useKeep(() => goalsApi.get(id).catch((e: unknown) => {
    if (e instanceof ApiError && e.status === 404) onBack()
    throw e
  }), id, nami.rev)
  const [form, setForm] = useState<'edit' | 'save' | 'take' | 'use' | null>(null)
  const [history, setHistory] = useState(false)
  const [note, setNote] = useState('')
  const [cheer, setCheer] = useState(false)
  const request = useRef(newRequestId())
  const g = view.data?.meta
  const { busy, run } = useTapLock(id)
  const { moved, guard } = useScreenGuard(g ? [g.situacao, g.cabe, g.sugestao_semana, g.arquivada].join() : null)

  // A comemoração aparece uma vez só: o servidor diz quem marcou primeiro, então outra aba ou outro dia não repete.
  const mustCheer = g?.comemorar ?? false
  useEffect(() => {
    if (mustCheer) goalsApi.celebrated(id).then((r) => { if (r.primeira) setCheer(true) }, () => undefined)
  }, [mustCheer, id])

  const back = <Button variant="ghost" size="sm" icon="left" onClick={onBack}>Todas as metas</Button>
  if (!g || !view.data) return <Page>{back}{view.status === 'error' ? <ErrorState onRetry={view.retry} /> : <LoadingState count={3} />}</Page>

  const act = (message: string, call: () => Promise<GoalAction>) => void run(['acao'], async () => {
    setNote('')
    try {
      const r = await call()
      request.current = newRequestId()
      nami.offerUndo(message, { type: 'goal', token: r.undo_token })
      nami.reload()
    } catch (e) { setNote(friendly(e, 'Não consegui guardar agora. Confira a internet e tente de novo.')) }
  })
  const patch = (message: string, body: GoalPatch) => act(message, () => goalsApi.update(id, body))
  const sending = busy.size > 0
  const isDebt = g.divida !== null
  const ready = g.situacao === 'pronta'
  const trip = view.data.orcamento_viagem

  return (
    <ScreenMoved.Provider value={moved}>
      <Page>
        <div className="nm-goals" onClickCapture={guard}>
          <div>{back}</div>
          {cheer && <section className="ds-card nm-pend" role="status"><p className="nm-pend-top"><b>{g.name}: você chegou lá!</b></p><p className="nm-note">{isDebt ? 'Essa dívida acabou. O que ia para ela agora é seu.' : `${money(g.guardado + g.usado)} juntados, de pouco em pouco.`}</p></section>}
          <section className="ds-card nm-pend" aria-labelledby="nm-meta">
            <h2 id="nm-meta" className="nm-goal-top"><Icon name={g.icon as IconName} size={22} /><span>{g.name}</span></h2>
            <ProgressBar value={g.pct} label={`${g.pct}%`} />
            <p className="nm-goal-nums"><span>{money(g.guardado + g.usado)} de {money(g.valor)}</span><span>{ready ? 'Completa' : `Faltam ${money(g.falta)}`}</span></p>
            {g.usado > 0 && <p className="nm-note">{g.guardado > 0 ? `${money(g.usado)} já usados, ${money(g.guardado)} ainda guardados` : `${money(g.usado)} já usados`}</p>}
            {!isDebt && g.por_semana > 0 && <p className="nm-note">{money(g.por_semana)} por semana, cerca de {money(g.por_mes)} por mês{g.data_alvo ? `, até ${dayOf(g.data_alvo)}` : g.data_estimada ? `. Fica pronta perto de ${dayOf(g.data_estimada)}` : ''}</p>}
            {(isDebt || g.por_semana === 0) && !ready && <p className="nm-note">{goalLine(g, money)}</p>}
            <div className="nm-two">
            {g.arquivada ? <Button variant="primary" disabled={sending} onClick={() => act(`${g.name} de volta`, () => goalsApi.archive(id, false))}>Trazer de volta</Button>
              : ready ? (isDebt || g.guardado === 0 ? <Button disabled={sending} onClick={() => act(`${g.name} arquivada`, () => goalsApi.archive(id, true))}>Arquivar</Button> : <Button variant="primary" onClick={() => setForm('use')}>Usei o dinheiro</Button>)
                : isDebt ? <Button variant="primary" onClick={() => nami.goto('debts')}>Ver Minhas dívidas</Button>
                  : g.situacao === 'escolher_data' ? <Button variant="primary" onClick={() => setForm('edit')}>Escolher nova data</Button>
                    : (
                      <>
                        {g.sugestao_semana > 0 && <Button variant="primary" disabled={sending} onClick={() => act(`${money(g.sugestao_semana)} separados para ${g.name}`, () => goalsApi.save(id, g.sugestao_semana, request.current))}>Separei {money(g.sugestao_semana)}</Button>}
                        <Button variant={g.sugestao_semana > 0 ? undefined : 'primary'} onClick={() => setForm('save')}>{g.sugestao_semana > 0 ? 'Outro valor' : 'Separar'}</Button>
                      </>
                    )}
            </div>
            {note && <p className="nm-pend-note" role="alert">{note}</p>}
          </section>

          {!g.cabe && g.saidas && !g.arquivada && (
            <section className="ds-card nm-pend" aria-labelledby="nm-cabe">
              <p className="nm-pend-top"><b id="nm-cabe">{g.cabe_por_semana > 0 ? `Costuma sobrar ${money(g.cabe_por_semana)} por semana` : 'Hoje ainda não sobra para esta meta'}</b></p>
              <p className="nm-note">A meta pede {money(g.por_semana)}{g.saidas.nova_data ? '. Dá para resolver de dois jeitos:' : ' por semana.'}</p>
              {g.saidas.nova_data?.data && <Button block disabled={sending} onClick={() => patch(`Nova data de ${g.name}`, { data_alvo: g.saidas?.nova_data?.data })}>Mudar para {dayOf(g.saidas.nova_data.data)}</Button>}
              <p className="nm-note">{g.saidas.nova_data ? `Ou manter${g.data_alvo ? ' a data' : ' assim'}, separando ${money(g.saidas.valor_necessario.por_semana)} por semana.` : 'Dá para começar com um valor menor e aumentar depois.'}</p>
              {!g.saidas.nova_data && <Button block onClick={() => setForm('edit')}>Mudar o valor</Button>}
            </section>
          )}

          {trip !== null && trip > 0 && trip !== g.valor && !g.arquivada && (
            <section className="ds-card nm-pend"><p className="nm-note">O orçamento da viagem agora é {money(trip)}.</p><Button disabled={sending} onClick={() => patch(`Valor de ${g.name}`, { valor: trip })}>Usar esse valor</Button></section>
          )}

          {g.divida?.caminhos && (
            <section aria-labelledby="nm-caminhos">
              <SectionHeader title="Dois caminhos" id="nm-caminhos" />
              <div className="ds-card nm-pend">
                {g.divida.caminhos.opcoes.map((w) => <p key={w.por_mes}>{debtWay(w, money)}</p>)}
                {g.divida.caminhos.economia !== null && g.divida.caminhos.economia > 0 && <p><b>No segundo você economiza {money(g.divida.caminhos.economia)} de juros.</b></p>}
                <p className="nm-note">É uma estimativa. {g.divida.pagando_hoje > 0 ? 'O que vai para ela no mês já sai do livre.' : 'Para começar, combine um valor em Minhas dívidas.'}</p>
              </div>
            </section>
          )}

          {g.compra && (
            <section aria-labelledby="nm-compra">
              <SectionHeader title="À vista ou parcelado" id="nm-compra" />
              <div className="ds-list">
                <InfoRow title="Juntar e pagar à vista" detail={g.data_alvo ?? g.data_estimada ? `Até ${dayOf((g.data_alvo ?? g.data_estimada)!)}` : 'Quando juntar tudo'} value={money(g.compra.avista.total)} />
                <InfoRow title={`${g.compra.parcelado.parcelas}x de ${money(g.compra.parcelado.valor_parcela)}`} detail={g.compra.parcelado.cabe ? 'A parcela cabe no que costuma sobrar' : 'A parcela não cabe no que costuma sobrar'} value={money(g.compra.parcelado.total)} />
              </div>
              {g.compra.diferenca > 0 && <p className="nm-note">Parcelando, sai {money(g.compra.diferenca)} mais caro.</p>}
            </section>
          )}

          {view.data.movimentos.length > 0 && (
            <div>
              <Button block variant="ghost" iconRight={history ? 'up' : 'down'} aria-expanded={history} aria-controls="nm-movs" onClick={() => setHistory(!history)}>{history ? 'Esconder o que já separei' : 'Ver o que já separei'}</Button>
              <Collapse open={history} id="nm-movs"><div className="ds-list">{view.data.movimentos.map((m) => <InfoRow key={m.id} title={MOVES[m.tipo]} detail={fmtDate(m.data)} value={money(Math.abs(m.valor))} />)}</div></Collapse>
            </div>
          )}

          {!g.arquivada && (
            <div className="nm-goal-more">
              <Button variant="ghost" size="sm" onClick={() => setForm('edit')}>Editar</Button>
              {!isDebt && !ready && g.guardado > 0 && <Button variant="ghost" size="sm" onClick={() => setForm('use')}>Usei o dinheiro</Button>}
              {!isDebt && g.guardado > 0 && <Button variant="ghost" size="sm" onClick={() => setForm('take')}>Tirar dinheiro</Button>}
              {!(ready && (isDebt || g.guardado === 0)) && <Button variant="ghost" size="sm" disabled={sending} onClick={() => act(`${g.name} arquivada`, () => goalsApi.archive(id, true))}>Arquivar</Button>}
            </div>
          )}
        </div>
        {form === 'edit' && <GoalForm goal={g} onClose={() => setForm(null)} />}
        {form === 'use' && <GoalUseForm goal={g} onClose={() => setForm(null)} />}
        {(form === 'save' || form === 'take') && <GoalMoneyForm goal={g} taking={form === 'take'} onClose={() => setForm(null)} />}
      </Page>
    </ScreenMoved.Provider>
  )
}
