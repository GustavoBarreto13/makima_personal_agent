// A sessão de foco ao vivo: o widget flutuante, o modal de iniciar (alvo + duração) e o de desistir (com motivo).
// O tempo restante NUNCA é contado do zero na tela: deriva sempre de `started_at` (o horário que o servidor guardou)
// a cada segundo — por isso sobrevive a recarregar a página sem perder precisão.

import { useEffect, useState } from 'react'
import { Button, Chip, Field, IconButton, Input, Modal, Select, Textarea, Toggle, confirm, toast } from '../../../design'
import { kaguyaApi } from '../api'
import type { CheckInBefore, FocusActivity, FocusSession, Habit, Task } from '../types'
import { lockFocus } from '../../../native/focusNotice'
import { isNativeApp } from '../../../native/nativeAuth'
import { setTimerPrefs, useTimerPrefs } from '../../../focusBell/prefs'
import { fmtMinutes } from '../lib/taskView'
import { FocusTree } from './FocusTree'
import { TimeDial } from './TimeDial'

// Mensagem de erro legível; o genérico "HTTP 500" cai no texto padrão.
const reason = (e: unknown, fallback: string) => (e instanceof Error && e.message && !/^HTTP \d+$/.test(e.message) ? e.message : fallback)
// Segundos → "MM:SS" (ex.: 90 → "01:30").
export const clock = (sec: number) => `${String(Math.floor(sec / 60)).padStart(2, '0')}:${String(Math.floor(sec % 60)).padStart(2, '0')}`

/** O tempo do cronômetro. Passou de uma hora, mostra as horas: "1:05:00" se lê melhor que "65:00". */
const upClock = (sec: number) => (sec < 3600 ? clock(sec) : `${Math.floor(sec / 3600)}:${clock(sec % 3600)}`)

/** Nome do foco na tela. */
export const focusName = (s: FocusSession) => s.task_title ?? s.habit_name ?? s.activity?.name ?? (s.count_up ? 'Cronômetro' : 'Foco avulso')

/** O que dizer quando a sessão termina. O cronômetro existe para responder isto: quanto levou. */
export const endedText = (s: FocusSession, min: number) => (!s.count_up ? 'Sessão concluída.' : min < 1 ? 'Levou menos de 1 minuto.' : `Levou ${fmtMinutes(min)}.`)

/**
 * Fase e tempo (escrito e em minutos, para o disco), andando a cada segundo. Pausada, o relógio fica parado na hora da pausa.
 * O foco mostra o que falta. O cronômetro mostra o que já passou, e o disco enche uma volta por hora.
 */
export function useFocusClock(session: FocusSession) {
  const [now, setNow] = useState(() => Date.now())
  // Atualiza "agora" a cada segundo; o tempo é recalculado a partir de `started_at`, nunca acumulado.
  useEffect(() => { const id = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(id) }, [])
  const at = session.paused_at ? new Date(session.paused_at).getTime() : now
  const elapsed = (at - new Date(session.started_at).getTime()) / 1000
  if (session.count_up) {
    // O relógio deste aparelho pode estar alguns segundos atrás do servidor: nunca mostra tempo negativo.
    const sec = Math.max(0, elapsed)
    const [label, time] = [session.paused_at ? 'Pausado' : 'Contando', upClock(sec)]
    return { up: true, over: false, phase: 'foco' as const, label, left: (sec / 60) % 60, time, said: `${label}: ${time}`, elapsedMin: Math.floor(sec / 60) }
  }
  const focusSec = session.duration_planned_min * 60
  const breakSec = session.break_planned_min * 60
  // Passou da duração do foco = está na pausa; o restante é contado até o fim da fase atual.
  const phase: 'foco' | 'pausa' = elapsed < focusSec ? 'foco' : 'pausa'
  const remaining = Math.max(0, phase === 'foco' ? focusSec - elapsed : focusSec + breakSec - elapsed)
  const label = session.paused_at ? 'Pausado' : phase === 'foco' ? 'Foco' : 'Pausa'
  const time = clock(remaining)
  // `over` = acabou, e o servidor ainda vai confirmar. `said` = o que o leitor de tela diz.
  return { up: false, over: remaining === 0, phase, label, left: remaining / 60, time, said: `${label}: ${time} restantes`, elapsedMin: Math.max(0, Math.floor(elapsed / 60)) }
}

