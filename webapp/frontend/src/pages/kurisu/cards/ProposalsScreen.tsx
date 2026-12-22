import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, EmptyState, ErrorState, ListRow, LoadingState, Page, fmtRelative, isoDate, pluralize } from '../../../design'
import { getAgent } from '../../../design/core/agents'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type Proposal } from './api/cardsApi'
import { ProposalChip, ProposalDiffModal, proposalTitle } from './ProposalDiffModal'
import { onUndone } from './undo'
import { UndoButton } from './UndoButton'
import './cards.css'

const SHOWN = 3 // as demais ficam recolhidas
const HUE = getAgent('kurisu').hue

/** Propostas de melhoria da Kurisu: `/kurisu/cards/propostas`. Nada muda nos cards sem a pessoa aprovar. */
export default function ProposalsScreen() {
  const navigate = useNavigate()
  const [opened, setOpened] = useState<string>()
  const [changes, setChanges] = useState(0) // decisões tomadas nesta tela
  const [undos, setUndos] = useState(0)
  useEffect(() => onUndone(action => { if (action.proposal) setUndos(n => n + 1) }), [])
  const { state, retry } = useLoad(async () => {
    const [waiting, recent, names] = await Promise.all([cardsApi.proposals('proposed'), cardsApi.proposals(),
      cardsApi.decks().then(r => new Map(r.decks.map(d => [d.id, d.name.split('::').join(' / ')])), () => new Map<number, string>())]) // sem os nomes, a lista ainda serve
    return { waiting: waiting.proposals, decided: recent.proposals.filter(p => p.status !== 'proposed'), names }
  }, [changes, undos])

  // A linha tocada muda de grupo ao decidir: sem isto o foco cairia no início da página.
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => { if (changes && !opened && document.activeElement === document.body) heading.current?.focus() }, [state, opened, changes])

  const data = state.status === 'ok' ? state.data : undefined
  const list = (proposals: Proposal[]) => <div className="ds-list">{proposals.map(p => <ListRow key={p.batch_id} hue={HUE}
    icon={p.tipo === 'template' ? 'template' : 'cards'} title={p.motivo || proposalTitle(p)}
    meta={[p.deck_id && data?.names.get(p.deck_id), p.tipo === 'template' ? 'Modelo' : pluralize(p.total_itens, 'nota', 'notas'),
      fmtRelative(isoDate(new Date(p.criada_em))), p.avisos.length > 0 && pluralize(p.avisos.length, 'aviso', 'avisos')].filter(Boolean).join(' · ')}
    trailing={<ProposalChip status={p.status} />} onOpen={() => setOpened(p.batch_id)} />)}</div>
  const more = data?.waiting.slice(SHOWN) ?? []
  return <Page className="kc-proposals">
    <div className="kc-row">
      <Button icon="left" variant="ghost" onClick={() => navigate('/kurisu/cards')}>Baralhos</Button>
      <UndoButton hotkey />
    </div>
    <div>
      <h2 ref={heading} tabIndex={-1}>Propostas da Kurisu</h2>
      <p>Nada muda nos cards sem você aprovar, e dá para desfazer depois.</p>
    </div>
    {state.status === 'loading' && <LoadingState variant="stat" count={2} />}
    {state.status === 'error' && <ErrorState title="Não foi possível abrir as propostas" onRetry={retry} />}
    {data && <>
      {data.waiting.length ? list(data.waiting.slice(0, SHOWN))
        : <EmptyState icon="insight" title="Nada para decidir agora" hint="Quando quiser, peça à Kurisu no chat para melhorar um baralho. A sugestão aparece aqui." />}
      {more.length > 0 && <details className="kc-more"><summary>Mais {more.length}</summary>{list(more)}</details>}
      {data.decided.length > 0 && <details className="kc-more"><summary>Já decididas ({data.decided.length})</summary>{list(data.decided)}</details>}
    </>}
    {opened && <ProposalDiffModal key={opened} id={opened} revision={undos} onClose={() => setOpened(undefined)} onChanged={() => setChanges(n => n + 1)} />}
  </Page>
}
