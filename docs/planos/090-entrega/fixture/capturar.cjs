// Fotografa o Caderno do servidor de teste. Uso (ver LEIAME.md): node capturar.cjs <pasta-de-saída>
// O cookie de login vem da variável SESSION_COOKIE (assinado com o segredo de TESTE).
const { chromium } = require('playwright')

const BASE = 'http://127.0.0.1:5197'
const SAIDA = process.argv[2] || '../antes'
const COOKIE = process.env.SESSION_COOKIE

// Os três tamanhos de tela pedidos pela spec.
const TELAS = { desktop: { width: 1440, height: 900 }, tablet: { width: 768, height: 900 }, celular: { width: 390, height: 844 } }

const falhas = []

async function abrir(navegador, tela, tema) {
  const ctx = await navegador.newContext({
    viewport: TELAS[tela], colorScheme: tema, locale: 'pt-BR', timezoneId: 'America/Sao_Paulo',
    hasTouch: tela === 'celular', isMobile: tela === 'celular',
  })
  await ctx.addCookies([{ name: 'makima_session', value: COOKIE, url: BASE }])
  return { ctx, page: await ctx.newPage() }
}

async function ir(page, caminho) {
  await page.goto(`${BASE}/kurisu${caminho}`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(900) // espera fontes e animações terminarem
}

// Cada foto é independente: se um passo falhar, anota e segue para a próxima.
async function foto(navegador, nome, tela, tema, caminho, passos) {
  if (process.env.SO && !process.env.SO.split(',').includes(nome)) return
  const { ctx, page } = await abrir(navegador, tela, tema)
  try {
    await ir(page, caminho)
    if (passos) { await passos(page); await page.waitForTimeout(700) }
    await page.screenshot({ path: `${SAIDA}/${nome}.png` })
    console.log('ok', nome)
  } catch (e) {
    falhas.push(nome)
    console.log('FALHOU', nome, e.message.split('\n')[0])
  } finally {
    await ctx.close()
  }
}

;(async () => {
  const navegador = await chromium.launch()
  // Descobre os ids das notas pelo título.
  const resposta = await fetch(`${BASE}/api/kurisu/tree?include_files=true`, { headers: { Cookie: `makima_session=${COOKIE}` } })
  const { files } = await resposta.json()
  const id = (titulo) => files.find((f) => f.title === titulo || f.path.endsWith(`/${titulo}.md`)).id
  const primeiros = `/nota/${id('Primeiros Passos')}`
  const codigo = `/nota/${encodeURIComponent(files.find((f) => f.path.endsWith('Código.md')).id)}`
  const desenho = `/nota/${encodeURIComponent(files.find((f) => f.path.endsWith('Excalidraw.md')).id)}`
  const botao = (nome) => (page) => page.getByRole('button', { name: nome, exact: true }).first().click()

  for (const tema of ['dark', 'light']) {
    const t = tema === 'dark' ? 'escuro' : 'claro'
    for (const tela of ['desktop', 'celular']) {
      await foto(navegador, `inicio-${tela}-${t}`, tela, tema, '/inicio')
      await foto(navegador, `lista-${tela}-${t}`, tela, tema, '/notas')
      await foto(navegador, `nota-${tela}-${t}`, tela, tema, primeiros)
    }
    await foto(navegador, `nota-tablet-${t}`, 'tablet', tema, primeiros)
    await foto(navegador, `codigo-desktop-${t}`, 'desktop', tema, codigo)
    await foto(navegador, `desenho-desktop-${t}`, 'desktop', tema, desenho)
  }
  const d = (nome, caminho, passos) => foto(navegador, nome, 'desktop', 'dark', caminho, passos)
  const c = (nome, caminho, passos) => foto(navegador, nome, 'celular', 'dark', caminho, passos)
  await d('nota-informacoes-desktop', primeiros, botao('Informações e sumário'))
  await d('nota-menu-desktop', primeiros, botao('Mais ações da nota'))
  await d('nota-aparencia-desktop', primeiros, botao('Aparência do texto'))
  await d('nota-zen-desktop', primeiros, botao('Modo zen (Ctrl+\\)'))
  await d('nota-capsula-desktop', primeiros, botao('Mostrar formatação'))
  await d('nota-selecao-desktop', primeiros, async (page) => { await page.locator('.cm-content').getByText('núcleo diário').first().dblclick() })
  await d('nota-barra-desktop', primeiros, async (page) => { await page.locator('.cm-content').click(); await page.keyboard.press('Control+End'); await page.keyboard.press('Enter'); await page.keyboard.type('/') })
  await d('busca-rapida-desktop', primeiros, async (page) => { await page.keyboard.press('Control+o') })
  await d('paleta-desktop', primeiros, async (page) => { await page.keyboard.press('Control+k') })
  await d('busca-lista-desktop', '/notas', async (page) => { await page.getByRole('textbox', { name: 'Buscar nas notas' }).fill('makima') })
  await d('menu-pasta-desktop', '/notas', botao('Ações de pasta 70 Documentação'))
  await d('pasta-desktop', '/notas/pasta/20%20Notas')
  await d('fixadas-desktop', '/notas/fixadas')
  await d('sem-tag-desktop', '/notas/sem-tag')
  await d('grafo-desktop', '/grafo')
  await d('estatisticas-desktop', '/estatisticas')
  await d('lixeira-desktop', '/lixeira')
  await d('flashcards-desktop', '/cards')
  await c('nota-informacoes-celular', primeiros, botao('Informações e sumário'))
  await c('nota-menu-celular', primeiros, botao('Mais ações da nota'))
  await c('nota-aparencia-celular', primeiros, botao('Aparência do texto'))
  await c('menu-app-celular', '/notas', async (page) => { await page.getByText('Mais', { exact: true }).click() })
  await c('codigo-celular', codigo)
  await c('desenho-celular', desenho)
  await navegador.close()
  console.log(falhas.length ? `Falhas: ${falhas.join(', ')}` : 'Tudo fotografado.')
})()
