// Botão "Abrir no Caderno" de um item de agente (spec 080, fatias 3 e 3c): garante a nota do item (criando-a com o que o
// agente já guarda) e abre o Caderno nela. Fica separado do `ItemNoteField` porque não carrega o editor — a aba Anotações
// da Komi só precisa do atalho, e o editor (CodeMirror) tem que ficar fora do bundle principal (limite do PWA: 2 MiB).

import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button } from '../../../design'
import { toast } from '../../../design/headless/toast'
import { kurisuApi } from '../kurisuApi'

export function OpenInNotebookButton({ agent, type, id }: { agent: string; type: string; id: string }) {
  const navigate = useNavigate()
  const [opening, setOpening] = useState(false)

  const open = async () => {
    setOpening(true)
    try {
      const { note } = await kurisuApi.openItemNote(agent, type, id)
      navigate(`/kurisu#nota/${note.id}`)
    } catch { toast('Não foi possível abrir a nota no Caderno.', { tone: 'error' }) }
    setOpening(false)
  }

  return <Button size="sm" variant="ghost" icon="journal" disabled={opening} onClick={() => void open()}>Abrir no Caderno</Button>
}
