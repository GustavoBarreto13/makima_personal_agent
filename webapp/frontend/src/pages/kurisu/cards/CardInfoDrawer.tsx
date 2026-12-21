import { ErrorState, LoadingState, Sheet } from '../../../design'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type Item } from './api/cardsApi'

const date = (iso: string) => new Date(iso).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo' })
export function CardInfoDrawer({ item, onClose }: { item: Item; onClose: () => void }) {
  const { state, retry } = useLoad(() => cardsApi.details(item.card_id), [item.card_id])
  const card = state.status === 'ok' ? state.data.card : item.card
  const history = state.status === 'ok' ? state.data.revlog ?? state.data.history ?? [] : []
  return <Sheet title="Informações do card" onClose={onClose}>
    <p>{item.deck_name} · {item.notetype.name}</p>
    <p>Estabilidade (S) · {card.stability == null ? '—' : Number(card.stability).toFixed(2) + ' dias'}</p>
    <p>Dificuldade (D) · {card.difficulty == null ? '—' : Number(card.difficulty).toFixed(2)}</p>
    <p>Tags · {item.tags.join(', ') || 'Sem tags'}</p>
    <details><summary>Histórico · {card.reps} revisões</summary>
      <p>Lapsos · {card.lapses}</p>
      {card.last_review_at && <p>Última revisão · {date(card.last_review_at)}</p>}
      {state.status === 'loading' && <LoadingState variant="stat" count={1} />}
      {state.status === 'error' && <ErrorState onRetry={retry} />}
      {history.map(log => <p key={log.reviewed_at}>{date(log.reviewed_at)} · {['', 'Errei', 'Difícil', 'Bom', 'Fácil'][log.rating]}</p>)}
    </details>
  </Sheet>
}
