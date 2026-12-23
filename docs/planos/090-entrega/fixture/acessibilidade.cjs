// Acessibilidade e gestos do Caderno no navegador de verdade (spec 090, pendências).
// Uso: SESSION_COOKIE=... node acessibilidade.cjs [pasta-de-saida]
// Precisa de `playwright` e `axe-core` na pasta onde roda (não entram no pacote do app; ver LEIAME.md).
// ATENÇÃO: cria notas no banco de teste e não as apaga. Só rode em banco descartável.
const fs = require('fs')
const { chromium } = require('playwright')
const AXE = fs.readFileSync(require.resolve('axe-core/axe.min.js'), 'utf8')
const BASE = process.env.BASE || 'http://127.0.0.1:5197', COOKIE = process.env.SESSION_COOKIE
const SAIDA = process.argv[2]
// Trava: este roteiro escreve no Caderno, então só aceita o servidor de teste local.
if (!/^http:\/\/(127\.0\.0\.1|localhost):5197$/.test(BASE)) throw new Error('Só roda contra o servidor de teste local.')
const falhas = []
const conferir = (nome, ok, detalhe = '') => { console.log(ok ? 'ok    ' : 'FALHOU', nome, ok ? '' : String(detalhe).slice(0, 600)); if (!ok) falhas.push(nome) }

// Chama a API do Caderno para preparar as notas.
const api = async (metodo, caminho, corpo) => (await fetch(`${BASE}/api/kurisu${caminho}`, { method: metodo, headers: { Cookie: `makima_session=${COOKIE}`, 'Content-Type': 'application/json' }, body: corpo && JSON.stringify(corpo) })).json()
const nova = async (title, body) => (await api('POST', '/notes', { title, folder: '20 Notas', body })).note.id
const corpoDe = async (id) => (await api('GET', `/notes/${id}`)).body_md

const CENA = '{"type":"excalidraw","version":2,"source":"plugin","elements":[],"appState":{},"files":{}}'
const TEXTO = '---\ntipo: guia\nordem: 4\nativo: true\n---\n# Acessível\n\n## Parte\n\n- [ ] tarefa\n- item [[Alvo]] #estudo\n\n> [!NOTE] aviso\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```python\nprint(1)\n```\n'
const CARTOES = '# Cartões\n\nantes\n\n> [!marcacoes]- Marcações (1)\n> - trecho um\n\nmeio\n\n> [!sessoes]- Sessões (1)\n> - 2026-12-20: 10 páginas\n\ndepois\n'

