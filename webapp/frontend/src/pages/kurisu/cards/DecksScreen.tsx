import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, EmptyState, ErrorState, Hero, IconButton, LoadingState, Page, confirm, pluralize, toast } from '../../../design'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type Deck } from './api/cardsApi'
import { DeckPresetModal } from './DeckPresetModal'
import { ExportDialog } from './ExportDialog'
import { FilteredDeckModal } from './FilteredDeckModal'
import { ImportDialog } from './ImportDialog'
import { useUndo } from './undo'
import { UndoButton } from './UndoButton'
import { useKept } from './useKept'
import { OfflineDeckButton, OfflineDeckStatus, useOfflineDecks } from './offline/OfflineDecks'
import { networkFailure, offlineCards } from './offline/runtime'
import './cards.css'

interface Branch { deck?: Deck; count: number; children: Map<string, Branch> }
const branch = (): Branch => ({ count: 0, children: new Map() })

function tree(decks: Deck[]) {
  const root = branch()
  for (const deck of decks) {
    let current = root
    for (const name of deck.name.split('::')) {
      const child = current.children.get(name) ?? branch()
      current.children.set(name, child)
      child.count += deck.card_count
      current = child
    }
    current.deck = deck
  }
  return root
}

function Branches({ node, onOptions, offline, local }: { node: Branch; onOptions: (deck: Deck) => void; offline: ReturnType<typeof useOfflineDecks>; local: boolean }) {
  const navigate = useNavigate()
  return <ul className="kc-tree">{Array.from(node.children, ([name, child]) => {
    const d = child.deck
    // Só o nome e as contagens quebram linha; as opções ficam sempre à direita deles.
    const row = d && <><div className="kc-deck">
      <div className="kc-row">
        <Button icon="cards" variant="ghost" onClick={() => navigate('/kurisu/cards/revisar/' + d.id)}>
          {child.children.size ? 'Revisar ' + name : name}
        </Button>
        <small>{local ? pluralize(d.card_count, 'card no aparelho', 'cards no aparelho') : d.is_filtered ? `Filtrado · ${pluralize(d.card_count, 'card', 'cards')}${d.filter_reschedule === false ? ' · só treino' : ''}`
          : `${d.new_count} novos · ${d.learning_count} aprendendo · ${d.review_due_count} para revisar`}</small>
      </div>
      {!local && <IconButton icon="sliders" label={'Opções de ' + d.name.split('::').join(' / ')} onClick={() => onOptions(d)} />}
    </div><OfflineDeckButton id={d.id} offline={offline} /></>
    return <li key={name}>{child.children.size ?
      <details><summary>{name} · {child.count} cards</summary>{row}<Branches node={child} onOptions={onOptions} offline={offline} local={local} /></details> : row}</li>
  })}</ul>
}

export default function DecksScreen() {
  const go = useNavigate()
  const [dialog, setDialog] = useState(false)
  const [options, setOptions] = useState<Deck>()
  const [custom, setCustom] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [saving, setSaving] = useState(false)
  // Desfazer pelo aviso muda as contagens: a lista recarrega sem piscar.
  const { last, undone } = useUndo()
  const [changes, setChanges] = useState(0)
  const offline = useOfflineDecks()
  const { state, retry } = useLoad(async () => {
    if (offline.online) {
      try {
        const [data, recovery] = await Promise.all([cardsApi.decks(), cardsApi.recovery()])
        return { decks: data.decks, recovery, local: false }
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
    return { decks, recovery: { has_backlog: false }, local: true }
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
  return <Page><div className="kc-decks">
    <Hero eyebrow="Kurisu · Flashcards" eyebrowIcon="cards" title="Meus baralhos" texture="none"
      meta="Um bloco de cada vez." actions={<>
        {!!decks.length && <Button variant="primary" icon="play" onClick={light}>Começar leve (5 cards)</Button>}
        {!local && !!decks.length && <Button icon="add" onClick={() => go('/kurisu/cards/novo')}>Novo card</Button>}
        {!local && <Button icon="import" onClick={() => setDialog(true)}>Importar</Button>}
        {last && <UndoButton hotkey />}
      </>} />
    <OfflineDeckStatus offline={offline} />
    {!decks.length && local ? <EmptyState icon="cards" title="Nenhum baralho no aparelho" hint="Quando estiver com internet, abra os baralhos e escolha os que quer baixar." /> : !decks.length ? <EmptyState icon="cards" title="Seu primeiro baralho" hint="Importe um arquivo do Anki ou uma tabela CSV ou TSV para começar." /> : <>
      {!local && recovery.has_backlog && <section className="kc-glass">
        <h2>Vamos retomar com calma?</h2>
        <p>Você pode começar com cinco cards ou dividir as revisões entre os próximos dias.</p>
        <div className="kc-row">
          <Button icon="review" onClick={light}>Retomar leve</Button>
          <Button disabled={saving} onClick={smooth}>Espalhar acumulado</Button>
          <Button onClick={normal}>Fila normal</Button>
        </div>
      </section>}
      <section className="kc-glass">
        <div className="kc-row"><h2>Baralhos</h2>{(local || !recovery.has_backlog) && <Button icon="play" onClick={normal}>Revisar todos</Button>}</div>
        <Branches node={tree(decks)} onOptions={setOptions} offline={offline} local={local} />
      </section>
      {!local && <><div className="kc-links"><Button variant="ghost" icon="filter" onClick={() => setCustom(true)}>Estudo personalizado</Button>
        <Button variant="ghost" icon="search" onClick={() => go('/kurisu/cards/navegar')}>Buscar cards</Button>
        <Button variant="ghost" icon="insight" onClick={() => go('/kurisu/cards/propostas')}>Propostas da Kurisu{proposals}</Button>
        <Button variant="ghost" icon="stats" onClick={() => go('/kurisu/cards/estatisticas')}>Estatísticas</Button></div>
      <details className="kc-more"><summary>Cuidar da coleção</summary><div className="kc-links">
        <Button variant="ghost" icon="template" onClick={() => go('/kurisu/cards/modelos')}>Modelos de card</Button>
        <Button variant="ghost" icon="download" onClick={() => setExporting(true)}>Exportar</Button>
        <Button variant="ghost" icon="check" onClick={() => go('/kurisu/cards/manutencao')}>Verificar coleção</Button></div></details></>}
    </>}
    {options && !options.is_filtered && <DeckPresetModal deck={options} onClose={() => setOptions(undefined)} onSaved={changed} />}
    {(custom || options?.is_filtered) && <FilteredDeckModal deck={options} decks={decks} onClose={() => { setCustom(false); setOptions(undefined) }} onDone={changed} />}
    {exporting && <ExportDialog decks={decks} onClose={() => setExporting(false)} />}
    {dialog && <ImportDialog decks={decks} onClose={() => setDialog(false)} onImported={() => { setDialog(false); retry() }} />}
  </div></Page>
}
