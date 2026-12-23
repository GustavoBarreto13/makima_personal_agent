// Confere no navegador real o que o jsdom não mede (spec 090) e, com uma pasta de saída, refaz as 13 capturas de `depois/`.
// Uso: SESSION_COOKIE=... [BASE=http://127.0.0.1:5197] node conferir.cjs [pasta-de-saída]   (ver LEIAME.md)
// Grava só no banco de teste, e desfaz o que gravou. A resposta da IA em `kurisu.png` é SIMULADA aqui.
const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:5197', COOKIE = process.env.SESSION_COOKIE, OUT = process.argv[2]
const falhas = []
const conferir = (nome, ok, detalhe = '') => { console.log(ok ? 'ok    ' : 'FALHOU', nome, ok ? '' : detalhe); if (!ok) falhas.push(nome) }

;(async () => {
  const b = await chromium.launch()
  const { files } = await (await fetch(`${BASE}/api/kurisu/tree?include_files=true`, { headers: { Cookie: `makima_session=${COOKIE}` } })).json()
  const rota = (t) => `/nota/${files.find((f) => f.path.endsWith(`${t}.md`)).id}`
  const abrir = async (w, h, abas, tema = 'dark') => {
    const touch = w < 640
    const ctx = await b.newContext({ viewport: { width: w, height: h }, colorScheme: tema, locale: 'pt-BR', timezoneId: 'America/Sao_Paulo', hasTouch: touch, isMobile: touch })
    await ctx.addCookies([{ name: 'makima_session', value: COOKIE, url: BASE }])
    const p = await ctx.newPage()
    p.on('pageerror', (e) => conferir('sem erro no console', false, e.message.slice(0, 200)))
    for (const [i, a] of abas.entries()) {
      if (!i) await p.goto(`${BASE}/kurisu${rota(a)}`, { waitUntil: 'networkidle', timeout: 45000 })
      else { await p.evaluate((u) => { history.pushState(null, '', u); dispatchEvent(new PopStateEvent('popstate')) }, `/kurisu${rota(a)}`); await p.waitForTimeout(500) }
    }
    await p.waitForTimeout(800)
    return p
  }
  const botao = (p, nome) => p.getByRole('button', { name: nome }).first().click()
  const aba = (p, nome) => p.getByRole('tab', { name: nome }).first().click()
  const foto = async (p, nome) => { if (OUT) { await p.waitForTimeout(600); await p.screenshot({ path: `${OUT}/${nome}.png` }) } }
  const PP = 'Primeiros Passos', TRES = [PP, 'Código', 'Excalidraw']

  // 1. Aba só corta o nome quando falta espaço na faixa.
  const abas = async (p, w) => {
    const r = await p.evaluate(() => {
      const tabs = [...document.querySelectorAll('.kr-tabs [role="tab"], [role="tablist"].kr-tabs [role="tab"], .kr-tab')]
      const list = tabs[0]?.closest('[role="tablist"]') ?? tabs[0]?.parentElement
      const cut = tabs.flatMap((t) => [...t.querySelectorAll('span')]).filter((s) => s.scrollWidth > s.clientWidth + 1 && getComputedStyle(s).textOverflow === 'ellipsis').map((s) => s.textContent)
      const last = tabs.at(-1)?.getBoundingClientRect().right ?? 0
      return { n: tabs.length, cut, free: (list?.getBoundingClientRect().right ?? 0) - last }
    })
    conferir(`abas inteiras em ${w}px`, r.n > 0 && !(r.cut.length && r.free > 24), JSON.stringify(r))
  }
  // 2. Alvo de toque: 44 px na barra, abas, propriedades e rodapé.
  const toque = async (p, onde) => {
    const r = await p.evaluate(() => [...document.querySelectorAll('.kr-workspace :is(button, a[href], [role="tab"]), .kr-tabs button')]
      .filter((e) => e.checkVisibility() && !e.closest('.cm-editor, .excalidraw, .kr-drawing')).map((e) => ({ n: e.getAttribute('aria-label') || e.textContent.trim().slice(0, 30), r: e.getBoundingClientRect() }))
      .filter(({ r }) => r.width && (r.height < 43.5 || r.width < 43.5)).map(({ n, r }) => `${n} ${Math.round(r.width)}x${Math.round(r.height)}`))
    conferir(`alvos de 44px em ${onde}`, !r.length, r.join(' | '))
  }

  const tarefas = [
    async () => { const p = await abrir(992, 866, [PP]); await abas(p, 992) },
    async () => {
      const p = await abrir(390, 844, [PP]); await abas(p, 390); await toque(p, '390px'); await foto(p, 'celular')
      await botao(p, /^Mostrar as ferramentas/); await foto(p, 'sumario-celular')
      const q = await abrir(390, 844, [PP]); await q.locator('.kr-workspace .kr-actions button').first().click(); await foto(q, 'arquivos-celular')
    },
    async () => { const p = await abrir(390, 844, ['Excalidraw']); await p.locator('.excalidraw canvas').first().waitFor(); await toque(p, 'desenho no celular') },
    // 3. Propriedade editada volta depois do F5, pela lista.
    async () => {
      const p = await abrir(1200, 866, [PP])
      const campo = p.getByRole('textbox', { name: 'Valor de ordem' })
      const antes = await campo.inputValue()
      await campo.fill('77'); await campo.press('Enter'); await p.waitForTimeout(900)
      await p.reload({ waitUntil: 'networkidle' })
      const gravou = await campo.inputValue()
      await botao(p, 'Desfazer ações recentes')
      const linha = p.getByRole('dialog').getByRole('listitem').filter({ hasText: '“ordem”' }).first()
      await linha.getByRole('button', { name: 'Desfazer' }).click(); await p.waitForTimeout(1200)
      await p.reload({ waitUntil: 'networkidle' })
      conferir('propriedade volta depois do F5', gravou === '77' && await campo.inputValue() === antes, `${antes} → ${gravou} → ${await campo.inputValue()}`)
    },
    // 4. Kurisu responde no painel; erro sem texto técnico.
    async () => {
      const p = await abrir(992, 866, TRES); await aba(p, PP); await aba(p, 'Kurisu')
      await botao(p, 'Resumir esta nota'); await p.locator('.kr-reply').getByRole('button', { name: /tentar/i }).waitFor({ timeout: 20000 })
      const erro = await p.locator('.kr-reply').innerText()
      conferir('erro da IA no painel, sem texto técnico', !/[A-Z]+_[A-Z]+/.test(erro) && !(await p.getByRole('dialog').count()), erro)
      await p.route('**/ai/summary', (r) => r.fulfill({ json: { status: 'ok', action: 'summary', note_id: 'x', base_hash: 'x', empty: false, summary: 'Comece pelo chat ou pela web. Registre uma tarefa, uma despesa ou uma ideia e explore os outros especialistas aos poucos.' } }))
      await p.locator('.kr-reply').getByRole('button', { name: /tentar/i }).click(); await p.locator('.kr-reply textarea').waitFor(); await foto(p, 'kurisu')
    },
  ]
  if (OUT) tarefas.push(
    async () => { const p = await abrir(992, 866, TRES); await aba(p, PP); await foto(p, 'caderno'); await aba(p, 'Conexões'); await foto(p, 'conexoes'); await botao(p, 'Aparência do texto'); await foto(p, 'aparencia') },
    async () => { const p = await abrir(1408, 866, TRES); await aba(p, PP); await foto(p, 'amplo') },
    async () => { const p = await abrir(992, 866, TRES, 'light'); await aba(p, PP); await foto(p, 'claro') },
    async () => { const p = await abrir(992, 866, [PP]); await botao(p, /^Modo zen/); await foto(p, 'foco') },
    async () => { const p = await abrir(736, 866, [PP]); await foto(p, 'tablet') },
    async () => { const p = await abrir(992, 866, TRES); await botao(p, /^Fechar o painel/); await p.locator('.excalidraw canvas').first().waitFor(); await foto(p, 'desenho'); await aba(p, 'Código'); await foto(p, 'codigo') },
  )
  // A propriedade vai primeiro e sozinha: as outras telas e as fotos usam a mesma nota.
  const [propriedade] = tarefas.splice(3, 1)
  try { await propriedade() } catch (e) { conferir('propriedade volta depois do F5', false, e.message.split('\n')[0]) }
  // Três telas por vez: mais rápido sem sufocar a máquina.
  const fila = tarefas.map((t, i) => [t, i])
  await Promise.all([0, 1, 2].map(async () => { for (let x; (x = fila.shift());) try { await x[0]() } catch (e) { conferir(`passo ${x[1] + 1}`, false, e.message.split('\n')[0]) } }))
  await b.close()
  console.log(falhas.length ? `${falhas.length} falha(s).` : 'Tudo certo.')
  process.exit(falhas.length ? 1 : 0)
})()
