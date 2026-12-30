// @vitest-environment jsdom
// Testes da tela da Maomao (spec 084): registro em poucos toques, tom sem culpa e sem meta de água.
import * as exportStore from '../../media/exportStore'
import { afterEach, beforeAll, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { mockLayoutApis, mockMatchMedia } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'
import { MaomaoShell } from './MaomaoShell'

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), del: vi.fn() }))
// O jsdom não sabe redesenhar imagens.
vi.mock('../../media/prepareImage', () => ({ cleanImage: async (f: File) => f }))
vi.mock('../../lib/api', () => ({
  api: http,
  authFetch: vi.fn(),
  apiUrl: (p: string) => p,
}))
beforeAll(() => {
  Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:x'), revokeObjectURL: vi.fn() })
  mockMatchMedia(false)
  mockLayoutApis()
})
afterEach(() => {
  freezer = {
    items: [stock(11, 1, 'Arroz com brócolis', 'carboidrato', 6), stock(12, 2, 'Carne de panela com cenoura', 'proteina', 4), stock(13, 3, 'Caldo de frango morno', 'resgate', 1, true)],
    low_safe_alerts: [{ recipe_id: 3, name: 'Caldo de frango morno', portions: 1, message: 'Caldo de frango morno: só uma porção. Quando der, vale repor.' }],
  }
  experiments = { active_experiment: null, recent: [] }
  statsData = stats()
  weekDays = []
  symptomRows = []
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

// Fatia 3: respostas de exemplo (mutáveis para cada teste).
const support = (situacao: string) => ({
  breathing_steps: [{ seconds: 4, text: 'Inspire devagar pelo nariz' }, { seconds: 11, text: 'Solte o ar bem lento' }],
  breathing_total_seconds: 60,
  three_bites_prompt: 'Regra das 3 colheradas: experimente só 3 colheradas pequenas.',
  rescue_options: [{ id: 3, name: 'Caldo de frango morno', texture_note: 'Líquido e leve' }, { id: null, name: 'Fruta macia amassada' }],
  ...(situacao === 'bloqueio' ? {} : {
    welcome_message: 'Tudo bem. Hoje foi um dia mais difícil.',
    recovery_24h: [{ when: 'Agora', text: 'Pequenos goles de água morna.' }, { when: 'Até amanhã', text: 'Descansar também faz parte.' }],
  }),
})
const experiment = (over = {}) => ({
  id: 5, title: 'Comer algo leve ao acordar', hypothesis: 'Talvez ajude no apetite', why: null, action: 'Uma fruta ao acordar', start_date: '2026-12-15',
  end_date: '2026-12-21', status: 'active', verdict: null, review: null, periods_done: 2, logged_current: false, days_remaining: 3, ...over,
})
let experiments: { active_experiment: unknown; recent: unknown[] } = { active_experiment: null, recent: [] }
const stats = (over = {}) => ({
  start: '2026-11-19', end: '2026-12-18', days: 30,
  top_safe_foods: [{ title: 'Arroz com frango', times: 4, confirmed_count: 2, consumed_count: 2 }],
  gentle_thermometer: { days_in_period: 30, days_with_care: 12, blocks_nourished: 31, message: 'Você se cuidou com alimento em 12 dos últimos 30 dias. Qualquer porção conta.' },
  appetite_windows: [{ window: 'Manhã', count: 2 }, { window: 'Almoço', count: 9 }, { window: 'Tarde', count: 0 }, { window: 'Noite', count: 5 }],
  multifactor_timeline: [
    { day: '2026-12-17', gut_state: 'crise', sleep_quality: 1, stress_level: 3, fatigue_level: 3, violet_emotions: ['Ansiedade'], violet: [{ name: 'Ansiedade', intensity: 8 }], frequencia_max: 3, consistencias: ['liquida'], has_symptoms: true, blocks_nourished: 1, confounded: true, note: 'Dia com outros fatores.' },
  ],
  supplement_summary: 'Suplementos registrados em 12 dos últimos 30 dias.',
  hydration_daily_ml: [{ day: '2026-12-17', total_ml: 1500 }],
  weight_series: [{ day: '2026-12-10', weight_kg: 70.5 }],
  ...over,
})
let statsData: ReturnType<typeof stats> = stats()
let weekDays: unknown[] = []
let symptomRows: unknown[] = []

/** Abre o formulário de um bloco pelo botão do cartão (ex.: Registrar, Planejar). */
const openBlock = (user: ReturnType<typeof userEvent.setup>, block: string, action = 'Registrar') =>
  screen.findByRole('article', { name: block }).then((card) => user.click(within(card).getByRole('button', { name: action })))

function show(hash = '', data = day()) {
  http.get.mockImplementation(async (path: string) => {
    if (path.includes('/experiments')) return experiments
    if (path.includes('/support/difficult-meal')) return support(new URLSearchParams(path.split('?')[1]).get('situacao') ?? 'bloqueio')
    if (path.includes('/stats')) return statsData
    if (path.includes('/report')) return { markdown: '# Relatório para consulta — últimos 30 dias\n\n## Top Safe Foods' }
    if (path.includes('/freezer')) return freezer
    if (path.includes('/recipes')) return { recipes }
    if (path.includes('/bottles')) return { bottles: [{ id: 7, name: 'Grande', volume_ml: 1000 }] }
    if (path.includes('/week')) return { days: weekDays }
    if (path.includes('/symptoms')) return { symptoms: symptomRows }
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
  expect(screen.getByText('Água e líquidos').closest('section')?.querySelector('.mm-total')?.textContent).toBe('1,6 L')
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
  await user.click(await screen.findByRole('button', { name: 'Vitamina D' }))
  await waitFor(() => expect(http.post).toHaveBeenCalledWith('/api/maomao/supplements/1/toggle', expect.anything()))
})

it('troca a fase do intestino e adapta a mensagem do dia', async () => {
  show('', day({ daily_state: { gut_state: 'crise' }, suggestions: { hide_heavy: true, highlight_rescue: true } }))
  expect(await screen.findByText(/Poucas garfadas já são cuidado/)).toBeTruthy()
})

it('registra uma refeição com poucas garfadas e conta como cuidado', async () => {
  const user = show()
  await openBlock(user, 'Almoço')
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

it('o resumo do freezer distingue uma porção de várias', async () => {
  const previous = freezer
  try {
    freezer = { ...freezer, items: [stock(1, 1, 'Arroz', 'carboidrato', 1), stock(2, 2, 'Carne', 'proteina', 3)] }
    show('#receitas')
    const summary = await screen.findByRole('group', { name: 'Porções disponíveis' })
    expect(within(summary).getByText('porção').parentElement?.textContent).toBe('1 porção')
    expect(summary.textContent).toContain('3 porções')
    expect(screen.getByLabelText('1 porção')).toBeTruthy()
  } finally {
    freezer = previous
  }
})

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
    <MemoryRouter initialEntries={['/maomao/receitas']}>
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
  await user.click(screen.getByRole('button', { name: 'Filtros' }))
  // Opção que não traria nada fica escondida: sem a busca, "Só seguras" volta a aparecer.
  await user.clear(screen.getByLabelText('Buscar receita'))
  await user.click(screen.getByRole('checkbox', { name: /^Só seguras/ }))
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
  await openBlock(user, 'Almoço')
  await user.click(await within(await screen.findByRole('dialog')).findByRole('button', { name: 'Montar com o freezer' }))
  await user.click(await screen.findByRole('button', { name: /Arroz com brócolis \(6x\)/ }))
  await user.click(screen.getByRole('button', { name: /Carne de panela com cenoura \(4x\)/ }))
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Salvar' }))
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
  await openBlock(user, 'Janta', 'Planejar')
  await user.click(await within(await screen.findByRole('dialog')).findByRole('button', { name: 'Montar com o freezer' }))
  await user.click(await screen.findByRole('button', { name: /Arroz com brócolis \(6x\)/ }))
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Planejar' }))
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

it('a lista formata frações, converte kg abaixo de 1 e usa a linha pronta só sem quantidade', async () => {
  const user = show('#receitas')
  http.post.mockResolvedValue({ items: [
    { name: 'Sal', qty: 0.25, unit: 'colher', line: 'Sal 0.25 colher' },
    { name: 'Arroz', qty: 0.125, unit: 'kg', line: 'Arroz 0.125 kg' },
    { name: 'Leite', qty: 2 / 3, unit: 'xícara' },
    { name: 'Batata', qty: 1, unit: 'kg' },
    { name: 'Salsa', qty: null, line: 'Salsa a gosto' },
  ] })
  await user.click(await screen.findByRole('button', { name: 'Lista na Nami' }))
  for (const name of [/Sal 0,25 colher/, /Arroz 125 g/, /Leite 0,67 xícara/, /Batata 1 kg/, /Salsa a gosto/]) {
    expect(await screen.findByRole('checkbox', { name })).toBeTruthy()
  }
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
  await openBlock(user, 'Almoço')
  const dialog = within(await screen.findByRole('dialog'))
  await user.click(await dialog.findByRole('button', { name: 'Montar com o freezer' }))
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
  await user.click(await screen.findByRole('button', { name: 'Vitamina D' }))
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
  await openBlock(user, 'Almoço')
  await user.click(await within(await screen.findByRole('dialog')).findByRole('button', { name: 'Montar com o freezer' }))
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


// ── Fatia 3 ──────────────────────────────────────────────────────────────────

const FORBIDDEN = /streak|sequência|esqueceu|adiou|falhou|falha|proibid|culpa|dias seguidos|%/i

it('"Tá difícil comer agora" abre o apoio com 3 colheradas e 2 resgates, e registra um resgate em 1 toque', async () => {
  const user = show()
  await user.click(await screen.findByRole('button', { name: /Tá difícil comer agora/ }))
  expect(await screen.findByText(/experimente só 3 colheradas/)).toBeTruthy()
  expect(screen.getByText('2. Regra das 3 colheradas')).toBeTruthy()
  expect(screen.getByText('Caldo de frango morno')).toBeTruthy()
  expect(screen.getByText('Fruta macia amassada')).toBeTruthy()
  // Em "travei", ainda não há plano de 24h.
  expect(screen.queryByText(/próximas 24h/)).toBeNull()
  expect(screen.getByRole('button', { name: 'Registrar resgate: Fruta macia amassada' })).toBeTruthy()
  await user.click(screen.getByRole('button', { name: 'Registrar resgate: Caldo de frango morno' }))
  await waitFor(() =>
    expect(http.post).toHaveBeenCalledWith(
      '/api/maomao/meals',
      expect.objectContaining({ status: 'resgate', title: 'Caldo de frango morno', recipe_ids: [3], portion_eaten: 'poucas_garfadas' }),
    ),
  )
})

it('nas situações de mal-estar e de não ter comido mostra acolhimento e o plano suave de 24h', async () => {
  const user = show()
  await user.click(await screen.findByRole('button', { name: /Tá difícil comer agora/ }))
  await screen.findByText(/experimente só 3 colheradas/)
  for (const nome of ['Comi algo que me fez mal', 'Não consegui comer']) {
    await user.click(screen.getByRole('button', { name: nome }))
    expect(await screen.findByText(/Plano suave das próximas 24h/)).toBeTruthy()
    expect(screen.getByText(/Tudo bem\. Hoje foi um dia mais difícil/)).toBeTruthy()
    expect(document.body.textContent).not.toMatch(FORBIDDEN)
  }
  expect(http.get).toHaveBeenCalledWith(expect.stringContaining('situacao=nao_consegui_comer'))
})

it('o timer de respiração inicia, pausa e reinicia', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  try {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    show()
    await user.click(await screen.findByRole('button', { name: /Tá difícil comer agora/ }))
    await user.click(await screen.findByRole('button', { name: 'Iniciar respiração' }))
    await vi.advanceTimersByTimeAsync(5000)
    const restante = () => Number(screen.getByRole('timer').textContent?.replace('s', ''))
    await waitFor(() => expect(restante()).toBeLessThanOrEqual(55))
    await user.click(screen.getByRole('button', { name: 'Pausar' }))
    const parado = restante()
    await vi.advanceTimersByTimeAsync(3000)
    expect(restante()).toBe(parado)
    await user.click(screen.getByRole('button', { name: 'Reiniciar' }))
    expect(restante()).toBe(60)
  } finally {
    vi.useRealTimers()
  }
})

it('em dia de crise o botão de apoio fica em destaque suave, sem cor de alerta', async () => {
  show('', day({ daily_state: { gut_state: 'crise' }, suggestions: { hide_heavy: true, highlight_rescue: true } }))
  const botao = await screen.findByRole('button', { name: /Tá difícil comer agora/ })
  expect(botao.className).toMatch(/primary/)
  expect(botao.className).not.toMatch(/danger/)
})

it('experimento semanal: convida a criar e envia título, ação e 7 dias', async () => {
  const user = show()
  await user.click(await screen.findByRole('button', { name: /Novo experimento/ }))
  await user.type(await screen.findByLabelText('O que você quer experimentar?'), 'Comer algo leve ao acordar')
  await user.type(screen.getByLabelText('Ação mínima de cada dia'), 'Uma fruta')
  await user.click(screen.getByRole('button', { name: 'Criar' }))
  await waitFor(() =>
    expect(http.post).toHaveBeenCalledWith('/api/maomao/experiments', { title: 'Comer algo leve ao acordar', hypothesis: '', action: 'Uma fruta', days: 7 }),
  )
})

it('experimento ativo: "Fiz hoje" em 1 toque e revisão com veredito acolhedor', async () => {
  experiments = { active_experiment: experiment(), recent: [] }
  const user = show()
  expect(await screen.findByText('Comer algo leve ao acordar')).toBeTruthy()
  expect(screen.getByText('Talvez ajude no apetite')).toBeTruthy()
  expect(screen.getByText('Ação mínima: Uma fruta ao acordar')).toBeTruthy()
  await user.click(screen.getByRole('button', { name: 'Fiz hoje' }))
  await waitFor(() => expect(http.post).toHaveBeenCalledWith('/api/maomao/experiments/5/log', { outcome: 'fiz' }))

  await user.click(await screen.findByRole('button', { name: 'Revisar' }))
  await user.click(await screen.findByRole('button', { name: 'Adaptar' }))
  await user.type(screen.getByLabelText(/O que você percebeu/), 'Ajudou nas manhãs')
  await user.click(screen.getByRole('button', { name: 'Concluir' }))
  await waitFor(() => expect(http.post).toHaveBeenCalledWith('/api/maomao/experiments/5/review', { verdict: 'pivot', review: 'Ajudou nas manhãs' }))
})

it('falha ao carregar o experimento não derruba o resto da tela Hoje', async () => {
  const user = show()
  http.get.mockImplementation(async (path: string) => {
    if (path.includes('/experiments')) throw new Error('fora do ar')
    if (path.includes('/freezer')) return freezer
    if (path.includes('/bottles')) return { bottles: [] }
    return day()
  })
  cleanup()
  render(<MemoryRouter initialEntries={['/maomao']}><MaomaoShell /></MemoryRouter>)
  expect(await screen.findByText('Café da manhã')).toBeTruthy()
  expect(await screen.findByText('Não consegui carregar o experimento')).toBeTruthy()
  expect(screen.getAllByRole('button', { name: 'Tentar de novo' }).length).toBeGreaterThan(0)
  void user
})

it('Padrões: termômetro gentil, top safe foods, apetite, anti-fobia, hidratação, peso e suplementos sem %', async () => {
  experiments = { active_experiment: null, recent: [experiment({ id: 4, status: 'completed', verdict: 'persist', review: 'Ajudou' })] }
  show('#padroes')
  expect(await screen.findByText('Termômetro Gentil de Nutrição')).toBeTruthy()
  expect(screen.getByText(/Você se cuidou com alimento em 12/)).toBeTruthy()
  expect(screen.getByText(/Arroz com frango · caiu bem 2× · comido sem avaliação 2×/)).toBeTruthy()
  expect(screen.getByText('Almoço')).toBeTruthy()
  // Faixa sem registro não aparece como "zero" cobrado.
  expect(screen.queryByText('Tarde')).toBeNull()
  // Linha do tempo: fase, sono, estresse, cansaço e Violet sempre visíveis, e o aviso anti-fobia.
  expect(screen.getByText(/não aponta nenhum alimento como causa/)).toBeTruthy()
  expect(screen.getByText(/sono ruim · estresse alto · cansaço alto · Violet: Ansiedade \(8\) · 3x ao banheiro · consistência liquida/)).toBeTruthy()
  // Hidratação e peso neutros; suplementação só descritiva.
  expect(screen.getByText('Média de 1,5 L nos dias com registro.')).toBeTruthy()
  expect(screen.getByText('1,5 L').parentElement?.textContent).toContain('17/12')
  expect(screen.getByText('70,5 kg').parentElement?.textContent).toContain('10/12')
  expect(screen.getByText('Suplementos registrados em 12 dos últimos 30 dias.')).toBeTruthy()
  expect(await screen.findByText(/Manter · Ajudou/)).toBeTruthy()
  expect(document.body.textContent).not.toMatch(FORBIDDEN)
  expect(document.body.textContent).not.toMatch(/\bmeta\b/i)
})

it('Padrões: troca o período para 14 dias e mostra vazio e erro com "Tentar de novo"', async () => {
  const user = show('#padroes')
  await screen.findByText('Termômetro Gentil de Nutrição')
  await user.click(screen.getByRole('button', { name: '14 dias' }))
  await waitFor(() => expect(http.get).toHaveBeenCalledWith('/api/maomao/stats?days=14'))
  // Sem peso, a seção some.
  cleanup()
  statsData = stats({ weight_series: [], top_safe_foods: [], hydration_daily_ml: [] })
  show('#padroes')
  expect(await screen.findByText('Ainda sem dados suficientes')).toBeTruthy()
  expect(screen.queryByText('Peso')).toBeNull()
})

it('Relatório de consulta: mostra o Markdown de 30 dias e permite copiar e exportar', async () => {
  const escrever = vi.fn().mockResolvedValue(undefined)
  Object.defineProperty(navigator, 'clipboard', { value: { writeText: escrever }, configurable: true })
  const exportar = vi.spyOn(exportStore, 'openExport').mockImplementation(() => {})
  const user = show('#padroes')
  // O userEvent instala o próprio clipboard; o espião entra depois dele.
  Object.defineProperty(navigator, 'clipboard', { value: { writeText: escrever }, configurable: true })
  await user.click(await screen.findByRole('button', { name: 'Relatório de consulta' }))
  expect(await screen.findByText(/Relatório para consulta — últimos 30 dias/)).toBeTruthy()
  expect(http.get).toHaveBeenCalledWith('/api/maomao/report?days=30&format=markdown')
  await user.click(screen.getByRole('button', { name: 'Copiar' }))
  expect(escrever).toHaveBeenCalledWith(expect.stringContaining('Top Safe Foods'))
  await user.click(screen.getByRole('button', { name: 'Exportar' }))
  // Saúde: a exportação avisa antes de o arquivo sair.
  expect(exportar).toHaveBeenCalledWith(expect.objectContaining({ sensitive: 'saúde' }))
})

it('Relatório com erro oferece "Tentar de novo"', async () => {
  const user = show('#padroes')
  await user.click(await screen.findByRole('button', { name: 'Relatório de consulta' }))
  http.get.mockRejectedValueOnce(new Error('x'))
  cleanup()
  http.get.mockImplementation(async (path: string) => {
    if (path.includes('/report')) throw new Error('x')
    if (path.includes('/experiments')) return experiments
    return statsData
  })
  render(<MemoryRouter initialEntries={['/maomao/padroes']}><MaomaoShell /></MemoryRouter>)
  const u2 = userEvent.setup()
  await u2.click(await screen.findByRole('button', { name: 'Relatório de consulta' }))
  expect(await screen.findByText('Não consegui montar o relatório')).toBeTruthy()
  expect(within(screen.getByRole('dialog')).getByRole('button', { name: 'Tentar de novo' })).toBeTruthy()
})


it('Padrões: trocar 30d para 14d com erro mostra "Tentar de novo" e nunca dados antigos', async () => {
  const user = show('#padroes')
  expect(await screen.findByText(/Arroz com frango/)).toBeTruthy()
  http.get.mockImplementation(async (path: string) => {
    if (path.includes('/stats?days=14')) throw new Error('fora do ar')
    if (path.includes('/experiments')) return experiments
    return statsData
  })
  await user.click(screen.getByRole('button', { name: '14 dias' }))
  expect(await screen.findByRole('button', { name: 'Tentar de novo' })).toBeTruthy()
  expect(screen.queryByText(/Arroz com frango/)).toBeNull()
  // Recuperável: com a rede de volta, o mesmo botão traz os dados de 14 dias.
  http.get.mockImplementation(async (path: string) => (path.includes('/experiments') ? experiments : { ...statsData, days: 14 }))
  await user.click(screen.getAllByRole('button', { name: 'Tentar de novo' })[0])
  expect(await screen.findByText(/Arroz com frango/)).toBeTruthy()
})

it('Padrões: nenhuma linha vira botão sem ação', async () => {
  experiments = { active_experiment: null, recent: [experiment({ id: 4, status: 'completed', verdict: 'persist', review: 'Ajudou' })] }
  show('#padroes')
  await screen.findByText('Termômetro Gentil de Nutrição')
  await screen.findByText(/Manter · Ajudou/)
  const page = document.querySelector('.mm-page') as HTMLElement
  const nomes = within(page).getAllByRole('button').map((b) => b.textContent)
  // Só controles reais: período e relatório (e o "Tentar de novo", se houvesse erro).
  expect(nomes.filter((n) => !/dias|Relatório/.test(n ?? ''))).toEqual([])
})


it('Modo Cozinha: "1 porção" no singular e plural nos demais casos', async () => {
  const unica = recipe({ id: 9, name: 'Sopa de abóbora', servings_base: 1 })
  recipes.push(unica)
  try {
    const user = show('#receitas')
    await screen.findByText('Carne de panela com cenoura')
    await goRecipes(user)
    // Abre o Modo Cozinha do cartão da receita nova (1 porção base).
    const cartao = (await screen.findByText('Sopa de abóbora')).closest('.mm-recipe') as HTMLElement
    await user.click(within(cartao).getByRole('button', { name: 'Modo Cozinha' }))
    expect(await screen.findByText('Rende cerca de 1 porção.')).toBeTruthy()
    await user.click(screen.getByRole('button', { name: '2x' }))
    expect(screen.getByText('Rende cerca de 2 porções.')).toBeTruthy()
  } finally {
    recipes.pop()
  }
})

it('Freezer vazio tem um único convite para congelar', async () => {
  freezer = { items: [], low_safe_alerts: [] }
  show('#receitas')
  expect(await screen.findByRole('button', { name: 'Congelar primeira porção' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Congelar porções' })).toBeNull()
})

// ── Rework 1031: semana, foto em 2 passos, contexto, água, diário e padrões ──

const mealRow = (over = {}) => ({
  id: 60, day: '2026-12-18', block: 'almoco', status: 'consumido', title: 'Arroz com frango', portion_eaten: 'metade', photo_id: 'ph1',
  vision_json: { foods: ['arroz', 'frango'], texture_prep: 'cozido macio' }, emotion_chips: ['tranquilo'], digestive_feedback: null, notes: '', eaten_at: null, ...over,
})

it('a faixa da semana troca o dia ativo para planejar outro dia', async () => {
  const user = show()
  await screen.findByRole('article', { name: 'Almoço' })
  const nav = screen.getByRole('navigation', { name: 'Semana' })
  await user.click(within(nav).getByRole('button', { name: 'Próxima semana' }))
  await waitFor(() => expect(http.get.mock.calls.some((c) => /\/week\?start=\d{4}-\d{2}-\d{2}&days=7/.test(String(c[0])))).toBe(true))
  const dayButtons = within(nav).getAllByRole('button', { pressed: false })
  await user.click(dayButtons.find((b) => /^Ter,/.test(b.getAttribute('aria-label') ?? ''))!)
  await waitFor(() => expect(http.get.mock.calls.filter((c) => String(c[0]).includes('/day?date=')).length).toBeGreaterThanOrEqual(2))
  expect(await screen.findByText('Planejando')).toBeTruthy()
  for (const label of ['Foto', 'Registrar', 'Água e líquidos', 'Comi o planejado', 'Registrar sintoma']) {
    expect(screen.queryByText(label)).toBeNull()
  }
  await openBlock(user, 'Janta', 'Usar freezer')
  const dialog = within(screen.getByRole('dialog'))
  expect(dialog.queryByText('Já comi')).toBeNull()
  await user.click(await dialog.findByRole('button', { name: /Arroz com brócolis \(6x\)/ }))
  await user.click(dialog.getByRole('button', { name: 'Planejar' }))
  await waitFor(() => expect(http.post).toHaveBeenCalledWith('/api/maomao/meals', expect.objectContaining({
    block: 'janta', status: 'planejado', recipe_ids: [1],
  })))
})

it('Sono, estresse e cansaço salvam em 1 toque mantendo a fase', async () => {
  const user = show()
  await user.click(await screen.findByRole('button', { name: 'Sono: Ruim' }))
  await waitFor(() => expect(http.put).toHaveBeenCalledWith('/api/maomao/day/state', expect.objectContaining({ gut_state: 'estavel', sleep_quality: 1 })))
  await user.click(screen.getByRole('button', { name: 'Cansaço: Alto' }))
  await waitFor(() => expect(http.put).toHaveBeenCalledWith('/api/maomao/day/state', expect.objectContaining({ fatigue_level: 3 })))
})

it('Água: "Outro volume" funciona sem garrafa cadastrada e "Desfazer último" apaga o registro', async () => {
  const user = show('', day({ hydration: { total_ml: 500, bottles: 0, label: '500 ml', logs: [{ id: 3, bottle_id: null, quantity: 1, volume_ml: 250, kind: 'agua' }, { id: 9, bottle_id: null, quantity: 1, volume_ml: 250, kind: 'cha' }] } }))
  const normal = http.get.getMockImplementation()!
  http.get.mockImplementation(async (path: string) => (path.includes('/bottles') ? { bottles: [] } : normal(path)))
  await user.click(await screen.findByRole('button', { name: 'Outro volume' }))
  const dialog = within(await screen.findByRole('dialog'))
  await user.type(dialog.getByLabelText('Quantos ml?'), '300')
  await user.click(dialog.getByRole('button', { name: 'Chá' }))
  await user.click(dialog.getByRole('button', { name: 'Salvar' }))
  await waitFor(() => expect(http.post).toHaveBeenCalledWith('/api/maomao/hydration', expect.objectContaining({ volume_ml: 300, kind: 'cha' })))
  await user.click(await screen.findByRole('button', { name: 'Desfazer último' }))
  await waitFor(() => expect(http.del).toHaveBeenCalledWith('/api/maomao/hydration/9'))
})

it('edita e arquiva suplemento e garrafa', async () => {
  const user = show()
  await user.click(await screen.findByRole('button', { name: 'Editar Vitamina D' }))
  let dialog = within(await screen.findByRole('dialog'))
  const nome = dialog.getByLabelText('Nome')
  await user.clear(nome)
  await user.type(nome, 'Vitamina D3')
  await user.click(dialog.getByRole('button', { name: 'Salvar' }))
  await waitFor(() => expect(http.patch).toHaveBeenCalledWith('/api/maomao/supplements/1', expect.objectContaining({ name: 'Vitamina D3' })))
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  await user.click(await screen.findByRole('button', { name: /Editar garrafa Grande/ }))
  dialog = within(await screen.findByRole('dialog'))
  await user.click(dialog.getByRole('button', { name: 'Arquivar' }))
  await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Arquivar' }))
  await waitFor(() => expect(http.patch).toHaveBeenCalledWith('/api/maomao/bottles/7', { active: false }))
})

it('foto: só é guardada; a IA lê quando a pessoa toca em Ler a foto e aceita o aviso', async () => {
  localStorage.removeItem('ds:consents')
  const { authFetch } = await import('../../lib/api')
  const vision = { foods: ['arroz', 'frango'], texture_prep: 'cozido macio', nutrient_groups: ['carboidrato', 'proteína'], confidence: 'alta', summary: 'Arroz com frango' }
  const asked: string[] = []
  vi.mocked(authFetch).mockImplementation(async (url) => {
    asked.push(String(url))
    return { ok: true, json: async () => (String(url).endsWith('/photo') ? { photo: { id: 'ph9' } } : { photo_id: 'ph9', vision, vision_failed: false }) } as Response
  })
  const user = show()
  await openBlock(user, 'Almoço', 'Foto')
  const dialog = within(await screen.findByRole('dialog'))
  // O app Android só abre a câmera se o campo pedir exatamente `image/*` (já quebrou uma vez).
  expect((dialog.getByLabelText('Tirar foto') as HTMLInputElement).accept).toBe('image/*')
  await user.upload(dialog.getByLabelText('Escolher foto') as HTMLInputElement, new File(['x'], 'prato.jpg', { type: 'image/jpeg' }))
  await dialog.findByText('Foto guardada. Ninguém leu.')
  // Nada foi para o Gemini sem o toque.
  expect(asked).toEqual(['/api/maomao/meals/photo'])
  await user.click(dialog.getByRole('button', { name: 'Ler a foto' }))
  await user.click(await screen.findByRole('button', { name: 'Agora não' }))
  expect(asked).toHaveLength(1)
  await user.click(dialog.getByRole('button', { name: 'Ler a foto' }))
  await user.click(await screen.findByRole('button', { name: 'Pode ler' }))
  expect(await dialog.findByText(/arroz, frango/)).toBeTruthy()
  expect(asked[1]).toBe('/api/maomao/meals/analyze-photo')
  await user.click(dialog.getByRole('button', { name: 'Salvar' }))
  await waitFor(() => expect(http.post).toHaveBeenCalledWith('/api/maomao/meals', expect.objectContaining({ photo_id: 'ph9', vision_json: vision, title: 'Arroz com frango' })))
})

it('se a foto não subir, dá para seguir com o registro manual', async () => {
  const { authFetch } = await import('../../lib/api')
  vi.mocked(authFetch).mockRejectedValue(new Error('Serviço fora do ar'))
  const user = show()
  await openBlock(user, 'Almoço')
  const dialog = within(await screen.findByRole('dialog'))
  await user.upload(dialog.getByLabelText('Escolher foto'), new File(['x'], 'prato.jpg', { type: 'image/jpeg' }))
  expect(await dialog.findByText(/Serviço fora do ar/)).toBeTruthy()
  await user.type(dialog.getByLabelText('O que é o prato?'), 'Sopa')
  await user.click(dialog.getByRole('button', { name: 'Salvar' }))
  await waitFor(() => expect(http.post).toHaveBeenCalledWith('/api/maomao/meals', expect.objectContaining({ title: 'Sopa' })))
})

it('Diário busca 14 dias incluindo hoje, filtra por foto e edita/apaga refeição e sintoma', async () => {
  const sym = { id: 70, day: '2026-12-18', recorded_at: '', gases: 1, distensao: null, dor: null, frequencia: null, consistencia: null, notes: '' }
  weekDays = [{ day: '2026-12-18', gut_state: 'sensivel', blocks_nourished: 1, meals: [mealRow(), mealRow({ id: 61, photo_id: null, title: 'Caldo', vision_json: undefined })] }]
  symptomRows = [sym]
  const user = show('#diario')
  expect(await screen.findByText('Vi: arroz, frango')).toBeTruthy()
  // Janela de 14 dias que termina em hoje: start = hoje - 13.
  const call = http.get.mock.calls.map((c) => String(c[0])).find((p) => p.includes('/week') && p.includes('days=14'))!
  const start = new URL(call, 'http://x').searchParams.get('start')!
  const [y, m, d] = start.split('-').map(Number)
  const end = new Date(y, m - 1, d + 13)
  const todayLocal = new Intl.DateTimeFormat('sv-SE', { timeZone: 'America/Sao_Paulo' }).format(new Date())
  expect(`${end.getFullYear()}-${String(end.getMonth() + 1).padStart(2, '0')}-${String(end.getDate()).padStart(2, '0')}`).toBe(todayLocal)
  expect(http.get).toHaveBeenCalledWith('/api/maomao/symptoms?days=14')
  // Filtro "Com foto" esconde o prato sem foto.
  await user.click(screen.getByRole('button', { name: 'Filtros' }))
  await user.click(screen.getByRole('checkbox', { name: /^Com foto/ }))
  expect(screen.queryByText('Caldo')).toBeNull()
  await user.click(screen.getByRole('button', { name: 'Limpar' }))
  // Editar abre o formulário já preenchido e salva com PATCH.
  await user.click(screen.getByRole('button', { name: 'Editar Arroz com frango' }))
  const dialog = within(await screen.findByRole('dialog'))
  expect((dialog.getByLabelText('O que é o prato?') as HTMLInputElement).value).toBe('Arroz com frango')
  await user.click(dialog.getByRole('button', { name: 'Salvar' }))
  await waitFor(() => expect(http.patch).toHaveBeenCalledWith('/api/maomao/meals/60', expect.objectContaining({ title: 'Arroz com frango' })))
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  // Apagar refeição e sintoma pedem confirmação e chamam DELETE.
  await user.click(screen.getByRole('button', { name: 'Apagar Caldo' }))
  await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Apagar' }))
  await waitFor(() => expect(http.del).toHaveBeenCalledWith('/api/maomao/meals/61'))
  await user.click(screen.getByRole('button', { name: 'Apagar sintoma' }))
  await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Apagar' }))
  await waitFor(() => expect(http.del).toHaveBeenCalledWith('/api/maomao/symptoms/70'))
})

it('Padrões mostra KPIs gentis e a barra de fases sem percentual', async () => {
  statsData = stats({ multifactor_timeline: [
    { ...stats().multifactor_timeline[0], day: '2026-12-16', gut_state: 'estavel', has_symptoms: false, violet: [], blocks_nourished: 2 },
    stats().multifactor_timeline[0],
  ] })
  show('#padroes')
  expect(await screen.findByText('Dias com cuidado')).toBeTruthy()
  expect(screen.getByText('Blocos nutridos')).toBeTruthy()
  expect(screen.getByText('Dias estáveis')).toBeTruthy()
  expect(screen.getByText('Hidratação média')).toBeTruthy()
  expect(screen.getByRole('img', { name: /Estável: 1 dia, Sensível: 0 dias, Crise: 1 dia/ })).toBeTruthy()
  expect(document.body.textContent).not.toMatch(FORBIDDEN)
})

it('refeição planejada não mostra os chips "Como caiu" nem em Hoje nem no Diário', async () => {
  const planned = mealRow({ id: 80, status: 'planejado', title: 'Arroz + Carne', photo_id: null, portion_eaten: null, vision_json: undefined, emotion_chips: [] })
  weekDays = [{ day: '2026-12-18', gut_state: 'estavel', blocks_nourished: 0, meals: [planned] }]
  show('', day({ meals: [planned] }))
  await screen.findByRole('button', { name: 'Comi o planejado' })
  expect(screen.queryByText('Caiu super bem')).toBeNull()
  cleanup()
  show('#diario')
  expect(await screen.findByText('Arroz + Carne')).toBeTruthy()
  expect(screen.queryByText('Caiu super bem')).toBeNull()
})

it('usa singular em "1 cuidado hoje" e deixa freezer e momento recolhidos até pedir', async () => {
  const cared = mealRow({ id: 81, photo_id: null, vision_json: undefined })
  const user = show('', day({ blocks_nourished: 1, meals: [cared] }))
  expect(await screen.findByText('1 cuidado hoje')).toBeTruthy()
  await openBlock(user, 'Janta')
  const dialog = within(await screen.findByRole('dialog'))
  expect(dialog.queryByRole('button', { name: /Arroz com brócolis \(6x\)/ })).toBeNull()
  expect(dialog.queryByRole('button', { name: 'Tranquilo' })).toBeNull()
  await user.click(dialog.getByRole('button', { name: /Como estava o momento/ }))
  expect(dialog.getByRole('button', { name: 'Tranquilo' })).toBeTruthy()
})

it('"Montar marmita no dia" abre o formulário já com o freezer à vista', async () => {
  const user = show('#receitas')
  await user.click(await screen.findByRole('button', { name: 'Montar marmita no dia' }))
  expect(await within(await screen.findByRole('dialog')).findByRole('button', { name: /Arroz com brócolis \(6x\)/ })).toBeTruthy()
})

async function confirmRemoval(user: ReturnType<typeof userEvent.setup>) {
  const dialog = within(await screen.findByRole('alertdialog'))
  await user.click(dialog.getByRole('button', { name: 'Tirar' }))
}

it.each(['Tirar', 'Remover'])('tira um plano futuro por %s, só após confirmar', async (action) => {
  const user = show('', day({ meals: [mealRow({ status: 'planejado' })] }))
  await screen.findByText('Comi o planejado')
  await user.click(screen.getByRole('button', { name: 'Próxima semana' }))
  await screen.findByText('Planejando')
  if (action === 'Remover') {
    await openBlock(user, 'Almoço', 'Editar Arroz com frango')
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: action }))
  } else {
    await openBlock(user, 'Almoço', 'Tirar Arroz com frango')
  }
  expect(http.del).not.toHaveBeenCalled()
  await confirmRemoval(user)
  await waitFor(() => expect(http.del).toHaveBeenCalledWith('/api/maomao/meals/60'))
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
})

it('Desfazer devolve a refeição confirmada ao plano', async () => {
  const user = show('', day({ meals: [mealRow({ status: 'planejado' })] }))
  await user.click(await screen.findByRole('button', { name: 'Comi o planejado' }))
  await user.click(await screen.findByRole('button', { name: 'Desfazer' }))
  expect(http.patch).toHaveBeenNthCalledWith(1, '/api/maomao/meals/60', { status: 'consumido' })
  expect(http.patch).toHaveBeenNthCalledWith(2, '/api/maomao/meals/60', { status: 'planejado' })
  expect(await screen.findByText('Desfeito')).toBeTruthy()
})

it.each([
  ['meals', 'meal', 'Registrar'],
  ['meals', 'meal', 'Planejar'],
  ['weight', 'weight', 'Anotar peso'],
  ['symptoms', 'symptom', 'Registrar sintoma'],
  ['hydration', 'log', 'Grande 1,0 L'],
])('Desfazer usa o id retornado por %s (%s, %s)', async (resource, key, action) => {
  const user = show()
  http.post.mockResolvedValue({ [key]: { id: 72 } })
  if (resource === 'meals') await openBlock(user, 'Janta', action)
  else await user.click(await screen.findByRole('button', { name: action }))
  if (resource !== 'hydration') {
    const dialog = within(await screen.findByRole('dialog'))
    if (resource === 'weight') await user.type(dialog.getByPlaceholderText('52,3'), '64')
    if (resource === 'symptoms') await user.type(dialog.getByLabelText('Idas ao banheiro'), '2')
    await user.click(dialog.getByRole('button', { name: action === 'Planejar' ? 'Planejar' : 'Salvar' }))
  }
  await user.click(await screen.findByRole('button', { name: 'Desfazer' }))
  expect(http.post).toHaveBeenCalledWith('/api/maomao/' + resource, expect.anything())
  await waitFor(() => expect(http.del).toHaveBeenCalledWith('/api/maomao/' + resource + '/72'))
})

it('lista e tira lanche extra e sintoma diretamente em Hoje', async () => {
  const user = show('', day({
    meals: [mealRow({ block: 'pequena_dose', title: 'Banana' })],
    symptoms: [{ id: 95, notes: 'Após o almoço' }],
  }))
  expect(await screen.findByText('Banana')).toBeTruthy()
  expect(screen.getByText(/Boa parte/)).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Editar Banana' })).toBeTruthy()
  for (const [name, path] of [['Tirar Banana', 'meals/60'], ['Tirar sintoma: Após o almoço', 'symptoms/95']]) {
    await user.click(screen.getByRole('button', { name }))
    await confirmRemoval(user)
    await waitFor(() => expect(http.del).toHaveBeenCalledWith('/api/maomao/' + path))
  }
})

it('mostra e permite tirar o segundo registro do mesmo bloco', async () => {
  const user = show('', day({ meals: [mealRow(), mealRow({ id: 66, title: 'Caldo', status: 'resgate' })] }))
  const card = within(await screen.findByRole('article', { name: 'Almoço' }))
  expect(card.getByText('Caldo')).toBeTruthy()
  await user.click(card.getByRole('button', { name: 'Tirar Caldo' }))
  await confirmRemoval(user)
  await waitFor(() => expect(http.del).toHaveBeenCalledWith('/api/maomao/meals/66'))
})

it('mantém Desfazer disponível enquanto outra gravação está em andamento', async () => {
  const user = show()
  http.post.mockResolvedValue({ log: { id: 93 } })
  let finish!: () => void
  http.put.mockReturnValueOnce(new Promise<void>((resolve) => { finish = resolve }))
  await user.click(await screen.findByRole('button', { name: 'Grande 1,0 L' }))
  await user.click(screen.getByRole('button', { name: 'Sono: Ruim' }))
  await user.click(await screen.findByRole('button', { name: 'Desfazer' }))
  expect(await screen.findByText(/Ainda estou salvando/)).toBeTruthy()
  expect(http.del).not.toHaveBeenCalled()
  finish()
  await user.click(await screen.findByRole('button', { name: 'Desfazer' }))
  await waitFor(() => expect(http.del).toHaveBeenCalledWith('/api/maomao/hydration/93'))
  expect(http.del).toHaveBeenCalledTimes(1)
})
