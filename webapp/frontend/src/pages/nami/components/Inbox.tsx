// "Pra conferir": as compras que o banco avisou, até 3 por vez. Um toque em "Tá certo" lança; nada é lançado sozinho.
// A linha só some depois que o servidor confirma. Se a internet falhar, ela volta a aceitar toques e diz o que houve.

import { useRef, useState } from 'react'
import { addDaysISO, fmtRelative, MONTHS_LONG } from '../../../design/core/format'
import { toast } from '../../../design/headless/toast'
import { ApiError } from '../../../lib/api'
import { Button, Chip, ErrorState, LoadingState, SectionHeader } from '../../../design'
import { useNami } from '../context'
import { categoriesFor, NO_CATEGORY } from '../lib/categories'
import { friendly } from '../lib/errors'
import { refundEffect, refundOption, refundQuestion } from '../lib/refund'
import { useReturnFocus } from '../lib/useReturnFocus'
import { useTapLock } from '../lib/useTapLock'
import { namiApi } from '../namiApi'
import { entradasApi } from '../entradasApi'
import { useKeep, type Keep } from '../lib/useKeep'
import type { InboxChoice, InboxItem, InboxPatch } from '../types'
import { Boleto } from './Boleto'
import { InboxForm, formOf, type FormDraft } from './InboxForm'
import { Word } from './Word'

export type InboxData = { items: InboxItem[]; total: number; total_valor: number }

/** Quantas aparecem por vez (regra de poucas escolhas: FR-087). */
export const VISIBLE = 3
/** Quantas buscar: as próximas já ficam prontas para entrar no lugar das resolvidas. */
export const FETCH = VISIBLE * 2
/** A partir de quantas na fila vale oferecer "Ignorar as mais antigas", e as opções. */
const MANY = 10
const OLD_DAYS = [7, 30, 90]

const FORMA: Record<string, string> = { credito: 'crédito', debito: 'débito', pix: 'PIX', boleto: 'boleto' }
const OFFLINE = 'Não consegui enviar agora. Nada se perdeu: confira a internet e tente de novo.'

const nameOf = (i: InboxItem) => i.merchant ?? (i.kind === 'entrada' ? 'Entrada sem nome' : 'Compra sem nome')
/** A Nami não entendeu o aviso, ou o banco não disse o valor. */
const unread = (i: InboxItem) => i.kind === 'nao_entendi' || i.valor === null
/** Não se sabe de qual cartão ou conta saiu (cartão novo, por exemplo): o servidor não lança sem isso. */
const noOrigin = (i: InboxItem) => !i.card_id && !i.account_id
/** Falta alguma informação para lançar: a linha oferece "Completar" no lugar de "Tá certo". */
const incomplete = (i: InboxItem) => unread(i) || noOrigin(i)

/** "Parece a sua conta Internet, R$ 100,00, vence dia 25." Entrada fala de renda: "o seu Salário". */
const recurrenceText = (i: InboxItem, rec: NonNullable<InboxItem['maybe_recurrence']>, money: (v: number) => string) => {
  const day = Number(rec.due.slice(8, 10))
  return i.kind === 'entrada' ? `Parece o seu ${rec.name}, ${money(rec.valor)}, previsto para o dia ${day}.` : `Parece a sua conta ${rec.name}, ${money(rec.valor)}, vence dia ${day}.`
}

/** "Parece a parcela 5 de 24 do Carro, R$ 500,00, vence dia 10." Com outro valor, diz o previsto e o que muda. */
const loanText = (i: InboxItem, loan: NonNullable<InboxItem['maybe_loan']>, money: (v: number) => string) => {
  const which = `Parece a parcela ${loan.parcela_numero} de ${loan.num_parcelas} de ${loan.name}`
  return loan.valor_diferente
    ? `${which}, com outro valor: o previsto era ${money(loan.valor)} e saiu ${money(i.valor ?? 0)}.`
    : `${which}, que vence dia ${Number(loan.due.slice(8, 10))}.`
}

/** Troca (ou limpa, com `null`) a entrada `id` de um dicionário, sem alterar o original. */
function put<T>(map: Record<string, T>, id: string, value: T | null): Record<string, T> {
  const next = { ...map }
  if (value === null) delete next[id]
  else next[id] = value
  return next
}

