// Seleção de cards como no computador: um clique marca um, Shift + clique marca do último clicado até o atual.
import { useEffect, useRef, useState } from 'react'
import { fmtNumber, toast } from '../../../design'
import { cardsApi, type BrowserQuery } from './api/cardsApi'

const NONE: ReadonlySet<number> = new Set()

interface Options {
  query: BrowserQuery
  /** Muda a cada gravação ou Desfazer: a lista pode ter mudado. */
  stamp: string
  total: number
  /** Id do card de uma linha; vazio se a página dela ainda não carregou. */
  idAt: (index: number) => number | undefined
  /** Traz a lista de novo, quando ela já não é a mesma do servidor. */
  reload: () => void
  /** Seleção a retomar, ao voltar do editor. */
  initial?: ReadonlySet<number>
}

export function useSelection({ query, stamp, total, idAt, reload, initial = NONE }: Options) {
  const { q, mode, sort, order } = query
  const filter = JSON.stringify([q, mode, sort, order])
  const [picked, setPicked] = useState(initial)
  const [checking, setChecking] = useState(false)
  // Só o pedido mais recente vale: limpar ou trocar a busca descarta a resposta dos anteriores.
  const job = useRef(0)
  // Onde o intervalo começa, e o que já estava marcado antes dele. Assim o intervalo pode crescer, encolher e virar de lado.
  const start = useRef<{ index: number; id?: number; base: ReadonlySet<number> }>(undefined)
  const end = useRef(0) // outra ponta do intervalo, para as setas do teclado

  // A tela só carrega as linhas à vista. Para marcar além delas, o servidor manda todos os ids, na mesma ordem da lista.
  const saved = useRef<{ key: string; list: ReturnType<typeof cardsApi.browserIds> }>(undefined)
  function everyone() {
    const key = filter + stamp
    if (saved.current?.key !== key) {
      const list = cardsApi.browserIds({ q, mode, sort, order })
      list.catch(() => { if (saved.current?.list === list) saved.current = undefined }) // uma falha não fica guardada
      saved.current = { key, list }
    }
    return saved.current.list
  }
  /** Busca todos os ids e os entrega a `use`, se ninguém pediu outra coisa nesse meio-tempo. */
  async function fetchAll(use: (ids: number[], all: number) => void, failed: () => void) {
    const mine = ++job.current
    setChecking(true)
    try {
      const { ids, total: all } = await everyone()
      if (mine === job.current) use(ids, all)
    } catch { if (mine === job.current) failed() }
    finally { if (mine === job.current) setChecking(false) }
  }

  function clear() {
    job.current++
    setChecking(false)
    setPicked(NONE)
    start.current = undefined
  }
  // Outro filtro ou outra busca começa do zero: nada fica marcado sem aparecer na lista.
  const last = useRef({ filter, stamp })
  useEffect(() => {
    const before = last.current
    last.current = { filter, stamp }
    if (before.filter !== filter) return clear()
    if (before.stamp === stamp) return
    // Depois de uma mudança, um card pode ter saído da lista; ele sai da seleção também.
    start.current = undefined
    job.current++
    setChecking(false)
    if (picked.size) void fetchAll(ids => {
      const here = new Set(ids)
      setPicked(old => new Set([...old].filter(id => here.has(id))))
    }, clear)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter, stamp])

  /** Marca ou desmarca um card só. */
  function toggle(index: number) {
    const id = idAt(index)
    if (id === undefined) return
    const next = new Set(picked)
    if (!next.delete(id)) next.add(id)
    start.current = { index, id, base: next }
    end.current = index
    setPicked(next)
  }
  /** Marca do último clicado até este, para cima ou para baixo. */
  function extend(index: number) {
    const from = start.current
    if (!from) return toggle(index)
    end.current = index
    const [first, final] = [Math.min(from.index, index), Math.max(from.index, index)]
    const mark = (ids: number[]) => setPicked(new Set([...from.base, ...ids]))
    const loaded = Array.from({ length: final - first + 1 }, (_, i) => idAt(first + i))
    if (loaded.every(id => id !== undefined)) {
      job.current++
      setChecking(false)
      return mark(loaded)
    }
    void fetchAll(ids => {
      // Um card criado ou apagado em outro aparelho desloca as linhas. Se o que está na tela não bate com a lista
      // nova, o intervalo pegaria cards errados: nada é marcado, e a lista recarrega.
      const same = (at: number, id?: number) => id === undefined || at >= ids.length || ids[at] === id
      if (!same(from.index, from.id) || !loaded.every((id, i) => same(first + i, id))) {
        saved.current = undefined
        toast('A lista mudou em outro lugar. Atualizei; marque o intervalo de novo.')
        return reload()
      }
      mark(ids.slice(first, final + 1))
      if (ids.length <= final) toast(`Uma ação alcança até ${fmtNumber(ids.length)} cards. Marquei até aí.`)
    }, () => toast('Não foi possível marcar o intervalo. Tente de novo.'))
  }
  /** Shift + seta: leva a ponta do intervalo uma linha adiante e devolve a linha onde ela parou. */
  function step(by: 1 | -1, focused?: number) {
    if (!total) return
    if (!start.current) {
      const index = focused ?? 0
      start.current = { index, id: idAt(index), base: picked }
      end.current = index
    }
    const next = Math.max(0, Math.min(total - 1, end.current + by))
    extend(next)
    return next
  }
  /** Marca tudo que o filtro e a busca encontram, inclusive o que ainda não carregou. */
  const all = () => void fetchAll((ids, found) => {
    start.current = undefined
    setPicked(new Set(ids))
    if (found > ids.length) toast(`Selecionei os primeiros ${fmtNumber(ids.length)}, o limite de uma vez.`)
  }, () => toast('Não foi possível selecionar todos. Tente de novo.'))

  return { picked, checking, toggle, extend, step, all, clear }
}
