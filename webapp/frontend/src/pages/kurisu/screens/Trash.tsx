// Lixeira: notas apagadas ficam aqui até serem restauradas ou excluídas de vez (sem volta).

import { Button, EmptyState, ErrorState, LoadingState, Page, SectionHeader } from '../../../design'
import { fmtRelative } from '../../../design/core/format'
import { localDay } from '../lib/dates'
import { confirm } from '../../../design/headless/confirm'
import { toast } from '../../../design/headless/toast'
import { useKurisu } from '../context'
import { kurisuApi } from '../kurisuApi'
import { useLoad } from '../lib/useLoad'
import type { TrashedNote } from '../types'

export function Trash() {
  const k = useKurisu()
  const { state, retry } = useLoad(() => kurisuApi.trash().then((r) => r.items), [k.rev])

  const restore = async (n: TrashedNote) => {
    try {
      await kurisuApi.restore(n.id)
      k.reload()
      toast(`“${n.title}” voltou para ${n.folder || 'a raiz'}`, { tone: 'success' })
    } catch { toast('Não foi possível restaurar.', { tone: 'error' }) }
  }

  const purge = async (n: TrashedNote) => {
    const ok = await confirm({ title: 'Excluir de vez?', body: `“${n.title}” e as versões dela serão apagadas. Não dá para desfazer.`, confirmLabel: 'Excluir de vez', danger: true })
    if (!ok) return
    try { await kurisuApi.purge(n.id); k.reload(); toast('Nota excluída', { tone: 'info' }) }
    catch { toast('Não foi possível excluir.', { tone: 'error' }) }
  }

  if (state.status === 'loading') return <Page><LoadingState variant="row" count={4} /></Page>
  if (state.status === 'error') return <Page><ErrorState onRetry={retry} /></Page>
  const items = state.data
  if (items.length === 0) return <Page><EmptyState icon="archive" title="A lixeira está vazia" hint="Notas que você apagar aparecem aqui e dá para restaurar." /></Page>

  return (
    <Page>
      <SectionHeader title="Na lixeira" mono={`${items.length}`} />
      <ul className="kr-trash" aria-label="Notas na lixeira">
        {items.map((n) => (
          <li key={n.id} className="kr-trash-row">
            <div className="kr-trash-main">
              <b>{n.title}</b>
              <span className="ds-mono kr-note-meta">{n.folder || 'Raiz'} · apagada {fmtRelative(localDay(n.deleted_at), k.today)}</span>
            </div>
            <Button size="sm" icon="restore" onClick={() => void restore(n)}>Restaurar</Button>
            <Button size="sm" variant="ghost" icon="delete" onClick={() => void purge(n)}>Excluir de vez</Button>
          </li>
        ))}
      </ul>
    </Page>
  )
}
