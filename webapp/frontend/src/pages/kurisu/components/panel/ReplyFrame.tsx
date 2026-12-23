// Onde a resposta da Kurisu aparece: dentro do painel direito quando há um (na nota), ou numa janela (no Início).
// O estado do pedido mora em quem usa esta moldura: trocar de ferramenta ou fechar o painel esconde a resposta sem perdê-la.

import { createContext, useContext, useEffect, useRef, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Modal } from '../../../../design'

/** Lugar da resposta no painel. `undefined` = não há painel (usa a janela); `null` = o painel está escondido agora. */
export const ReplySlot = createContext<HTMLElement | null | undefined>(undefined)

interface Props { title: string; onClose: () => void; footer: ReactNode; children: ReactNode }

export function ReplyFrame({ title, onClose, footer, children }: Props) {
  const slot = useContext(ReplySlot)
  if (slot === undefined) return <Modal title={title} onClose={onClose} footer={footer}>{children}</Modal>
  return slot && createPortal(<Reply title={title} footer={footer}>{children}</Reply>, slot)
}

function Reply({ title, footer, children }: Omit<Props, 'onClose'>) {
  const ref = useRef<HTMLElement>(null)
  // Quem pediu pelo menu da nota, ou num painel já rolado, é levado até a resposta.
  useEffect(() => { ref.current?.focus({ preventScroll: true }); ref.current?.scrollIntoView?.({ block: 'nearest' }) }, [])
  return (
    <section ref={ref} className="kr-reply" aria-label={title} tabIndex={-1}>
      {children}
      <div className="kr-reply-actions">{footer}</div>
    </section>
  )
}
