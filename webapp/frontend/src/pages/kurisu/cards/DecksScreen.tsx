import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, EmptyState, ErrorState, Hero, IconButton, LoadingState, Menu, Page, confirm, fmtNumber, pluralize, toast, type MenuItem } from '../../../design'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type BrowserQuery, type Deck } from './api/cardsApi'
import { deckTerm } from './core/searchQuery'
import { cardActions, doneText } from './deckActions'
import { DeckPresetModal } from './DeckPresetModal'
import { ExportDialog } from './ExportDialog'
import { FilteredDeckModal } from './FilteredDeckModal'
import { ImportDialog } from './ImportDialog'
import { exclusive, explainSave, isFinal, offerUndo, track, useUndo } from './undo'
import { UndoButton } from './UndoButton'
import { useBulk } from './useBulk'
import { useKept } from './useKept'
import { OfflineDeckProgress, OfflineDeckStatus, offlineCleanup, offlineItem, useOfflineDecks } from './offline/OfflineDecks'
import { networkFailure, offlineCards } from './offline/runtime'
import './cards.css'

interface Branch { deck?: Deck; children: Map<string, Branch> }
const branch = (): Branch => ({ children: new Map() })

function tree(decks: Deck[]) {
  const root = branch()
  for (const deck of decks) {
    let current = root
    for (const name of deck.name.split('::')) {
      const child = current.children.get(name) ?? branch()
      current.children.set(name, child)
      current = child
    }
    current.deck = deck
  }
  return root
}

/** O que dá para estudar hoje. Com um servidor antigo, que não manda a conta pronta, vale o que já venceu. */
const todayOf = (d: Deck) => d.today_count ?? d.learning_count + d.review_due_count
const readable = (name: string) => name.split('::').join(' / ')
type Offline = ReturnType<typeof useOfflineDecks>
/** O que as linhas de baralho pedem à tela. */
interface Asks { options: (deck: Deck) => void; all: (deck: Deck, kind: 'off' | 'on') => void; remove: (deck: Deck) => void }
/** Busca dos cards que a ação mudaria: desativar só alcança os ativos, e reativar só os desativados. */
const affected = (deck: Deck, kind: 'off' | 'on'): BrowserQuery =>
  ({ q: `${deckTerm(deck.id)} ${kind === 'off' ? '-' : ''}is:suspended`, mode: 'cards', sort: 'created', order: 'asc' })

function DeckMenu({ deck, asks, offline, local, onClose }: { deck: Deck; asks: Asks; offline: Offline; local: boolean; onClose: () => void }) {
  // Quantos cards cada ação mudaria. A conta só é feita quando a pessoa abre o menu.
  const { state } = useLoad(() => local ? Promise.resolve(undefined)
    : Promise.all((['off', 'on'] as const).map(kind => cardsApi.browser({ ...affected(deck, kind), limit: 1, offset: 0 }).then(r => r.total))), [])
  const mass = (kind: 'off' | 'on', label: string): MenuItem => {
    const n = state.status === 'ok' ? state.data?.[kind === 'off' ? 0 : 1] : undefined
    // Se a conta falhar, a ação continua disponível: ela conta de novo antes de gravar.
    return { id: kind, label: state.status === 'loading' ? label + ' (contando…)' : n === undefined ? label : `${label} (${pluralize(n, 'card', 'cards')})`,
      disabled: state.status === 'loading' || n === 0, onSelect: () => asks.all(deck, kind) }
  }
  const items = [
    ...local ? [] : [{ id: 'options', label: 'Opções do baralho', onSelect: () => asks.options(deck) }, mass('off', 'Desativar todos'), mass('on', 'Reativar todos')],
    offlineItem(deck.id, offline), offlineCleanup(deck.id, offline),
    // Por último, longe das opções do dia a dia. Sem internet não aparece: quem apaga é o servidor.
    ...local ? [] : [{ id: 'delete', label: 'Apagar baralho', onSelect: () => asks.remove(deck) }],
  ].filter(item => item !== undefined)
  return <Menu label={'Opções de ' + readable(deck.name)} items={items} onClose={onClose} />
}

