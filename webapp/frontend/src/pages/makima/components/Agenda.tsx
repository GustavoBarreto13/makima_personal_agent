// Linha da agenda do Hoje (spec 087, história 1): retrato do agente, título, quando, e ações rápidas.
// As ações seguem as regras da Kaguya: concluir pede confirmação se houver subtarefas, "Amanhã" reagenda
// a ocorrência certa da recorrente e hábito quantitativo pede o valor. Pagamentos não têm botão aqui:
// abrem a Nami (a navegação sozinha nunca lança despesa).

import { useState } from 'react'
import { Button, Modal, confirm, toast } from '../../../design'
import { AgentPortrait } from '../../../design/ui/AgentPortrait'
import { kaguyaApi } from '../../kaguya/api'
import type { HubEvent } from '../types'

/**
 * Uma linha da agenda. `controlsOnly` mostra só os botões (usado abaixo do destaque "Agora");
 * `dismiss` aparece no "Continue de onde parou" e esconde a sugestão até o dia seguinte.
 */
export function AgendaRow({ item, go, refresh, talk, dismiss, date, controlsOnly }: {
  item: HubEvent; go: (url: string) => void; refresh: () => void; talk?: (context: string) => void
  controlsOnly?: boolean; dismiss?: () => void; date: string
}) {
  const [pending, setPending] = useState(false)  // pedido em andamento (desabilita os botões)
  const [quantity, setQuantity] = useState<string>()  // valor do hábito quantitativo; undefined = modal fechado
  const [queued, setQueued] = useState(false)  // sem rede: a ação ficou na fila offline, aguardando sincronizar
  // Texto do "quando": Vencida · dd/mm (se não for hoje) · hh:mm.
  const when = [item.overdue && 'Vencida', item.day && item.day !== date && item.day.slice(5).split('-').reverse().join('/'), item.time].filter(Boolean).join(' · ')
  // Executa a ação na Kaguya e distingue sucesso, fila offline (sincronização pendente) e falha (FR-005).
  async function mutate(action: 'check' | 'done' | 'later') {
    if (pending || queued) return
    setPending(true)
    try {
      let result = action === 'check'
        ? await kaguyaApi.checkin(item.habit!, { date, value: quantity === undefined ? undefined : Number(quantity) })
        : action === 'later' ? await kaguyaApi.reschedule(item.task!, 'tomorrow') : await kaguyaApi.complete(item.task!)
      if (result.needs_cascade || result.status === 'needs_cascade') {
        if (!await confirm({ title: 'Concluir também as subtarefas?', body: item.title, confirmLabel: 'Concluir todas' })) return
        result = await kaguyaApi.complete(item.task!, true)
      }
      if (result.status === 'queued') {
        setQueued(true)
        toast('Aguardando sincronização')
      } else if (result.status === 'ok') {
        toast('Atualizado', { tone: 'success' })
        refresh()
      } else throw new Error(result.message || 'Confira o registro na Kaguya.')
      setQuantity(undefined)
    } catch (error) {
      toast(error instanceof Error ? error.message : 'Não foi possível salvar.', { tone: 'error' })
    } finally {
      setPending(false)
    }
  }
  return <article className="mk-entry" data-agent={item.agent}>
    {!controlsOnly && <button className="mk-row" onClick={() => go(item.href)}>
      <AgentPortrait agent={item.agent} className="mk-avatar" />
      <span className="mk-row-t"><strong>{item.title}</strong><span>{queued ? 'Aguardando sincronização' : when}</span></span>
    </button>}
    <div className="mk-tools">
      {item.task && <>
        <Button size="sm" disabled={pending || queued} onClick={() => void mutate('done')}>Concluir</Button>
        {item.day <= date && <Button size="sm" disabled={pending || queued} onClick={() => void mutate('later')}>Amanhã</Button>}
      </>}
      {item.habit && <Button size="sm" disabled={pending || queued} onClick={() => item.target != null ? setQuantity('') : void mutate('check')}>Registrar</Button>}
      {dismiss && <Button size="sm" onClick={dismiss}>Dispensar hoje</Button>}
      {queued && controlsOnly && <small role="status">Aguardando sincronização</small>}
      {talk && <Button size="sm" variant="ghost" onClick={() => talk([when, item.title].filter(Boolean).join(' · '))}>Chat</Button>}
    </div>
    {quantity !== undefined && <Modal size="sm" title={item.title} onClose={() => setQuantity(undefined)}>
      <label>Meta de {item.target} {item.unit}
        <input className="mk-search" type="number" inputMode="decimal" value={quantity} onChange={e => setQuantity(e.target.value)} />
      </label>
      <Button disabled={pending || !quantity || Number(quantity) <= 0} onClick={() => void mutate('check')}>Salvar</Button>
    </Modal>}
  </article>
}
