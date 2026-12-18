// Pessoas da Komi para a Futaba: busca, cadastro e a regra de desambiguação do nome digitado
// na captura rápida (`+Ana`). A Komi é a dona da identidade; a Futaba só guarda o id do vínculo.
import type { PersonOption } from '../../design'
import { komiApi } from '../komi/komiApi'

/** Busca pessoas na Komi por nome, apelido ou prefixo. */
export async function searchPeople(q: string): Promise<PersonOption[]> {
  const r = await komiApi.search(q)
  return (r.matches ?? []).map((p) => ({ id: p.id, name: p.name, hint: p.relationship || undefined }))
}

/** Cadastra uma pessoa nova na Komi e devolve como opção do seletor. */
export async function createPerson(name: string): Promise<PersonOption> {
  const r = await komiApi.create({ name: name.trim() })
  return { id: r.id, name: name.trim() }
}

/** Resultado de resolver um nome digitado: nenhuma, uma ou várias pessoas parecidas. */
export type Resolution = { name: string; match: 'none' | 'one' | 'many'; people: PersonOption[] }

/**
 * Resolve um nome na Komi. Um nome exato (sem caixa) que bate com uma só pessoa vale como "uma",
 * mesmo que o prefixo traga outras (ex.: "Ana" com "Ana" e "Ana Lima" → a "Ana").
 */
export function classify(name: string, found: PersonOption[]): Resolution {
  const exact = found.filter((p) => p.name.trim().toLowerCase() === name.trim().toLowerCase())
  const people = exact.length === 1 ? exact : found
  return { name, match: people.length === 0 ? 'none' : people.length === 1 ? 'one' : 'many', people }
}

/** Resolve todos os nomes de uma vez (um pedido por nome). */
export async function resolveNames(names: string[], search = searchPeople): Promise<Resolution[]> {
  return Promise.all(names.map(async (n) => classify(n, await search(n))))
}
