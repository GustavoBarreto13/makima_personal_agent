// @vitest-environment jsdom
// Testes da tela da Maomao (spec 084): registro em poucos toques, tom sem culpa e sem meta de água.
import { afterEach, beforeAll, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { mockLayoutApis, mockMatchMedia } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'
import { MaomaoShell } from './MaomaoShell'

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), del: vi.fn() }))
vi.mock('../../lib/api', () => ({
  api: http,
  authFetch: vi.fn(),
  apiUrl: (p: string) => p,
}))
beforeAll(() => {
  mockMatchMedia(false)
  mockLayoutApis()
})
afterEach(() => {
  freezer = {
    items: [stock(11, 1, 'Arroz com brócolis', 'carboidrato', 6), stock(12, 2, 'Carne de panela com cenoura', 'proteina', 4), stock(13, 3, 'Caldo de frango morno', 'resgate', 1, true)],
    low_safe_alerts: [{ recipe_id: 3, name: 'Caldo de frango morno', portions: 1, message: 'Caldo de frango morno: só uma porção. Quando der, vale repor.' }],
  }
  cleanup()
  __resetToasts()
  localStorage.clear()
  vi.clearAllMocks()
})

const day = (over = {}) => ({
  day: '2026-12-18',
  daily_state: { gut_state: 'estavel' },
  violet_context: { available: false, emotions: [] },
  suggestions: { hide_heavy: false, highlight_rescue: false },
  meals: [],
  blocks_nourished: 0,
  symptoms: [],
  supplements: [{ id: 1, name: 'Vitamina D', dose_note: '', reminder_time: null, taken: false }],
  hydration: { total_ml: 1600, bottles: 2, label: '1,6 L' },
  ...over,
})

// Fatia 2: catálogo e freezer de exemplo (arroz e carne de panela com estoque; caldo seguro quase acabando).
const recipe = (over = {}) => ({
  id: 1, name: 'Arroz com brócolis', category: 'carboidrato', digestibility_tags: ['macia'], prep_energy: 'rapida',
  flavor_pref: '', texture_note: '', thaw_acceptance: 'otima', sensitive_adaptation: '', is_safe_food: false,
  is_lifesaver_kit: false, ingredients: [{ name: 'Arroz', qty: 2, unit: 'xícara' }, { name: 'Sal', qty: null, unit: '' }],
  steps: ['Cozinhar o arroz', 'Misturar o brócolis'], servings_base: 2, ...over,
})
const recipes = [
  recipe(),
  recipe({ id: 2, name: 'Carne de panela com cenoura', category: 'proteina', digestibility_tags: [] }),
  recipe({ id: 3, name: 'Caldo de frango morno', category: 'resgate', is_safe_food: true, sensitive_adaptation: 'Beba morno, devagar.' }),
]
const stock = (id: number, recipe_id: number, name: string, category: string, n: number, safe = false) => ({
  id, recipe_id, name, category, portions_available: n, low_threshold: 2, prepared_at: '2026-12-10', is_safe_food: safe, thaw_acceptance: 'otima',
})
let freezer = {
  items: [stock(11, 1, 'Arroz com brócolis', 'carboidrato', 6), stock(12, 2, 'Carne de panela com cenoura', 'proteina', 4), stock(13, 3, 'Caldo de frango morno', 'resgate', 1, true)],
  low_safe_alerts: [{ recipe_id: 3, name: 'Caldo de frango morno', portions: 1, message: 'Caldo de frango morno: só uma porção. Quando der, vale repor.' }],
}

function show(hash = '', data = day()) {
  http.get.mockImplementation(async (path: string) => {
    if (path.includes('/freezer')) return freezer
    if (path.includes('/recipes')) return { recipes }
    if (path.includes('/bottles')) return { bottles: [{ id: 7, name: 'Grande', volume_ml: 1000 }] }
    if (path.includes('/week')) return { days: [] }
    if (path.includes('/symptoms')) return { symptoms: [] }
    return data
  })
  http.post.mockResolvedValue({ status: 'ok' })
  http.put.mockResolvedValue({ status: 'ok' })
  http.patch.mockResolvedValue({ status: 'ok' })
  http.del.mockResolvedValue({ ok: true })
  render(
    <MemoryRouter initialEntries={['/maomao' + hash]}>
      <MaomaoShell />
    </MemoryRouter>,
  )
  return userEvent.setup()
}

