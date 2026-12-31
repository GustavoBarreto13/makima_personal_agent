// Nami · Finanças — shell sobre o AppShell do Design System.
// Carrega contas, cartões e categorias uma vez, expõe as ações comuns pelo contexto (lançar, pagar,
// desfazer) e troca de tela por hash (/nami#cartoes), mantendo os atalhos antigos funcionando.

import { onOfflineSynced } from '../../lib/offlineWrites'
import { onCaptured } from '../../quick/actions'
import { useCallback, useEffect, useMemo, useState, type ReactElement } from 'react'
import { useNavigate } from 'react-router-dom'
import '../../design'
import { fmtMoney, MONTHS_LONG, todayISO } from '../../design/core/format'
import { getAgent } from '../../design/core/agents'
import type { CaptureResult } from '../../design/core/capture'
import { confirm } from '../../design/headless/confirm'
import { toast } from '../../design/headless/toast'
import { usePrefs } from '../../design/headless/usePrefs'
import { AppShell, useShellRoute, ErrorState, LoadingState, Page, SettingRow, Select, Toggle } from '../../design'
import { EntryForm } from './components/EntryForm'
import { GuidePanel, TourModal } from './components/Guide'
import { NavMenu } from './components/NavMenu'
import { PayModal } from './components/PayModal'
import { NamiContext, type DebtCheer, type NamiCtx, type OpenEntry, type PayRequest, type ViewId } from './context'
import { applySuggestion, canSaveQuickly, draftFromCapture, emptyDraft, toSources, txToDraft, type EntryDraft, type Source } from './lib/entry'
import { friendly } from './lib/errors'
import { partOf, type GuidePart, type PartId, type Spot } from './lib/guide'
import { MAIN, NAV, SCREENS as MENU } from './lib/menu'
import { VIEW_HASH, viewFromHash } from './lib/routes'
import { ALREADY_PAID } from './lib/pay'
import { useUndo } from './lib/undo'
import { useTour } from './lib/useTour'
import { deletedTransaction, submitEntry, updateEntry } from './lib/submit'
import { namiApi } from './namiApi'
import { ritualApi } from './ritualApi'
import { Accounts } from './screens/Accounts'
import { Budgets } from './screens/Budgets'
import { Cards } from './screens/Cards'
import { Debts } from './screens/Debts'
import { Goals } from './screens/Goals'
import { Home } from './screens/Home'
import { Import } from './screens/Import'
import { Installments } from './screens/Installments'
import { Loans } from './screens/Loans'
import { Notices } from './screens/Notices'
import { Recurring } from './screens/Recurring'
import { Rules } from './screens/Rules'
import { Shopping } from './screens/Shopping'
import { Summary } from './screens/Summary'
import { Transactions } from './screens/Transactions'
import type { Account, Card, Category, Transaction } from './types'
import './nami.css'

// Dados fixos do agente (nome, retrato, arte padrão) vindos do registro único do Design System.
const AGENT = getAgent('nami')

// Artes de fundo escolhíveis nas Preferências (o padrão do agente é a carta náutica).
const ART_OPTIONS = [{ value: 'default', label: 'Padrão' }, { value: 'nautica', label: 'Carta náutica' }]
// Chave única de conta/cartão (os ids podem repetir entre os dois tipos); guardada em `prefs.lastSource`.
const keyOf = (s: Source | null) => (s ? `${s.kind}:${s.id}` : '')

