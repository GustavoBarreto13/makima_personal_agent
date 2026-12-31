// Tarefas do Hoje: o destaque do "Agora" (começar, dividir, trocar, adiar) e as linhas com a bolinha de concluir.
// Nada aqui conta atraso nem adiamento: a tela só oferece o próximo passo (spec 097, FR-032 e FR-038).

import { useRef, useState } from 'react'
import { Button, DatePicker, Field, Icon, IconButton, Input, Modal, confirm } from '../../../design'
import { addDaysISO, fmtDate, parseISODate } from '../../../design/core/format'
import { ApiError } from '../../../lib/api'
import { kaguyaApi } from '../../kaguya/api'
import type { Step } from '../types'
import { failed, saved } from '../undo'

/** O que as linhas e o destaque precisam da tela. `hide` = modo discreto: nenhum título aparece. */
export interface TaskProps { go: (href: string) => void; refresh: () => void; hide?: boolean }

/** Conclui uma tarefa. Com subtarefas abertas, pergunta antes; o Desfazer reabre exatamente as que foram junto. */
export async function completeTask(id: number, refresh: () => void): Promise<void> {
  try {
    // "ask" não grava nada quando há subtarefas abertas: só avisa quantas são.
    let done = await kaguyaApi.bulk([id], 'complete', 'ask')
    if (done.needs_cascade) {
      if (!await confirm({ title: 'Concluir as subtarefas também?', body: 'Esta tarefa ainda tem partes abertas.', confirmLabel: 'Concluir todas' })) return
      done = await kaguyaApi.bulk([id], 'complete')
    }
    saved('Concluída', () => kaguyaApi.bulkUndo(done.undo), refresh)
  } catch (e) {
    failed(e)
  }
}

/** Começa um foco de 15 min, numa tarefa ou livre, e abre o relógio em tela inteira. `remember: false` deixa a duração de costume como está. */
export async function startFocus(taskId: number | null, refresh: () => void, go: (href: string) => void): Promise<void> {
  try {
    const session = await kaguyaApi.focus.start({ task_id: taskId, focus_min: 15, break_min: 5, remember: false })
    saved('Foco de 15 min começou', () => kaguyaApi.focus.discard(session.id), refresh)
    go('/foco')
  } catch (e) {
    failed(e, 'Não deu para começar agora.')
    // Já havia um foco aberto em outro lugar: recarrega para mostrá-lo aqui.
    if (e instanceof ApiError) refresh()
  }
}

/** Bolinha de concluir: 22 px à vista, 44 px de área de toque. */
export function CheckDot({ label, onCheck }: { label: string; onCheck: () => Promise<void> }) {
  // Enquanto grava, a bolinha fica marcada e não aceita outro toque.
  const [busy, setBusy] = useState(false)
  return (
    <button type="button" className="mk-check" aria-label={label} disabled={busy} data-on={busy || undefined}
      onClick={() => { setBusy(true); void onCheck().finally(() => setBusy(false)) }}>
      <i>{busy && <Icon name="check" size={14} />}</i>
    </button>
  )
}

/** Uma tarefa em uma linha: bolinha, título e quanto tempo leva. */
export function TaskRow({ step, go, refresh, hide }: TaskProps & { step: Step }) {
  const title = hide ? 'Detalhes ocultos' : step.title
  return (
    <li>
      <CheckDot label={`Concluir ${title}`} onCheck={() => completeTask(step.task_id, refresh)} />
      <button type="button" className="mk-t" onClick={() => go(step.href)}><b>{title}</b><span>{step.minutes} min</span></button>
    </li>
  )
}

/** Destaque do "Agora": uma tarefa só, com um botão principal e três discretos. */
export function Lead({ step, date, go, refresh, hide, compact, onSwap, onTalk }: TaskProps & {
  /** Só o nome e o botão principal. */
  compact?: boolean
  step: Step
  /** Hoje no servidor (AAAA-MM-DD); as opções de adiar partem daqui. */
  date: string
  /** Mostra outra sugestão. Ausente quando não há outra. */
  onSwap?: () => void
  onTalk?: () => void
}) {
  const [sheet, setSheet] = useState<'split' | 'later'>()
  const [busy, setBusy] = useState(false)
  const title = hide ? 'Detalhes ocultos' : step.title

  const start = () => { setBusy(true); void startFocus(step.task_id, refresh, go).finally(() => setBusy(false)) }

  return (
    <div className="mk-now" key={step.task_id}>
      <div className="mk-now-head">
        <CheckDot label={`Concluir ${title}`} onCheck={() => completeTask(step.task_id, refresh)} />
        <div>
          <h3><button type="button" onClick={() => go(step.href)}>{title}</button></h3>
          <p>{step.minutes} min · {step.reason}</p>
          {step.first_step && !hide && <p>Comece por: {step.first_step}</p>}
        </div>
        {onTalk && <IconButton icon="journal" label="Conversar sobre isto" onClick={onTalk} />}
      </div>
      <Button variant="primary" block icon="play" disabled={busy} onClick={start}>Começar 15 min</Button>
      {!compact && <div className="mk-quiet">
        <button type="button" onClick={() => setSheet('split')}>Dividir</button>
        {onSwap && <button type="button" onClick={onSwap}>Trocar</button>}
        <button type="button" onClick={() => setSheet('later')}>Adiar</button>
      </div>}
      {sheet === 'split' && <SplitSheet step={step} title={title} refresh={refresh} onClose={() => setSheet(undefined)} />}
      {sheet === 'later' && <LaterSheet step={step} date={date} refresh={refresh} onClose={() => setSheet(undefined)} />}
    </div>
  )
}

