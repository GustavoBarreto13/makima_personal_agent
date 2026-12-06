// "Nota completa" na página de um item de agente (spec 080, fatia 7c): recolhida por padrão; ao abrir mostra a nota
// inteira do Caderno (texto livre, seções desconhecidas e os cartões). Garante a paridade: tudo que se escreve na nota
// aparece aqui, e o que se escreve aqui aparece na nota. O editor só carrega ao abrir (fora do bundle principal).

import { lazy, Suspense, useState } from 'react'
import { Button, LoadingState } from '../../../design'

const FullNoteEditor = lazy(() => import('./FullNoteEditor').then((m) => ({ default: m.FullNoteEditor })))

export function FullNoteField({ agent, type, id }: { agent: string; type: string; id: string }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="ds-stack">
      <div>
        <Button size="sm" variant="ghost" icon={open ? 'up' : 'down'} aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {open ? 'Recolher a nota completa' : 'Nota completa'}
        </Button>
      </div>
      {open && (
        <Suspense fallback={<LoadingState />}>
          <FullNoteEditor agent={agent} type={type} id={id} />
        </Suspense>
      )}
    </div>
  )
}
