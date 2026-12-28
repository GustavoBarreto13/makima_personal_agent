// Teste de contrato dos wrappers de API da Mai (maiApi) e do Yato (yatoApi).
//
// Chama CADA método do wrapper com argumentos de mentira e confere que ele faz exatamente uma requisição
// HTTP, com o verbo certo, para um caminho dentro do prefixo do domínio e sem pedaços "undefined".
// Assim, um método novo que alguém esquecer de apontar para a rota certa quebra aqui antes de chegar ao usuário.
// O cliente HTTP base (`lib/api`) é simulado — nenhuma rede é usada.

import { beforeEach, describe, expect, it, vi } from 'vitest'

// vi.hoisted garante que o dublê exista antes de os módulos serem importados.
const http = vi.hoisted(() => {
  const resposta = () => vi.fn(async () => ({}))
  return { get: resposta(), post: resposta(), put: resposta(), patch: resposta(), del: resposta() }
})
vi.mock('../lib/api', () => ({ api: http }))

import { maiApi } from './mai/maiApi'
import { yatoApi } from './yato/yatoApi'

const VERBOS = ['get', 'post', 'put', 'patch', 'del'] as const

/** Zera os dublês e devolve todas as chamadas feitas desde então, como [verbo, caminho]. */
function chamadas(): Array<[string, string]> {
  const out: Array<[string, string]> = []
  for (const verbo of VERBOS) {
    for (const call of http[verbo].mock.calls as unknown as unknown[][]) out.push([verbo, String(call[0])])
  }
  return out
}

beforeEach(() => {
  for (const verbo of VERBOS) http[verbo].mockClear()
})

// Métodos cujo argumento obrigatório é um objeto com campos próprios (o 'x' genérico não serve).
const ARGUMENTOS_ESPECIAIS: Record<string, unknown[]> = {
  getComfort: [{ hours: 6 }],
}

/** Executa o método com tantos argumentos de mentira quantos ele declara. */
async function chamar(nome: string, metodo: (...args: unknown[]) => unknown): Promise<void> {
  const args = ARGUMENTOS_ESPECIAIS[nome] ?? Array.from({ length: metodo.length }, () => 'x')
  try {
    await metodo(...args)
  } catch {
    // O wrapper pode tropeçar ao processar a resposta vazia ({}); o que importa é a requisição feita.
  }
}

describe.each([
  ['maiApi', maiApi, '/api/series'],
  ['yatoApi', yatoApi, '/api/travel'],
] as const)('%s', (_nome, objeto, prefixo) => {
  const metodos = Object.entries(objeto as Record<string, unknown>)
    .filter(([, v]) => typeof v === 'function') as Array<[string, (...a: unknown[]) => unknown]>

  it('tem métodos para testar', () => {
    expect(metodos.length).toBeGreaterThan(5)
  })

  it.each(metodos)('%s faz exatamente uma requisição, para o prefixo certo e sem "undefined"', async (nome, fn) => {
    await chamar(nome, fn)
    const feitas = chamadas()
    expect(feitas).toHaveLength(1)
    const [verbo, caminho] = feitas[0]
    expect(VERBOS).toContain(verbo)
    expect(caminho.startsWith(prefixo)).toBe(true)
    expect(caminho).not.toContain('undefined')
    expect(caminho).not.toContain('//')
  })
})

describe('detalhes que o contrato genérico não pega', () => {
  it('maiApi.search codifica o texto da busca na URL', async () => {
    await maiApi.search('a b&c')
    expect(http.get).toHaveBeenCalledWith('/api/series/search?q=a%20b%26c')
  })

  it('maiApi.undo devolve ao servidor o que a gravação guardou', async () => {
    await maiApi.undo('s1', { previous: { fields: {} }, updated_at: '2026-12-27T10:00:00Z' })
    expect(http.post).toHaveBeenCalledWith('/api/series/s1/undo', { previous: { fields: {} }, expected_updated_at: '2026-12-27T10:00:00Z' })
  })

  it('maiApi.setEpisode manda { watched } no corpo', async () => {
    await maiApi.setEpisode('s1', 2, 5, true)
    expect(http.patch).toHaveBeenCalledWith('/api/series/s1/episodes/2/5', { watched: true })
  })

  it('yatoApi.getDossier codifica UF e cidade (acentos e espaços)', async () => {
    await yatoApi.getDossier('SP', 'São José')
    expect(http.get).toHaveBeenCalledWith('/api/travel/dossiers/SP/S%C3%A3o%20Jos%C3%A9')
  })

  it('yatoApi.listTrips só põe na URL os parâmetros informados', async () => {
    await yatoApi.listTrips()
    await yatoApi.listTrips({ status: 'planejada', limit: 5 })
    expect((http.get.mock.calls as unknown[][]).map(c => c[0])).toEqual([
      '/api/travel/trips', '/api/travel/trips?status=planejada&limit=5',
    ])
  })

  it('yatoApi.createTrip devolve a viagem já desembrulhada da resposta do backend', async () => {
    http.post.mockResolvedValueOnce({ status: 'ok', trip: { id: 't1' } })
    const viagem = await yatoApi.createTrip({ city: 'Gramado', state_uf: 'RS', start_date: '2026-12-01', end_date: '2026-12-05' })
    expect(viagem).toEqual({ id: 't1' })
  })
})
