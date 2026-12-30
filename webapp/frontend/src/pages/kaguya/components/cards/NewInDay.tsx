// O campo que abre ao tocar no "+" de um dia: escrever e teclar Enter cria a tarefa naquele dia. Esc desiste.

import { useState } from 'react'

interface Props {
  /** O dia por extenso, para o leitor de tela ("30 de dezembro"). */
  dayName: string
  /** Cria a tarefa; devolve false se não deu, e o texto continua no campo. */
  onCreate: (text: string) => Promise<boolean>
  onClose: () => void
}

export function NewInDay({ dayName, onCreate, onClose }: Props) {
  const [text, setText] = useState('')
  // Gravando: o campo trava, para um segundo Enter não criar a tarefa duas vezes.
  const [saving, setSaving] = useState(false)
  const submit = async () => {
    if (saving || !text.trim()) return
    setSaving(true)
    if (await onCreate(text)) onClose()
    else setSaving(false)
  }
  return (
    <input
      className="kc-new" autoFocus value={text} readOnly={saving} aria-label={`Nova tarefa em ${dayName}`} placeholder="Nova tarefa e Enter"
      onChange={(e) => setText(e.target.value)}
      // Sair do campo vazio fecha. Com texto, ele fica: nada do que foi escrito se perde.
      onBlur={() => { if (!text.trim()) onClose() }}
      onKeyDown={(e) => {
        // `isComposing` = o teclado ainda está montando uma letra com acento; esse Enter não é o de criar.
        if (e.key === 'Enter' && !e.nativeEvent.isComposing) { e.preventDefault(); void submit() }
        if (e.key === 'Escape') { e.stopPropagation(); onClose() }
      }}
    />
  )
}
