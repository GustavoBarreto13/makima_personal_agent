// Campo de registro: escreve, confere e salva. É a "Barra" do painel Registrar e também o campo do Hoje.
// No painel a barra fica embaixo, colada no teclado, e a conferência em cima; no Hoje (`inline`) é o contrário.

import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Icon, IconButton, cx, toast } from '../design'
import { useVoiceProvider } from '../design/headless/voice'
import { HoldToTalk } from '../native/HoldToTalk'
import { askInChat, friendly, newId } from './actions'
import { Answer, placesFor } from './Answer'
import { askAction, findMovie, runDirect } from './direct'
import { ManyReview } from './ManyReview'
import { Pill, Review } from './Review'
import type { Choice, Kind, Preview } from './types'
import { useCapture } from './useCapture'
import './quick.css'

// Frases de exemplo do Hoje (uma de cada tipo).
const EXAMPLES = ['32 almoço', 'ligar pro contador amanhã', 'recebi 500 de freela', 'nota: senha do portão']

/** Pergunta curta para cada tipo de dúvida. */
function ask(p: Preview, offline: boolean): string {
  if (offline) return 'Sem internet para ler a frase. Guardar como?'
  if (p.kind === 'chat') return 'Quer perguntar no Chat?'
  if (p.agent === 'maomao') return 'Isso fica com a Maomao.'
  if (p.agent === 'violet') return 'Isso fica no diário.'
  if (p.kind === 'open') return 'Onde registrar?'
  return p.kind === 'expense' ? 'É gasto ou tarefa?' : 'É tarefa ou nota?'
}
const CHOICE_ICON = { expense: 'expense', income: 'income', task: 'task', note: 'notebook', open: 'right', chat: 'journal', do: 'check' } as const

/** Pergunta com até três respostas. */
export function Question({ text, choices, onPick }: { text: string; choices: Choice[]; onPick: (c: Choice) => void }) {
  return (
    <div className="qk-ask" role="group" aria-label={text}>
      <p className="qk-say" role="status">{text}</p>
      <div className="qk-pills">{choices.map((c) => <Pill key={c.label} icon={CHOICE_ICON[c.kind]} onClick={() => onPick(c)}>{c.label}</Pill>)}</div>
    </div>
  )
}

interface CaptureFormProps {
  /** Nome do rascunho: o painel e o Hoje guardam cada um o seu. */
  name: string
  seed?: { text?: string; kind?: Kind }
  inline?: boolean
  /** Sair para outra tela (registro de outro agente ou Chat). */
  onLeave: (href: string) => void
  onSaved?: () => void
  /** Botão à esquerda da barra vazia (os recentes, no painel). */
  before?: ReactNode
  /** O que aparece enquanto nada foi escrito (os atalhos, no painel). */
  children?: (pick: (kind: Kind) => void) => ReactNode
}

