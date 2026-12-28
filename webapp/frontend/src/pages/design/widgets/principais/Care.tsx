// Widget da Maomao: refeições e água, sem comida, sintoma, meta nem cobrança à mostra.

import { useEffect, useState } from 'react'
import { Icon, type IconName } from '../../../../design'
import { Card, Head, special, Tool, useLast, type Situation } from './base'

type MealId = 'cafe' | 'almoco' | 'lanche' | 'janta'
type MealState = 'none' | 'planned' | 'done'

const MEALS: { id: MealId; name: string; done: string; icon: IconName }[] = [
  { id: 'cafe', name: 'Café', done: 'Café anotado', icon: 'lunch' },
  { id: 'almoco', name: 'Almoço', done: 'Almoço anotado', icon: 'dining' },
  { id: 'lanche', name: 'Lanche', done: 'Lanche anotado', icon: 'food' },
  { id: 'janta', name: 'Janta', done: 'Janta anotada', icon: 'evening' },
]
const HOW_MUCH = ['Tudo', 'Boa parte', 'Umas garfadas']
const SAY: Record<MealState, string> = { none: 'sem anotação. Toque para anotar', planned: 'planejado. Toque para confirmar', done: 'anotado' }
/** Sem resposta em 30 segundos, a pergunta se fecha sozinha e nada é gravado. */
const ASK_MS = 30_000
/** "1 L", "1,25 L". */
const liters = (ml: number) => `${(ml / 1000).toLocaleString('pt-BR', { maximumFractionDigits: 2 })} L`

export function CareWidget({ cols, rows, situation, note, asking }: { cols: number; rows: number; situation: Situation; note?: string; asking?: MealId }) {
  const [meals, setMeals] = useState<Record<MealId, MealState>>({ cafe: 'done', almoco: 'none', lanche: 'planned', janta: 'none' })
  const [water, setWater] = useState(1000)
  const [ask, setAsk] = useState<MealId | null>(asking ?? null)
  const last = useLast()
  const small = cols <= 2

  useEffect(() => {
    // No desenho que já nasce com a pergunta aberta, ela não fecha: é para dar tempo de olhar.
    if (!ask || asking) return
    const timer = setTimeout(() => setAsk(null), ASK_MS)
    return () => clearTimeout(timer)
  }, [ask, asking])

  const save = (id: MealId) => {
    const before = meals[id]
    setMeals((m) => ({ ...m, [id]: 'done' }))
    setAsk(null)
    last.say({ text: MEALS.find((m) => m.id === id)!.done, undo: () => setMeals((m) => ({ ...m, [id]: before })) })
  }
  const tap = (id: MealId) => {
    if (meals[id] === 'planned') save(id) // já se sabe o que é: um toque confirma
    else if (meals[id] === 'none') setAsk(ask === id ? null : id) // tocar de novo na mesma cancela
  }
  const drink = (ml: number) => {
    setWater((w) => w + ml)
    last.say({ text: 'Água anotada', undo: () => setWater((w) => w - ml) })
  }

  const body = special(situation, rows <= 2)
  if (body) return <Card cols={cols} rows={rows} name="Refeições" agent="maomao" note={note}><Head title={situation === 'signedout' ? 'Maomao' : 'Refeições'} />{body}</Card>
  if (situation === 'private') return <Card cols={cols} rows={rows} name="Maomao" agent="maomao" note={note}><div className="w4-msg"><Icon name="blocked" size={20} /><button type="button" className="w4-btn">Registrar</button></div></Card>

  const question = (id: MealId) => <div className="w4-ask" role="group" aria-label={`Quanto comeu: ${MEALS.find((m) => m.id === id)!.name}`}>{HOW_MUCH.map((x) => <button key={x} type="button" onClick={() => save(id)}>{x}</button>)}</div>
  const undoLine = <div className="w4-water"><p aria-live="polite">{last.last?.text}</p>{last.canUndo && <button type="button" className="w4-link" onClick={last.undo}>Desfazer</button>}</div>
  const total = situation === 'empty' ? 0 : water
  const waterLine = (
    <div className="w4-water">
      <p>Água<span>{situation === 'offline' ? '1 registro espera internet' : total ? `${liters(total)} hoje` : 'Nada anotado hoje'}</span></p>
      <button type="button" className="w4-btn" aria-label="Anotar meia garrafa" onClick={() => drink(250)}>½</button>
      <button type="button" className="w4-btn" aria-label="Anotar uma garrafa" onClick={() => drink(500)}>+ garrafa</button>
    </div>
  )

  if (small) {
    // Só a refeição do horário. A pergunta vira três botões, um embaixo do outro.
    return (
      <Card cols={cols} rows={rows} name="Refeições" agent="maomao" note={note}>
        {ask ? <div className="w4-stack">{question(ask)}</div> : meals.almoco === 'done'
          ? <div className="w4-one-meal"><Icon name="check" size={24} /><b>Almoço</b>{last.canUndo ? <button type="button" className="w4-btn" onClick={last.undo}>Desfazer</button> : <button type="button" className="w4-btn" onClick={() => drink(500)}>+ garrafa</button>}</div>
          : <div className="w4-one-meal"><Icon name="dining" size={24} /><b>Almoço</b><button type="button" className="w4-btn" data-main onClick={() => tap('almoco')}>Anotar</button></div>}
      </Card>
    )
  }

  return (
    <Card cols={cols} rows={rows} name="Refeições" agent="maomao" note={note}>
      {rows > 2 && <Head title="Refeições"><Tool icon="camera" label="Registrar com foto" /><Tool icon="more" label="Opções" /></Head>}
      <div className="w4-meals">
        {MEALS.map((m) => {
          const s = situation === 'empty' ? 'none' : meals[m.id]
          return (
            <button key={m.id} type="button" data-s={s} data-ask={ask === m.id || undefined} aria-label={`${m.name}, ${SAY[s]}`} onClick={() => tap(m.id)}>
              <Icon name={s === 'done' ? 'check' : m.icon} size={22} />{m.name}{s === 'planned' && <i />}
            </button>
          )
        })}
      </div>
      {/* Água, pergunta e Desfazer dividem o mesmo lugar, com a mesma altura: o cartão nunca muda de tamanho. */}
      {ask ? question(ask) : last.last ? undoLine : waterLine}
      {rows > 2 && <div className="w4-two"><button type="button" className="w4-btn" onClick={() => last.say({ text: 'Pequena dose anotada', undo: () => {} })}>Pequena dose</button><button type="button" className="w4-btn">Como estou</button></div>}
    </Card>
  )
}