;(async () => {
  const b = await chromium.launch()
  // Um perfil por tema e tamanho: as telas dele dividem o cache dos arquivos, e só a primeira espera baixar tudo.
  const perfis = new Map()
  const perfil = (tema, w, h, touch) => { const k = `${tema}${w}`; if (!perfis.has(k)) perfis.set(k, criar(tema, w, h, touch)); return perfis.get(k) }
  const criar = async (tema, w, h, touch) => {
    const ctx = await b.newContext({ viewport: { width: w, height: h }, colorScheme: tema, locale: 'pt-BR', timezoneId: 'America/Sao_Paulo', hasTouch: touch, isMobile: touch, reducedMotion: 'reduce' })
    await ctx.addCookies([{ name: 'makima_session', value: COOKIE, url: BASE }])
    return ctx
  }
  const abrir = async (rota, { tema = 'dark', w = 1440, h = 900, touch = false } = {}) => {
    const p = await (await perfil(tema, w, h, touch)).newPage()
    p.on('pageerror', (e) => conferir(`sem erro no console (${rota})`, false, e.message))
    p.setDefaultTimeout(8000)
    await p.goto(`${BASE}/kurisu${rota}`, { waitUntil: 'load', timeout: 45000 })
    await p.locator('.ds-app').first().waitFor({ timeout: 30000 })
    await p.waitForTimeout(1500)
    return p
  }
  // Roda o axe na tela atual. O miolo do Excalidraw é de terceiros e fica de fora.
  const axe = async (p, nome) => {
    await p.waitForTimeout(300)
    await p.evaluate(AXE)
    const r = await p.evaluate(() => window.axe.run({ exclude: [['.excalidraw']] }, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'best-practice'], resultTypes: ['violations'] }))
    for (const v of r.violations) achados.set(v.id, [...(achados.get(v.id) ?? []), nome])
    conferir(`axe: ${nome}`, !r.violations.length, r.violations.map((v) => `\n   [${v.impact}] ${v.id} ×${v.nodes.length}: ${v.nodes.slice(0, 2).map((n) => `${n.target.join(' ')} ${(n.any[0] ?? n.all[0] ?? n.none[0])?.message ?? ''}`.slice(0, 210)).join(' | ')}`).join(''))
    if (SAIDA) await p.screenshot({ path: `${SAIDA}/${nome.replace(/[^\w-]+/g, '_')}.png` })
  }

  const achados = new Map()
  await nova('Alvo', '# Alvo\n\ntexto #estudo\n')
  const nota = await nova('Acessível', TEXTO)
  const cartoes = await nova('Cartões', CARTOES)
  const codigo = await nova('Trecho', '---\ntipo: codigo\nlinguagem: python\n---\n# Trecho\n\n```python\nx = 1\n```\n')
  const corpoDesenho = `---\nexcalidraw-plugin: parsed\n---\n==⚠  Switch to EXCALIDRAW VIEW in the MORE OPTIONS menu of this document. ⚠==\n\n## Verso\n\n- [ ] medir a parede, ver [[Alvo]]\n\n# Excalidraw Data\n\n## Text Elements\n%%\n## Drawing\n\`\`\`json\n${CENA}\n\`\`\`\n%%\n`
  const desenho = await nova('Planta', corpoDesenho)

  const estados = (tema) => {
    const t = (s) => `${tema} ${s}`
    const celular = { tema, w: 390, h: 844, touch: true }
    // Uma tela por perfil de navegador: elas não dependem umas das outras.
    const tela = async (nome, rota, opcoes = { tema }, antes) => { const p = await abrir(rota, opcoes); await antes?.(p); await axe(p, t(nome)); await p.close() }
    return [
      async () => {
        const p = await abrir(`/nota/${nota}`, { tema })
        await axe(p, t('nota'))
        for (const f of ['Conexões', 'Kurisu']) { await p.getByRole('tab', { name: f, exact: true }).click(); await axe(p, t(`painel ${f}`)) }
        await p.getByRole('button', { name: 'Mais ações da nota' }).click(); await axe(p, t('menu da nota')); await p.keyboard.press('Escape')
        await p.getByRole('button', { name: 'Desfazer ações recentes' }).first().click(); await axe(p, t('dialogo desfazer'))
        await p.close()
      },
      () => tela('inicio', ''),
      () => tela('desenho', `/nota/${desenho}`, { tema }, (p) => p.locator('.excalidraw').first().waitFor({ timeout: 20000 })),
      () => tela('codigo', `/nota/${codigo}`), () => tela('cartoes', `/nota/${cartoes}`), () => tela('tags', '/notas/tag/estudo'),
      () => tela('celular nota', `/nota/${nota}`, celular), () => tela('celular lista', '/notas', celular),
      () => tela('celular desenho', `/nota/${desenho}`, celular, (p) => p.locator('.excalidraw').first().waitFor({ timeout: 20000 })),
    ]
  }

  // Arrasta a alça do 1º cartão para depois do 2º, com o mouse de verdade; depois desfaz.
  const arrastar = async () => {
    const p = await abrir(`/nota/${cartoes}`)
    const ordem = () => p.locator('.nb-card').evaluateAll((l) => l.map((e) => e.dataset.key).join(' '))
    conferir('cartões: os dois aparecem', await ordem() === 'marcacoes sessoes', await ordem())
    const de = await p.locator('.nb-card[data-key="marcacoes"] .nb-card-grip').boundingBox()
    const ate = await p.locator('.nb-card[data-key="sessoes"]').boundingBox()
    const x = de.x + de.width / 2, y = de.y + de.height / 2
    await p.mouse.move(x, y); await p.mouse.down(); await p.mouse.move(x, y + 30, { steps: 5 })
    await p.mouse.move(x, ate.y + ate.height + 45, { steps: 15 })
    if (SAIDA) await p.screenshot({ path: `${SAIDA}/arrastando.png` })
    await p.keyboard.press('Escape'); await p.mouse.up(); await p.waitForTimeout(200)
    conferir('cartões: Esc no meio do gesto cancela', await ordem() === 'marcacoes sessoes', await ordem())
    await p.mouse.move(x, y); await p.mouse.down(); await p.mouse.move(x, ate.y + ate.height + 45, { steps: 20 }); await p.mouse.up(); await p.waitForTimeout(300)
    conferir('cartões: soltar abaixo do segundo troca a ordem', await ordem() === 'sessoes marcacoes', await ordem())
    await p.waitForTimeout(1800)
    const salvo = await corpoDe(cartoes)
    conferir('cartões: a ordem nova foi gravada, com o texto inteiro', salvo.indexOf('[!sessoes]') < salvo.indexOf('[!marcacoes]') && ['antes', 'meio', 'depois', 'trecho um', '10 páginas'].every((s) => salvo.includes(s)), salvo)
    await p.locator('.cm-content').first().focus(); await p.keyboard.press('Control+z'); await p.waitForTimeout(1800)
    conferir('cartões: Ctrl+Z devolve a nota igual', await corpoDe(cartoes) === CARTOES, await corpoDe(cartoes))
    await p.close()
  }

  // Papéis e nomes que o leitor de tela anuncia, e as pendências 1 a 3.
  const arvore = async () => {
    const p = await abrir(`/nota/${nota}`)
    const tem = async (papel, nome) => conferir(`leitor de tela: ${papel} "${nome}"`, await p.getByRole(papel, { name: nome }).count() > 0)
    await tem('treeitem', /Acessível/); await tem('tablist', 'Abas do Caderno'); await tem('tab', /^Acessível/); await tem('region', 'Propriedades da nota')
    await tem('textbox', 'Valor de ordem'); await tem('textbox', 'Texto da nota'); await tem('tab', 'Sumário'); await tem('tree', /./); await tem('heading', /./)
    const semNome = await p.evaluate(() => [...document.querySelectorAll('button,a[href],input,textarea,[role=tab],[role=treeitem],[role=button]')].filter((e) => e.checkVisibility() && !(e.getAttribute('aria-label') || e.getAttribute('aria-labelledby') || e.title || e.innerText?.trim() || e.labels?.length || e.placeholder)).map((e) => e.outerHTML.slice(0, 120)))
    conferir('leitor de tela: nenhum controle sem nome', !semNome.length, semNome.join('\n'))
    if (SAIDA) fs.writeFileSync(`${SAIDA}/arvore.yml`, await p.locator('body').ariaSnapshot())
    await p.getByRole('textbox', { name: 'Nome de ordem' }).fill('ativo'); await p.keyboard.press('Enter'); await p.waitForTimeout(200)
    await p.reload(); await p.waitForTimeout(2500)
    conferir('valor recusado volta depois do F5', await p.getByRole('textbox', { name: 'Nome de ordem' }).inputValue() === 'ativo')
    conferir('valor recusado não foi gravado', await corpoDe(nota) === TEXTO)
    await p.close()
    const d = await abrir(`/nota/${desenho}`)
    await d.locator('.excalidraw').first().waitFor({ timeout: 20000 }); await d.waitForTimeout(1500)
    conferir('arquivo do plugin mostra o texto acima dos dados', /medir a parede/.test(await d.getByRole('textbox', { name: 'Texto do desenho' }).innerText()))
    await d.goto(`${BASE}/kurisu`); await d.waitForTimeout(1200)
    conferir('abrir o arquivo do plugin não o gravou', await corpoDe(desenho) === corpoDesenho)
    await d.close()
  }
  // Três filas ao mesmo tempo: rápido sem disputar o processador a ponto de estourar os prazos.
  const fila = [arrastar, arvore, ...estados('dark'), ...estados('light')]
  await Promise.all([1, 2, 3].map(async () => { for (let f; (f = fila.shift());) await f().catch((e) => conferir(`roteiro ${f.name || 'telas'}`, false, e.message)) }))
  for (const [id, onde] of achados) console.log(`axe ${id}: ${onde.length} tela(s): ${onde.join(', ')}`)
  await b.close()
  console.log(falhas.length ? `\n${falhas.length} falha(s)` : '\nTudo certo')
  process.exit(falhas.length ? 1 : 0)
})()
