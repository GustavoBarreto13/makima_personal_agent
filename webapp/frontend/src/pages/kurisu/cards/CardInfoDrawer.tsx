import { ErrorState, LoadingState, Sheet } from '../../../design'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type Item, type Memory } from './api/cardsApi'

const date = (iso: string) => new Date(iso).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo' })
/** Dados de estudo de um card. `known` aparece enquanto o histórico não chega. */
export function CardInfo({ cardId, where, tags, known }: { cardId: number; where: string; tags: string[]; known?: Memory }) {
  const { state, retry } = useLoad(() => cardsApi.details(cardId), [cardId])
  const card = state.status === 'ok' ? state.data.card : known
  const history = state.status === 'ok' ? state.data.revlog ?? state.data.history ?? [] : []
  if (!card) return state.status === 'error' ? <ErrorState title="As informações não abriram" onRetry={retry} /> : <LoadingState variant="stat" count={1} />
  return <>
    <p>{where}</p>
    <p>Estabilidade (S) · {card.stability == null ? '—' : Number(card.stability).toFixed(2) + ' dias'}</p>
    <p>Dificuldade (D) · {card.difficulty == null ? '—' : Number(card.difficulty).toFixed(2)}</p>
    <p>Tags · {tags.join(', ') || 'Sem tags'}</p>
    <details><summary>Histórico · {card.reps} revisões</summary>
      <p>Lapsos · {card.lapses}</p>
      {card.last_review_at && <p>Última revisão · {date(card.last_review_at)}</p>}
      {state.status === 'loading' && <LoadingState variant="stat" count={1} />}
      {state.status === 'error' && <ErrorState onRetry={retry} />}
      {history.map(log => <p key={log.reviewed_at}>{date(log.reviewed_at)} · {['', 'Errei', 'Difícil', 'Bom', 'Fácil'][log.rating]}</p>)}
    </details>
  </>
}
export function CardInfoDrawer({ item, onClose }: { item: Item; onClose: () => void }) {
  return <Sheet title="Informações do card" onClose={onClose}>
    <CardInfo cardId={item.card_id} where={item.deck_name + ' · ' + item.notetype.name} tags={item.tags} known={item.card} />
  </Sheet>
}