/** Pausa ou retoma no servidor. Vale para todos os aparelhos. Devolve a sessão nova, ou `null` se não deu. */
export async function togglePause(session: FocusSession): Promise<FocusSession | null> {
  try { return await (session.paused_at ? kaguyaApi.focus.resume(session.id) : kaguyaApi.focus.pause(session.id)) }
  catch (e) { toast(reason(e, 'Não foi possível mudar o foco agora.'), { tone: 'error' }); return null }
}

/** Aviso do fim do foco, com o Desfazer que faz a sessão voltar a correr. */
export function toastFocusEnded(message: string, id: number, before: CheckInBefore | null | undefined, onBack: (s: FocusSession) => void): void {
  const back = () => void kaguyaApi.focus.reopen(id, before).then(
    (s) => { onBack(s); toast('Voltou de onde parou.') },
    (e) => toast(reason(e, 'Não deu para voltar ao foco agora.'), { tone: 'error', undo: back }),
  )
  toast(message, { tone: 'success', undo: back })
}

/** Liga e desliga o sinal do fim, neste aparelho. No app Android quem manda no som é o próprio sistema. */
export function SoundButton({ size = 16 }: { size?: number }) {
  const { sound } = useTimerPrefs()
  if (isNativeApp()) return null
  return <IconButton icon={sound ? 'volume' : 'volume-off'} label={sound ? 'Desligar o som do fim' : 'Ligar o som do fim'} size={size} onClick={() => setTimerPrefs({ sound: !sound })} />
}

/** Trava o celular neste foco e avisa se a contagem para voltar não vai aparecer (spec 112). */
export async function lockPhone(session: FocusSession): Promise<void> {
  try {
    if (!await lockFocus(session)) toast('Os avisos da Makima estão desligados no Android. Se você sair, a contagem para voltar não aparece.', { duration: 10_000 })
  } catch { toast('Não deu para travar agora. O foco continua.', { tone: 'error' }) }
}

// Timer flutuante: o disco com o tempo que falta, a fase e a contagem; botões de som, pausar, concluir e desistir.
export function FocusWidget({ session, onOpen, onPause, onFinish, onCancel }: { session: FocusSession; /** Abre o relógio em tela inteira. */ onOpen: () => void; onPause: () => void; onFinish: () => void; onCancel: () => void }) {
  const t = useFocusClock(session)
  return (
    <aside className="kn-fw" aria-label="Sessão de foco em andamento">
      <button type="button" className="kn-fw-open" title="Abrir o relógio grande" onClick={onOpen}>
        <TimeDial left={t.left} phase={t.phase} />
        <span className="kn-fw-info">
          <span className="ds-mono">{t.label}</span>
          <b className="ds-num" role="timer" aria-label={t.said}>{t.time}</b>
          <span className="kn-fw-task">{focusName(session)}</span>
        </span>
      </button>
      {!t.up && <SoundButton />}
      {isNativeApp() && !t.up && t.phase === 'foco' && <IconButton icon="blocked" label="Travar o celular neste foco" size={16} onClick={() => void lockPhone(session)} />}
      <IconButton icon={session.paused_at ? 'play' : 'pause'} label={session.paused_at ? 'Retomar foco' : 'Pausar foco'} size={16} onClick={onPause} />
      <IconButton icon="check" label="Concluir sessão" size={16} onClick={onFinish} />
      {/* Na pausa a árvore já é da pessoa: não há do que desistir. */}
      {t.phase === 'foco' && <IconButton icon="close" label={t.up ? 'Descartar a contagem' : 'Desistir da sessão'} size={16} onClick={onCancel} />}
    </aside>
  )
}

// Combinações prontas de foco/pausa em minutos.
const PRESETS = [{ label: '25 / 5', focus: 25, brk: 5 }, { label: '50 / 10', focus: 50, brk: 10 }]
// A que o foco se liga: uma tarefa, um hábito ou nada (avulso).
type Target = 'task' | 'habit' | 'activity' | 'none'
const ACTIVITY: Record<Exclude<FocusActivity['kind'], 'free'>, string> = { book: 'Leitura', game: 'Jogo', deck: 'Estudo' }

