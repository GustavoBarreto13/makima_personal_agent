// Rascunho de um formulário: guarda o que está sendo escrito e oferece continuar na próxima vez.
//
// Pode haver mais de um rascunho do mesmo formulário (a pessoa começou outro sem mexer no primeiro). Eles ficam numa
// lista, o mais novo no fim, e cada formulário aberto só mexe no seu. Assim um rascunho nunca apaga o outro.
//
// Ao EDITAR algo que já existe, cada item tem a sua lista, e o rascunho guarda também como o item estava. Se ele mudou
// desde então (em outro aparelho, por exemplo), a faixa avisa antes de continuar.

import { useEffect, useRef, useState } from 'react'
import { toast, type DraftState } from '../design'
import { ApiError } from './api'
import { clearDraft, readDraft, saveDraft } from './drafts'

/** Um rascunho guardado: `id` diz de qual formulário aberto ele veio; `base`, como o item estava (só na edição). */
interface Kept<T> { id: string; value: T; base?: string }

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

/** Junta os textos escritos no formulário, para copiar. Datas, códigos e opções de lista ficam de fora. */
function textsOf(value: unknown): string[] {
  if (typeof value === 'string') return /\s|[À-ÿ]|^[A-Z]/.test(value.trim()) && !/^\d{4}-\d\d-\d\d/.test(value) ? [value.trim()] : []
  return value && typeof value === 'object' ? Object.values(value).flatMap(textsOf) : []
}

/** O item do formulário foi apagado enquanto a pessoa escrevia? */
const isGone = (e: unknown): boolean => (e instanceof ApiError && e.status === 404) || (e instanceof Error && /n[ãa]o (foi )?encontrad|not found/i.test(e.message))

/** Ajustes do rascunho. */
export interface FormDraftOptions<T> {
  /** Id do item em edição (nada = criando). Cada item guarda o seu rascunho. */
  item?: string | number | null
  /** Criando algo dentro de outra coisa (um lugar nesta viagem): separa os rascunhos sem comparar versões. */
  within?: string | number
  /** Como chamar o rascunho na faixa. Em telas privadas, não use o que a pessoa escreveu. */
  title?: (value: T) => string
  /** O formulário já abriu com algo que a pessoa escreveu (na linha rápida, por exemplo): isso também é guardado. */
  seeded?: boolean
}

/**
 * Liga um formulário ao rascunho dele. O resultado vai na propriedade `draft` do `Modal`.
 *
 * O que os campos tinham na primeira vez conta como "nada escrito": só o que mudou depois disso é guardado.
 *
 * @param name - Nome do rascunho ('tarefa', 'lancamento').
 * @param value - O que guardar agora; `null` quando não há nada para guardar.
 * @param restore - Coloca um rascunho guardado de volta nos campos.
 * @param options - Item em edição e como chamar o rascunho.
 */
export function useFormDraft<T>(name: string, value: T | null, restore: (value: T) => void, { item, within, title, seeded }: FormDraftOptions<T> = {}) {
  const versioned = item !== undefined && item !== null
  const place = within === undefined ? name : `${name}@${within}`
  const key = versioned ? `${place}#${item}` : place
  // O texto (JSON) serve de comparação: só grava quando algo mudou de verdade.
  const now = value === null ? '' : JSON.stringify(value)
  const base = useRef(seeded ? '' : now).current
  const json = now === base ? '' : now
  // Rascunho igual ao que já está salvo não tem o que oferecer.
  const [offer, setOffer] = useState<Kept<T> | null>(() => {
    const last = listOf<T>(key).at(-1) ?? null
    return last && JSON.stringify(last.value) !== base ? last : null
  })
  const id = useRef<string>('')
  if (!id.current) id.current = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`
  const finished = useRef(false) // já salvo ou descartado: nada mais é guardado por este formulário
  const [stored, setStored] = useState(false)
  const [gone, setGone] = useState(false)

  useEffect(() => {
    if (finished.current) return
    if (json) setStored(put(key, { id: id.current, value: JSON.parse(json) as T, ...(versioned ? { base } : {}) }))
    else { drop(key, id.current); setStored(false) }
  }, [key, json, base, versioned])

  /** O formulário foi salvo de verdade: o rascunho dele não serve mais. */
  const done = () => { finished.current = true; drop(key, id.current) }

  /** Apaga um rascunho, com Desfazer. */
  const remove = (old: Kept<T>) => {
    drop(key, old.id)
    toast('Rascunho descartado.', {
      undo: () => {
        if (put(key, old)) toast('Rascunho de volta. Ele aparece quando você abrir o formulário.')
        else toast('Não deu para recuperar o rascunho neste aparelho.', { tone: 'error' })
      },
    })
  }

  const draft: DraftState = {
    offer: offer ? title?.(offer.value) || 'um rascunho' : null,
    changed: !!offer?.base && offer.base !== base,
    written: json !== '',
    stored,
    gone,
    resume: () => { if (offer) { id.current = offer.id; restore(offer.value); setOffer(null) } },
    discardOffer: () => { if (offer) { remove(offer); setOffer(null) } },
    discard: () => { finished.current = true; if (json) remove({ id: id.current, value: JSON.parse(json) as T, ...(versioned ? { base } : {}) }) },
    copy: () => {
      void navigator.clipboard.writeText(textsOf(value).join('\n'))
        .then(() => toast('Texto copiado.', { tone: 'success' }))
        .catch(() => toast('Não deu para copiar. O texto continua no formulário.', { tone: 'error' }))
    },
  }
  /** Salvar falhou: se o item não existe mais, a janela avisa e oferece copiar o texto. */
  const failed = (e: unknown) => { if (versioned && isGone(e)) setGone(true) }
  return {
    ...draft,
    done,
    failed,
    /** Embrulha a ação de salvar: deu certo, o rascunho sai; deu errado, ele fica. */
    saving: <R,>(action: () => Promise<R>) => async (): Promise<R> => {
      try { const result = await action(); done(); return result } catch (e) { failed(e); throw e }
    },
  }
}
