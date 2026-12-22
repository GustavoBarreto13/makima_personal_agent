import { Fragment, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Button, EmptyState, ErrorState, Icon, LoadingState, Modal, StatusChip, pluralize, toast, type Status } from '../../../design'
import { ApiError } from '../../../lib/api'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type Proposal, type ProposalAction, type ProposalItem } from './api/cardsApi'
import { compare, legible, readable, shorten, type Change, type Part } from './core/diff'
import { speechLangs } from './core/fieldMedia'
import { exclusive, isFinal, offerUndo, track, useUndo, type Action } from './undo'

const SHOWN_ITEMS = 3 // as demais notas ficam recolhidas

export const proposalTitle = ({ tipo }: Proposal) => ({ card: 'Melhoria de um card', deck: 'Melhoria do baralho', template: 'Mudança no modelo' })[tipo]
const chips: Partial<Record<Proposal['status'], [Status, string]>> = { applied: ['done', 'Aplicada'], reverted: ['paused', 'Desfeita'], rejected: ['paused', 'Rejeitada'] }
export function ProposalChip({ status }: { status: Proposal['status'] }) {
  const chip = chips[status]
  return chip ? <StatusChip status={chip[0]} label={chip[1]} /> : null
}

const kinds: Record<ProposalAction, Action['kind']> = { apply: 'apply', undo: 'revert', reject: 'reject', reopen: 'reopen' }
function done(action: ProposalAction, { tipo, total_itens }: Proposal) {
  if (action === 'apply') return `Melhoria aplicada ${tipo === 'template' ? 'ao modelo' : 'em ' + pluralize(total_itens, 'nota', 'notas')}.`
  if (action === 'undo') return 'Lote desfeito. Tudo voltou a ser como antes.'
  return action === 'reject' ? 'Proposta rejeitada. Nada mudou nos cards.' : 'Proposta reaberta para você decidir.'
}

/** A letra japonesa é outra, e o leitor de tela precisa saber o idioma. */
const langOf = (text: string) => speechLangs(text, null)[0] === 'ja' ? 'ja' : undefined

/** Recolhido, nem é montado: um lote pode ter 200 notas para comparar. */
function Fold({ label, children }: { label: string; children: () => ReactNode }) {
  const [open, setOpen] = useState(false)
  return <details className="kc-more" onToggle={e => { if (e.target === e.currentTarget) setOpen(e.currentTarget.open) }}><summary>{label}</summary>{open && children()}</details>
}

/** Um lado da comparação, sempre como texto: o conteúdo pode trazer HTML de um baralho importado. */
function Side({ label, parts, mark: Mark }: { label: string; parts: Part[]; mark: 'del' | 'ins' }) {
  const own = Mark === 'del' ? 'out' : 'in'
  const shown = parts.filter(p => p.kind === own || p.kind === 'same' || p.kind === 'gap')
  return <div className="kc-side-by">
    <small>{label}</small>
    <p lang={langOf(shown.map(p => p.text).join(''))}>{shown.length ? shown.map((p, i) => p.kind === own ? <Mark key={i}>{p.text}</Mark>
      : p.kind === 'gap' ? <small key={i} className="kc-gap">… trecho igual …</small> : <Fragment key={i}>{p.text}</Fragment>)
      : <span className="kc-gap">Vazio</span>}</p>
  </div>
}

function Sides({ before, after }: { before: string; after: string }) {
  const parts = useMemo(() => shorten(compare(before, after)), [before, after])
  return <div className="kc-sides">
    <Side label="Antes" parts={parts} mark="del" />
    <Side label="Depois" parts={parts} mark="ins" />
  </div>
}

function Difference({ change }: { change: Change }) {
  const { source, ...sides } = useMemo(() => readable(change), [change])
  return <div className="kc-change">
    <h4>{change.campo}</h4>
    <Sides {...sides} />
    {source && <Fold label="Ver o HTML">{() => <Sides {...source} />}</Fold>}
  </div>
}

function Item({ item }: { item: ProposalItem }) {
  const title = legible(item.titulo) || 'Sem título'
  return <section className="kc-item">
    <h3 lang={langOf(title)}>{title}</h3>
    {item.mudancas.map((change, i) => <Difference key={i} change={change} />)}
  </section>
}