// Modal de iniciar: escolhe o alvo (se não veio de uma tarefa) e a duração (preset ou personalizada).
export function FocusStartModal({ task, habitId, onClose, onStarted }: { task?: Task | null; habitId?: number | null; onClose: () => void; onStarted: () => void }) {
  const [focusMin, setFocusMin] = useState(25)
  const [breakMin, setBreakMin] = useState(5)
  const [custom, setCustom] = useState(false)
  const [up, setUp] = useState(false) // cronômetro no lugar da duração
  const [starting, setStarting] = useState(false)
  const { lock } = useTimerPrefs()
  const [target, setTarget] = useState<Target>(task ? 'task' : habitId ? 'habit' : 'none')
  const [habits, setHabits] = useState<Habit[]>([])
  const [habit, setHabit] = useState<number | null>(habitId ?? null)

  // Leituras, jogos e baralhos: só são buscados se a pessoa escolher esse alvo.
  const [activities, setActivities] = useState<FocusActivity[]>()
  const [activity, setActivity] = useState('')
  useEffect(() => { if (target === 'activity') kaguyaApi.focus.activities().then(setActivities, () => setActivities([])) }, [target])
  const chosen = activities?.find((a) => `${a.kind}:${a.ref}` === activity)

  // Sugere a última duração usada (lembrada no servidor).
  useEffect(() => {
    kaguyaApi.focus.prefs().then((p) => {
      setFocusMin(p.focus_min); setBreakMin(p.break_min)
      setCustom(!PRESETS.some((pr) => pr.focus === p.focus_min && pr.brk === p.break_min))
    }).catch(() => { /* fica no 25/5 */ })
  }, [])
  // A lista de hábitos só importa quando o alvo não está travado numa tarefa.
  useEffect(() => { if (!task) kaguyaApi.listHabits().then(setHabits).catch(() => setHabits([])) }, [task])

  // Inicia a sessão; se o servidor avisar que já existe uma ativa, pergunta e reenvia com `force` para encerrar a anterior.
  const start = async (force = false): Promise<void> => {
    setStarting(true)
    try {
      const session = await kaguyaApi.focus.start({
        task_id: target === 'task' ? (task?.id ?? null) : null,
        habit_id: target === 'habit' ? habit : null,
        ...(target === 'activity' && chosen && { activity: { kind: chosen.kind, ref: chosen.ref } }),
        ...(up ? { count_up: true } : { focus_min: focusMin, break_min: breakMin }), force,
      })
      if (!up) setTimerPrefs({ minutes: focusMin }) // o relógio gigante abre neste tempo da próxima vez
      if (lock && !up && isNativeApp()) void lockPhone(session)
      onStarted()
      onClose()
    } catch (e) {
      // 409: já existe uma sessão ativa — confirma encerrar a anterior antes de reenviar.
      if (!force && /já existe/i.test(String((e as Error)?.message ?? ''))) {
        if (await confirm({ title: 'Já existe uma sessão de foco ativa', body: 'Encerrar a anterior e iniciar esta?', confirmLabel: 'Encerrar e iniciar' })) await start(true)
      } else toast(reason(e, 'Não foi possível iniciar o foco.'), { tone: 'error' })
    } finally { setStarting(false) }
  }

  return (
    <Modal
      title="Focar"
      size="sm"
      onClose={onClose}
      footer={(
        <>
          <Button variant="ghost" onClick={onClose}>Cancelar</Button>
          <Button variant="primary" icon="play" disabled={starting || (target === 'habit' && habit == null) || (target === 'activity' && !chosen)} onClick={() => void start(false)}>{starting ? 'Iniciando…' : 'Iniciar'}</Button>
        </>
      )}
    >
      {task ? (
        <p>Na tarefa: <b>{task.title}</b></p>
      ) : (
        <Field label="Focar em">{(c) => (
          <>
            <div className="kn-chips" role="group" aria-label="Focar em">
              <Chip on={target === 'none'} aria-pressed={target === 'none'} onClick={() => setTarget('none')}>Avulso</Chip>
              <Chip on={target === 'habit'} aria-pressed={target === 'habit'} onClick={() => setTarget('habit')}>Hábito</Chip>
              <Chip on={target === 'activity'} aria-pressed={target === 'activity'} onClick={() => setTarget('activity')}>Leitura, jogo ou estudo</Chip>
            </div>
            {target === 'habit' && (
              <Select {...c} aria-label="Hábito" value={habit ?? ''} onChange={(e) => setHabit(e.target.value ? Number(e.target.value) : null)}>
                <option value="">Escolha um hábito…</option>
                {habits.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
              </Select>
            )}
            {target === 'activity' && (activities?.length === 0 ? <p className="ds-hint">Nada em andamento agora.</p> : (
              <Select {...c} aria-label="Leitura, jogo ou estudo" value={activity} onChange={(e) => setActivity(e.target.value)}>
                <option value="">{activities ? 'Escolha…' : 'Carregando…'}</option>
                {(['book', 'game', 'deck'] as const).map((k) => activities?.some((a) => a.kind === k) && (
                  <optgroup key={k} label={ACTIVITY[k]}>
                    {activities.filter((a) => a.kind === k).map((a) => <option key={a.ref} value={`${k}:${a.ref}`}>{a.name}</option>)}
                  </optgroup>
                ))}
              </Select>
            ))}
          </>
        )}</Field>
      )}
      <Field label="Duração">{() => (
        <div className="kn-chips" role="group" aria-label="Duração">
          {PRESETS.map((p) => (
            <Chip key={p.label} on={!up && !custom && focusMin === p.focus && breakMin === p.brk} aria-pressed={!up && !custom && focusMin === p.focus && breakMin === p.brk} onClick={() => { setUp(false); setCustom(false); setFocusMin(p.focus); setBreakMin(p.brk) }}>{p.label}</Chip>
          ))}
          <Chip on={!up && custom} aria-pressed={!up && custom} onClick={() => { setUp(false); setCustom(true) }}>Personalizada</Chip>
          <Chip on={up} aria-pressed={up} onClick={() => setUp(true)}>Cronômetro</Chip>
        </div>
      )}</Field>
      {up && <p className="ds-hint">Conta para cima até você concluir. No fim, mostra quanto tempo levou.</p>}
      {custom && !up && (
        <div className="kn-props">
          <Field label="Foco (min)">{(c) => <Input {...c} type="number" min={1} value={focusMin} onChange={(e) => setFocusMin(Math.max(1, Number(e.target.value) || 1))} />}</Field>
          <Field label="Pausa (min)">{(c) => <Input {...c} type="number" min={0} value={breakMin} onChange={(e) => setBreakMin(Math.max(0, Number(e.target.value) || 0))} />}</Field>
        </div>
      )}
      {isNativeApp() && !up && (
        <div className="kn-sound">
          <span>Travar o celular<small className="kn-wrap">Se sair do app, você tem 15 segundos para voltar antes de perder esta árvore.</small></span>
          <Toggle checked={lock} onChange={(on) => setTimerPrefs({ lock: on })} label="Travar o celular" />
        </div>
      )}
    </Modal>
  )
}

// Modal de desistência: motivo opcional ("o que te tirou do foco?"), que alimenta as estatísticas de onde se falha.
export function FocusCancelModal({ sessionId, elapsedMin, onClose, onCancelled }: { sessionId: number; elapsedMin: number; onClose: () => void; onCancelled: () => void }) {
  const [why, setWhy] = useState('')
  const [busy, setBusy] = useState(false)
  const give = async () => {
    setBusy(true)
    try { await kaguyaApi.focus.cancel(sessionId, why.trim() || undefined); onCancelled(); onClose() }
    catch (e) { toast(reason(e, 'Não foi possível desistir da sessão.'), { tone: 'error' }) }
    finally { setBusy(false) }
  }
  return (
    <Modal
      title="Desistir do foco?"
      size="sm"
      onClose={onClose}
      footer={(
        <>
          <Button variant="ghost" onClick={onClose}>Voltar ao foco</Button>
          <Button variant="danger" disabled={busy} onClick={() => void give()}>{busy ? 'Cancelando…' : 'Desistir'}</Button>
        </>
      )}
    >
      <div className="kn-fc-tree"><FocusTree minutes={elapsedMin} outcome="cancelled" size={72} /></div>
      <p className="ds-hint kn-center">{elapsedMin} min focados até agora — esta sessão não conta como concluída.</p>
      <Field label="O que te tirou do foco? (opcional)">{(c) => <Textarea {...c} rows={3} value={why} onChange={(e) => setWhy(e.target.value)} placeholder="Ex.: notificação, alguém chamou, perdi o interesse…" />}</Field>
    </Modal>
  )
}
