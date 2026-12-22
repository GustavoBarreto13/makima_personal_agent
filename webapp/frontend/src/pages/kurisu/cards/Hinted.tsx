import { useId, type ComponentProps } from 'react'
import { Button } from '../../../design'

/**
 * Botão com uma frase curta que explica o que ele faz. Com mouse ou teclado, a frase aparece ao apontar ou focar;
 * no celular, que não tem mouse, ela fica escrita embaixo (as regras estão em cards.css, na classe .kc-hinted).
 */
export function Hinted({ hint, ...button }: ComponentProps<typeof Button> & { hint: string }) {
  // O id liga a frase ao botão: leitores de tela leem o nome e, em seguida, a explicação.
  const id = useId()
  return <div className="kc-hinted"><Button {...button} aria-describedby={id} /><small id={id}>{hint}</small></div>
}
