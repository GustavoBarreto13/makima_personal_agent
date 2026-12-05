// Campo de texto de uma sessão nos formulários dos agentes (Frieren, Akane, Marin, Mai): o editor do Caderno em um bloco à
// parte, carregado só quando o formulário abre (PWA: o bundle principal não pode crescer — limite de precache de 2 MiB).
// Enquanto o bloco chega, mostra o esqueleto do campo; o texto digitado depois sobe para o formulário a cada pausa curta.

import { lazy, Suspense } from 'react'
import type { SessionTextEditorProps } from './SessionTextEditor'
import './sectionEditor.css'

const SessionTextEditor = lazy(() => import('./SessionTextEditor').then((m) => ({ default: m.SessionTextEditor })))

export function SessionTextField(props: SessionTextEditorProps) {
  return (
    <Suspense fallback={<div className="kr-sec kr-sess" data-size={props.size ?? 'compact'} aria-busy="true"><div className="kr-sec-doc kr-sec-skel" /></div>}>
      <SessionTextEditor {...props} />
    </Suspense>
  )
}
