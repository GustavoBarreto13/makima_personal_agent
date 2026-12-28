// Widget Tarefas, na visão Meu dia. Concluir leva um toque, e a linha fica no lugar até o Desfazer acabar.

import { useState } from 'react'
import { Icon } from '../../../../design'
import { Box, Card, Foot, Head, special, Tool, useLast, type Situation } from './base'

interface Task { id: string; title: string; list?: string; prio?: 1 | 2 | 3; tags?: string[]; time?: string; min?: number; hidden?: boolean }

const PRIO = { 1: 'Baixa', 2: 'Média', 3: 'Alta' } as const

// Tudo inventado. `hidden` é um item que parece de saúde: aparece sem título e sem lista.
const GROUPS: { id: string; title: string; items: Task[] }[] = [
  { id: 'hoje', title: 'Hoje', items: [
    { id: 'a', title: 'Enviar o relatório', list: 'Trabalho', prio: 3, time: '16:00', min: 15 },
    { id: 'b', title: 'Comprar café', list: 'Casa', prio: 2, tags: ['mercado'] },
    { id: 'c', title: 'Item privado', hidden: true },
  ] },
  { id: 'energia', title: 'Se sobrar energia', items: [
    { id: 'd', title: 'Separar os livros para doar', list: 'Casa', min: 15 },
    { id: 'e', title: 'Responder a Bia', list: 'Pessoal', prio: 1 },
    { id: 'f', title: 'Trocar a lâmpada da sala', list: 'Casa' },
    { id: 'g', title: 'Organizar a mesa', list: 'Casa', min: 15 },
  ] },
  { id: 'amanha', title: 'Amanhã', items: [
    { id: 'h', title: 'Levar o casaco para lavar', list: 'Casa', time: '9:00' },
    { id: 'i', title: 'Revisar a proposta', list: 'Trabalho', prio: 2 },
  ] },
]
const EMPTY = 'Nada pedindo você agora.'

export function TasksWidget({ cols, rows, situation, note }: { cols: number; rows: number; situation: Situation; note?: string }) {
  const [done, setDone] = useState<ReadonlySet<string>>(new Set())
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set(['hoje']))
  const last = useLast()
  const small = cols <= 2

  // Muda só um item, criando um conjunto novo (o React compara conjuntos inteiros).
  const mark = (id: string, on: boolean) => setDone((s) => { const n = new Set(s); if (on) n.add(id); else n.delete(id); return n })
  const toggle = (t: Task) => {
    const on = !done.has(t.id)
    mark(t.id, on)
    if (on) last.say({ text: 'Concluída', undo: () => mark(t.id, false) })
    else last.say(null)
  }
  const label = (t: Task) => (done.has(t.id) ? `${t.title}, concluída. Toque para desfazer` : `Concluir ${t.title}`)

  const body = special(situation, small)
  if (body) return <Card cols={cols} rows={rows} name="Tarefas" note={note}><Head title="Meu dia" />{body}</Card>
  if (situation === 'private' || situation === 'empty') {
    // No modo privado as caixinhas somem, para ninguém concluir sem saber o quê.
    return (
      <Card cols={cols} rows={rows} name="Tarefas" note={note}>
        <Head title={situation === 'private' ? 'Tarefas' : 'Meu dia'}>{!small && <Tool icon="add" label="Adicionar tarefa" />}</Head>
        <div className="w4-msg"><p>{situation === 'private' ? '3 para hoje' : EMPTY}</p>{small && <Tool icon="add" label="Adicionar tarefa" />}</div>
      </Card>
    )
  }

  if (small) {
    const first = GROUPS[0].items[0]
    return (
      <Card cols={cols} rows={rows} name="Tarefas" note={note}>
        <div className="w4-one" data-done={done.has(first.id) || undefined}>
          <Box on={done.has(first.id)} prio={first.prio} label={label(first)} onToggle={() => toggle(first)} />
          <b>{first.title}</b><span>{first.time}</span>
        </div>
        <Foot state={last} situation={situation} short="Meu dia" />
      </Card>
    )
  }

  return (
    <Card cols={cols} rows={rows} name="Tarefas" note={note}>
      <Head title="Meu dia"><Tool icon="add" label="Adicionar tarefa" /><Tool icon="filter" label="Filtros" /><Tool icon="more" label="Opções" /></Head>
      <div className="w4-list">
        {GROUPS.map((g) => {
          const isOpen = open.has(g.id)
          return (
            <section key={g.id}>
              <button type="button" className="w4-group" aria-expanded={isOpen} aria-label={`${g.title}, ${g.items.length} tarefas, ${isOpen ? 'aberto' : 'recolhido'}`}
                onClick={() => setOpen((s) => { const n = new Set(s); if (!n.delete(g.id)) n.add(g.id); return n })}>
                <Icon name="down" size={16} />{g.title}{!isOpen && <span>{g.items.length}</span>}
              </button>
              {isOpen && <ul>{g.items.map((t) => (
                <li key={t.id} data-done={done.has(t.id) || undefined}>
                  <Box on={done.has(t.id)} prio={t.prio} label={label(t)} onToggle={() => toggle(t)} />
                  <div>
                    <b>{t.title}</b>
                    {!t.hidden && <small>{[t.list, t.prio && PRIO[t.prio], t.min && `${t.min} min`, ...(t.tags ?? []).map((x) => `#${x}`)].filter(Boolean).join(' · ')}</small>}
                  </div>
                  {t.time && <time>{t.time}</time>}
                </li>
              ))}</ul>}
            </section>
          )
        })}
      </div>
      <Foot state={last} situation={situation} />
    </Card>
  )
}
