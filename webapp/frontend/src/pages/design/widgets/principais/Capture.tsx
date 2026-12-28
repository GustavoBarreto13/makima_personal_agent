// Widget Captura rápida e a janela de escrever, que abre por cima da tela inicial com o teclado já aberto.

import { useState } from 'react'
import { Icon, type IconName } from '../../../../design'
import { Card, special, useLast, type LastState, type Situation } from './base'

export type CaptureKind = 'texto' | 'tarefa' | 'gasto' | 'nota'

const KINDS: { id: CaptureKind; label: string; icon: IconName; title: string; hint: string; saved: string }[] = [
  { id: 'texto', label: 'Texto', icon: 'register', title: 'Registrar', hint: 'Escreva o que veio à cabeça', saved: 'Guardado' },
  { id: 'tarefa', label: 'Tarefa', icon: 'task', title: 'Nova tarefa', hint: 'Comprar café amanhã 10h', saved: 'Tarefa criada' },
  { id: 'gasto', label: 'Gasto', icon: 'money', title: 'Novo gasto', hint: 'Mercado 45', saved: 'Gasto anotado' },
  { id: 'nota', label: 'Nota', icon: 'page', title: 'Nova nota', hint: 'Uma ideia para guardar', saved: 'Nota criada' },
]

/** Os botões. Sem dado nenhum à mostra, por isso o modo privado não muda nada aqui. */
export function CaptureWidget({ cols, situation, note, last, onOpen }: { cols: number; situation: Situation; note?: string; last?: LastState; onOpen?: (k: CaptureKind) => void }) {
  if (situation === 'signedout') return <Card cols={cols} rows={1} name="Captura rápida" agent="makima" note={note}><div className="w4-inline">{special(situation, true)}</div></Card>
  const shown = cols <= 2 ? KINDS.slice(0, 2) : KINDS
  return (
    <Card cols={cols} rows={1} name="Captura rápida" agent="makima" note={note}>
      <div className="w4-cap">
        {shown.map((k) => <button key={k.id} type="button" aria-label={`Registrar ${k.label.toLowerCase()}`} onClick={() => onOpen?.(k.id)}><Icon name={k.icon} size={22} />{cols > 2 && k.label}</button>)}
        {last?.canUndo && <button type="button" data-undo onClick={last.undo}><Icon name="undo" size={22} />Desfazer</button>}
      </div>
    </Card>
  )
}

/** O que a Makima entendeu do texto. No app isso vem do servidor; aqui são só alguns exemplos. */
function understood(kind: CaptureKind, text: string): string[] {
  const out: string[] = []
  if (/amanh[ãa]/i.test(text)) out.push(`Amanhã${/(\d{1,2})h/.exec(text) ? ` ${/(\d{1,2})h/.exec(text)![1]}:00` : ''}`)
  if (kind === 'gasto' && /\d/.test(text)) out.push(`R$ ${/\d+(,\d{2})?/.exec(text)![0]}`)
  if (kind === 'tarefa' && text) out.push('Entrada')
  return out
}

/** Um celular de mentira, para ver a janela de escrever no lugar dela. */
export function CaptureScene() {
  const last = useLast()
  const [kind, setKind] = useState<CaptureKind | null>('tarefa')
  const [drafts, setDrafts] = useState<Partial<Record<CaptureKind, string>>>({ tarefa: 'Comprar café amanhã 10h' })
  const [missing, setMissing] = useState(false)
  const k = KINDS.find((x) => x.id === kind)
  const text = (kind && drafts[kind]) ?? ''
  const write = (value: string) => { setMissing(false); setDrafts((d) => ({ ...d, [kind!]: value })) }
  const save = () => {
    if (!k || !text.trim()) return
    if (k.id === 'gasto' && !/\d/.test(text)) return setMissing(true) // falta o valor: não fecha
    const saved = text
    setDrafts((d) => ({ ...d, [k.id]: '' }))
    setKind(null)
    // Desfazer devolve o texto para o rascunho, em vez de jogar fora.
    last.say({ text: k.saved, undo: () => setDrafts((d) => ({ ...d, [k.id]: saved })) })
  }
  return (
    <figure className="w4-fig">
      <div className="w4-phone">
        <CaptureWidget cols={4} situation="normal" note="" last={last} onOpen={(id) => { setMissing(false); setKind(id) }} />
        {last.last && !k && <p className="w4-said" role="status">{last.last.text}{last.canUndo && <button type="button" onClick={last.undo}>Desfazer</button>}</p>}
        {k && <>
          <button type="button" className="w4-out" aria-label="Fechar e guardar o rascunho" onClick={() => setKind(null)} />
          <form className="w4-write" data-agent="makima" onSubmit={(e) => { e.preventDefault(); save() }}>
            <header><h4>{k.title}</h4>{text ? <button type="button" className="w4-link" onClick={() => write('')}>Limpar</button> : null}<button type="button" className="w4-link">Mais opções</button></header>
            <input aria-label={k.title} placeholder={k.hint} value={text} onChange={(e) => write(e.target.value)} />
            <div>
              {missing ? <p role="alert">Falta o valor. Quanto foi?</p> : <ul aria-label="O que a Makima entendeu">{understood(k.id, text).map((x) => <li key={x}>{x}</li>)}</ul>}
              <button type="submit" className="w4-btn" data-main disabled={!text.trim()}>Salvar</button>
            </div>
          </form>
          <div className="w4-keys" aria-hidden="true">{['qwertyuiop', 'asdfghjkl', 'zxcvbnm'].map((r) => <span key={r}>{[...r].map((c) => <i key={c}>{c}</i>)}</span>)}<span><i data-space /></span></div>
        </>}
      </div>
      <figcaption>Janela de escrever <span>toque nos botões</span></figcaption>
    </figure>
  )
}