function DeckLine({ deck: d, label, asks, offline, local }: { deck: Deck; label: string; asks: Asks; offline: Offline; local: boolean }) {
  const navigate = useNavigate()
  const [menu, setMenu] = useState(false)
  const name = readable(d.name)
  const today = todayOf(d)
  const saved = offline.state?.pins.get(d.id) ? ' · baixado' : ''
  return <><div className="kc-deck">
    <div className="kc-deckname"><strong>{label}</strong>
      <small>{local ? pluralize(d.card_count, 'card no aparelho', 'cards no aparelho') : (d.is_filtered ? 'Filtrado · ' : '')
        + (today ? fmtNumber(today) + ' para hoje' : 'Nada para hoje') + (d.is_filtered && d.filter_reschedule === false ? ' · só treino' : '')}{saved}</small></div>
    <Button size="sm" icon="play" aria-label={'Revisar ' + name} onClick={() => navigate('/kurisu/cards/revisar/' + d.id)}>Revisar</Button>
    {!local && <Button size="sm" icon="cards" variant="ghost" aria-label={'Cards de ' + name} onClick={() => navigate('/kurisu/cards/baralho/' + d.id)}>Cards</Button>}
    {(!local || offlineItem(d.id, offline)) && <div className="ds-anchor">
      <IconButton icon="more" label={'Opções de ' + name} aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu(!menu)} />
      {menu && <DeckMenu deck={d} asks={asks} offline={offline} local={local} onClose={() => setMenu(false)} />}
    </div>}
  </div><OfflineDeckProgress id={d.id} offline={offline} /></>
}

// Todos os baralhos ficam à vista, com os filhos logo abaixo do pai.
function Branches({ node, ...rest }: { node: Branch; asks: Asks; offline: Offline; local: boolean }) {
  return <ul className="kc-tree">{Array.from(node.children, ([name, child]) => <li key={name}>
    {child.deck ? <DeckLine deck={child.deck} label={name} {...rest} /> : <strong>{name}</strong>}
    {child.children.size > 0 && <Branches node={child} {...rest} />}
  </li>)}</ul>
}

