import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, EmptyState, ErrorState, Hero, LoadingState, Page, confirm, toast } from '../../../design'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type Deck } from './api/cardsApi'
import { ImportDialog } from './ImportDialog'
import { useUndo } from './undo'
import { UndoButton } from './UndoButton'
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

function Branches({ node }: { node: Branch }) {
  const navigate = useNavigate()
  return <ul className="kc-tree">{Array.from(node.children, ([name, child]) => {
    const d = child.deck
    const row = d && <div className="kc-row">
      <Button icon="cards" variant="ghost" onClick={() => navigate('/kurisu/cards/revisar/' + d.id)}>
        {child.children.size ? 'Revisar ' + name : name}
      </Button>
      <small>{d.new_count} novos · {d.learning_count} aprendendo · {d.review_due_count} para revisar</small>
    </div>
    return <li key={name}>{child.children.size ?
      <details><summary>{name} · {child.count} cards</summary>{row}<Branches node={child} /></details> : row}</li>
  })}</ul>
}

export default function DecksScreen() {
  const go = useNavigate()
  const [dialog, setDialog] = useState(false)
  const [saving, setSaving] = useState(false)
  // Desfazer pelo aviso muda as contagens: a lista recarrega sem piscar.
  const { last, undone } = useUndo()
  const { state, retry } = useLoad(() => Promise.all([cardsApi.decks(), cardsApi.recovery()]), [undone])
  // Só um número no botão: se a consulta falhar, os baralhos abrem do mesmo jeito.
  const { state: waiting } = useLoad(() => cardsApi.proposals('proposed').then(r => r.proposals.length), [undone])
  const proposals = waiting.status === 'ok' && waiting.data > 0 ? ` (${waiting.data})` : ''
  if (state.status === 'loading') return <Page><LoadingState variant="stat" count={3} /></Page>
  if (state.status === 'error') return <Page><ErrorState title="Não foi possível abrir os baralhos" onRetry={retry} /></Page>
  const [{ decks }, recovery] = state.data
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
        {!!decks.length && <Button icon="add" onClick={() => go('/kurisu/cards/novo')}>Novo card</Button>}
        <Button icon="import" onClick={() => setDialog(true)}>Importar</Button>
        {last && <UndoButton hotkey />}
      </>} />
    {!decks.length ? <EmptyState icon="cards" title="Seu primeiro baralho" hint="Importe um arquivo do Anki ou uma tabela CSV ou TSV para começar." /> : <>
      {recovery.has_backlog && <section className="kc-glass">
        <h2>Vamos retomar com calma?</h2>
        <p>Você pode começar com cinco cards ou dividir as revisões entre os próximos dias.</p>
        <div className="kc-row">
          <Button icon="review" onClick={light}>Retomar leve</Button>
          <Button disabled={saving} onClick={smooth}>Espalhar acumulado</Button>
          <Button onClick={normal}>Fila normal</Button>
        </div>
      </section>}
      <section className="kc-glass">
        <div className="kc-row"><h2>Baralhos</h2>{!recovery.has_backlog && <Button icon="play" onClick={normal}>Revisar todos</Button>}</div>
        <Branches node={tree(decks)} />
      </section>
      <div><Button variant="ghost" icon="insight" onClick={() => go('/kurisu/cards/propostas')}>Propostas da Kurisu{proposals}</Button></div>
    </>}
    {dialog && <ImportDialog decks={decks} onClose={() => setDialog(false)} onImported={() => { setDialog(false); retry() }} />}
  </div></Page>
}