/** Mostra o antes e o depois de uma proposta e deixa decidir. `revision` sobe quando um Desfazer muda a proposta. */
export function ProposalDiffModal({ id, revision, onClose, onChanged }: { id: string; revision: number; onClose: () => void; onChanged: () => void }) {
  const [reads, setReads] = useState(0) // reler sem piscar nem perder o lugar da leitura
  const { state, retry } = useLoad(() => cardsApi.proposal(id).then(r => r.proposal)
    .catch(err => { if (err instanceof ApiError && err.status === 404) return null; throw err }), [id, revision, reads])
  const loaded = state.status === 'ok' ? state.data : undefined
  // A resposta de uma ação vale até a próxima leitura do servidor.
  const [reply, setReply] = useState<{ to: Proposal; proposal: Proposal }>()
  const proposal = loaded && reply?.to === loaded ? reply.proposal : loaded
  const [task, setTask] = useState<ProposalAction>()
  const [error, setError] = useState('')
  const { running } = useUndo()
  const alive = useRef(false)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])

  // O botão tocado some quando o estado muda: sem isto o foco sairia da janela.
  const top = useRef<HTMLDivElement>(null)
  const status = proposal?.status
  useEffect(() => { if (status && document.activeElement === document.body) top.current?.focus() }, [status, running])

  // Os avisos ficam no começo do texto: quem aprovou lá do fim é levado até eles.
  const notices = useRef<HTMLDivElement>(null)
  useEffect(() => { if (reply?.proposal.status === 'applied') notices.current?.focus() }, [reply])

  async function decide(action: ProposalAction) {
    if (!loaded) return
    const ran = await exclusive(async () => {
      setTask(action)
      setError('')
      try {
        const { proposal: now } = await track(cardsApi.decide(id, action))
        const warned = action === 'apply' && now.avisos.length ? ` Há ${pluralize(now.avisos.length, 'aviso', 'avisos')} na proposta.` : ''
        offerUndo({ kind: kinds[action], text: done(action, now) + warned, proposal: id })
        onChanged()
        if (!alive.current) return
        if (action === 'reopen' || (action === 'apply' && now.avisos.length)) setReply({ to: loaded, proposal: now })
        else onClose()
      } catch (err) {
        const final = isFinal(err)
        const text = final && !err.message.startsWith('HTTP') ? err.message : 'Não foi possível concluir. Tente de novo.'
        if (!alive.current) return void toast(text)
        setError(text)
        if (final) { setReads(n => n + 1); onChanged() } // a proposta mudou em outro lugar: mostra como ela está agora
      } finally { setTask(undefined) }
    })
    if (!ran) toast('Só um instante: a ação anterior está terminando.')
  }

  const act = (action: ProposalAction, label: string, going: string, look: Partial<React.ComponentProps<typeof Button>> = {}) =>
    <Button {...look} disabled={running} onClick={() => void decide(action)}>{task === action ? going : label}</Button>
  const items = proposal?.itens ?? []
  const rest = items.slice(SHOWN_ITEMS)
  return <Modal title={proposal ? proposalTitle(proposal) : 'Proposta da Kurisu'} size="lg" onClose={onClose} footer={(proposal || error) && <>
    {/* Junto dos botões: no texto, que rola, o erro passaria despercebido. */}
    {error && <div className="kc-same" role="alert"><Icon name="info" size={16} /><p>{error}</p></div>}
    {status === 'proposed' && <>{act('reject', 'Rejeitar', 'Rejeitando…', { variant: 'ghost' })}{act('apply', 'Aprovar', 'Aplicando…', { variant: 'primary', icon: 'check' })}</>}
    {status === 'applied' && act('undo', 'Desfazer lote', 'Desfazendo…', { icon: 'undo' })}
    {(status === 'rejected' || status === 'reverted') && act('reopen', 'Reabrir', 'Reabrindo…', { icon: 'restore' })}
  </>}>
    {state.status === 'loading' && <LoadingState variant="stat" count={2} />}
    {state.status === 'error' && <ErrorState title="Não foi possível abrir a proposta" onRetry={retry} />}
    {state.status === 'ok' && !proposal && <EmptyState icon="insight" title="Esta proposta não está mais aqui" hint="Ela pode ter sido apagada em outro lugar." />}
    {proposal && <div className="kc-diff" ref={top} tabIndex={-1}>
      {proposal.motivo && <p className="kc-reason" lang={langOf(proposal.motivo)}>{proposal.motivo}</p>}
      <div className="kc-row"><small>{proposal.tipo === 'template' ? 'Vale para todas as notas deste modelo' : pluralize(proposal.total_itens, 'nota', 'notas')}</small><ProposalChip status={proposal.status} /></div>
      {proposal.avisos.length > 0 && <div className="kc-same" role="status" ref={notices} tabIndex={-1}><Icon name="info" size={16} />
        <ul aria-label="Avisos">{proposal.avisos.map((text, i) => <li key={i} lang={langOf(text)}>{text}</li>)}</ul></div>}
      {items.slice(0, SHOWN_ITEMS).map(item => <Item key={item.revision_id} item={item} />)}
      {rest.length > 0 && <Fold label={'Mais ' + pluralize(rest.length, 'nota', 'notas')}>{() => rest.map(item => <Item key={item.revision_id} item={item} />)}</Fold>}
    </div>}
  </Modal>
}