export default function DecksScreen() {
  const go = useNavigate()
  const [dialog, setDialog] = useState(false)
  const [options, setOptions] = useState<Deck>()
  const [custom, setCustom] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [saving, setSaving] = useState(false)
  const [more, setMore] = useState(false)
  const write = useBulk()
  // Desfazer pelo aviso muda as contagens: a lista recarrega sem piscar.
  const { last, undone } = useUndo()
  const [changes, setChanges] = useState(0)
  const offline = useOfflineDecks()
  const { state, retry } = useLoad(async () => {
    if (offline.online) {
      try {
        const [data, recovery] = await Promise.all([cardsApi.decks(), cardsApi.recovery()])
        return { decks: data.decks, today: data.today_count, recovery, local: false }
      } catch (error) { if (!networkFailure(error)) throw error }
    }
    const { db } = await offlineCards()
    const [saved, cards] = await Promise.all([db.getAll('decks'), db.getAll('cards')])
    const counts = new Map<number, number>()
    for (const card of cards) {
      if (card.deck_id !== undefined) counts.set(card.deck_id, (counts.get(card.deck_id) ?? 0) + 1)
    }
    const decks: Deck[] = saved.filter(d => typeof d.name === 'string').map(d => ({
      id: d.id, name: String(d.name), is_filtered: !!d.is_filtered, card_count: counts.get(d.id) ?? 0,
      new_count: 0, learning_count: 0, review_due_count: 0,
    }))
    return { decks, today: undefined, recovery: { has_backlog: false }, local: true }
  }, [undone, changes, offline.online])
  // Só um número no botão: se a consulta falhar, os baralhos abrem do mesmo jeito.
  const { state: waiting } = useLoad(() => offline.online ? cardsApi.proposals('proposed').then(r => r.proposals.length) : Promise.resolve(0), [undone, offline.online])
  const proposals = waiting.status === 'ok' && waiting.data > 0 ? ` (${waiting.data})` : ''
  const presetIsOpen = !!options && !options.is_filtered
  const data = useKept(state, !presetIsOpen) // com as opções abertas, o próprio diálogo avisa da falha
  if (!data && state.status === 'loading') return <Page><LoadingState variant="stat" count={3} /></Page>
  if (!data) return <Page><ErrorState title="Não foi possível abrir os baralhos" onRetry={retry} /></Page>
  const { decks, recovery } = data
  const local = data.local || !offline.online
  const changed = () => setChanges(n => n + 1)
  // Baralho de topo já soma os filhos; o servidor manda o total pronto, e a soma só cobre a falta dele.
  const today = data.today ?? decks.filter(d => !d.name.includes('::')).reduce((sum, d) => sum + todayOf(d), 0)
  async function all(deck: Deck, kind: 'off' | 'on') {
    try {
      const { ids, total } = await cardsApi.browserIds(affected(deck, kind))
      if (!ids.length) return void toast('Já estava assim. Nada mudou.')
      const limit = total > ids.length ? ` São ${fmtNumber(total)} no total; o limite de uma vez é ${fmtNumber(ids.length)}.` : ''
      // Desativar tudo é uma mudança grande: a pessoa confirma antes, sabendo quantos cards são.
      if (kind === 'off' && !await confirm({ title: `Desativar todos os cards de ${readable(deck.name)}?`, confirmLabel: 'Desativar todos',
        body: `${pluralize(ids.length, 'card sai', 'cards saem')} da revisão, contando os baralhos dentro deste. O progresso fica guardado, e dá para desfazer.${limit}` })) return
      const ran = await exclusive(async () => {
        try { await write({ card_ids: ids }, cardActions[kind].body, doneText(kind, ids.length), cardActions[kind].undo) } finally { changed() }
      })
      if (!ran) toast('Outra mudança ainda está sendo salva. Tente de novo em instantes.')
    } catch (err) {
      toast(isFinal(err) ? explainSave(err) : 'A resposta não chegou. Confira a lista e, se mudou, use o Desfazer.')
    }
  }
  /** Apaga o baralho e os que estão dentro dele. O servidor só marca como apagado, e por isso o Desfazer traz tudo de volta. */
  async function remove(deck: Deck) {
    const name = readable(deck.name)
    // O baralho filtrado só pega cards emprestados: eles voltam para casa, nada se perde e não precisa confirmar.
    if (!deck.is_filtered) {
      // O servidor conta os cards de cada baralho sem os filhos: aqui somamos tudo o que vai junto, para avisar o tamanho certo.
      const inside = decks.filter(d => d.name.startsWith(deck.name + '::'))
      const cards = [deck, ...inside].reduce((sum, d) => sum + (d.is_filtered ? 0 : d.card_count), 0)
      const what = [cards > 0 && pluralize(cards, 'card', 'cards'), inside.length > 0 && pluralize(inside.length, 'baralho de dentro', 'baralhos de dentro')].filter(Boolean).join(' e ')
      if (!await confirm({ title: `Apagar o baralho ${name}?`, confirmLabel: 'Apagar baralho', danger: true,
        body: `${what ? `Sai da lista junto com ${what}.` : 'O baralho está vazio.'} Dá para desfazer logo depois.` })) return
    }
    const ran = await exclusive(async () => {
      try {
        const { revision_id, returned } = await track(cardsApi.deleteDeck(deck.id))
        const back = returned ? ` ${pluralize(returned, 'card voltou', 'cards voltaram')} ao baralho de origem.` : ''
        if (revision_id) offerUndo({ kind: 'deck_delete', text: `“${name}” foi apagado.${back}`, steps: [{ on: 'decks', revision: revision_id }] })
      } catch (err) {
        if (isFinal(err)) return void toast(explainSave(err))
        // A resposta se perdeu, mas o baralho pode ter sido apagado: o Desfazer repete o pedido para descobrir e reverter.
        offerUndo({ kind: 'deck_delete', text: 'A resposta não chegou, e o baralho pode ter sido apagado. Confira a lista.', lostDeck: { do: 'delete', id: deck.id } })
      } finally { changed() }
    })
    if (!ran) toast('Outra mudança ainda está sendo salva. Tente de novo em instantes.')
  }
  const light = () => go('/kurisu/cards/leve')
  const normal = () => go('/kurisu/cards/revisar')
  async function smooth() {
    if (!await confirm({ title: 'Distribuir as revisões por 7 dias?', body: 'As datas das revisões acumuladas de todos os baralhos serão ajustadas. Isso não tem volta: as datas atuais não ficam guardadas.', confirmLabel: 'Distribuir revisões' })) return
    setSaving(true)
    try {
      const plan = await cardsApi.smooth(true)
      toast(plan.applied ? 'Revisões distribuídas.' : 'Não há revisões para distribuir agora.')
      retry()
    } catch { toast('Não foi possível distribuir as revisões. Tente novamente.') }
    finally { setSaving(false) }
  }
  const calm = !local && recovery.has_backlog // o painel de retomada já traz os botões de revisar
  const study = !!decks.length && !calm && (local || today > 0)
  const extras: MenuItem[] = [
    { id: 'new', label: 'Novo card', disabled: !decks.length, onSelect: () => go('/kurisu/cards/novo') },
    { id: 'import', label: 'Importar', onSelect: () => setDialog(true) },
    { id: 'browse', label: 'Buscar cards', onSelect: () => go('/kurisu/cards/navegar') },
    { id: 'custom', label: 'Estudo personalizado', disabled: !decks.length, onSelect: () => setCustom(true) },
    { id: 'proposals', label: 'Propostas da Kurisu' + proposals, onSelect: () => go('/kurisu/cards/propostas') },
    { id: 'stats', label: 'Estatísticas', onSelect: () => go('/kurisu/cards/estatisticas') },
    { id: 'models', label: 'Modelos de card', onSelect: () => go('/kurisu/cards/modelos') },
    { id: 'export', label: 'Exportar', disabled: !decks.length, onSelect: () => setExporting(true) },
    { id: 'care', label: 'Verificar coleção', onSelect: () => go('/kurisu/cards/manutencao') },
  ]
  return <Page><div className="kc-decks">
    <Hero eyebrow="Kurisu · Flashcards" eyebrowIcon="cards" texture="none"
      title={local || !decks.length ? 'Meus baralhos' : today ? pluralize(today, 'card para hoje', 'cards para hoje') : 'Nada para revisar hoje'}
      meta={local ? 'Sem internet: dá para revisar o que está no aparelho.' : 'Um bloco de cada vez.'} actions={<>
        {study && <Button variant="primary" icon="play" onClick={normal}>Revisar</Button>}
        {study && <Button variant="ghost" onClick={light}>Começar leve (5 cards)</Button>}
        {last && <UndoButton hotkey />}
      </>} />
    <OfflineDeckStatus offline={offline} />
    {!decks.length && local ? <EmptyState icon="cards" title="Nenhum baralho no aparelho" hint="Quando estiver com internet, abra os baralhos e escolha os que quer baixar." /> : <>
      {calm && !!decks.length && <section className="kc-glass">
        <h2>Vamos retomar com calma?</h2>
        <p>Você pode começar com cinco cards ou dividir as revisões entre os próximos dias.</p>
        <div className="kc-row">
          <Button icon="review" onClick={light}>Retomar leve</Button>
          <Button disabled={saving} onClick={smooth}>Espalhar acumulado</Button>
          <Button onClick={normal}>Fila normal</Button>
        </div>
      </section>}
      <section className="kc-glass">
        <div className="kc-row"><h2>Baralhos</h2>{!local && <div className="ds-anchor">
          <Button size="sm" variant="ghost" icon="more" aria-haspopup="menu" aria-expanded={more} onClick={() => setMore(!more)}>Mais</Button>
          {more && <Menu label="Mais" items={extras} onClose={() => setMore(false)} />}</div>}</div>
        {decks.length ? <Branches node={tree(decks)} asks={{ options: setOptions, all: (deck, kind) => void all(deck, kind), remove: deck => void remove(deck) }} offline={offline} local={local} />
          : <EmptyState icon="cards" title="Seu primeiro baralho" hint="Importe um arquivo do Anki ou uma tabela CSV ou TSV para começar."
            action={<Button variant="primary" icon="import" onClick={() => setDialog(true)}>Importar</Button>} />}
      </section>
    </>}
    {options && !options.is_filtered && <DeckPresetModal deck={options} onClose={() => setOptions(undefined)} onSaved={changed} />}
    {(custom || options?.is_filtered) && <FilteredDeckModal deck={options} decks={decks} onClose={() => { setCustom(false); setOptions(undefined) }} onDone={changed} />}
    {exporting && <ExportDialog decks={decks} onClose={() => setExporting(false)} />}
    {dialog && <ImportDialog decks={decks} onClose={() => setDialog(false)} onImported={() => { setDialog(false); retry() }} />}
  </div></Page>
}