it('mostra os 4 blocos e o total de água sem meta nem porcentagem', async () => {
  show()
  expect(await screen.findByText('Café da manhã')).toBeTruthy()
  expect(screen.getByText('Janta')).toBeTruthy()
  expect(screen.getByText('hoje: 1,6 L')).toBeTruthy()
  // Nada de linguagem de cobrança na tela.
  expect(document.body.textContent).not.toMatch(/meta|sequência|streak|falhou|esqueceu|%/i)
})

it('registra uma garrafa inteira com 1 toque', async () => {
  const user = show()
  await user.click(await screen.findByRole('button', { name: /Grande 1,0 L/ }))
  await waitFor(() =>
    expect(http.post).toHaveBeenCalledWith('/api/maomao/hydration', expect.objectContaining({ bottle_id: 7, quantity: 1 })),
  )
})

it('marca o suplemento como tomado em 1 toque', async () => {
  const user = show()
  await user.click(await screen.findByRole('button', { name: /Vitamina D/ }))
  await waitFor(() => expect(http.post).toHaveBeenCalledWith('/api/maomao/supplements/1/toggle', expect.anything()))
})

it('troca a fase do intestino e adapta a mensagem do dia', async () => {
  show('', day({ daily_state: { gut_state: 'crise' }, suggestions: { hide_heavy: true, highlight_rescue: true } }))
  expect(await screen.findByText(/Poucas garfadas já são cuidado/)).toBeTruthy()
})

it('registra uma refeição com poucas garfadas e conta como cuidado', async () => {
  const user = show()
  await user.click(await screen.findByText('Almoço'))
  await user.click(await screen.findByRole('button', { name: 'Só umas garfadas' }))
  await user.click(screen.getByRole('button', { name: 'Salvar' }))
  await waitFor(() =>
    expect(http.post).toHaveBeenCalledWith(
      '/api/maomao/meals',
      expect.objectContaining({ block: 'almoco', portion_eaten: 'poucas_garfadas' }),
    ),
  )
})

it('o sintoma não pede vínculo com refeição e só salva com algo marcado', async () => {
  const user = show()
  await user.click(await screen.findByRole('button', { name: /Registrar sintoma/ }))
  const salvar = await screen.findByRole('button', { name: 'Salvar' })
  expect((salvar as HTMLButtonElement).disabled).toBe(true)
  // O formulário de sintoma não tem escolha de bloco/prato: não há vínculo com refeição.
  const dialog = within(await screen.findByRole('dialog'))
  expect(dialog.queryByText('Qual bloco?')).toBeNull()
  expect(dialog.queryByText('O que era?')).toBeNull()
})

// ── Fatia 2: receitas, freezer, montador, Modo Cozinha e compras ─────────────

/** Vai para a sub-aba "Receitas" (o nome também existe na navegação, então busca dentro do grupo certo). */
const goRecipes = (user: ReturnType<typeof userEvent.setup>) =>
  user.click(within(screen.getByRole('group', { name: 'Freezer ou receitas' })).getByRole('button', { name: 'Receitas' }))

it('a aba Receitas mostra o freezer e ajusta -1 / +1 em 1 toque', async () => {
  const user = show('#receitas')
  expect(await screen.findByText('Carne de panela com cenoura')).toBeTruthy()
  await user.click(screen.getByRole('button', { name: 'Tirar uma porção de Carne de panela com cenoura' }))
  await waitFor(() => expect(http.patch).toHaveBeenCalledWith('/api/maomao/freezer/12', { delta: -1 }))
  await user.click(screen.getByRole('button', { name: 'Somar uma porção de Arroz com brócolis' }))
  await waitFor(() => expect(http.patch).toHaveBeenCalledWith('/api/maomao/freezer/11', { delta: 1 }))
  // Tom: aviso gentil de reposição, sem cobrança, meta ou sequência.
  expect(screen.getByText(/Quando der, vale repor/)).toBeTruthy()
  expect(document.body.textContent).not.toMatch(/meta|sequência|streak|falhou|esqueceu|proibid|culpa/i)
})

