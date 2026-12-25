// Campo de registro: escreve, confere e salva. É a "Barra" do painel Registrar e também o campo do Hoje.
// No painel a barra fica embaixo, colada no teclado, e a conferência em cima; no Hoje (`inline`) é o contrário.

import { useRef, type ReactNode } from 'react'
import { Icon, IconButton, cx, toast } from '../design'
import { useVoiceProvider } from '../design/headless/voice'
import { askInChat } from './actions'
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
const CHOICE_ICON = { expense: 'expense', income: 'income', task: 'task', note: 'notebook', open: 'right', chat: 'journal' } as const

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

  const pick = (choice: Choice) => {
    if (choice.kind === 'chat') { askInChat(c.text.trim()); c.reset(); onLeave('/#conversar') }
    else if (choice.kind === 'open') onLeave(choice.href!)
    else { c.patch({ kind: choice.kind }); focus() }
  }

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

  const body = (
    <div className="qk-top">
      {empty && children?.((kind) => { c.patch({ kind }); focus() })}
      {empty && inline && <div className="qk-pills qk-examples" aria-label="Exemplos">{EXAMPLES.map((ex) => <Pill key={ex} onClick={() => { c.setText(ex); focus() }}>{ex}</Pill>)}</div>}
      {c.question && <Question text={ask(c.question, c.offline)} choices={c.question.choices} onPick={pick} />}
      {c.draft && <Review draft={c.draft} patch={c.patch} options={c.options} editing={c.editing} setEditing={c.setEditing} onDone={focus} />}
      {c.people.length > 0 && c.draft && !isNote && <p className="qk-hint"><Icon name="person" size={14} />Com {c.people.map((p) => p.name).join(', ')}</p>}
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
          c.enter()
        }}
      />
      {voice && !c.draft && <IconButton icon="mic" label="Falar" onClick={() => void speak()} />}
      {(!voice || c.draft) && <IconButton type="submit" primary icon="check" label={c.saving ? 'Salvando…' : 'Salvar'} aria-busy={c.reading || c.saving || undefined} disabled={!c.ready} />}
    </div>
  )

  return (
    <form className={cx('qk-form', inline && 'qk-inline')} aria-label="Registrar" noValidate onSubmit={(e) => { e.preventDefault(); void c.save() }}>
      {inline ? <>{bar}{body}</> : <>{body}{bar}</>}
    </form>
  )
}
