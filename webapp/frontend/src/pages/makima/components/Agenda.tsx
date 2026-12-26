// Linha de um compromisso, hábito ou tarefa de outro dia na linha do dia (specs 087 e 097).
// Tarefa e hábito têm a bolinha de concluir, com Desfazer; hábito com meta pede o valor. Pagamento não tem bolinha aqui:
// abre a Nami (a navegação sozinha nunca lança despesa).

import { useState, type CSSProperties, type ReactNode } from 'react'
import { Button, Field, Modal, NumberInput, toast } from '../../../design'
import type { AgentId } from '../../../design/core/agents'
import { AgentPortrait } from '../../../design/ui/AgentPortrait'
import { cancelOfflineWrite } from '../../../lib/offlineWrites'
import { newId } from '../../../quick/actions'
import { kaguyaApi } from '../../kaguya/api'
import type { HubEvent } from '../types'
import { failed, saved } from '../undo'
import { CheckDot, completeTask } from './Tasks'

export function AgendaRow({ item, title, date, go, refresh, showTime = true, meta, color }: {
  item: HubEvent
  /** Título já com o modo discreto aplicado. */
  title: string
  date: string; go: (href: string) => void; refresh: () => void
  /** O horário já está no nome do ponto da linha? Então não se repete aqui. */
  showTime?: boolean
  /** Segunda linha com detalhes (lista, prioridade, etiquetas). Só os widgets usam. */
  meta?: ReactNode
  /** Cor própria do item, como a do hábito. */
  color?: string | null
}) {
  const [asking, setAsking] = useState(false)
  const [value, setValue] = useState('')
  const [queued, setQueued] = useState(false)  // sem internet: o registro espera no aparelho

  // Marca o hábito de hoje. O Desfazer devolve o que havia antes: nada, ou o valor parcial já registrado.
  const checkHabit = async (amount?: number) => {
    const key = newId()
    const before = item.value ?? null
    try {
      const r = await kaguyaApi.checkin(item.habit!, { date, value: amount }, key)
      const undo = () => before === null ? kaguyaApi.removeCheckin(item.habit!, date) : kaguyaApi.checkin(item.habit!, { date, value: before })
      if (r.status === 'queued') {
        setQueued(true)
        // Ainda no aparelho: cancelar basta. Se já tiver sido enviado, desfaz no servidor.
        toast('Sem internet. Salvo no aparelho, envio quando voltar.', {
          undo: () => void cancelOfflineWrite(key).then((held) => held ? undefined : undo()).then(() => { setQueued(false); refresh() }, (e) => failed(e, 'Não deu para desfazer agora.')),
        })
      } else saved('Hábito marcado', undo, refresh)
      setAsking(false)
      setValue('')
    } catch (e) {
      failed(e)
    }
  }

  const detail = queued ? 'Esperando internet' : [showTime && item.time, item.payment && 'Conta', item.target != null && `Meta: ${item.target} ${item.unit ?? ''}`.trim()].filter(Boolean).join(' · ')
  return (
    <li data-priority={item.priority || undefined} style={color ? { '--mk-own': color } as CSSProperties : undefined}>
      {item.task && !queued ? <CheckDot label={`Concluir ${title}`} onCheck={() => completeTask(item.task!, refresh)} />
        : item.habit && !queued ? <CheckDot label={`Marcar ${title}`} onCheck={async () => { if (item.target != null) setAsking(true); else await checkHabit() }} />
          : <AgentPortrait agent={item.agent as AgentId} className="mk-avatar" />}
      <button type="button" className="mk-t" onClick={() => go(item.href)}><b>{title}</b>{detail && <span>{detail}</span>}{meta}</button>
      {asking && (
        <Modal size="sm" title={title} onClose={() => setAsking(false)}
          footer={<Button variant="primary" disabled={!(Number(value) > 0)} onClick={() => void checkHabit(Number(value))}>Salvar</Button>}>
          <form className="mk-sheet" onSubmit={(e) => { e.preventDefault(); if (Number(value) > 0) void checkHabit(Number(value)) }}>
            <Field label="Quanto foi hoje?" hint={`Meta: ${item.target} ${item.unit ?? ''}`.trim()}>
              {(c) => <NumberInput {...c} autoFocus min={0} step="any" value={value} onChange={(e) => setValue(e.target.value)} />}
            </Field>
          </form>
        </Modal>
      )}
    </li>
  )
}
