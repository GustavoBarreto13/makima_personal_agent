// "Quando quiser": o que está em andamento, com o próximo passo em um toque e Desfazer (spec 097, FR-033).
// O servidor só manda a ação direta quando dá para voltar exatamente ao que era; sem ela, o item apenas abre.

import { useState } from 'react'
import { Button, Field, IconButton, Modal, NumberInput } from '../../../design'
import type { AgentId } from '../../../design/core/agents'
import { todayISO } from '../../../design/core/format'
import { AgentPortrait } from '../../../design/ui/AgentPortrait'
import { frierenApi } from '../../frieren/frierenApi'
import { maiApi } from '../../mai/maiApi'
import { marinApi } from '../../marin/marinApi'
import type { ResumeAction, ResumeItem } from '../types'
import { failed, saved } from '../undo'

type Pages = Extract<ResumeAction, { type: 'pages' }>['payload']
// Pergunta certa para cada unidade de leitura.
const ASK: Record<string, string> = { pages: 'Em que página você está?', chapters: 'Em que capítulo você está?', volumes: 'Em que volume você está?' }

/** Um item em andamento. `onDismiss` o esconde até amanhã. */
export function ResumeRow({ item, go, refresh, hide, onDismiss }: {
  item: ResumeItem; go: (href: string) => void; refresh: () => void; hide?: boolean; onDismiss: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [asking, setAsking] = useState(false)
  const title = hide ? 'Detalhes ocultos' : item.title
  const action = item.action

  const run = async () => {
    if (!action) return go(item.href)
    if (action.type === 'focus') return go('/foco')
    if (action.type === 'pages') return setAsking(true)
    const p = action.payload
    setBusy(true)
    try {
      if (p.agent === 'mai') {
        // Desfazer devolve a série ao que era: desmarcar o episódio não bastaria, porque marcar vale para os anteriores.
        const change = await maiApi.setEpisode(p.id, p.season!, p.episode, true)
        saved('Episódio marcado', () => maiApi.undo(p.id, change), refresh)
      } else {
        const { log_id, previous } = await marinApi.logWatch(p.id, { ep_start: p.episode, ep_end: p.episode, watched_date: todayISO() })
        // Marcar também muda situação e datas do anime, e o servidor devolve tudo com `previous`. Sem ele (ficou na fila,
        // sem internet), basta tirar a sessão.
        saved('Episódio marcado', () => (previous ? marinApi.undoLog(p.id, log_id!, previous) : marinApi.deleteLog(log_id!)), refresh)
      }
    } catch (e) {
      failed(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <li>
      <AgentPortrait agent={item.agent as AgentId} className="mk-avatar" />
      <button type="button" className="mk-t" onClick={() => go(item.href)}><b>{title}</b></button>
      {/* Juntos: com letra grande, os dois descem para a linha de baixo e o título fica inteiro. */}
      <span className="mk-acts">
        <Button size="sm" disabled={busy} aria-label={`${action?.label ?? 'Abrir'}: ${title}`} onClick={() => void run()}>{action?.label ?? 'Abrir'}</Button>
        <IconButton icon="close" size={14} label={`Esconder ${title} por hoje`} onClick={onDismiss} />
      </span>
      {asking && action?.type === 'pages' && <PagesSheet title={title} href={item.href} pages={action.payload} go={go} refresh={refresh} onClose={() => setAsking(false)} />}
    </li>
  )
}

/** Pergunta até onde a leitura foi. */
function PagesSheet({ title, href, pages, go, refresh, onClose }: {
  title: string; href: string; pages: Pages; go: (href: string) => void; refresh: () => void; onClose: () => void
}) {
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const n = Number(value)
  // Chegar ao fim muda também a situação do livro: isso se faz na página dele, que cuida de nota e resenha.
  const finished = pages.total != null && n >= pages.total
  const error = !value ? undefined : !Number.isInteger(n) || n <= pages.at ? `Precisa ser depois de ${pages.at}.`
    : finished ? 'Terminou? Marque como lido na página do livro.' : undefined

  const save = async () => {
    if (!value || error || busy) return
    setBusy(true)
    try {
      const { log_id, undo } = await frierenApi.log(pages.id, { current_page: n, log_date: todayISO() })
      // Igual ao episódio: `undo` devolve também a situação e as datas do livro.
      saved('Leitura registrada', () => (undo ? frierenApi.undo(pages.id, [undo]) : frierenApi.deleteSession(pages.id, log_id!)), refresh)
      onClose()
    } catch (e) {
      failed(e)
      setBusy(false)
    }
  }

  return (
    <Modal title={title} size="sm" onClose={onClose}
      footer={finished ? <Button variant="primary" onClick={() => go(href)}>Abrir o livro</Button>
        : <Button variant="primary" disabled={!value || !!error || busy} onClick={() => void save()}>Salvar</Button>}>
      <form className="mk-sheet" onSubmit={(e) => { e.preventDefault(); void save() }}>
        <Field label={ASK[pages.unit] ?? 'Até onde você leu?'} hint={`Você parou em ${pages.at}${pages.total ? ` de ${pages.total}` : ''}.`} error={error}>
          {(c) => <NumberInput {...c} autoFocus min={pages.at + 1} value={value} onChange={(e) => setValue(e.target.value)} />}
        </Field>
      </form>
    </Modal>
  )
}
