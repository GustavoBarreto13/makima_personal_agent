// Peças comuns dos mockups de widget: moldura em dp, estados (carregando, sem login, vazio, desatualizado),
// cabeçalho, caixinha e capa de livro. O Glance não desenha vidro, blur nem animação: tudo aqui é sólido e estático.

import type { CSSProperties, ReactNode } from 'react'
import { Icon, type IconName } from '../../../design'
import type { WidgetState } from './widgetData'

// Tamanho de uma célula da grade de widgets do Android, em dp (pixels independentes de densidade).
const CELL_W = 80
const CELL_H = 96
// Converte colunas×linhas da grade no tamanho real em dp; o -16 desconta a margem que o Android deixa em volta.
export const dim = (cols: number, rows: number) => ({ w: cols * CELL_W - 16, h: rows * CELL_H - 16 })
// Define a variável CSS --h (matiz de cor) para o elemento; o cast é necessário porque o TypeScript não conhece variáveis CSS.
export const hue = (h: number): CSSProperties => ({ '--h': h } as CSSProperties)

// Props que todo widget recebe: estado atual, modo discreto (esconde valores sensíveis) e hora da última atualização.
export interface CommonProps { state: WidgetState; discreet: boolean; time: string }

interface FrameProps { cols: number; rows: number; name: string; children: ReactNode; agent?: string }

/** Moldura do widget no tamanho real. `agent` troca o acento (Frieren, Nami…); sem ele vale o da Kaguya do palco. */
export function Frame({ cols, rows, name, children, agent }: FrameProps) {
  const { w, h } = dim(cols, rows)
  return (
    <figure className="wg-fig">
      <div className="wg" data-agent={agent} data-cols={cols} style={{ width: w, height: h }} role="group" aria-label={name}>{children}</div>
      <figcaption>{name} <span>{cols}×{rows} · {w}×{h} dp</span></figcaption>
    </figure>
  )
}

/** Corpo dos estados que não são "normal". Devolve null quando o widget deve mostrar o conteúdo. */
export function stateBody(state: WidgetState, empty: { icon: IconName; text: string }, compact = false): ReactNode | null {
  if (state === 'loading') return <div className="wg-sk" data-compact={compact} aria-label="Carregando"><i /><i /><i /></div>
  if (state === 'login') {
    return (
      <div className="wg-msg" data-compact={compact}>
        <Icon name="person" size={22} />
        <b>Sessão expirada</b>
        {!compact && <span>Abra o app para entrar de novo.</span>}
        <button type="button" className="wg-cta">Abrir a Makima</button>
      </div>
    )
  }
  if (state === 'empty') {
    return (
      <div className="wg-msg" data-compact={compact}>
        <Icon name={empty.icon} size={22} />
        <b>{empty.text}</b>
      </div>
    )
  }
  return null
}

// Faixa de aviso mostrada só quando os dados estão desatualizados (sem conexão).
export function Stale({ state, time }: { state: WidgetState; time: string }) {
  if (state !== 'stale') return null
  return <div className="wg-stale"><Icon name="warning" size={13} />Sem conexão · atualizado às {time}</div>
}

// Rodapé "atualizado às HH:MM"; some nos estados de carregando e desatualizado (que têm aviso próprio).
export function Foot({ state, time }: { state: WidgetState; time: string }) {
  return state === 'stale' || state === 'loading' ? null : <footer className="wg-foot">atualizado às {time}</footer>
}

// Cabeçalho do widget: ícone opcional, título, contador opcional e botão "+" (que no app abre a captura rápida).
export function Header({ title, count, add = true, addLabel = 'Nova tarefa', icon }: { title: string; count?: ReactNode; add?: boolean; addLabel?: string; icon?: IconName }) {
  return (
    <header className="wg-h">
      {icon && <Icon name={icon} size={16} />}
      <span className="wg-h-t">{title}</span>
      {count !== undefined && <span className="wg-h-n">{count}</span>}
      <span className="wg-h-sp" />
      {add && <button type="button" className="wg-add" aria-label={addLabel}><Icon name="add" size={18} /></button>}
    </header>
  )
}

// Caixinha de marcar tarefa; a bolinha mostra "!" quando a prioridade é 3 (alta) e ainda não está marcada.
export function Check({ on, prio, label, onToggle }: { on: boolean; prio?: number; label: string; onToggle: () => void }) {
  return (
    <button type="button" className="wg-chk" data-prio={prio ?? 0} aria-pressed={on} aria-label={label} onClick={onToggle}>
      <span>{on ? <Icon name="check" size={13} strokeWidth={3} /> : prio === 3 ? <b>!</b> : null}</span>
    </button>
  )
}

// Barra de progresso fininha; Math.max(1, total) evita divisão por zero e Math.min(100, …) trava a barra em 100%.
export function ProgressLine({ done, total, color }: { done: number; total: number; color?: boolean }) {
  return <div className={`wg-bar${color ? ' wg-hue' : ''}`} role="img" aria-label={`${done} de ${total}`}><i style={{ width: `${Math.min(100, (done / Math.max(1, total)) * 100)}%` }} /></div>
}

/** Capa de livro de mentira: no Android é a imagem da capa em cache; aqui, só a cor e as iniciais. */
export function Cover({ title, h, size = 'md' }: { title: string; h: number; size?: 'sm' | 'md' | 'lg' }) {
  return <span className="wg-cover wg-hue" data-size={size} style={hue(h)} aria-hidden="true"><b>{title.slice(0, 2)}</b></span>
}
