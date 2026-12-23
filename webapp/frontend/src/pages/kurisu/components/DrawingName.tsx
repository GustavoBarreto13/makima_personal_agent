// Nome do desenho no topo da nota. O desenho não tem `# Título` para conduzir o nome do arquivo, então ele é editado aqui:
// Enter ou sair do campo renomeia, Esc desiste. Com Desfazer, como todo renomear do Caderno.

import { useState } from 'react'
import { useKurisu } from '../context'
import { kurisuApi } from '../kurisuApi'
import { toastUndo } from '../lib/undo'

export function DrawingName({ noteId, name }: { noteId: string; name: string }) {
  const k = useKurisu()
  const [draft, setDraft] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const commit = async () => {
    const next = draft?.trim()
    if (busy) return
    if (!next || next === name) { setDraft(null); setError(''); return }
    setBusy(true)
    try {
      const r = await k.restructure(() => kurisuApi.rename(noteId, next))
      setDraft(null)
      setError('')
      k.tabActions.edit(noteId)
      toastUndo(k, `Renomeado para “${next}”`, [r.undo_id])
    } catch (e) {
      // O que foi digitado continua no campo.
      setError(e instanceof Error && e.message ? e.message : 'Não foi possível renomear. Confira a conexão.')
    } finally { setBusy(false) }
  }
  return (
    <>
      <input className="kr-document-name kr-drawing-name" aria-label="Nome do desenho" value={draft ?? name} maxLength={200} readOnly={busy}
        aria-invalid={error ? true : undefined} onChange={(e) => setDraft(e.target.value)} onBlur={() => void commit()}
        onKeyDown={(e) => {
          if (e.key === 'Enter') { e.preventDefault(); void commit() }
          if (e.key === 'Escape' && draft !== null) { e.preventDefault(); e.stopPropagation(); setDraft(null); setError('') }
        }} />
      {error && <p className="ds-errmsg" role="alert">{error}</p>}
    </>
  )
}
