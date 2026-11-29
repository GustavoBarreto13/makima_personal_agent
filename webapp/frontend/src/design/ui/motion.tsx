// Componentes de movimento do padrão (v2): Collapse (accordion), Swap (troca no lugar) e TextReveal (título de
// destaque entrando palavra por palavra). Só CSS do catálogo (motion.css + components.css): respeitam
// prefers-reduced-motion e o toggle "Reduzir animações" sem código extra.

import type { CSSProperties, ElementType, ReactNode } from 'react'
import { cx } from './primitives'

/** Conteúdo que abre e fecha animando a altura (0fr → 1fr). Fechado, fica fora da leitura e do Tab. */
export function Collapse({ open, id, className, children }: { open: boolean; id?: string; className?: string; children: ReactNode }) {
  return (
    <div id={id} className={cx('ds-collapse', className)} data-open={open ? 'true' : 'false'} inert={!open || undefined}>
      <div className="ds-collapse-in">{children}</div>
    </div>
  )
}

/** Troca um ícone, texto curto ou número no lugar: mudar `k` remonta o conteúdo e toca a entrada `ds-swap`. */
export function Swap({ k, className, children }: { k: string | number; className?: string; children: ReactNode }) {
  return <span key={k} className={cx('ds-swap', className)}>{children}</span>
}

/** Máximo de passos do escalonamento: 7 × 40 ms = 280 ms, abaixo dos 300 ms da regra de polish. */
const MAX_STAGGER = 7

/** Título de destaque que entra palavra por palavra (Hero, boas-vindas). Nunca em listas, tabelas ou texto longo.
 *  Leitores de tela leem o texto inteiro (aria-label); as palavras animadas ficam aria-hidden. */
export function TextReveal({ text, as: Tag = 'span', className }: { text: string; as?: ElementType; className?: string }) {
  const words = text.split(/(\s+)/).filter((w) => w.length > 0)
  let i = 0
  return (
    <Tag className={cx('ds-trv', className)} aria-label={text}>
      {words.map((w, idx) => {
        if (/^\s+$/.test(w)) return <span key={idx} aria-hidden="true">{w}</span>
        const style = { '--ds-i': Math.min(i++, MAX_STAGGER) } as CSSProperties
        return <span key={idx} className="ds-trv-w" aria-hidden="true" style={style}>{w}</span>
      })}
    </Tag>
  )
}
