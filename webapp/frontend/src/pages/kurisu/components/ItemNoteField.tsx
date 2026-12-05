// Campo de texto de um item de agente (resenha do livro/anime/série, anotações do filme) que mora na nota do Caderno da
// Kurisu (spec 080, fatias 3 e 3b). Um só componente para Frieren, Akane, Marin e Mai: o editor (CodeMirror 6) vem em um
// bloco à parte, só quando a página do item abre — se entrasse no bundle principal, o PWA passaria do limite de precache
// (2 MiB) e o build quebraria. "Abrir no Caderno" devolve a nota (criando-a com o que o agente já guarda).

import { lazy, Suspense, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, LoadingState } from '../../../design'
import { toast } from '../../../design/headless/toast'
import { kurisuApi } from '../kurisuApi'
import type { ItemSection } from '../types'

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
  const navigate = useNavigate()
  const [opening, setOpening] = useState(false)

  const openInNotebook = async () => {
    setOpening(true)
    try {
      const { note } = await kurisuApi.openItemNote(agent, type, id)
      navigate(`/kurisu#nota/${note.id}`)
    } catch { toast('Não foi possível abrir a nota no Caderno.', { tone: 'error' }) }
    setOpening(false)
  }

  return (
    <div className="ds-stack">
      <Suspense fallback={<LoadingState />}>
        <SectionEditor agent={agent} type={type} id={id} section={section} label={label} placeholder={placeholder} />
      </Suspense>
      <div><Button size="sm" variant="ghost" icon="journal" disabled={opening} onClick={() => void openInNotebook()}>Abrir no Caderno</Button></div>
    </div>
  )
}
