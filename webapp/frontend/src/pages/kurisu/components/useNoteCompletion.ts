// Autocomplete (`@` pessoas da Komi, `/` itens de outros agentes) e ações do live preview para os campos compactos do
// NoteEditor fora do Caderno: o campo de seção da página do item (SectionEditor) e o texto dos formulários de sessão
// (SessionTextEditor). `[[links]]` e #tags ficam para o Caderno.

import { useMemo, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from '../../../design/headless/toast'
import type { CompletionData, LivePreviewOptions } from '../../../design/ui/note-editor'
import { refDeepLink } from '../../violet/lib/refs'
import { kurisuApi } from '../kurisuApi'
import { openAttachment } from '../lib/attachments'
import type { RefProvider } from '../types'

export function useNoteCompletion(): { data: CompletionData; preview: LivePreviewOptions } {
  const navigate = useNavigate()
  const providers = useRef<Promise<RefProvider[]> | null>(null)

  const data = useMemo<CompletionData>(() => ({
    notes: () => [],
    tags: () => [],
    people: async (q) => (await kurisuApi.people(q)).people.map((p) => ({ id: p.id, name: p.name, hint: p.relationship ?? undefined })),
    agents: () => {
      if (!providers.current) providers.current = kurisuApi.refProviders().catch((e: unknown) => { providers.current = null; throw e })
      return providers.current
    },
    refs: async (a, q) => (await kurisuApi.refSearch(a, q)).results.map((r) => ({
      agent: r.agent, type: r.entity_type, id: r.entity_id, label: r.label, hint: r.sublabel ?? undefined,
    })),
  }), [])

  const preview = useMemo<LivePreviewOptions>(() => ({
    resolveNote: () => false,
    onOpenNote: () => toast('Abra a nota no Caderno para seguir esse link.', { tone: 'info' }),
    onTag: () => undefined,
    onOpenLink: (href) => { if (/^https?:\/\//i.test(href)) window.open(href, '_blank', 'noopener,noreferrer') },
    onOpenPerson: (pid) => navigate(`/people#pessoa/${encodeURIComponent(pid)}`),
    onOpenRef: (a, t, rid) => navigate(refDeepLink(a, t, rid)),
    attachment: openAttachment,
  }), [navigate])

  return { data, preview }
}
