// Rascunho de um formulário: guarda o que está sendo escrito e oferece continuar na próxima vez.
//
// Pode haver mais de um rascunho do mesmo formulário (a pessoa começou outro sem mexer no primeiro). Eles ficam numa
// lista, o mais novo no fim, e cada formulário aberto só mexe no seu. Assim um rascunho nunca apaga o outro.

import { useEffect, useRef, useState } from 'react'
import { toast } from '../design'
import { clearDraft, readDraft, saveDraft } from './drafts'

/** Um rascunho guardado: `id` diz de qual formulário aberto ele veio. */
interface Kept<T> { id: string; value: T }

const listOf = <T,>(name: string): Kept<T>[] => {
  const saved = readDraft<Kept<T>[]>(name)
  return Array.isArray(saved) ? saved : []
}

/** Grava a lista e diz se ela ficou mesmo guardada (o aparelho pode estar sem espaço ou sem conta conhecida). */
function write<T>(name: string, list: Kept<T>[]): boolean {
  if (list.length) saveDraft(name, list)
  else clearDraft(name)
  return listOf(name).length === list.length
}

/** Acrescenta ou troca um rascunho, sem mexer nos outros. */
const put = <T,>(name: string, kept: Kept<T>): boolean => write(name, [...listOf<T>(name).filter((k) => k.id !== kept.id), kept])
const drop = (name: string, id: string): boolean => {
  const all = listOf(name)
  const rest = all.filter((k) => k.id !== id)
  return rest.length === all.length || write(name, rest)
}

/**
 * Liga um formulário ao rascunho dele.
 *
 * @param name - Nome do rascunho ('tarefa', 'lancamento'); `null` desliga (ex.: ao editar algo que já existe).
 * @param value - O que guardar agora; `null` quando não há nada escrito.
 * @param restore - Coloca um rascunho guardado de volta nos campos.
 */
export function useFormDraft<T>(name: string | null, value: T | null, restore: (value: T) => void) {
  const [offer, setOffer] = useState<Kept<T> | null>(() => (name ? (listOf<T>(name).at(-1) ?? null) : null))
  const id = useRef<string>('')
  if (!id.current) id.current = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`
  const finished = useRef(false) // já salvo ou descartado: nada mais é guardado por este formulário
  const [stored, setStored] = useState(false)

  // O texto (JSON) serve de comparação: só grava quando algo mudou de verdade.
  const json = name && value !== null ? JSON.stringify(value) : ''
  useEffect(() => {
    if (!name || finished.current) return
    if (json) setStored(put(name, { id: id.current, value: JSON.parse(json) as T }))
    else { drop(name, id.current); setStored(false) }
  }, [name, json])

  /** O formulário foi salvo de verdade: o rascunho dele não serve mais. */
  const done = () => { finished.current = true; if (name) drop(name, id.current) }

  /** Apaga um rascunho, com Desfazer. */
  const remove = (gone: Kept<T>) => {
    if (!name) return
    drop(name, gone.id)
    toast('Rascunho descartado.', {
      undo: () => {
        if (put(name, gone)) toast('Rascunho de volta. Ele aparece quando você abrir o formulário.')
        else toast('Não deu para recuperar o rascunho neste aparelho.', { tone: 'error' })
      },
    })
  }

  return {
    /** Rascunho de antes, para oferecer (`null` se não há). */
    offer: offer?.value ?? null,
    /** O que está escrito agora já está guardado no aparelho? Se não, fechar precisa perguntar. */
    stored,
    /** Continua o rascunho oferecido. O que já tinha sido escrito aqui vira outro rascunho, e não se perde. */
    resume: () => { if (offer) { id.current = offer.id; restore(offer.value); setOffer(null) } },
    /** Descarta o rascunho oferecido e segue com o formulário como está. */
    discardOffer: () => { if (offer) { remove(offer); setOffer(null) } },
    /** Descarta o que está escrito agora (quem chama fecha o formulário). */
    discard: () => { finished.current = true; if (value !== null) remove({ id: id.current, value }) },
    done,
  }
}
