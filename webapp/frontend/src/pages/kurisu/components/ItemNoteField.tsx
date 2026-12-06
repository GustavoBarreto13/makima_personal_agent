// Campo de texto de um item de agente (resenha do livro/anime/série, anotações do filme) que mora na nota do Caderno da
// Kurisu (spec 080, fatias 3 e 3b). Um só componente para Frieren, Akane, Marin e Mai: o editor (CodeMirror 6) vem em um
// bloco à parte, só quando a página do item abre — se entrasse no bundle principal, o PWA passaria do limite de precache
// (2 MiB) e o build quebraria. "Abrir no Caderno" devolve a nota (criando-a com o que o agente já guarda).

import { lazy, Suspense } from 'react'
import { LoadingState } from '../../../design'
import type { ItemSection } from '../types'
import { FullNoteField } from './FullNoteField'
import { ItemMentions } from './ItemMentions'
import { OpenInNotebookButton } from './OpenInNotebookButton'

const SectionEditor = lazy(() => import('./SectionEditor').then((m) => ({ default: m.SectionEditor })))

export interface ItemNoteFieldProps {
  agent: string
  type: string
  id: string
  section: ItemSection
  label: string
  placeholder?: string
}

export function ItemNoteField({ agent, type, id, section, label, placeholder }: ItemNoteFieldProps) {
  return (
    <div className="ds-stack">
      <Suspense fallback={<LoadingState />}>
        <SectionEditor agent={agent} type={type} id={id} section={section} label={label} placeholder={placeholder} />
      </Suspense>
      <div><OpenInNotebookButton agent={agent} type={type} id={id} /></div>
      <FullNoteField agent={agent} type={type} id={id} />
      <ItemMentions agent={agent} type={type} id={id} />
    </div>
  )
}
