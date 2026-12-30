// Tudo que a visão Cartões GRAVA: mudar de dia, concluir/reabrir e criar. Cada ação oferece Desfazer.
// O cartão muda de dia na hora, antes de o servidor responder, e volta sozinho se a gravação falhar.

import { useEffect, useMemo, useRef, useState } from 'react'
import { toast } from '../../../../design'
import { fmtDate } from '../../../../design/core/format'
import { kaguyaApi } from '../../api'
import { useKaguya } from '../../context'
import * as act from '../../lib/actions'
import { taskToEvent } from '../../lib/calendar'
import { taskParser } from '../../lib/quickAdd'
import type { CalEvent, Task } from '../../types'
import { createFromCapture } from '../QuickAddBar'

/** Dá para concluir e mover? Só tarefa da Kaguya que existe de verdade: prevista, Google e outros agentes ficam de fora. */
export const isOwnTask = (ev: CalEvent): boolean => ev.cal === 'kaguya' && !!ev.taskId

// Uma mudança de dia em andamento: para onde o cartão foi e se o servidor já confirmou.
interface Move { day: string; saved: boolean }

interface Args {
  events: CalEvent[]
  /** Muda quando os dados novos chegam do servidor. */
  tasks: Task[]
  /** Tarefas sem data (aba "Sem data"). */
  undated: Task[]
  onRefresh: () => void
  /** Os Filtros ligados esconderiam esta tarefa? */
  hidesTask: (t: Task) => boolean
}

export function useCardActions({ events, tasks, undated, onRefresh, hidesTask }: Args) {
  const k = useKaguya()
  const deps = { reload: onRefresh }
  // Mudanças de dia por tarefa, enquanto o dado novo não chega.
  const [moves, setMoves] = useState<Record<number, Move>>({})
  // Tarefas sendo concluídas agora: a bolinha não aceita um segundo clique.
  const [busy, setBusy] = useState<number[]>([])

  // Chegou dado novo: o que o servidor já confirmou não precisa mais do "faz de conta".
  useEffect(() => { setMoves((cur) => Object.fromEntries(Object.entries(cur).filter(([, m]) => !m.saved))) }, [tasks])

  // Tarefas sem data que acabaram de ganhar um dia: saem da lista na hora, antes de a lista nova chegar.
  const [placed, setPlaced] = useState<number[]>([])
  // Cópia sempre atual das mudanças: o efeito abaixo consulta, mas só deve rodar quando a lista nova chega.
  const latest = useRef(moves)
  useEffect(() => { latest.current = moves }, [moves])
  // Lista nova: só continua escondida aqui a tarefa cuja mudança o servidor ainda não confirmou.
  useEffect(() => { setPlaced((cur) => (cur.length ? cur.filter((id) => latest.current[id] && !latest.current[id].saved) : cur)) }, [undated])
  const loose = useMemo(() => undated.filter((t) => !placed.includes(t.id!)), [undated, placed])

  // Os eventos como a pessoa deve ver: o cartão movido já aparece no dia novo.
  const shown = useMemo(
    () => events.map((ev) => { const m = ev.taskId ? moves[ev.taskId] : undefined; return m ? { ...ev, day: m.day } : ev }),
    [events, moves],
  )

  /** Muda a tarefa de dia. Soltar no mesmo dia, ou de novo enquanto a mudança anterior grava, não faz nada. */
  const move = async (taskId: number, day: string): Promise<void> => {
    if (moves[taskId]) return
    // Ou ela está num dia do calendário, ou está solta, sem data. Se não estiver em nenhum, segue sem conferir a origem.
    const ev = shown.find((e) => e.taskId === taskId)
    const free = ev ? undefined : undated.find((t) => t.id === taskId)
    if (ev?.day === day) return
    if (free) setPlaced((cur) => [...cur, taskId])
    setMoves((cur) => ({ ...cur, [taskId]: { day, saved: false } }))
    const ok = await act.moveToDay(deps, { id: taskId, title: ev?.title ?? free?.title }, day, free ? null : ev?.day)
    // Deu certo: espera o dado novo chegar. Falhou: tira o "faz de conta", e o cartão volta ao lugar.
    if (!ok) setPlaced((cur) => cur.filter((x) => x !== taskId))
    setMoves(({ [taskId]: _, ...rest }) => (ok ? { ...rest, [taskId]: { day, saved: true } } : rest))
  }

  /** Conclui ou reabre. Busca a tarefa completa porque, com subtarefas abertas, a ação pede confirmação. */
  const toggle = async (ev: CalEvent): Promise<void> => {
    const id = ev.taskId
    if (!id || busy.includes(id)) return
    setBusy((cur) => [...cur, id])
    try { await act.toggleComplete(deps, await kaguyaApi.getTask(id)) }
    catch { toast('Não foi possível salvar. Tente de novo.', { tone: 'error' }) }
    finally { setBusy((cur) => cur.filter((x) => x !== id)) }
  }

  // Frase do aviso depois de criar. Se a tarefa não vai aparecer no dia clicado, diz onde ela ficou.
  const createdMessage = (t: Task, day: string): string => {
    const name = `“${t.title}” criada`
    // Uma data escrita no texto ("amanhã") vale mais que o dia clicado.
    const at = taskToEvent(t)?.day
    if (at && at !== day) return `${name} em ${fmtDate(at)}`
    // Trabalho/Pessoal vem da lista. Se for o outro espaço, a tarefa não aparece aqui.
    const list = k.projects.find((p) => p.id === t.project_id)
    if (k.space && list?.context && list.context !== k.space) return `${name} na lista ${list.name}, no espaço ${list.context === 'work' ? 'Trabalho' : 'Pessoal'}.`
    if (hidesTask(t)) return `${name}. Se ela não aparecer aqui, são os Filtros.`
    return `${name}.`
  }

  /** Cria a tarefa no dia. Devolve false se não criou, para o campo guardar o texto. */
  const create = async (day: string, text: string): Promise<boolean> => {
    const id = await createFromCapture(taskParser(text), { projects: k.projects, projectId: k.inboxId, due: day })
    if (id === false) return false
    if (id === 0) return true // sem internet: ficou guardada no aparelho, e o aviso disso já saiu
    onRefresh()
    // Se a busca falhar, a tarefa já existe: o aviso sai mais curto, mas o Desfazer continua.
    const t = await kaguyaApi.getTask(id).catch(() => null)
    toast(t ? createdMessage(t, day) : 'Tarefa criada.', {
      tone: 'success',
      // Desfazer uma criação = mandar para a lixeira, de onde ainda dá para restaurar.
      undo: () => { kaguyaApi.bulk([id], 'delete').then(onRefresh).catch(() => toast('Não foi possível desfazer. Confira a tarefa.', { tone: 'error' })) },
    })
    return true
  }

  return { shown, loose, move, toggle, create, isMoving: (id: number) => !!moves[id], isBusy: (id: number) => busy.includes(id) }
}
