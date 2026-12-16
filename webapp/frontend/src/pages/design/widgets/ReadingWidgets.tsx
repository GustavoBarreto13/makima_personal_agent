// Widgets de leitura da Frieren: marcar o progresso sem abrir o app. O passo vem na unidade do livro
// (páginas, capítulos ou volumes — agents/frieren/units.py). No Android cada toque vira `POST /api/books/{id}/log`
// com a posição nova (a rota recebe a posição, não o avanço) e mostra "Desfazer".

import { Icon } from '../../../design'
import { Cover, Frame, Header, ProgressLine, Stale, hue, stateBody, type CommonProps } from './shared'
import { BOOKS, READING, UNIT_ABBR, type WBook } from './widgetData'

// Último passo registrado (livro e quanto avançou): é o que o botão "Desfazer" desfaz.
export interface Last { id: string; delta: number }

// Props dos widgets de leitura: as comuns + posição atual de cada livro, último passo e as ações de avançar/desfazer.
interface ReadProps extends CommonProps {
  pos: Readonly<Record<string, number>>
  last: Last | null
  step: (id: string, delta: number) => void
  undo: () => void
}

// Texto de posição, ex.: "pág 120 de 300".
const where = (b: WBook, pos: number) => `${UNIT_ABBR[b.unit]} ${pos} de ${b.total}`
// Porcentagem lida, arredondada para inteiro.
const pct = (b: WBook, pos: number) => Math.round((pos / b.total) * 100)
// Rótulo do botão de passo: páginas só mostram "+10"; capítulos/volumes acrescentam a unidade ("+1 cap").
const stepLabel = (b: WBook, n: number) => `+${n}${b.unit === 'pages' ? '' : ` ${UNIT_ABBR[b.unit]}`}`

// Botões de passo rápido do livro (+10, +20…); cada toque chama step(id, quantidade). `big` aumenta os botões.
function Steps({ b, step, big }: { b: WBook; step: ReadProps['step']; big?: boolean }) {
  return (
    <span className="wg-steps" data-big={big}>
      {b.steps.map((n) => <button key={n} type="button" className="wg-step" aria-label={`Li ${n} ${b.unit === 'pages' ? 'páginas' : b.unit === 'chapters' ? 'capítulos' : 'volumes'} de ${b.title}`} onClick={() => step(b.id, n)}>{stepLabel(b, n)}</button>)}
    </span>
  )
}

// Linha "+N registrado · Desfazer" mostrada logo após avançar; some se o livro não existir mais.
function UndoLine({ last, undo }: { last: Last | null; undo: () => void }) {
  if (!last) return null
  const b = BOOKS.find((x) => x.id === last.id)
  if (!b) return null
  return <div className="wg-undo"><Icon name="check" size={13} />{stepLabel(b, last.delta)} registrado<button type="button" onClick={undo}>Desfazer</button></div>
}

/** 2×2 · um livro: capa, barra e o passo principal. */
export function ReadingSmall({ state, discreet, time, pos, last, step, undo }: ReadProps) {
  const b = BOOKS[0]
  const p = pos[b.id]
  const body = stateBody(state, { icon: 'book', text: 'Nada em leitura' })
  return (
    <Frame cols={2} rows={2} name="Lendo · 1 livro" agent="frieren">
      <Header title="Lendo" add={false} icon="book" />
      {body ?? (
        <div className="wg-rd1 wg-hue" style={hue(b.hue)}>
          <div className="wg-rd1-h"><Cover title={b.title} h={b.hue} size="sm" /><span><b>{discreet ? 'Livro' : b.title}</b><small>{pct(b, p)}% · {where(b, p)}</small></span></div>
          <ProgressLine done={p} total={b.total} color />
          {last ? <UndoLine last={last} undo={undo} /> : <Steps b={b} step={step} big />}
        </div>
      )}
      <Stale state={state} time={time} />
    </Frame>
  )
}

/** 4×1 · uma linha: título, barra e os passos. */
export function ReadingRow({ state, discreet, time, pos, step }: ReadProps) {
  const b = BOOKS[0]
  const p = pos[b.id]
  const body = stateBody(state, { icon: 'book', text: 'Nada em leitura' }, true)
  return (
    <Frame cols={4} rows={1} name="Lendo · linha" agent="frieren">
      {body ?? (
        <div className="wg-rd-row wg-hue" style={hue(b.hue)}>
          <Cover title={b.title} h={b.hue} size="sm" />
          <span className="wg-rd-t"><b>{discreet ? 'Livro' : b.title}</b><ProgressLine done={p} total={b.total} color /><small>{where(b, p)} · {pct(b, p)}%</small></span>
          <Steps b={b} step={step} />
        </div>
      )}
      <Stale state={state} time={time} />
    </Frame>
  )
}

/** 4×2 · um livro em destaque: capa, progresso, os passos e "Parei em…". */
export function ReadingBook({ state, discreet, time, pos, last, step, undo }: ReadProps) {
  const b = BOOKS[0]
  const p = pos[b.id]
  const body = stateBody(state, { icon: 'book', text: 'Nada em leitura' })
  return (
    <Frame cols={4} rows={2} name="Lendo · livro" agent="frieren">
      {body ?? (
        <div className="wg-rd2 wg-hue" style={hue(b.hue)}>
          <Cover title={b.title} h={b.hue} size="lg" />
          <div className="wg-rd2-b">
            <b>{discreet ? 'Livro' : b.title}</b>
            <small>{discreet ? '' : b.author}</small>
            <ProgressLine done={p} total={b.total} color />
            <span className="wg-rd2-p">{where(b, p)} · {pct(b, p)}%</span>
            {last ? <UndoLine last={last} undo={undo} /> : (
              <span className="wg-rd2-a"><Steps b={b} step={step} /><button type="button" className="wg-step wg-step-ghost" aria-label="Informar a página exata">Parei em…</button></span>
            )}
          </div>
        </div>
      )}
      <Stale state={state} time={time} />
    </Frame>
  )
}

/** 4×3 · vários livros: um passo por livro, mais a sequência e a leitura de hoje. */
export function ReadingList({ state, discreet, time, pos, last, step, undo }: ReadProps) {
  const body = stateBody(state, { icon: 'book', text: 'Nada em leitura' })
  return (
    <Frame cols={4} rows={3} name="Lendo · lista" agent="frieren">
      <Header title="Lendo agora" add={false} icon="book" count={BOOKS.length} />
      {body ?? (
        <>
          <ul className="wg-list">
            {BOOKS.map((b) => (
              <li key={b.id} className="wg-rd-li wg-hue" style={hue(b.hue)}>
                <Cover title={b.title} h={b.hue} size="sm" />
                <span className="wg-rd-t"><b>{discreet ? 'Livro' : b.title}</b><ProgressLine done={pos[b.id]} total={b.total} color /><small>{where(b, pos[b.id])}</small></span>
                <Steps b={b} step={step} />
              </li>
            ))}
          </ul>
          {last ? <UndoLine last={last} undo={undo} /> : <div className="wg-foot wg-foot-l"><Icon name="trend-up" size={12} />{READING.streak} dias seguidos · hoje {READING.todayPages}/{READING.goalPages} págs</div>}
        </>
      )}
      <Stale state={state} time={time} />
    </Frame>
  )
}