it('sem receitas, oferece carregar a base da nutri com 1 toque', async () => {
  http.get.mockImplementation(async (path: string) => (path.includes('/freezer') ? { items: [], low_safe_alerts: [] } : { recipes: [] }))
  http.post.mockResolvedValue({ status: 'ok', inserted: 22 })
  render(
    <MemoryRouter initialEntries={['/maomao#receitas']}>
      <MaomaoShell />
    </MemoryRouter>,
  )
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: /Carregar base da nutri/ }))
  await waitFor(() => expect(http.post).toHaveBeenCalledWith('/api/maomao/recipes/seed', {}))
})

it('o catálogo filtra por busca e destaca o Resgate de Apetite Zero', async () => {
  const user = show('#receitas')
  await screen.findByText('Carne de panela com cenoura')
  await goRecipes(user)
  expect(await screen.findByRole('heading', { name: 'Resgate de Apetite Zero' })).toBeTruthy()
  await user.type(screen.getByLabelText('Buscar receita'), 'carne')
  expect(screen.getByText('Carne de panela com cenoura')).toBeTruthy()
  expect(screen.queryByText('Arroz com brócolis')).toBeNull()
  await user.click(screen.getByRole('button', { name: 'Só seguras' }))
  expect(screen.queryByText('Carne de panela com cenoura')).toBeNull()
})

it('Hoje avisa com suavidade que a Comida Segura está acabando e leva a lista para a Nami', async () => {
  const user = show()
  expect(await screen.findByText(/só uma porção/)).toBeTruthy()
  http.post.mockResolvedValue({ items: [{ name: 'Caldo', qty: 1, unit: 'porção', source_recipes: ['Caldo de frango morno'], line: 'Caldo 1 porção' }], start_date: '', end_date: '' })
  await user.click(screen.getByRole('button', { name: 'Repor na Nami' }))
  await waitFor(() =>
    expect(http.post).toHaveBeenCalledWith('/api/maomao/shopping/preview', expect.objectContaining({ recipe_ids: [3], include_planned: false })),
  )
})

it('"Comi o planejado" confirma o bloco em 1 toque', async () => {
  const planned = { id: 41, day: '2026-12-18', block: 'almoco', status: 'planejado', title: 'Arroz + Carne', portion_eaten: null, photo_id: null, emotion_chips: [], digestive_feedback: null, notes: '', eaten_at: null, recipe_ids: [1, 2] }
  const user = show('', day({ meals: [planned] }))
  await user.click(await screen.findByRole('button', { name: 'Comi o planejado' }))
  await waitFor(() => expect(http.patch).toHaveBeenCalledWith('/api/maomao/meals/41', { status: 'consumido' }))
})

it('monta a marmita com 2 itens do freezer e registra com recipe_ids', async () => {
  const user = show()
  await user.click(await screen.findByText('Almoço'))
  await user.click(await screen.findByRole('button', { name: /Arroz com brócolis \(6x\)/ }))
  await user.click(screen.getByRole('button', { name: /Carne de panela com cenoura \(4x\)/ }))
  await user.click(screen.getByRole('button', { name: 'Comi agora' }))
  await waitFor(() =>
    expect(http.post).toHaveBeenCalledWith(
      '/api/maomao/meals',
      expect.objectContaining({ block: 'almoco', title: 'Arroz com brócolis + Carne de panela com cenoura', recipe_ids: [1, 2] }),
    ),
  )
  expect(http.post.mock.calls.find((c) => c[0] === '/api/maomao/meals')![1]).not.toHaveProperty('status')
})

it('o montador permite planejar o bloco em vez de comer agora', async () => {
  const user = show()
  await user.click(await screen.findByText('Janta'))
  await user.click(await screen.findByRole('button', { name: /Arroz com brócolis \(6x\)/ }))
  await user.click(screen.getByRole('button', { name: 'Planejar bloco' }))
  await waitFor(() => expect(http.post).toHaveBeenCalledWith('/api/maomao/meals', expect.objectContaining({ status: 'planejado', recipe_ids: [1] })))
})

it('o Modo Cozinha mostra a nota do Modo Sensível da receita', async () => {
  const user = show('#receitas')
  await screen.findByText('Carne de panela com cenoura')
  await goRecipes(user)
  // O Caldo (resgate) vem primeiro, na prateleira de Resgate de Apetite Zero.
  await user.click((await screen.findAllByRole('button', { name: 'Modo Cozinha' }))[0])
  expect(await screen.findByText(/Beba morno, devagar/)).toBeTruthy()
})

