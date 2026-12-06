// Aviso entre os dois editores da MESMA nota de item na página do agente (spec 080, fatia 7c): o campo de seção
// (Resenha/Anotações) e a "Nota completa". Quando um grava, o outro recarrega em silêncio, para não gravar em cima de
// um texto velho (o servidor faria uma cópia de conflito). Só existe no navegador; sem estado global do React.

const NAME = 'kurisu:item-note-changed'

interface Detail { key: string; from: string }

const keyOf = (agent: string, type: string, id: string) => `${agent}/${type}/${id}`

/** Avisa que `from` gravou o texto da nota do item. */
export function announceItemNote(agent: string, type: string, id: string, from: string): void {
  window.dispatchEvent(new CustomEvent<Detail>(NAME, { detail: { key: keyOf(agent, type, id), from } }))
}

/** Escuta gravações da nota do item feitas por OUTRO editor (`self` não se ouve). Devolve a função que desliga. */
export function onItemNoteChanged(agent: string, type: string, id: string, self: string, fn: () => void): () => void {
  const key = keyOf(agent, type, id)
  const handler = (e: Event) => {
    const d = (e as CustomEvent<Detail>).detail
    if (d.key === key && d.from !== self) fn()
  }
  window.addEventListener(NAME, handler)
  return () => window.removeEventListener(NAME, handler)
}
