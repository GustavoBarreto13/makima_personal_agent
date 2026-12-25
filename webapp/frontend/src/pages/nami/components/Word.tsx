// Uma palavra de finanças que se explica com um toque. O texto vem de lib/guide.ts; o balão é do Design System.
// No máximo uma por bloco da tela, onde a palavra aparece pela primeira vez.

import type { ReactNode } from 'react'
import { HelpTerm } from '../../../design'
import { WORDS, type WordId } from '../lib/guide'

/** `ask`: a pergunta escrita na tela ("O que é a fatura?"), para quando a palavra só aparece dentro de um botão ou selo. */
export function Word({ id, ask, children }: { id: WordId; ask?: string; children?: ReactNode }) {
  const { title, text } = WORDS[id]
  return <HelpTerm title={title} text={text} icon={!!ask}>{ask ?? children}</HelpTerm>
}
