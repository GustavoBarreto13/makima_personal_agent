// Um celular em miniatura do Laboratório: título, uma frase e a tela desenhada.

import type { ReactNode } from 'react'

export function Phone({ title, note, look, agent, children }: {
  title: string
  note: string
  /** Estilo próprio da tela, em `lab.css` (`data-look`). */
  look?: string
  /** Usa a cor deste agente. */
  agent?: string
  children: ReactNode
}) {
  return (
    <figure className="labm-one">
      <figcaption><b>{title}</b><span>{note}</span></figcaption>
      <div className="labm-screen" data-look={look} data-agent={agent}>{children}</div>
    </figure>
  )
}
