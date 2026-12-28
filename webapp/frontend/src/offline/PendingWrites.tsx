// "Envios guardados" (spec 093, história 14): o que espera internet, o que o servidor recusou e as notas com duas versões.
// Montado em todo AppShell (MobileBar.tsx). O aviso da PwaPrompt e a paleta (Ctrl+K) abrem esta janela.

import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { Button, EmptyState, LoadingState, Modal, SettingRow, toast, useCommandProvider } from '../design'
import { cancelOfflineWrite, discardFailedWrite, flushOfflineWrites, requeueWrite, retryFailedWrite, usePendingWrites, useSending, type NoteConflict } from '../lib/offlineWrites'
import { api } from '../lib/api'
import { agentOf, ruleFor } from './rules'
import type { QueuedRequest } from '../design/core/offlineQueue'

const SHOW = 'makima:pending-writes'
/** Abre a janela, de qualquer tela. */
export const showPending = () => window.dispatchEvent(new Event(SHOW))

const Compare = lazy(() => import('./CompareNotes'))
const Fields = lazy(() => import('./CompareFields'))

/** Item apagado em outro lugar e mudado aqui: de onde ele volta. */
const BACK = /^\/api\/(tasks|kurisu\/notes|journal\/letters|people\/interactions|travel\/itinerary|travel\/checklist)\/([\w-]+)$/

/** Nome curto do item. O texto do diário e das notas não aparece: a lista pode ser vista por quem está perto. */
export function describeWrite({ method, path, body }: Pick<QueuedRequest, 'path' | 'body'> & { method?: QueuedRequest['method'] }): string {
  const agent = agentOf(path)
  const kind = ruleFor(method ?? 'POST', path)?.label ?? (/^\/api\/hub\/capture\/.+\/undo$/.test(path) ? 'Desfazer um registro' : /^\/api\/hub\/capture\//.test(path) ? 'Registro' : 'Alteração')
  const b = (body ?? {}) as Record<string, unknown>
  // Diário, saúde e notas: só o tipo.
  if (agent === 'violet' || agent === 'maomao' || agent === 'kurisu' || b.private === true) return kind
  const inner = (b.fields ?? {}) as Record<string, unknown>
  const name = b.title ?? b.description ?? inner.title ?? inner.description
  return typeof name === 'string' && name.trim() ? `${kind}: ${name.trim().slice(0, 80)}` : kind
}

const when = new Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Sao_Paulo', dateStyle: 'short', timeStyle: 'short' })

export function PendingWrites() {
  const [open, setOpen] = useState(false)
  const [compare, setCompare] = useState<NoteConflict | null>(null)
  const [choose, setChoose] = useState<QueuedRequest | null>(null)
  const { items, failed, conflicts } = usePendingWrites()
  const total = items.length + failed.length + conflicts.length
  useEffect(() => {
    const show = () => setOpen(true)
    window.addEventListener(SHOW, show)
    return () => window.removeEventListener(SHOW, show)
  }, [])
  useCommandProvider(useMemo(() => ({ id: 'pending-writes', commands: total ? [{
    id: 'pending.show', label: 'Envios guardados', icon: 'clock', keywords: 'sem internet offline fila pendente conflito', run: () => setOpen(true),
  }] : [] }), [total]))

  const busy = useSending()

  const cancel = async (item: QueuedRequest) => {
    if (await cancelOfflineWrite(item.id)) toast('Cancelado. Não será enviado.', { undo: () => void requeueWrite(item) })
    else toast('Já tinha sido enviado. Para tirar, abra o agente.')
  }
  const discard = (item: QueuedRequest) => {
    const undo = discardFailedWrite(item.id)
    if (undo) toast('Descartado.', { undo })
  }

  /** Traz o item de volta e manda a mudança de novo. */
  const recreate = async (item: QueuedRequest) => {
    try {
      await api.post(`${item.path}/restore`, {})
      await retryFailedWrite(item.id)
      // Desfazer: o item volta para onde estava, apagado.
      toast('Voltou, com a sua mudança.', { tone: 'success', undo: () => void api.del(item.path).catch(() => toast('Não deu para desfazer agora.', { tone: 'error' })) })
    } catch { toast('Não deu para trazer de volta agora. A sua mudança continua guardada.', { tone: 'error' }) }
  }

  if (choose) return <Suspense fallback={null}><Fields item={choose} onClose={() => setChoose(null)} /></Suspense>
  if (compare) return <Suspense fallback={null}><Compare conflict={compare} onClose={() => setCompare(null)} /></Suspense>
  if (!open) return null
  return (
    <Modal title="Envios guardados" size="sm" onClose={() => setOpen(false)}
      footer={items.length > 0 ? <Button variant="primary" onClick={() => void flushOfflineWrites()}>Enviar agora</Button> : undefined}>
      {total === 0 && <EmptyState title="Tudo foi enviado" />}
      {conflicts.map((c) => (
        <SettingRow key={c.copy} title={c.title} help="Mudou também em outro aparelho. As duas versões estão guardadas.">
          <Button size="sm" onClick={() => { setOpen(false); setCompare(c) }}>Comparar</Button>
        </SettingRow>
      ))}
      {failed.filter((i) => i.conflict).map((i) => (
        <SettingRow key={i.id} title={describeWrite(i)} help="Mudou também em outro aparelho. Falta escolher o que fica.">
          <Button size="sm" onClick={() => { setOpen(false); setChoose(i) }}>Escolher</Button>
        </SettingRow>
      ))}
      {failed.filter((i) => !i.conflict && i.status === 404 && i.method !== 'DELETE').map((i) => (
        <SettingRow key={i.id} title={describeWrite(i)} help="Este item foi apagado em outro aparelho.">
          {i.method === 'PATCH' && BACK.test(i.path) && <Button size="sm" onClick={() => void recreate(i)}>Trazer de volta</Button>}
          <Button size="sm" variant="ghost" onClick={() => discard(i)}>Descartar</Button>
        </SettingRow>
      ))}
      {failed.filter((i) => !i.conflict && (i.status !== 404 || i.method === 'DELETE')).map((i) => (
        <SettingRow key={i.id} title={describeWrite(i)} help={i.reason && !/^HTTP/.test(i.reason) ? `Não foi aceito: ${i.reason}` : 'A Makima não aceitou este registro.'}>
          <Button size="sm" onClick={() => void retryFailedWrite(i.id)}>Tentar de novo</Button>
          <Button size="sm" variant="ghost" onClick={() => discard(i)}>Descartar</Button>
        </SettingRow>
      ))}
      {items.map((i) => (
        <SettingRow key={i.id} title={describeWrite(i)} help={`${i.uncertain ? 'Conferindo se foi salvo' : busy ? 'Enviando' : 'Salvo neste aparelho; espera a internet'}. Feito em ${when.format(new Date(i.createdAt))}.`}>
          {/* Um envio incerto pode já estar gravado: cancelar aqui não o tiraria do servidor */}
          {i.uncertain ? <LoadingState variant="stat" count={1} /> : <Button size="sm" variant="ghost" aria-label={`Cancelar ${describeWrite(i)}`} onClick={() => void cancel(i)}>Cancelar</Button>}
        </SettingRow>
      ))}
    </Modal>
  )
}
