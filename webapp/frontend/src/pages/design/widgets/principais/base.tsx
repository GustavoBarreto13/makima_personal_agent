// Peças comuns dos quatro widgets principais (spec 098): cartão, linha de baixo com Desfazer e estados especiais.
// Medidas e textos vêm de specs/098-widgets-agentes/contracts/ui.md. Aqui 1 px vale 1 dp do Android.

import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Icon, IconButton, type IconName } from '../../../../design'
import { dim } from '../shared'

/** Situação simulada no Laboratório. No celular, quem decide é o próprio widget. */
export type Situation = 'normal' | 'empty' | 'offline' | 'private' | 'signedout' | 'first'

/** O que a linha de baixo conta depois de um toque, e como voltar atrás. */
export interface Last { text: string; undo: () => void }

/** Por quanto tempo o Desfazer fica à vista (60 segundos, como na spec). */
const UNDO_MS = 60_000

/** Guarda a última ação do widget. Passado o prazo, a linha de baixo volta ao normal sozinha. */
export function useLast() {
  const [last, setLast] = useState<Last | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const say = (next: Last | null, ms = UNDO_MS) => {
    clearTimeout(timer.current)
    setLast(next)
    if (next) timer.current = setTimeout(() => setLast(null), ms)
  }
  // Ao sair da tela, cancela o relógio para ele não mexer num widget que não existe mais.
  useEffect(() => () => clearTimeout(timer.current), [])
  const undo = () => { last?.undo(); say({ text: 'Voltou como estava', undo: () => {} }, 4_000) }
  return { last, say, undo, canUndo: last !== null && last.text !== 'Voltou como estava' }
}
export type LastState = ReturnType<typeof useLast>

interface CardProps { cols: number; rows: number; name: string; agent?: string; note?: string; children: ReactNode }

/** O cartão no tamanho real. `agent` escolhe a cor de destaque. */
export function Card({ cols, rows, name, agent = 'kaguya', note, children }: CardProps) {
  const { w, h } = dim(cols, rows)
  return (
    <figure className="w4-fig">
      <div className="w4" data-agent={agent} data-small={cols <= 2 || undefined} style={{ width: w, height: h }} role="group" aria-label={name}>{children}</div>
      <figcaption>{note ?? name} <span>{cols} × {rows}</span></figcaption>
    </figure>
  )
}

/** Título do widget com os botões à direita. Cada botão tem 48 de área de toque. */
export function Head({ title, big, children }: { title: string; big?: boolean; children?: ReactNode }) {
  return <header className="w4-h" data-big={big || undefined}><h4>{title}</h4>{children}</header>
}

/** Botão só com ícone, usado no cabeçalho. Neste desenho ele não abre nada. */
export const Tool = ({ icon, label, onClick }: { icon: IconName; label: string; onClick?: () => void }) => <IconButton className="w4-tool" icon={icon} size={20} label={label} onClick={onClick} />

/** Linha de baixo. Tem sempre a mesma altura: aparecer ou sumir texto não empurra o resto. */
export function Foot({ state, situation, short }: { state: LastState; situation: Situation; short?: string }) {
  const { last, undo, canUndo } = state
  return (
    <footer className="w4-f" aria-live="polite">
      <span>{last ? last.text : situation === 'offline' ? '1 registro espera internet' : short ?? 'Atualizado às 14:32'}</span>
      {canUndo && <button type="button" onClick={undo}>Desfazer</button>}
    </footer>
  )
}

/** Estados que tomam o cartão todo. Devolve null quando o widget deve mostrar o conteúdo normal. */
export function special(situation: Situation, small = false): ReactNode | null {
  if (situation === 'signedout') return <div className="w4-msg"><p>Entre na Makima para ver</p><button type="button" className="w4-btn">Abrir</button></div>
  // Primeira vez: o formato do widget com faixas cinza paradas. Nada pulsa nem gira.
  if (situation === 'first') return <div className="w4-shape" role="img" aria-label="Buscando os dados pela primeira vez">{Array.from({ length: small ? 2 : 3 }, (_, i) => <i key={i} />)}</div>
  return null
}

/** Caixinha de concluir: desenho de 19 dentro de uma área de toque de 48. */
export function Box({ on, prio = 0, round, label, onToggle }: { on: boolean; prio?: number; round?: boolean; label: string; onToggle: () => void }) {
  return (
    <button type="button" className="w4-box" data-prio={prio} data-round={round || undefined} aria-label={label} onClick={onToggle}>
      <i data-on={on || undefined}>{on && <Icon name="check" size={13} strokeWidth={3} />}</i>
    </button>
  )
}