/** Raiz da Nami: carrega contas/cartões/categorias, guarda as ações comuns no contexto e escolhe a tela pelo hash. */
export function NamiShell() {
  const navigate = useNavigate()
  const today = useMemo(() => todayISO(), [])
  // Preferências salvas no aparelho: ocultar valores, última origem usada e arte de fundo.
  const [prefs, setPrefs] = usePrefs('nami', { hide: false, lastSource: '', art: AGENT.art ?? 'nautica' })

  const [accounts, setAccounts] = useState<Account[]>([])
  const [cards, setCards] = useState<Card[]>([])
  const [categories, setCategories] = useState<Category[]>([])
  // Estado do carregamento inicial; depois de `ok`, uma falha de recarga não derruba a tela (mantém os dados).
  const [boot, setBoot] = useState<'loading' | 'ok' | 'error'>('loading')
  // `tries` força nova tentativa do carregamento inicial (botão "Tentar de novo"); `rev` recarrega depois de cada gravação.
  const [tries, setTries] = useState(0)
  const [rev, setRev] = useState(0)
  const { sub, goto: gotoSub } = useShellRoute('/nami') // rota limpa: /nami/contas
  const view = useMemo<ViewId>(() => viewFromHash(sub), [sub]) // tela atual, derivada da URL
  const [entry, setEntry] = useState<{ initial: EntryDraft; editing: Transaction | null } | null>(null)
  const [pay, setPay] = useState<PayRequest | null>(null)

  const reload = useCallback(() => setRev((n) => n + 1), [])
  // Dívida que acabou de zerar. Fica no shell porque dá para quitar tanto no Início quanto em "Minhas dívidas".
  const [cheer, setCheer] = useState<DebtCheer | null>(null)
  const clearCheer = useCallback(() => setCheer(null), [])
  // Desfazer das ações do Início: fica no shell para valer em qualquer tela da Nami. Desfez? A comemoração sai também.
  const undone = useCallback(() => { setCheer(null); reload() }, [reload])
  const { offer: offerUndo, noUndo, settled: undoSettled, last: lastUndo, undoLatest, letGo: letGoUndo } = useUndo(namiApi, undone)
  const payDebt = useCallback<NamiCtx['payDebt']>(async (body, name) => {
    const r = await namiApi.payDebt(body)
    if (r.already) { toast(ALREADY_PAID); reload(); return }
    offerUndo(r.quitou ? `Quitada: ${name}` : `Pago: ${name}`, { type: 'debt', token: r.undo_token })
    // Sobra a parcela que a dívida cobrava por mês, também quando ela zera por um pagamento extra. No cartão não há
    // parcela a passar: o valor extra do plano já segue sozinho para a próxima.
    if (r.quitou) setCheer({ name, freed: body.tipo === 'cartao' ? 0 : r.valor_liberado_mensal ?? 0, next: r.proxima_divida ?? null })
    reload()
  }, [offerUndo, reload])
  // Escritas feitas sem internet foram enviadas: recarrega a tela para mostrar o que entrou.
  useEffect(() => onOfflineSynced(reload), [reload])
  useEffect(() => onCaptured(reload), [reload]) // algo registrado pelo painel rápido

  // Contas e cartões recarregam a cada gravação (saldo e dívida mudam); categorias só uma vez.
  useEffect(() => {
    let live = true
    Promise.all([namiApi.getAccounts(), namiApi.getCards(), namiApi.getCategories()])
      .then(([a, c, cat]) => { if (!live) return; setAccounts(a.accounts); setCards(c.cards); setCategories(cat); setBoot('ok') })
      .catch(() => { if (live) setBoot((b) => (b === 'ok' ? b : 'error')) })
    return () => { live = false }
  }, [rev, tries])

  // Origens possíveis de um lançamento (contas + cartões) numa lista só.
  const sources = useMemo(() => toSources(accounts, cards), [accounts, cards])
  // Origem padrão: a última usada em gasto; se não houver, a primeira conta.
  const defaultSource = useMemo<Source | null>(
    () => sources.find((s) => keyOf(s) === prefs.lastSource) ?? sources.find((s) => s.kind === 'account') ?? null,
    [sources, prefs.lastSource],
  )
  // Formata dinheiro respeitando "ocultar valores"; todas as telas usam esta, nunca `fmtMoney` direto.
  const money = useCallback((v: number) => fmtMoney(v, { mask: prefs.hide }), [prefs.hide])

  // Replace (não push): trocar de aba não enche o histórico do navegador.
  const goto = useCallback((v: ViewId) => gotoSub(VIEW_HASH[v], true), [gotoSub])

  // Guia: o passeio, o painel "Como funciona" e o lugar do Início para onde ele leva.
  const tour = useTour()
  const [guide, setGuide] = useState<PartId | null>(null)
  const [spot, setSpot] = useState<Spot | null>(null)
  const spotDone = useCallback(() => setSpot(null), [])
  const openGuide = useCallback((part?: PartId) => setGuide(part ?? partOf(view)), [view])
  const followGuide = (go: GuidePart['go']) => { setGuide(null); setSpot(go.spot ?? null); goto(go.view as ViewId) }

  // Abre o formulário: editando um lançamento, ou novo (gasto usa a origem padrão; entrada/transferência exigem conta).
  const openEntry = useCallback((open: OpenEntry = {}) => {
    if (open.edit) { setEntry({ initial: txToDraft(open.edit, sources), editing: open.edit }); return }
    const kind = open.kind ?? 'gasto'
    const source = kind === 'gasto' ? defaultSource : defaultSource?.kind === 'account' ? defaultSource : sources.find((s) => s.kind === 'account') ?? null
    setEntry({ initial: open.draft ?? emptyDraft(kind, source, today), editing: null })
  }, [sources, defaultSource, today])

  // Atalho do ícone do app (makima://nami/novo-gasto → /nami/novo-gasto): abre o lançamento de gasto já pronto.
  // Espera as contas carregarem para a conta padrão já vir escolhida; depois troca a URL (replace) para não reabrir ao voltar.
  useEffect(() => {
    if (sub !== 'novo-gasto' || boot !== 'ok') return
    gotoSub(VIEW_HASH.home, true)
    openEntry({ kind: 'gasto' })
  }, [sub, boot, gotoSub, openEntry])

  // "Corrigir" do aviso "Pagou a luz?" (makima://nami/corrigir/<id>): abre o lançamento criado, já em edição.
  useEffect(() => {
    if (!sub.startsWith('corrigir/') || boot !== 'ok') return
    const id = sub.slice('corrigir/'.length)
    gotoSub(VIEW_HASH.home, true)
    ritualApi.getPayment(id)
      .then((r) => openEntry({ edit: r.transaction }))
      .catch((e: unknown) => toast(friendly(e, 'Não deu para abrir agora. Ele está em Lançamentos.'), { tone: 'error' }))
  }, [sub, boot, gotoSub, openEntry])

  // Grava (cria ou edita) e oferece Desfazer por 10 min; lembra a origem usada em gastos para a próxima vez.
  const save = useCallback(async (draft: EntryDraft, editing?: Transaction | null) => {
    const result = editing ? await updateEntry(editing, draft, namiApi, money) : await submitEntry(draft, namiApi, money)
    if (draft.kind === 'gasto' && draft.source) setPrefs({ lastSource: keyOf(draft.source) })
    if (result.undo) offerUndo(result.message, result.undo)
    else { noUndo(); toast(result.message, { tone: 'success' }) }
    reload()
  }, [money, reload, setPrefs, offerUndo, noUndo])

  // Captura rápida: salva direto quando está completa; senão abre o formulário preenchido (sempre abre com Shift+Enter).
  const quickCapture = useCallback((r: CaptureResult, forceForm = false): boolean => {
    const { draft, issues } = draftFromCapture(r, { sources, categories, defaultSource, today })
    if (forceForm || !canSaveQuickly(draft, issues)) {
      if (issues.place) toast(`Não achei a conta ou cartão “@${issues.place}”. Escolha no formulário.`)
      setEntry({ initial: draft, editing: null })
      return true
    }
    void (async () => {
      let d = draft
      try { d = applySuggestion(d, (await namiApi.suggestEntry(d.name)).suggestions, sources) } catch { /* sem sugestão: segue com o que foi digitado */ }
      await save(d)
    })().catch((e: unknown) => toast(e instanceof Error ? e.message : 'Não foi possível salvar.', { tone: 'error' }))
    return true
  }, [sources, categories, defaultSource, today, save])

  // Excluir com confirmação e Desfazer. Transferência costuma ter duas pontas: apaga todas de uma vez, e o Desfazer as traz de volta.
  const remove = useCallback(async (tx: Transaction, siblings: Transaction[] = []): Promise<boolean> => {
    const isTransfer = tx.tipo === 'Transferencia'
    const pair = siblings.length > 1
    const ok = await confirm({
      title: isTransfer && pair ? 'Excluir esta transferência?' : 'Excluir este lançamento?',
      body: isTransfer ? `${pair ? 'As duas pontas somem' : 'Ele some'} e o saldo volta ao que era. Você poderá desfazer logo depois.` : 'Ele sai das contas e dos resumos. Você poderá desfazer logo depois.',
      confirmLabel: 'Excluir',
      danger: true,
    })
    if (!ok) return false
    try {
      if (isTransfer && tx.transfer_id) {
        await namiApi.deleteTransfer(tx.transfer_id)
        const from = siblings.find((s) => s.valor < 0)
        const to = siblings.find((s) => s.valor > 0)
        // Só o par de valores iguais pode ser recriado; ajuste de saldo e pagamento importado voltam pelo mesmo registro.
        if (from && to && from.valor === -to.valor) {
          offerUndo('Transferência excluída', {
            type: 'transfer-deleted',
            id: tx.transfer_id,
            body: { from_account: from.conta, valor: Math.abs(from.valor), data: from.data, ...(to.card_id ? { to_card: to.conta } : { to_account: to.conta }) },
          })
        } else offerUndo(`Excluído: ${tx.name}`, { type: 'transfer-removed', id: tx.transfer_id })
      } else {
        await namiApi.deleteTransaction(tx.id)
        // Compra paga com dinheiro de meta volta pelo mesmo registro: recriada, ela perderia a ligação e pesaria no livre.
        offerUndo(`Excluído: ${tx.name}`, tx.source === 'meta' ? { type: 'goal-purchase-deleted', id: tx.id } : deletedTransaction(tx))
      }
      reload()
      return true
    } catch (e) {
      toast(e instanceof Error ? e.message : 'Não foi possível excluir.', { tone: 'error' })
      return false
    }
  }, [reload, offerUndo, noUndo])

  // Contexto entregue às telas; `useMemo` evita re-renderizar todas a cada render do shell.
  const ctx = useMemo<NamiCtx>(() => ({
    accounts, cards, categories, sources, defaultSource, rev, reload, offerUndo, noUndo, undoSettled, lastUndo, undoLatest, letGoUndo, hide: prefs.hide, money, goto, openEntry,
    openPay: setPay, payDebt, cheer, clearCheer, quickCapture, save, remove, tour, openGuide, spot, spotDone,
  }), [tour, openGuide, spot, spotDone, payDebt, cheer, clearCheer, accounts, cards, categories, sources, defaultSource, rev, reload, offerUndo, noUndo, undoSettled, lastUndo, undoLatest, letGoUndo, prefs.hide, money, goto, openEntry, quickCapture, save, remove])

  const month = MONTHS_LONG[Number(today.slice(5, 7)) - 1]
  const SUBTITLE: Partial<Record<ViewId, string>> = {
    home: `${month} de ${today.slice(0, 4)}`, transactions: 'Tudo que entrou e saiu', cards: 'Faturas e limites', recurring: 'Todo mês', summary: 'Retrospectiva',
    accounts: 'Saldo real', installments: 'Compras parceladas', loans: 'Contratos e simulações', debts: 'Uma de cada vez', goals: 'De pouco em pouco', budgets: 'Limites por categoria', shopping: 'Mercado e mais', notices: 'Quando a Nami chama você', import: 'Arquivo do banco', rules: 'Do seu jeito',
  }
  const subtitle = SUBTITLE[view] ?? 'Finanças'

  // Cada tela só é criada quando é a atual (funções, não elementos prontos).
  const SCREENS: Record<ViewId, () => ReactElement> = {
    home: () => <Home />, transactions: () => <Transactions />, cards: () => <Cards />, recurring: () => <Recurring />, summary: () => <Summary />,
    accounts: () => <Accounts />, installments: () => <Installments />, loans: () => <Loans />, debts: () => <Debts />, goals: () => <Goals />, budgets: () => <Budgets />, shopping: () => <Shopping />, notices: () => <Notices />, import: () => <Import />, rules: () => <Rules />,
  }
  const body = boot === 'loading'
    ? <Page><LoadingState variant="stat" count={4} /></Page>
    : boot === 'error'
      ? <Page><ErrorState onRetry={() => { setBoot('loading'); setTries((n) => n + 1) }} /></Page>
      : SCREENS[view]()

  return (
    <NamiContext.Provider value={ctx}>
      <AppShell
        agent={{ id: 'nami', name: AGENT.name, subtitle: 'Finanças · Dinheiro', portrait: AGENT.portrait }}
        nav={NAV}
        active={view}
        onNavigate={(id) => goto(id as ViewId)}
        navSlot={<NavMenu active={view} onNavigate={goto} onHelp={() => openGuide()} />}
        mobileTabs={MAIN}
        primary={{ label: 'Lançar', icon: 'add', key: 'n', onClick: () => openEntry(), capture: boot === 'ok' }}
        title={MENU[view].label}
        subtitle={subtitle}
        onGoAgent={(route) => navigate(route)}
        art={{ value: prefs.art, options: ART_OPTIONS, onChange: (art) => setPrefs({ art }) }}
        artValue={prefs.art}
        commands={[
          { id: 'nami.entry.gasto', label: 'Lançar um gasto', icon: 'expense', run: () => openEntry({ kind: 'gasto' }) },
          { id: 'nami.entry.entrada', label: 'Lançar uma entrada', icon: 'income', run: () => openEntry({ kind: 'entrada' }) },
          { id: 'nami.entry.transfer', label: 'Transferir entre contas ou pagar fatura', icon: 'transfer', keywords: 'pagar fatura cartão', run: () => openEntry({ kind: 'transferencia' }) },
          { id: 'nami.guide', label: 'Como funciona', icon: 'help', keywords: 'ajuda guia passeio', run: () => openGuide() },
        ]}
        preferences={
          <>
            <SettingRow title="Ocultar valores" help="Troca os valores por R$ ••••• nas telas (útil em público)."><Toggle label="Ocultar valores" checked={prefs.hide} onChange={(hide) => setPrefs({ hide })} /></SettingRow>
            <SettingRow title="Origem padrão" help="Conta ou cartão usado quando o lançamento não diz de onde saiu.">
              <Select aria-label="Origem padrão" value={keyOf(defaultSource)} onChange={(e) => setPrefs({ lastSource: e.target.value })}>
                {sources.map((s) => <option key={keyOf(s)} value={keyOf(s)}>{s.name}</option>)}
              </Select>
            </SettingRow>
          </>
        }
      >
        {body}
        {entry && <EntryForm key={entry.editing?.id ?? 'novo'} initial={entry.initial} editing={entry.editing} onClose={() => setEntry(null)} />}
        {pay && <PayModal req={pay} onClose={() => setPay(null)} />}
        {guide && <GuidePanel part={guide} onPart={setGuide} onGo={followGuide} onClose={() => setGuide(null)} />}
        {tour.open && <TourModal />}
      </AppShell>
    </NamiContext.Provider>
  )
}
