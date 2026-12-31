// Tela da Baixa energia (spec 101): uma frase, uma coisa pequena e outra sugestão. O registro fica logo acima, no Hoje.
// Nada aqui fala em atraso, conta tarefas ou pergunta por que a sugestão não serviu.

import { useState, type ReactNode } from 'react'
import { Button } from '../../../design'
import type { Step, TodayPayload } from '../types'
import { CheckDot, completeTask, startFocus } from './Tasks'

/** Alternativa de sempre: nunca falta outra sugestão, nem num dia sem tarefas. */
const CARDS = { title: 'Revisar cinco cartões', href: '/kurisu/cards/leve' }

export function CalmDay({ data, hide, go, refresh, focus }: {
  data: TodayPayload; hide: boolean; go: (href: string) => void; refresh: () => void
  /** Foco em andamento, que toma o lugar da sugestão. */
  focus?: ReactNode
}) {
  const [at, setAt] = useState(0)
  const [busy, setBusy] = useState(false)
  const options: (Step | typeof CARDS)[] = [...(data.first_steps ?? []), CARDS]
  const now = options[at % options.length]
  const step = 'task_id' in now ? now : undefined
  const title = hide && step ? 'Detalhes ocultos' : now.title
  const start = () => {
    if (!step) return go(CARDS.href)
    setBusy(true)
    void startFocus(step.task_id, refresh, go).finally(() => setBusy(false))
  }
  return (
    <section className="mk-calm" aria-label="Baixa energia">
      <p className="mk-calm-hi">Vamos com calma hoje.</p>
      {focus ?? (
        // A chave troca a cada sugestão, para ela entrar suave no lugar da anterior.
        <div className="mk-now" key={title}>
          <div className="mk-now-head">
            {step && <CheckDot label={`Concluir ${title}`} onCheck={() => completeTask(step.task_id, refresh)} />}
            <div>
              <h3>{title}</h3>
              <p>{step?.first_step && !hide ? `Comece por: ${step.first_step}` : 'Só um pouquinho já vale.'}</p>
            </div>
          </div>
          <Button variant="primary" block icon="play" disabled={busy} onClick={start}>{step ? 'Começar 15 min' : 'Começar'}</Button>
          {options.length > 1 && <Button variant="ghost" block onClick={() => setAt(at + 1)}>Outra sugestão</Button>}
        </div>
      )}
      {/* Só informa: um compromisso com hora marcada não pode passar batido. */}
      {data.now.next && <p className="mk-calm-next">Às {data.now.next.time}: {hide ? 'compromisso' : data.now.next.title}.</p>}
    </section>
  )
}
