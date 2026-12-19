import { useCallback, useMemo, useState } from 'react'
import type { PersonOption } from '../../../design'
import { kaguyaApi } from '../api'
import { safe, useLoad } from '../lib/useLoad'
import type { Person, WorkContext } from '../types'

// Minúsculas e sem acento, para buscar nomes sem se importar com isso.
const norm = (s: string) => s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '')
// Converte uma pessoa da Komi no formato do seletor de pessoas.
const opt = (p: Person): PersonOption => ({ id: p.id, name: p.name, avatar: p.avatar_url })

/**
 * O catálogo da Komi é carregado uma vez por abertura do painel e filtrado aqui (sem acento nem caixa).
 *
 * Com `space`, a BUSCA só sugere quem vale naquele espaço (pessoas "trabalho" e "ambos" no espaço Trabalho;
 * "pessoal" e "ambos" no Pessoal). `all` continua com todo mundo, para quem já está atribuído a uma tarefa
 * seguir com o nome aparecendo mesmo que mude de espaço.
 */
export function usePeople(space?: WorkContext) {
  const { state } = useLoad<Person[]>(() => safe(() => kaguyaApi.listPeople(), []), [])
  const [added, setAdded] = useState<Person[]>([]) // pessoas criadas agora, ainda fora do catálogo carregado
  // Catálogo completo (carregado + recém-criadas).
  const all = useMemo(() => [...(state.status === 'ok' ? state.data : []), ...added], [state, added])
  // Busca pessoas pelo nome (máx. 8), respeitando o espaço.
  const search = useCallback(
    (q: string) =>
      all
        .filter((p) => !space || (p.context ?? 'personal') === space || p.context === 'both')
        .filter((p) => norm(p.name).includes(norm(q)))
        .slice(0, 8)
        .map(opt),
    [all, space],
  )
  // Cadastra uma pessoa nova na Komi e a inclui na lista local.
  const create = useCallback(async (name: string) => {
    const p = await kaguyaApi.createPerson(name)
    setAdded((cur) => [...cur, p])
    return opt(p)
  }, [])
  return { all, search, create }
}
