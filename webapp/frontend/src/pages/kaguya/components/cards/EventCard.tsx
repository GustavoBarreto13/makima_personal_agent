// Um cartão da visão Cartões: título em até 3 linhas e, embaixo, a bolinha de concluir (nas tarefas) ou o ícone do tipo, com o
// horário e a lista. Clicar abre o mesmo detalhe das outras visões. Tarefa da Kaguya também se arrasta e tem o botão de ações.

import type { CSSProperties, MouseEvent } from 'react'
import { Icon } from '../../../../design'
import type { CardField, CardItem } from '../../lib/cards'
import type { CalEvent } from '../../types'

type Pos = { x: number; y: number }

/** O que se pode fazer com um cartão. A visão entrega estas funções prontas. */
export interface CardActions {
  onOpen: (ev: CalEvent, pos: Pos) => void
  /** Abre o menu de ações (botão "…" ou clique direito). */
  onMenu: (ev: CalEvent, pos: Pos) => void
  /** Conclui ou reabre. */
  onToggle: (ev: CalEvent) => void
  /** É uma tarefa da Kaguya, que se pode concluir e mover? */
  isOwn: (ev: CalEvent) => boolean
  /** Há uma gravação em andamento nesta tarefa? Enquanto houver, ela não se move nem se conclui de novo. */
  isSaving: (ev: CalEvent) => boolean
}

interface Props {
  card: CardItem
  /** Campos mostrados embaixo do título. */
  fields: CardField[]
  actions: CardActions
  /** Dá para arrastar? Só na grade do mês, que tem onde soltar. */
  drag?: boolean
}

// Onde abrir o detalhe ou o menu: no ponto clicado ou, pelo teclado (clique sem posição), logo abaixo do elemento.
const posOf = (e: MouseEvent<HTMLElement>): Pos => {
  const r = e.currentTarget.getBoundingClientRect()
  return e.detail === 0 ? { x: r.left, y: r.bottom } : { x: e.clientX, y: e.clientY }
}

// Desenha o cartão. A cor da origem é só um reforço: a bolinha, o ícone e o texto já dizem o que é o item.
export function EventCard({ card, fields, actions, drag }: Props) {
  const { ev } = card
  const own = actions.isOwn(ev)
  const saving = actions.isSaving(ev)
  // Só aparece o que está ligado nos ajustes e existe neste item: campo vazio não ocupa linha.
  const [first, ...rest] = fields.filter((f) => card[f]).map((f) => ({ f, text: card[f] }))
  // Na tarefa comum a bolinha já diz o tipo. Evento e aniversário da Kaguya mostram a bolinha e o ícone deles.
  const showIcon = !own || (card.icon !== 'task' && card.icon !== 'success')
  // Estados que mudam o visual: concluída (sem cor) e prevista (mais clara).
  const state = `${ev.done ? ' done' : ''}${ev.virtual ? ' virtual' : ''}`
  return (
    <div
      className={`kc-card${state}`}
      // `--kc-tone` é a cor deste cartão; o CSS a usa no fundo e no ícone. Sem cor, o CSS cai no neutro.
      style={card.color ? ({ '--kc-tone': card.color } as CSSProperties) : undefined}
      // Marca de qual tarefa é o cartão: a visão usa para levar o foco até ele depois de mudar de dia.
      data-task={ev.taskId}
      draggable={!!drag && own && !saving}
      // O mesmo tipo de dado que o Mês e a lateral usam para arrastar tarefas.
      onDragStart={(e) => { e.dataTransfer.setData('text/task-id', String(ev.taskId)); e.dataTransfer.effectAllowed = 'move' }}
      // O clique vale no cartão inteiro. O botão do título existe para o teclado, e o clique dele sobe até aqui.
      onClick={(e) => actions.onOpen(ev, posOf(e))}
      onContextMenu={(e) => { e.preventDefault(); actions.onMenu(ev, { x: e.clientX, y: e.clientY }) }}
    >
      <button type="button" className="kc-open" aria-label={[ev.title, card.kind, first?.text, ...rest.map((x) => x.text)].filter(Boolean).join(', ')}>
        <span className="kc-title">{ev.title}</span>
      </button>
      <span className="kc-line">
        {/* O ícone anda colado no primeiro texto. O que não couber ao lado dele desce inteiro para a linha de baixo. */}
        <span className="kc-first">
          {own && (
            <button
              type="button" className="kc-check" disabled={saving} aria-label={`${ev.done ? 'Reabrir' : 'Concluir'} “${ev.title}”`} title={ev.done ? 'Reabrir' : 'Concluir'}
              onClick={(e) => { e.stopPropagation(); actions.onToggle(ev) }}
            >
              {ev.done ? <Icon name="success" size={17} /> : <span className="kc-dot"><Icon name="check" size={11} /></span>}
            </button>
          )}
          {showIcon && <Icon name={card.icon} size={15} />}
          {/* Escondido do leitor de tela porque o botão do título já diz tudo isto. */}
          {first && <span className={first.f === 'time' ? 'kc-time' : undefined} aria-hidden="true">{first.text}</span>}
        </span>
        {rest.map((x) => <span key={x.f} aria-hidden="true">{x.text}</span>)}
      </span>
      {own && (
        <button type="button" className="kc-dots" aria-haspopup="menu" aria-label={`Ações de “${ev.title}”`} title="Ações" onClick={(e) => { e.stopPropagation(); actions.onMenu(ev, posOf(e)) }}>
          <Icon name="more" size={16} />
        </button>
      )}
    </div>
  )
}