export function CaptureForm({ name, seed, inline, onLeave, onSaved, before, children }: CaptureFormProps) {
  const c = useCapture({ name, seed, onSaved })
  const input = useRef<HTMLTextAreaElement>(null)
  const voice = useVoiceProvider()
  const focus = () => input.current?.focus({ preventScroll: true })
  const isNote = c.draft?.kind === 'note'
  const empty = !c.text && !c.draft

  // Filmes encontrados depois do toque em "Procurar". Mudar o texto volta ao começo.
  const [found, setFound] = useState<Choice[] | null>(null)
  useEffect(() => setFound(null), [c.text])
  const [doing, setDoing] = useState(false)
  // Um id por opção: tocar de novo depois de uma falha não grava duas vezes.
  const keys = useRef(new Map<string, string>())

  /** Ação direta em outro agente. O texto só sai do campo depois de dar certo. */
  const act = async (choice: Choice) => {
    if (doing || c.stale) return // toque duplo, ou opções de um texto que já mudou
    setDoing(true)
    c.setError('')
    try {
      if (choice.do === 'watch') { setFound(await findMovie(String(choice.args?.title))); return }
      const what = JSON.stringify(choice)
      const key = keys.current.get(what) ?? newId()
      keys.current.set(what, key)
      await runDirect(choice, key)
      keys.current.delete(what)
      const next = c.rest
      c.reset()
      if (next) c.setText(next)
      else onSaved?.()
    } catch (e) {
      c.setError(friendly(e, 'Não deu certo agora. O que você escreveu continua aqui.'))
    } finally { setDoing(false) }
  }
  const asked = c.action && (found
    ? { text: found.length ? 'Qual filme?' : 'Não achei esse filme.', choices: found.length ? found : [{ kind: 'open', label: 'Abrir a Akane', href: '/akane?registrar=1' } satisfies Choice] }
    : askAction(c.action))

  const pick = (choice: Choice) => {
    if (choice.kind === 'do') void act(choice)
    else if (choice.kind === 'chat') { askInChat(c.text.trim()); c.reset(); onLeave('/#conversar') }
    else if (choice.kind === 'open') onLeave(choice.href!)
    else { c.patch({ kind: choice.kind }); focus() }
  }

  // Comando com uma única saída possível: o Enter e o botão seguem por ela.
  const places = c.action?.fields.do === 'goto' ? placesFor(String(c.action.fields.q)) : []
  const single: (() => void) | null = !c.action || c.stale || doing ? null
    : places.length === 1 ? () => onLeave(places[0].href)
    : asked?.choices.length === 1 ? () => pick(asked.choices[0]) : null
  const enter = () => { if (c.action && !c.stale) single?.(); else c.enter() }

  const erase = () => {
    const undo = c.reset()
    focus()
    if (c.text) toast('Texto apagado', { undo })
  }

  // O texto falado entra depois do que já estava escrito.
  const speak = async () => {
    try {
      const said = (await voice!()).trim()
      if (said) c.setText((t) => (t ? `${t} ${said}` : said))
    } catch { /* o provedor já avisa a pessoa */ }
  }

  // Vários pedidos de uma vez: um cartão para cada. "É um pedido só" volta ao caminho comum, com este mesmo texto.
  const [asOne, setAsOne] = useState('')
  if (c.items && asOne !== c.text) return (
    <div className={cx('qk-form', inline && 'qk-inline')} role="group" aria-label="Registrar vários">
      <ManyReview key={c.text} items={c.items} go={onLeave} onProgress={c.keep} onDone={() => { c.reset(); onSaved?.() }} onBack={() => setAsOne(c.text)} />
    </div>
  )

  const body = (
    <div className="qk-top">
      {empty && children?.((kind) => { c.patch({ kind }); focus() })}
      {empty && inline && <div className="qk-pills qk-examples" aria-label="Exemplos">{EXAMPLES.map((ex) => <Pill key={ex} onClick={() => { c.setText(ex); focus() }}>{ex}</Pill>)}</div>}
      {c.question && <Question text={ask(c.question, c.offline)} choices={c.question.choices} onPick={pick} />}
      {asked && <Question text={asked.text} choices={asked.choices} onPick={pick} />}
      {c.action && !asked && <Answer fields={c.action.fields} go={onLeave} />}
      {c.draft && <Review draft={c.draft} patch={c.patch} options={c.options} editing={c.editing} setEditing={c.setEditing} onDone={focus} />}
      {c.people.length > 0 && c.draft && !isNote && <p className="qk-hint"><Icon name="person" size={14} />Com {c.people.map((p) => p.name).join(', ')}</p>}
      {c.contacts.length > 0 && <div className="qk-pills">{c.contacts.map((p) => <Pill key={p.id} icon="person" onClick={() => { c.link(p.id); focus() }}>É {p.name}?</Pill>)}</div>}
      {c.rest && <p className="qk-hint"><Icon name="right" size={14} />Depois: {c.rest}</p>}
      {c.warnings.map((w) => <p key={w} className="qk-hint" role="status"><Icon name="warning" size={14} />{w}</p>)}
      {c.error && <p className="qk-hint qk-err" role="alert"><Icon name="warning" size={14} />{c.error}</p>}
    </div>
  )

  const bar = (
    <div className="qk-bar">
      {empty ? before : <IconButton icon="close" label="Apagar" onClick={erase} />}
      <textarea
        ref={input}
        data-autofocus={inline ? undefined : ''}
        rows={1}
        aria-label="O que você quer registrar?"
        placeholder={isNote ? 'Escreva a nota…' : 'Gasto, tarefa, nota…'}
        autoComplete="off"
        enterKeyHint={isNote ? 'enter' : c.ready ? 'done' : 'go'}
        maxLength={5000}
        value={c.text}
        onChange={(e) => c.setText(e.target.value)}
        onKeyDown={(e) => {
          // Numa nota, Enter pula linha (Ctrl+Enter salva). Nos outros, Enter confirma e Shift+Enter pula linha.
          if (e.key !== 'Enter' || e.nativeEvent.isComposing || (isNote ? !(e.ctrlKey || e.metaKey) : e.shiftKey)) return
          e.preventDefault()
          enter()
        }}
      />
      {!c.draft && !single && <HoldToTalk onText={(said) => c.setText((t) => (t ? `${t} ${said}` : said))} fallback={voice && <IconButton icon="mic" label="Falar" onClick={() => void speak()} />} />}
      {(!voice || c.draft || single) && <IconButton type="submit" primary icon="check" label={c.saving ? 'Salvando…' : c.action ? 'Confirmar' : 'Salvar'} aria-busy={c.reading || c.saving || doing || undefined} disabled={!c.ready && !single} />}
    </div>
  )

  return (
    <form className={cx('qk-form', inline && 'qk-inline')} aria-label="Registrar" noValidate onSubmit={(e) => { e.preventDefault(); if (single) single(); else void c.save() }}>
      {inline ? <>{bar}{body}</> : <>{body}{bar}</>}
    </form>
  )
}