/** Quantas categorias aparecem antes de "Ver todas". */
const QUICK = 6

/** O que está aberto dentro de uma linha: a troca de categoria (`all`: com a lista inteira), o formulário ou a escolha
 *  entre compras parceladas iguais. */
type Panel = { id: string; kind: 'category' | 'form' | 'refund'; all?: boolean } | null

/** As perguntas que uma pendência pode trazer. */
type Asks = Pick<InboxItem, 'maybe_duplicate_of' | 'maybe_recurrence' | 'maybe_installment_refund' | 'maybe_loan'>
/** Além do repetido, há outra pergunta esperando resposta (conta fixa, estorno de parcelado ou parcela de empréstimo)? */
const asksMore = (i: InboxItem) => !!i.maybe_loan || !!i.maybe_recurrence || !!i.maybe_installment_refund?.length

export function Inbox({ inbox, today }: { inbox: Keep<InboxData>; today: string }) {
  const nami = useNami()
  const [panel, setPanel] = useState<Panel>(null)
  // Avisos por linha.
  const [notes, setNotes] = useState<Record<string, string>>({})
  // Perguntas que o servidor só descobriu na hora de confirmar (repetido, conta fixa ou estorno de compra parcelada).
  const [asks, setAsks] = useState<Record<string, Asks>>({})
  // Respondidas com "É outro gasto". Fica só aqui: nada é enviado enquanto faltar responder a segunda pergunta.
  const [notDup, setNotDup] = useState<Record<string, true>>({})
  // O que foi digitado fica aqui em cima, por id: se a lista andar ou recarregar, o texto continua guardado.
  const [drafts, setDrafts] = useState<Record<string, FormDraft>>({})
  const [top, setTop] = useState<string[] | null>(null)
  const listRef = useRef<HTMLDivElement>(null)
  // Boletos do e-mail e contas que chegaram. Se esta busca falhar, as compras continuam funcionando sozinhas.
  const entradas = useKeep(() => entradasApi.get(), 'entradas', nami.rev)
  const [askOld, setAskOld] = useState(false)
  // No máximo um boleto por vez, e ele ocupa um dos três lugares.
  const boletos = (entradas.data?.boletos ?? []).filter((b) => !entradas.isDropped(b.id)).slice(0, 1)
  const contas = (entradas.data?.contas ?? []).filter((c) => !entradas.isDropped(c.undo_token))

  const waiting = (inbox.data?.items ?? []).filter((i) => !inbox.isDropped(i.id))
    .map((i) => ({
      ...i,
      maybe_duplicate_of: notDup[i.id] ? null : i.maybe_duplicate_of ?? asks[i.id]?.maybe_duplicate_of ?? null,
      maybe_recurrence: i.maybe_recurrence ?? asks[i.id]?.maybe_recurrence ?? null,
      maybe_installment_refund: i.maybe_installment_refund ?? asks[i.id]?.maybe_installment_refund ?? null,
      maybe_loan: i.maybe_loan ?? asks[i.id]?.maybe_loan ?? null,
    }))
  const shown = waiting.slice(0, VISIBLE - boletos.length)
  const firstRefund = shown.find((i) => i.kind === 'estorno')?.id   // só ele explica a palavra
  const hidden = (inbox.data?.items.length ?? 0) - waiting.length
  const laterItems = Math.max(0, (inbox.data?.total ?? 0) - hidden - shown.length)
  const goneBoletos = (entradas.data?.boletos.length ?? 0) - (entradas.data?.boletos ?? []).filter((b) => !entradas.isDropped(b.id)).length
  const later = laterItems + Math.max(0, (entradas.data?.boletos_total ?? 0) - goneBoletos - boletos.length)
  // Tudo que muda a altura da lista ou troca os botões de uma linha por outros (uma pergunta no lugar do "Tá certo").
  const { busy, run } = useTapLock([
    inbox.data === null, inbox.stale, later > 0, !!panel?.all, panel?.kind === 'refund',
    ...shown.map((i) => [i.id, !!i.maybe_duplicate_of, asksMore(i), incomplete(i), notes[i.id] ?? ''].join(':')),
  ].join('|'))
  // "Tudo certo" só leva o que dá para lançar sem perguntar nada.
  const ready = shown.filter((i) => !incomplete(i) && !i.maybe_duplicate_of && !asksMore(i))
  const anyBusy = ready.some((i) => busy.has(i.id))

  // O botão usado some (ou desabilita) e leva o foco do teclado junto; estes ajudantes dizem para onde ele volta.
  const goFocus = useReturnFocus()
  /** Procura um elemento dentro da linha `id`. */
  const inRow = (id: string, selector: string) => () =>
    [...(listRef.current?.querySelectorAll<HTMLElement>('[data-item]') ?? [])].find((el) => el.dataset.item === id)?.querySelector<HTMLElement>(selector)
  const openForm = (id: string) => { goFocus(inRow(id, 'form button, form input')); setPanel({ id, kind: 'form' }) }
  /** Fecha o que estiver aberto na linha e devolve o foco para o botão que a pessoa usaria em seguida. */
  const closePanel = (id: string, selector = '[data-foco="principal"]') => { goFocus(inRow(id, selector)); setPanel(null) }

  /** Linhas resolvidas: somem, e o que se sabia delas é esquecido (se voltarem pelo Desfazer, perguntam de novo). */
  const settle = (ids: string[]) => {
    if (ids.length === 0) return
    ids.forEach(inbox.drop)
    goFocus(() => listRef.current)
    setPanel((p) => (p && ids.includes(p.id) ? null : p))
    setAsks((a) => ids.reduce((acc, id) => put(acc, id, null), a))
    setNotDup((a) => ids.reduce((acc, id) => put(acc, id, null), a))
  }

  /** Envia uma ação com os ids travados e mostra a falha nas próprias linhas. */
  const act = (ids: string[], work: () => Promise<void>) => run(ids, async () => {
    const from = document.activeElement as HTMLElement | null
    setNotes((n) => ids.reduce((acc, id) => put(acc, id, null), n))
    try { await work() }
    catch (e) {
      const message = friendly(e, OFFLINE)
      goFocus(() => (from?.isConnected ? from : listRef.current))   // não deu: volta para o botão usado, para tentar de novo
      if (e instanceof ApiError && e.status === 409) {
        // Já resolvida em outro lugar (celular, outra aba): a lista se atualiza e a linha sai. O aviso fica num toast,
        // porque a linha some; o Desfazer da ação anterior continua onde estava.
        toast(message)
        nami.reload()
        return
      }
      setNotes((n) => ids.reduce((acc, id) => put(acc, id, message), n))
    }
  })

  const accept = async (items: InboxItem[], choice: InboxChoice = {}) => {
    const r = await namiApi.acceptInbox(items.map((i) => i.id), choice)
    settle(r.accepted.map((a) => a.id))
    r.needs_confirmation.forEach((i) => {
      // A tela inteira precisa saber da pergunta: o próximo vencimento não oferece "Paguei" para a mesma conta.
      inbox.patch((d) => ({ ...d, items: d.items.map((x) => (x.id === i.id ? { ...x, maybe_recurrence: i.maybe_recurrence, maybe_loan: i.maybe_loan } : x)) }))
      setAsks((a) => ({ ...a, [i.id]: { maybe_duplicate_of: i.maybe_duplicate_of, maybe_recurrence: i.maybe_recurrence, maybe_installment_refund: i.maybe_installment_refund, maybe_loan: i.maybe_loan } }))
      goFocus(inRow(i.id, '[data-foco="pergunta"]'))   // quem usa leitor de tela ouve a pergunta antes das respostas
    })
    r.failed.forEach((f) => {
      setNotes((n) => put(n, f.id, f.message))
      if (!choice.installment_refund_ids?.[f.id]) return
      // A compra parcelada mudou enquanto a pergunta estava na tela (já cancelada, por exemplo). O aviso diz o motivo e a
      // lista se atualiza: se a pergunta não vale mais, volta o "Tá certo", que lança como estorno comum.
      setAsks((a) => put(a, f.id, null))
      closePanel(f.id, '[data-foco="aviso"]')
      nami.reload()
    })
    if (r.undo_ids.length > 0) {
      const one = items.find((i) => i.id === r.accepted[0]?.id)
      const done = one && choice.installment_refund_ids?.[one.id] ? 'Parcelas canceladas' : one && choice.loan_ids?.[one.id] ? 'Parcela paga' : 'Lançado'
      nami.offerUndo(r.accepted.length === 1 && one ? `${done}: ${nameOf(one)}` : `${r.accepted.length} lançados`, { type: 'inbox', ids: r.undo_ids }, r.accepted.map((a) => a.id))
    }
    if (r.accepted.length > 0) nami.reload()
  }

  const ignore = (i: InboxItem) => act([i.id], async () => {
    const r = await namiApi.ignoreInbox([i.id])
    settle(r.ignored)
    if (r.undo_ids.length > 0) nami.offerUndo(`Ignorado: ${nameOf(i)}`, { type: 'inbox', ids: r.undo_ids }, r.ignored)
    nami.reload()
  })

  /** Decisões já tomadas nesta linha: "É outro gasto" vai junto com o que vier depois. */
  const forced = (i: InboxItem): InboxChoice => (notDup[i.id] ? { force_ids: [i.id] } : {})
  const sayNotDup = (i: InboxItem) => {
    setNotDup((n) => ({ ...n, [i.id]: true }))
    if (noOrigin(i)) openForm(i.id)
    else if (asksMore(i)) goFocus(inRow(i.id, '[data-foco="pergunta"]'))
    else void act([i.id], () => accept([i], { force_ids: [i.id] }))
  }

  /** "É essa": este estorno cancela a compra parcelada `groupId`. Se antes ele parecia repetido, essa resposta vai junto. */
  const refund = (i: InboxItem, groupId: string) => void act([i.id], () => accept([i], { ...forced(i), installment_refund_ids: { [i.id]: groupId } }))

  /** Corrige campos da pendência e guarda o que havia antes. `completing`: o Desfazer se junta ao do lançamento. */
  const edit = async (i: InboxItem, patch: InboxPatch, message: string, completing = false): Promise<InboxItem> => {
    // O servidor diz o que mudou de verdade: escolher uma conta também tira o cartão, e a categoria pode mudar junto.
    const { item, antes } = await namiApi.updateInbox(i.id, patch)
    inbox.patch((d) => ({ ...d, items: d.items.map((x) => (x.id === i.id ? item : x)) }))
    // O item volta com as perguntas refeitas para os dados novos: as descobertas antes da correção não valem mais.
    setAsks((a) => put(a, i.id, null))
    if (Object.keys(antes).length > 0) nami.offerUndo(message, { type: 'inbox-edit', id: i.id, patch: antes, completing })
    return item
  }

  const changeCategory = (i: InboxItem, categoria: string) => {
    if (categoria === i.categoria) { closePanel(i.id, '[data-foco="categoria"]'); return }
    void act([i.id], async () => {
      await edit(i, { categoria }, `Categoria trocada: ${nameOf(i)}`)
      // Se havia outra categoria num formulário fechado sem salvar, vale esta, que é a mais recente. O resto do rascunho fica.
      setDrafts((all) => (all[i.id] ? { ...all, [i.id]: { ...all[i.id], categoria: null } } : all))
      closePanel(i.id, '[data-foco="categoria"]')
    })
  }

  /** Salvar o formulário já lança? Só se faltava algo e não há a pergunta "é o mesmo?" esperando resposta. */
  const launches = (i: InboxItem) => incomplete(i) && !i.maybe_duplicate_of

  /** Formulário: completa o que faltava e já lança, ou só corrige uma pendência que estava inteira (ou que tem pergunta). */
  const submitForm = (i: InboxItem, patch: InboxPatch) => void act([i.id], async () => {
    const item = Object.keys(patch).length > 0 ? await edit(i, patch, `Corrigido: ${patch.merchant ?? nameOf(i)}`, launches(i)) : i
    closePanel(i.id)
    setDrafts((d) => put(d, i.id, null))
    // Corrigiu uma possível repetida: a pergunta continua de pé e é lida de novo, já com os dados certos.
    if (i.maybe_duplicate_of && item.maybe_duplicate_of) goFocus(inRow(i.id, '[data-foco="pergunta"]'))
    if (launches(i)) {
      // Já disse que não é repetido, mas agora parece uma conta fixa ou estorno de parcelado: a linha pergunta antes de lançar.
      if (notDup[i.id] && asksMore(item)) goFocus(inRow(i.id, '[data-foco="pergunta"]'))
      else await accept([item], forced(i))
    } else nami.reload()   // o valor mudou: o "livre" muda junto
  })

  const openCategories = (id: string) => {
    setPanel({ id, kind: 'category' })
    if (top === null) namiApi.getTopCategories().then((r) => setTop(r.items)).catch(() => setTop([]))
  }

  const catName = (id: string) => (id === NO_CATEGORY ? 'Sem categoria' : nami.categories.find((c) => c.id === id)?.name ?? id)
  /** Até 6 categorias para um toque: as mais usadas (ou as primeiras da lista), sempre com a atual entre elas. */
  const quick = (i: InboxItem): string[] => {
    const all = categoriesFor(i.kind, nami.categories).map((c) => c.id)
    const few = (i.kind === 'entrada' || !top?.length ? all : top).slice(0, QUICK)
    const missing = i.categoria !== NO_CATEGORY && all.includes(i.categoria) && !few.includes(i.categoria)
    return missing ? [...few.slice(0, QUICK - 1), i.categoria] : few
  }
  /** As que ficam guardadas em "Ver todas". Vêm depois das primeiras, para nenhuma mudar de lugar ao abrir. */
  const others = (i: InboxItem): string[] => {
    const few = quick(i)
    return categoriesFor(i.kind, nami.categories).map((c) => c.id).filter((id) => !few.includes(id))
  }

  /** "Ignorar as mais antigas que X": some de uma vez, sem bronca, e volta com um Desfazer só. */
  const ignoreOld = (days: number) => void act(shown.map((i) => i.id), async () => {
    const r = await entradasApi.ignoreOld(addDaysISO(today, -days))
    setAskOld(false)
    if (r.undo_token) nami.offerUndo(`${r.ignored} ${r.ignored === 1 ? 'antiga ignorada' : 'antigas ignoradas'}`, { type: 'entrada', token: r.undo_token })
    else toast('Não há nenhuma tão antiga.')
    nami.reload()
  })

  /** A conta voltou a usar o valor cadastrado. */
  const keepOldValue = (token: string) => void run([token], async () => {
    try {
      const r = await entradasApi.undo(token)
      entradas.drop(token)
      toast(r.message)
      nami.reload()
    } catch (e) { toast(friendly(e, OFFLINE), { tone: 'error' }) }
  })

  const body = () => {
    if (inbox.data === null) return inbox.status === 'error' ? <ErrorState title="Não consegui buscar as compras" onRetry={inbox.retry} /> : <LoadingState count={2} />
    if (shown.length === 0 && boletos.length === 0) {
      return later > 0
        ? <LoadingState count={1} label="Buscando as próximas…" />
        : (
          <div className="ds-card nm-pend">
            <p>Nada pra conferir agora. As próximas compras do banco aparecem aqui.</p>
            <Button className="nm-ignore" variant="ghost" size="sm" icon="import" onClick={() => nami.goto('import')}>Importar um arquivo</Button>
          </div>
        )
    }
    return <ul className="nm-inbox" aria-labelledby="nm-conferir">
      {boletos.map((b) => <Boleto key={b.id} boleto={b} today={today} drive={!!entradas.data?.drive_ligado} onDone={() => { entradas.drop(b.id); goFocus(() => listRef.current) }} />)}
      {shown.map((i) => row(i))}
    </ul>
  }

  const row = (i: InboxItem) => {
    const sending = busy.has(i.id)
    const off = sending || inbox.stale   // lista antiga é só para consulta
    const dup = i.maybe_duplicate_of
    // Uma pergunta por vez: primeiro o repetido, depois o que falta preencher, por último a conta fixa ou a compra parcelada.
    const rec = !dup && !incomplete(i) ? i.maybe_recurrence : null
    const refunds = !dup && !incomplete(i) ? i.maybe_installment_refund ?? [] : []
    const loan = !dup && !incomplete(i) ? i.maybe_loan ?? null : null
    const choosing = panel?.id === i.id && panel.kind === 'refund'
    const another = i.kind === 'entrada' ? 'É outra entrada' : i.kind === 'estorno' ? 'É outro estorno' : 'É outro gasto'
    const [yes, no] = i.kind === 'entrada' ? ['É esse', 'É outro'] : ['É essa', 'É outra']
    const name = nameOf(i)
    const meta = [i.kind === 'entrada' && 'Entrada', i.origem_nome, i.forma && FORMA[i.forma], i.installments > 1 && ((i.parcela_inicial ?? 1) > 1 ? `parcela ${i.parcela_inicial} de ${i.installments}, e as próximas` : `em ${i.installments}x`), fmtRelative(i.data, today)].filter(Boolean).join(' · ')
    const formOpen = panel?.id === i.id && panel.kind === 'form'
    const catOpen = panel?.id === i.id && panel.kind === 'category'
    const showAll = catOpen && !!panel.all
    // Entrada só tem uma categoria: não há o que trocar, então o botão vai direto para a correção.
    const single = categoriesFor(i.kind, nami.categories).length <= 1
    return (
      <li key={i.id} data-item={i.id} className="ds-card nm-pend" aria-busy={sending || undefined}>
        {unread(i) ? (
          <>
            <p className="nm-pend-top"><b>{i.kind === 'nao_entendi' ? 'Não entendi bem' : name}</b></p>
            <p className="nm-note">{i.kind === 'nao_entendi' ? 'O banco avisou isto:' : 'O banco não disse o valor em reais.'}</p>
            {i.raw_text && <blockquote className="nm-raw">{i.raw_text}</blockquote>}
          </>
        ) : (
          <>
            <p className="nm-pend-top"><b>{name}</b><span className={i.kind === 'gasto' ? 'nm-amt' : 'nm-amt nm-in'}>{i.kind === 'gasto' ? '' : '+ '}{nami.money(i.valor ?? 0)}</span></p>
            <div className="nm-pend-mid">
              <span className="nm-note">
                {i.kind === 'estorno' && <>{i.id === firstRefund ? <Word id="estorno">Estorno</Word> : 'Estorno'} · </>}
                {meta}
              </span>
              {!formOpen && (
                <Chip data-foco="categoria" className="ds-dim" aria-expanded={single ? undefined : catOpen} aria-label={`${single ? 'Corrigir' : 'Trocar categoria'}: ${catName(i.categoria)} (${name})`} aria-pressed={undefined} disabled={off} onClick={() => (single ? openForm(i.id) : catOpen ? setPanel(null) : openCategories(i.id))}>
                  {catName(i.categoria)} · {single ? 'corrigir' : i.categoria === NO_CATEGORY ? 'escolher' : 'trocar'}
                </Chip>
              )}
            </div>
          </>
        )}

        {catOpen && (
          <div className="nm-pend-panel" role="group" aria-label={`Categoria de ${name}`}>
            <div className="ds-chips">
              {[...quick(i), ...(showAll ? others(i) : [])].map((c) => <Chip key={c} className="ds-dim" on={c === i.categoria} disabled={off} onClick={() => changeCategory(i, c)}>{catName(c)}</Chip>)}
            </div>
            <div className="nm-pend-more">
              {others(i).length > 0 && <Button variant="ghost" size="sm" icon={showAll ? 'up' : 'down'} aria-expanded={showAll} disabled={off} onClick={() => setPanel({ id: i.id, kind: 'category', all: !showAll })}>{showAll ? 'Ver menos' : 'Ver todas'}</Button>}
              <Button variant="ghost" size="sm" icon="edit" disabled={off} onClick={() => openForm(i.id)}>Corrigir outra coisa</Button>
            </div>
          </div>
        )}

        {!unread(i) && noOrigin(i) && !formOpen && <p className="nm-note">{i.kind === 'entrada' ? 'Falta só dizer em qual conta entrou.' : 'Falta só dizer de qual cartão ou conta.'}</p>}
        {formOpen ? (
          <InboxForm
            item={i}
            draft={drafts[i.id] ?? formOf(i)}
            onDraft={(d) => setDrafts((all) => ({ ...all, [i.id]: d }))}
            disabled={off}
            submitLabel={sending ? 'Salvando…' : launches(i) ? 'Tá certo' : 'Salvar'}
            onSubmit={(patch) => submitForm(i, patch)}
            onClose={() => closePanel(i.id)}
          />
        ) : dup ? (
          <>
            <p className="nm-dup" data-foco="pergunta" tabIndex={-1}>Parece o mesmo que “{dup.name}”, {nami.money(dup.valor)}, {fmtRelative(dup.data, today)}{dup.kind === 'transaction' ? ', que já está lançado' : ''}.</p>
            <div className="nm-two">
              <Button data-foco="principal" variant="primary" disabled={off} aria-label={`É o mesmo: ${name}`} onClick={() => void ignore(i)}>É o mesmo</Button>
              <Button disabled={off} aria-label={`${another}: ${name}`} onClick={() => sayNotDup(i)}>{another}</Button>
            </div>
          </>
        ) : refunds.length > 0 ? (
          <>
            <div className="nm-dup" data-foco="pergunta" tabIndex={-1}>
              <p>{refundQuestion(refunds, today, nami.money)}</p>
              {refunds.length === 1 && <p>{refundEffect(refunds[0], nami.money)}</p>}
            </div>
            {/* Compras iguais ficam recolhidas até a pessoa pedir para escolher; aí cada uma mostra data e parcelas. */}
            {choosing && refunds.length > 1 && (
              <div className="nm-pend-panel" role="group" aria-label={`Qual compra foi estornada em ${name}`}>
                {refunds.map((o) => {
                  const { which, effect } = refundOption(o, today, nami.money)
                  return <Button key={o.id} block className="nm-opt" disabled={off} onClick={() => refund(i, o.id)}><b>{which}</b> <span>{effect}</span></Button>
                })}
              </div>
            )}
            <div className="nm-two">
              {refunds.length === 1
                ? <Button data-foco="principal" variant="primary" disabled={off} aria-label={`É essa: ${name}`} onClick={() => refund(i, refunds[0].id)}>{sending ? 'Enviando…' : 'É essa'}</Button>
                : choosing
                  ? <Button data-foco="principal" disabled={off} aria-label={`Voltar: ${name}`} onClick={() => setPanel(null)}>Voltar</Button>
                  : <Button data-foco="principal" variant="primary" disabled={off} aria-label={`Escolher qual: ${name}`} onClick={() => setPanel({ id: i.id, kind: 'refund' })}>Escolher qual</Button>}
              <Button disabled={off} aria-label={`Não é: ${name}`} onClick={() => void act([i.id], () => accept([i], { force_ids: [i.id] }))}>Não é</Button>
            </div>
            <Button className="nm-ignore" variant="ghost" size="sm" disabled={off} aria-label={`Ignorar: ${name}`} onClick={() => void ignore(i)}>Ignorar</Button>
          </>
        ) : loan ? (
          <>
            <div className="nm-dup" data-foco="pergunta" tabIndex={-1}>
              <p>{loanText(i, loan, nami.money)}</p>
              <p>Se for, ela abate o empréstimo e não conta como gasto a mais.</p>
            </div>
            <div className="nm-two">
              <Button data-foco="principal" variant="primary" disabled={off} aria-label={`É essa: ${name}`} onClick={() => void act([i.id], () => accept([i], { ...forced(i), loan_ids: { [i.id]: loan.id } }))}>{sending ? 'Enviando…' : 'É essa'}</Button>
              <Button disabled={off} aria-label={`É outro gasto: ${name}`} onClick={() => void act([i.id], () => accept([i], { force_ids: [i.id] }))}>É outro gasto</Button>
            </div>
            <Button className="nm-ignore" variant="ghost" size="sm" disabled={off} aria-label={`Ignorar: ${name}`} onClick={() => void ignore(i)}>Ignorar</Button>
          </>
        ) : rec ? (
          <>
            <p className="nm-dup" data-foco="pergunta" tabIndex={-1}>{recurrenceText(i, rec, nami.money)}</p>
            <div className="nm-two">
              <Button data-foco="principal" variant="primary" disabled={off} aria-label={`${yes}: ${name}`} onClick={() => void act([i.id], () => accept([i], { ...forced(i), recurrence_ids: { [i.id]: rec.id } }))}>{sending ? 'Enviando…' : yes}</Button>
              <Button disabled={off} aria-label={`${no}: ${name}`} onClick={() => void act([i.id], () => accept([i], { force_ids: [i.id] }))}>{no}</Button>
            </div>
            {/* Toda pendência pode ser ignorada (FR-088), inclusive a que parece uma conta fixa. */}
            <Button className="nm-ignore" variant="ghost" size="sm" disabled={off} aria-label={`Ignorar: ${name}`} onClick={() => void ignore(i)}>Ignorar</Button>
          </>
        ) : (
          <div className="nm-two">
            {incomplete(i)
              ? <Button variant="primary" disabled={off} data-foco="principal" aria-label={`Completar: ${name}`} onClick={() => openForm(i.id)}>Completar</Button>
              : <Button variant="primary" disabled={off} data-foco="principal" aria-label={`Tá certo: ${name}`} onClick={() => void act([i.id], () => accept([i], forced(i)))}>{sending ? 'Enviando…' : 'Tá certo'}</Button>}
            <Button disabled={off} aria-label={`Ignorar: ${name}`} onClick={() => void ignore(i)}>Ignorar</Button>
          </div>
        )}
        {notes[i.id] && <p className="nm-pend-note" role="alert" data-foco="aviso" tabIndex={-1}>{notes[i.id]}</p>}
      </li>
    )
  }

  return (
    <section aria-labelledby="nm-conferir">
      <SectionHeader title="Pra conferir" id="nm-conferir" />
      {inbox.stale && (
        <div className="nm-stale" role="status">
          <span>Não consegui atualizar. Esta lista é de antes, só para consulta.</span>
          <Button size="sm" onClick={inbox.retry}>Tentar de novo</Button>
        </div>
      )}
      <div className="nm-focus" ref={listRef} tabIndex={-1} aria-labelledby="nm-conferir" role="group">{body()}</div>
      {ready.length > 1 && (
        <Button block disabled={anyBusy || inbox.stale} onClick={() => void act(ready.map((i) => i.id), () => accept(ready))}>
          {anyBusy ? 'Enviando…' : `Tudo certo nestas ${ready.length}`}
        </Button>
      )}
      {shown.length > 0 && later > 0 && <p className="nm-note nm-center">Mais {later} depois destas</p>}
      {/* Só aparece quando juntou bastante coisa: no dia a dia, seria mais uma escolha à toa. */}
      {laterItems >= MANY && !inbox.stale && (askOld ? (
        <div className="nm-old" role="group" aria-label="Ignorar as mais antigas que">
          <span className="nm-note">Ignorar as mais antigas que</span>
          <div className="ds-chips">{OLD_DAYS.map((d) => <Chip key={d} className="ds-dim" aria-pressed={undefined} disabled={anyBusy} onClick={() => ignoreOld(d)}>{d} dias</Chip>)}</div>
        </div>
      ) : <Button className="nm-ignore" variant="ghost" size="sm" onClick={() => setAskOld(true)}>Ignorar as mais antigas</Button>)}
      {contas.map((c) => (
        <p key={c.undo_token} className="nm-conta">
          <span>{c.name} veio {nami.money(c.valor)} {c.mes === today.slice(0, 7) ? 'neste mês' : `em ${MONTHS_LONG[Number(c.mes.slice(5, 7)) - 1]}`}.</span>
          <Button variant="ghost" size="sm" disabled={busy.has(c.undo_token)} aria-label={`Voltar ${c.name} ao valor de antes`} onClick={() => keepOldValue(c.undo_token)}>Voltar ao de antes</Button>
        </p>
      ))}
    </section>
  )
}