it('no Modo Cozinha 2x dobra a quantidade e dá para marcar os passos', async () => {
  const user = show('#receitas')
  await screen.findByText('Carne de panela com cenoura')
  await goRecipes(user)
  await user.type(screen.getByLabelText('Buscar receita'), 'arroz')
  await user.click(await screen.findByRole('button', { name: 'Modo Cozinha' }))
  expect(await screen.findByLabelText(/2 xícara Arroz/)).toBeTruthy()
  await user.click(screen.getByRole('button', { name: '2x' }))
  expect(screen.getByLabelText(/4 xícara Arroz/)).toBeTruthy()
  const passo = screen.getByLabelText(/Cozinhar o arroz/) as HTMLInputElement
  await user.click(passo)
  expect(passo.checked).toBe(true)
})

it('na lista de compras, marcar "Já tenho em casa" risca o item e só os não marcados vão para a Nami', async () => {
  const user = show('#receitas')
  http.post.mockImplementation(async (path: string) =>
    path.includes('/preview')
      ? { items: [
          { name: 'Arroz', qty: 2, unit: 'xícara', source_recipes: ['A'], line: 'Arroz 2 xícara' },
          { name: 'Cenoura', qty: 3, unit: 'unidade', source_recipes: ['A'], line: 'Cenoura 3 unidade' },
        ], start_date: '', end_date: '' }
      : { sent_count: 1, list_name: 'Mercado' },
  )
  await user.click(await screen.findByRole('button', { name: 'Lista na Nami' }))
  const arroz = (await screen.findByLabelText(/Arroz 2 xícara/)) as HTMLInputElement
  expect(arroz.checked).toBe(false)
  await user.click(arroz)
  expect(arroz.checked).toBe(true)
  await user.click(screen.getByRole('button', { name: /Enviar para a Nami \(1\)/ }))
  await waitFor(() => expect(http.post).toHaveBeenCalledWith('/api/maomao/shopping/send-nami', {
    items: [{ name: 'Cenoura', qty: 3, unit: 'unidade' }],
    list_name: 'Mercado',
  }))
})

it('a prévia aceita o payload mínimo (sem unit nem line) e envia unit vazia', async () => {
  const user = show('#receitas')
  http.post.mockImplementation(async (path: string) =>
    path.includes('/preview') ? { items: [{ name: 'Sal', qty: null, source_recipes: ['A'] }, { name: 'Arroz', qty: 2, source_recipes: ['A'] }] } : { sent_count: 2, list_name: 'Mercado' },
  )
  await user.click(await screen.findByRole('button', { name: 'Lista na Nami' }))
  expect(await screen.findByLabelText(/Arroz 2/)).toBeTruthy()
  await user.click(screen.getByRole('button', { name: /Enviar para a Nami \(2\)/ }))
  await waitFor(() => expect(http.post).toHaveBeenCalledWith('/api/maomao/shopping/send-nami', {
    items: [{ name: 'Sal', qty: null, unit: '' }, { name: 'Arroz', qty: 2, unit: '' }],
    list_name: 'Mercado',
  }))
})

it('erro na prévia mostra "Tentar de novo" e refaz a chamada', async () => {
  const user = show('#receitas')
  let calls = 0
  http.post.mockImplementation(async (path: string) => {
    if (!path.includes('/preview')) return {}
    calls += 1
    if (calls === 1) throw new Error('fora do ar')
    return { items: [{ name: 'Sal', qty: null, source_recipes: ['A'] }] }
  })
  await user.click(await screen.findByRole('button', { name: 'Lista na Nami' }))
  await user.click(await screen.findByRole('button', { name: 'Tentar de novo' }))
  expect(await screen.findByRole('checkbox', { name: /Sal/ })).toBeTruthy()
  expect(calls).toBe(2)
})