/** Divide a tarefa em até três partes pequenas, que viram subtarefas. */
function SplitSheet({ step, title, refresh, onClose }: { step: Step; title: string; refresh: () => void; onClose: () => void }) {
  const [parts, setParts] = useState(['', '', ''])
  const [busy, setBusy] = useState(false)
  const close = useRef<(() => void) | null>(null)
  const filled = parts.map((p) => p.trim()).filter(Boolean)

  const save = async () => {
    if (!filled.length || busy) return
    setBusy(true)
    const made: number[] = []
    const removeAll = () => Promise.all(made.map((id) => kaguyaApi.remove(id)))
    try {
      // Uma por vez, para ficarem na ordem em que foram escritas.
      for (const part of filled) made.push((await kaguyaApi.createTask({ title: part, parent_id: step.task_id })).id!)
      saved(made.length === 1 ? 'Primeira parte criada' : 'Tarefa dividida', removeAll, refresh)
      onClose()
    } catch (e) {
      // Falhou no meio: tira as que entraram, para tentar de novo não criar repetidas. O texto continua na folha.
      await removeAll().catch(() => {})
      failed(e)
      setBusy(false)
    }
  }

  return (
    <Modal title="Dividir em partes" size="sm" closer={close} dirty={filled.length > 0 && !busy} onClose={onClose}
      footer={<Button variant="primary" disabled={!filled.length || busy} onClick={() => void save()}>Dividir</Button>}>
      <form className="mk-sheet" onSubmit={(e) => { e.preventDefault(); void save() }}>
        <p>{title}</p>
        {parts.map((part, i) => (
          <Field key={i} label={['Qual é a primeira coisinha a fazer?', 'E depois? (se quiser)', 'Mais uma? (se quiser)'][i]}>
            {(c) => <Input {...c} autoFocus={i === 0} maxLength={200} value={part} onChange={(e) => setParts(parts.map((p, j) => (j === i ? e.target.value : p)))} />}
          </Field>
        ))}
        {/* Botão invisível: com ele, Enter no teclado do celular envia o formulário. */}
        <button type="submit" hidden />
      </form>
    </Modal>
  )
}

/** Escolhe para quando a tarefa vai. Ela sai do Hoje até lá; o prazo final, se houver, não muda. */
function LaterSheet({ step, date, refresh, onClose }: { step: Step; date: string; refresh: () => void; onClose: () => void }) {
  const [busy, setBusy] = useState(false)
  const [other, setOther] = useState(false)
  const tomorrow = addDaysISO(date, 1)
  const [day, setDay] = useState(tomorrow)
  // Próxima segunda-feira: getDay() dá 0 no domingo e 1 na segunda.
  const monday = addDaysISO(date, ((8 - parseISODate(date).getDay()) % 7) || 7)

  const send = async (day: string, label: string) => {
    setBusy(true)
    try {
      const done = await kaguyaApi.bulk([step.task_id], 'postpone', day)
      saved(`Fica para ${label}`, () => kaguyaApi.bulkUndo(done.undo), refresh)
      onClose()
    } catch (e) {
      failed(e)
      setBusy(false)
    }
  }

  return (
    <Modal title="Adiar para quando?" size="sm" onClose={onClose}>
      {other
        // A folha cresce para o calendário abrir inteiro embaixo do campo.
        ? <div className="mk-sheet mk-sheet-day">
          <Field label="Escolha o dia" hint="Ela volta a aparecer nesse dia.">
            {(c) => <DatePicker {...c} value={day} onChange={(d) => setDay(d > date ? d : tomorrow)} />}
          </Field>
          <Button block variant="primary" disabled={busy} onClick={() => void send(day, fmtDate(day))}>Adiar para {fmtDate(day)}</Button>
        </div>
        : <div className="mk-sheet">
          <Button block disabled={busy} onClick={() => void send(tomorrow, 'amanhã')}>Amanhã</Button>
          {monday !== tomorrow && <Button block disabled={busy} onClick={() => void send(monday, 'segunda')}>Segunda, {fmtDate(monday)}</Button>}
          <Button block variant="ghost" disabled={busy} onClick={() => setOther(true)}>Outro dia</Button>
        </div>}
    </Modal>
  )
}