it('o montador mostra "Tentar de novo" se o freezer falha, sem esconder o registro manual', async () => {
  const user = show()
  const normal = http.get.getMockImplementation()!
  let falhar = true
  http.get.mockImplementation(async (path: string) => {
    if (path.includes('/freezer') && falhar) throw new Error('fora do ar')
    return normal(path)
  })
  await user.click(await screen.findByText('Almoço'))
  const dialog = within(await screen.findByRole('dialog'))
  await dialog.findByText(/Não consegui abrir o freezer/)
  expect(dialog.getByRole('button', { name: 'Salvar' })).toBeTruthy()
  falhar = false
  await user.click(dialog.getByRole('button', { name: 'Tentar de novo' }))
  expect(await dialog.findByRole('button', { name: /Arroz com brócolis \(6x\)/ })).toBeTruthy()
})

it('"Comi o planejado" continua visível mesmo com outro registro já consumido no bloco', async () => {
  const base = { day: '2026-12-18', block: 'almoco', portion_eaten: null, photo_id: null, emotion_chips: [], digestive_feedback: null, notes: '', eaten_at: null }
  const meals = [
    { ...base, id: 50, status: 'consumido', title: 'Caldo', portion_eaten: 'metade' },
    { ...base, id: 51, status: 'planejado', title: 'Arroz + Carne' },
  ]
  const user = show('', day({ meals }))
  await user.click(await screen.findByRole('button', { name: 'Comi o planejado' }))
  await waitFor(() => expect(http.patch).toHaveBeenCalledWith('/api/maomao/meals/51', { status: 'consumido' }))
})

it('com mais de 2 Comidas Seguras acabando, mostra +N e deixa expandir', async () => {
  freezer = { ...freezer, low_safe_alerts: [1, 2, 3, 4].map((n) => ({ recipe_id: n, name: `Seg ${n}`, portions: 1, message: `Seg ${n}: só uma porção.` })) }
  const user = show()
  await screen.findByText(/Seg 1/)
  expect(screen.queryByText(/Seg 3/)).toBeNull()
  await user.click(screen.getByRole('button', { name: /\+2 outras/ }))
  expect(screen.getByText(/Seg 4/)).toBeTruthy()
})

it('depois de gravar, Hoje recarrega sozinha (rev)', async () => {
  const user = show()
  await user.click(await screen.findByRole('button', { name: /Vitamina D/ }))
  const dayCalls = () => http.get.mock.calls.filter((c) => String(c[0]).includes('/day?')).length
  await waitFor(() => expect(dayCalls()).toBeGreaterThanOrEqual(2))
})

it('a importação recusa link e só habilita com texto da receita', async () => {
  const user = show('#receitas')
  await user.click(await screen.findByRole('button', { name: 'Importar texto' }))
  const area = await screen.findByLabelText('Texto da receita')
  await user.type(area, 'https://site.com/receita')
  expect((screen.getByRole('button', { name: 'Ler receita' }) as HTMLButtonElement).disabled).toBe(true)
  expect(screen.getByText(/Ainda não abro links/)).toBeTruthy()
})

it('combinação pronta do freezer registra o bloco com os dois itens em 1 toque', async () => {
  const user = show()
  await user.click(await screen.findByText('Almoço'))
  await user.click(await screen.findByRole('button', { name: 'Arroz com brócolis + Carne de panela com cenoura' }))
  await waitFor(() =>
    expect(http.post).toHaveBeenCalledWith('/api/maomao/meals', expect.objectContaining({ recipe_ids: [1, 2], title: 'Arroz com brócolis + Carne de panela com cenoura' })),
  )
})

it('congelar porções diferencia erro de lista vazia e oferece "Tentar de novo"', async () => {
  const user = show('#receitas')
  const normal = http.get.getMockImplementation()!
  let falhar = true
  http.get.mockImplementation(async (path: string) => {
    if (falhar && path.endsWith('/recipes')) throw new Error('fora do ar')
    return normal(path)
  })
  await user.click(await screen.findByRole('button', { name: 'Congelar porções' }))
  const dialog = within(await screen.findByRole('dialog'))
  await dialog.findByText(/Não consegui carregar as receitas/)
  expect(dialog.queryByText(/Ainda não há receitas/)).toBeNull()
  falhar = false
  await user.click(dialog.getByRole('button', { name: 'Tentar de novo' }))
  expect(await dialog.findByRole('option', { name: 'Arroz com brócolis' })).toBeTruthy()
})
