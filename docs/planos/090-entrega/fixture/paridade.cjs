// Confere no navegador as linhas da matriz de paridade (spec 090) que não têm teste automático que baste.
// Uso: SESSION_COOKIE=... node paridade.cjs [grupo,grupo]   (roda como o conferir.cjs; ver LEIAME.md)
// ATENÇÃO: cria notas no banco de teste e não as apaga. Rode em banco descartável e semeie de novo depois.
const { chromium } = require('playwright')

// Endereço da tela de teste e cookie de login.
const BASE = process.env.BASE || 'http://127.0.0.1:5197', COOKIE = process.env.SESSION_COOKIE
// Grupos pedidos na linha de comando; vazio = todos.
const SO = (process.argv[2] || '').split(',').filter(Boolean)
const falhas = []
// Imprime o resultado de uma conferência e guarda as que falharam.
const conferir = (nome, ok, detalhe = '') => { console.log(ok ? 'ok    ' : 'FALHOU', nome, ok ? '' : String(detalhe).slice(0, 300)); if (!ok) falhas.push(nome) }

// Chama a API do Caderno direto, para preparar o cenário.
const api = async (metodo, caminho, corpo) => {
  const r = await fetch(`${BASE}/api/kurisu${caminho}`, { method: metodo, headers: { Cookie: `makima_session=${COOKIE}`, 'Content-Type': 'application/json' }, body: corpo && JSON.stringify(corpo) })
  return r.json()
}
// Cria uma nota de teste e devolve o id.
const nova = async (title, body, folder = '20 Notas') => (await api('POST', '/notes', { title, folder, body })).note.id

;(async () => {
  const b = await chromium.launch()
  // Abre um navegador limpo (perfil novo) na rota pedida.
  const abrir = async (rota = '', { w = 1200, h = 860, touch = false, antes } = {}) => {
    const ctx = await b.newContext({ viewport: { width: w, height: h }, colorScheme: 'dark', locale: 'pt-BR', timezoneId: 'America/Sao_Paulo', hasTouch: touch, isMobile: touch, permissions: ['clipboard-read', 'clipboard-write'] })
    await ctx.addCookies([{ name: 'makima_session', value: COOKIE, url: BASE }])
    if (antes) await ctx.addInitScript(antes)
    const p = await ctx.newPage()
    p.on('pageerror', (e) => conferir(`sem erro no console (${rota})`, false, e.message))
    p.setDefaultTimeout(8000)
    await p.goto(`${BASE}/kurisu${rota}`, { waitUntil: 'load', timeout: 60000 })
    await p.locator('.ds-app').first().waitFor({ timeout: 30000 })
    await p.waitForTimeout(1500)
    return p
  }
  const espera = (p, ms = 500) => p.waitForTimeout(ms)
  // Texto cru do editor visível (o que seria gravado).
  const texto = (p) => p.evaluate(() => document.querySelector('.kr-workspace .cm-content').cmTile.view.state.doc.toString())
  // Troca o texto do editor e seleciona o trecho pedido.
  const por = (p, doc, sel) => p.evaluate(([d, s]) => {
    const v = document.querySelector('.kr-workspace .cm-content').cmTile.view
    const i = s ? d.indexOf(s) : -1
    v.dispatch({ changes: { from: 0, to: v.state.doc.length, insert: d }, selection: i >= 0 ? { anchor: i, head: i + s.length } : { anchor: d.length }, userEvent: 'input' })
    v.focus()
  }, [doc, sel])
  const nAbas = (p) => p.locator('.kr-tabs [role="tab"]').count()
  const abaAtiva = (p) => p.locator('.kr-tabs [role="tab"][aria-selected="true"]').innerText()

  const alvo = await nova('Alvo', '# Alvo\n\n## Parte\n\ntexto #estudo/calc\n')
  const liga = await nova('Ligacoes', '# Ligacoes\n\nvai [[Alvo]] aqui\n\ncria [[Nota Que Nao Existe]] aqui\n\n[site](https://example.com/x) aqui\n\nmarca #estudo/calc aqui\n\n@[Ana](komi:1) aqui\n\n[Duna](frieren:book:7) aqui\n\n![[Alvo]]\n\nfim\n')
  const rascunho = await nova('Rascunho', '# Rascunho\n')

  const grupos = {
    // Botões do Início: cada um cria/abre o que promete.
    async inicio() {
      for (const [botao, esperado] of [['Nova nota', /^# Sem título/], ['Novo desenho', 'desenho'], ['Nota de código', /```/], ['Nota de hoje', /./]]) {
        const p = await abrir()
        await p.getByRole('main').getByRole('button', { name: botao, exact: true }).click()
        await p.waitForURL(/\/kurisu\/nota\//); await espera(p, 1200)
        if (esperado === 'desenho') conferir(`Início: ${botao}`, await p.locator('.excalidraw').first().waitFor({ timeout: 20000 }).then(() => true, () => false), await p.locator('body').innerText())
        else conferir(`Início: ${botao}`, esperado.test(await texto(p)), await texto(p))
        await p.context().close()
      }
      const p = await abrir()
      await p.getByRole('main').getByRole('button', { name: 'Perguntar às notas' }).click()
      conferir('Início: Perguntar às notas abre o diálogo', await p.getByRole('dialog').count() === 1)
    },
    // Paleta Ctrl+K: os comandos de cards levam à tela certa.
    async paleta() {
      for (const [nome, rota] of [['Novo card', 'cards/novo'], ['Buscar cards', 'cards/navegar'], ['Modelos de card', 'cards/modelos'], ['Estatísticas dos cards', 'cards/estatisticas'], ['Verificar coleção de cards', 'cards/manutencao'], ['Propostas da Kurisu', 'cards/propostas']]) {
        const p = await abrir(`/nota/${alvo}`)
        await p.keyboard.press('Control+k')
        await p.keyboard.type(nome); await espera(p, 600); await p.getByRole('option', { name: new RegExp(`^${nome}`) }).first().click(); await espera(p, 1000)
        conferir(`paleta: ${nome}`, new URL(p.url()).pathname === `/kurisu/${rota}`, p.url())
        await p.context().close()
      }
    },
    // Ctrl+O: abre o seletor, anda com as setas e abre em aba nova.
    async seletor() {
      const p = await abrir(`/nota/${rascunho}`)
      await p.locator('.kr-workspace .cm-content').click()
      await p.keyboard.press('Control+o')
      const campo = p.getByRole('combobox', { name: 'Nome da nota' })
      await campo.waitFor(); await campo.fill('a'); await espera(p, 900)
      await p.keyboard.press('ArrowDown'); await espera(p, 200)
      const escolhida = await p.getByRole('option', { selected: true }).innerText()
      await p.keyboard.press('Enter'); await espera(p, 1200)
      conferir('Ctrl+O: setas e Enter abrem a escolhida em aba', await nAbas(p) === 2 && escolhida.startsWith(await abaAtiva(p)), `${escolhida} / ${await abaAtiva(p)} / ${await nAbas(p)}`)
    },
    // Atalhos do app: / busca, ? preferências, Ctrl+Z desfaz o aviso (no editor, desfaz texto), Esc fecha a gaveta.
    async atalhos() {
      let p = await abrir(`/nota/${rascunho}`)
      await p.evaluate(() => document.activeElement?.blur())
      await p.keyboard.press('/'); await espera(p, 500)
      conferir('/ foca a busca', await p.evaluate(() => !!document.activeElement?.closest('.kr-find') || /busca/i.test(document.activeElement?.getAttribute('aria-label') || document.activeElement?.placeholder || '')), await p.evaluate(() => document.activeElement?.outerHTML.slice(0, 150)))
      await p.evaluate(() => document.activeElement.blur())
      await p.keyboard.press('?'); await espera(p, 500)
      conferir('? abre as preferências', await p.getByRole('dialog', { name: /prefer/i }).count() === 1)
      await p.keyboard.press('Escape'); await espera(p, 500)
      await p.getByRole('button', { name: /^Fixar/ }).first().click(); await espera(p, 900)
      await p.evaluate(() => document.activeElement.blur())
      await p.keyboard.press('Control+z'); await espera(p, 1200)
      const fixada = (await api('GET', `/notes/${rascunho}`)).pinned
      conferir('Ctrl+Z fora do texto desfaz o último aviso (fixar)', fixada === false && await p.getByRole('button', { name: /^Fixar/ }).count() > 0, `${fixada}`)
      await p.getByRole('button', { name: /^Fixar/ }).first().click(); await espera(p, 900)
      await p.locator('.kr-workspace .cm-content').click(); await p.keyboard.press('Control+End'); await p.keyboard.type(' zzz'); await p.keyboard.press('Control+z'); await espera(p, 900)
      conferir('Ctrl+Z no texto desfaz o texto, não a fixação', !(await texto(p)).includes('zzz') && await p.getByRole('button', { name: /^Soltar/ }).count() > 0, await texto(p))
      await p.context().close()
      p = await abrir(`/nota/${rascunho}`, { w: 390, h: 844, touch: true })
      await p.locator('.kr-workspace').getByRole('button', { name: /Notas/ }).first().click(); await espera(p, 600)
      const aberta = await p.locator('.ds-app.ds-drawer-open').count()
      await p.keyboard.press('Escape'); await espera(p, 600)
      conferir('Esc fecha a gaveta no celular', aberta === 1 && await p.locator('.ds-app.ds-drawer-open').count() === 0, `${aberta}`)
    },
    // Rotas antigas e novas levam à tela certa e sobrevivem.
    async rotas() {
      const casos = [
        [`#nota/${alvo}`, async (p) => (await texto(p)).startsWith('# Alvo')],
        [`/nota/${alvo}`, async (p) => (await abaAtiva(p)) === 'Alvo'],
        ['/notas/pasta/20%20Notas', async (p) => await p.getByRole('treeitem', { name: /Alvo/ }).count() > 0],
        ['/notas/tag/estudo/calc', async (p) => await p.locator('.ds-side').getByText('Ligacoes').count() > 0],
        ['/notas/raiz', async (p) => await p.locator('.ds-side').getByText('Índice', { exact: true }).count() > 0],
        ['/notas/sem-tag', async (p) => await p.locator('.ds-side').getByText(/Sem tag/).count() > 0],
        ['/notas/fixadas', async (p) => await p.locator('.ds-side').getByText('Canais de Acesso').count() > 0],
        [`/grafo/${alvo}`, async (p) => await p.getByRole('main').locator('svg, canvas').count() > 0],
        ['/grafo/tag/estudo/calc', async (p) => p.getByText('Em volta de “#estudo/calc”').first().waitFor({ timeout: 20000 }).then(() => true, () => false)],
        ['/cards', async (p) => (await p.getByRole('main').innerText()).length > 20],
        ['/cards/leve', async (p) => (await p.getByRole('main').innerText()).length > 0],
        ['/lixeira', async (p) => /lixeira/i.test(await p.getByRole('main').innerText())],
      ]
      for (const [rota, ok] of casos) {
        const p = await abrir(rota); await espera(p, 800)
        conferir(`rota ${rota.replace(alvo, '<id>')}`, await ok(p), await p.getByRole('main').first().innerText())
        await p.context().close()
      }
    },
    // F5 mantém tela, filtro, abas e nota; o filtro sobrevive a abrir uma nota.
    async recarga() {
      const p = await abrir('/notas/tag/estudo/calc')
      await p.locator('.ds-side').getByText('Alvo', { exact: true }).filter({ visible: true }).first().click(); await espera(p, 800)
      await p.locator('.ds-side').getByText('Ligacoes', { exact: true }).filter({ visible: true }).first().click(); await espera(p, 800)
      const filtro = await p.locator('.ds-side').innerText()
      conferir('filtro sobrevive a abrir a nota', /estudo/.test(filtro), filtro)
      const antes = [await nAbas(p), await abaAtiva(p), p.url()]
      await p.reload({ waitUntil: 'networkidle' }); await espera(p, 1500)
      const depois = [await nAbas(p), await abaAtiva(p), p.url()]
      conferir('F5 mantém abas e nota', JSON.stringify(antes) === JSON.stringify(depois), `${antes} → ${depois}`)
      const chaves = await p.evaluate(() => Object.keys(sessionStorage))
      conferir('abas guardadas por conta e espaço', chaves.some((k) => /teste@example\.com.*all|tabs/i.test(k)), chaves.join())
      await p.goto(`${BASE}/kurisu/notas/fixadas`, { waitUntil: 'networkidle' }); await p.reload({ waitUntil: 'networkidle' })
      conferir('F5 mantém o filtro da URL', new URL(p.url()).pathname.endsWith('/notas/fixadas') && await p.locator('.ds-side').getByText('Canais de Acesso').count() > 0, p.url())
    },
    // Teclas do editor e desfazer/refazer.
    async teclas() {
      const p = await abrir(`/nota/${rascunho}`)
      const casos = [
        ['Control+b', 'um dois', 'dois', 'um **dois**'], ['Control+i', 'um dois', 'dois', 'um _dois_'], ['Control+e', 'um dois', 'dois', 'um `dois`'],
        ['Control+Shift+H', 'um dois', 'dois', 'um ==dois=='], ['Control+Shift+K', 'um dois', 'dois', /um \[dois\]\(/], ['Control+Shift+L', 'um dois', 'dois', /<(span|mark)/],
        ['Control+Alt+1', 'um', '', '# um'], ['Control+Alt+2', 'um', '', '## um'], ['Control+Alt+3', 'um', '', '### um'],
        ['Control+Enter', '- [ ] um', '', '- [x] um'], ['Tab', '- um\n- dois', '', /- um\n\s+- dois/], ['Shift+Tab', '- um\n  - dois', '', '- um\n- dois'],
      ]
      for (const [tecla, doc, sel, fim] of casos) {
        await por(p, doc, sel); await p.keyboard.press(tecla); await espera(p, 150)
        const t = await texto(p)
        conferir(`tecla ${tecla}`, typeof fim === 'string' ? t === fim : fim.test(t), JSON.stringify(t))
      }
      await por(p, 'base', ''); await espera(p, 700); await p.keyboard.type(' mais'); await p.keyboard.press('Control+z')
      const sem = await texto(p); await p.keyboard.press('Control+y')
      conferir('desfazer e refazer', sem === 'base' && await texto(p) === 'base mais', `${sem} / ${await texto(p)}`)
      await por(p, 'aaa\nbbb', ''); await p.keyboard.press('Alt+ArrowUp')
      conferir('atalho padrão do CodeMirror (Alt+↑ move a linha)', await texto(p) === 'bbb\naaa', await texto(p))
      await por(p, 'ver aqui', 'aqui'); await p.evaluate(() => navigator.clipboard.writeText('https://example.com')); await p.keyboard.press('Control+v'); await espera(p)
      conferir('colar URL sobre a seleção vira link', await texto(p) === 'ver [aqui](https://example.com)', await texto(p))
    },
    // Cápsula de formatação: abre, aplica, persiste e existe no celular.
    async capsula() {
      for (const [w, touch] of [[1200, false], [390, true]]) {
        const p = await abrir(`/nota/${rascunho}`, { w, h: 844, touch })
        await p.getByRole('button', { name: 'Mostrar formatação' }).click()
        const barra = p.getByRole('toolbar', { name: 'Formatação do texto' })
        const nomes = await barra.getByRole('button').evaluateAll((l) => l.map((e) => e.getAttribute('aria-label') || e.textContent.trim()))
        conferir(`cápsula em ${w}px tem título, lista, tarefa, citação e cores`, ['tulo', 'ista', 'arefa', 'ita', 'or'].every((n) => nomes.some((x) => x.includes(n))), nomes.join('|'))
        for (const [nome, fim] of [[/t[ií]tulo/i, /^#+ um/], [/^lista/i, /^- um/], [/tarefa/i, /^- \[ \] um/], [/cita/i, /^> um/]]) {
          await por(p, 'um', ''); await barra.getByRole('button', { name: nome }).first().click(); await espera(p, 200)
          conferir(`cápsula ${w}px: ${nome.source}`, fim.test(await texto(p)), JSON.stringify(await texto(p)))
        }
        await por(p, 'um', 'um'); await barra.getByRole('button', { name: /cor/i }).first().click(); await espera(p, 300)
        const amostras = await p.getByRole('button', { name: /vermelho|azul|verde/i }).count()
        await p.getByRole('button', { name: /vermelho/i }).first().click(); await espera(p, 300)
        conferir(`cápsula ${w}px: cor`, amostras > 0 && /<(span|mark)/.test(await texto(p)), JSON.stringify(await texto(p)))
        await p.reload({ waitUntil: 'networkidle' }); await espera(p, 800)
        conferir(`cápsula ${w}px continua aberta depois do F5`, await p.getByRole('toolbar', { name: 'Formatação do texto' }).count() === 1)
        await p.getByRole('button', { name: 'Recolher formatação' }).first().click()
        await p.context().close()
      }
    },
    // Ctrl+clique e clique em tag.
    async cliques() {
      const ir = async () => { const p = await abrir(`/nota/${liga}`); await espera(p, 800); return p }
      let p = await ir()
      await p.locator('.cm-content [data-note="Alvo"]').first().click({ modifiers: ['Control'] }); await espera(p, 900)
      conferir('Ctrl+clique em wikilink abre em aba', await abaAtiva(p) === 'Alvo' && await nAbas(p) === 2, `${await nAbas(p)}`)
      await p.context().close(); p = await ir()
      await p.locator('.cm-content [data-note="Nota Que Nao Existe"]').click({ modifiers: ['Control'] }); await espera(p, 1500)
      conferir('Ctrl+clique em wikilink inexistente cria e abre', (await abaAtiva(p)) === 'Nota Que Nao Existe', await abaAtiva(p))
      await p.context().close(); p = await ir()
      await p.context().route('https://example.com/**', (r) => r.fulfill({ body: 'ok' }))
      const [pop] = await Promise.all([p.context().waitForEvent('page'), p.locator('.cm-content [data-href^="http"]').first().click({ modifiers: ['Control'] })])
      conferir('Ctrl+clique em link http abre outra guia', pop.url() === 'https://example.com/x' || pop.url() === 'about:blank', pop.url())
      await p.context().close(); p = await ir()
      await p.locator('.cm-content [data-person-id="1"]').click({ modifiers: ['Control'] }); await espera(p, 900)
      conferir('Ctrl+clique em @pessoa abre a Komi', new URL(p.url()).pathname === '/komi/pessoa/1', p.url())
      await p.context().close(); p = await ir()
      await p.locator('.cm-content [data-ref="frieren:book:7"]').click({ modifiers: ['Control'] }); await espera(p, 900)
      conferir('Ctrl+clique em chip de item abre o agente', new URL(p.url()).pathname.startsWith('/frieren'), p.url())
      await p.context().close(); p = await ir()
      const embed = p.locator('.cm-content .nb-embed-card').first()
      await embed.scrollIntoViewIfNeeded(); await embed.click({ modifiers: ['Control'] }); await espera(p, 900)
      conferir('Ctrl+clique em nota embutida abre', await abaAtiva(p) === 'Alvo', await abaAtiva(p))
      await p.context().close(); p = await ir()
      await p.locator('.cm-content [data-tag="estudo/calc"]').click(); await espera(p, 900)
      const lateral = await p.locator('.ds-side').innerText()
      conferir('clique em #tag abre o modo Tags filtrado', /estudo/.test(lateral) && /Ligacoes/.test(lateral), lateral)
    },
    // Mais → Mover ou renomear, com Desfazer.
    async mover() {
      const id = await nova('Para Mover', '# Para Mover\n')
      const p = await abrir(`/nota/${id}`)
      await p.locator('.kr-workspace').getByRole('button', { name: /^Mais/ }).first().click(); await p.getByText('Mover ou renomear…').click()
      await p.getByRole('dialog').getByRole('textbox', { name: 'Nome do arquivo' }).fill('Movida')
      await p.getByRole('dialog').getByRole('button', { name: 'Salvar' }).click(); await espera(p, 1200)
      const depois = (await api('GET', `/notes/${id}`)).path
      await p.getByRole('button', { name: 'Desfazer', exact: true }).last().click(); await espera(p, 1500)
      conferir('Mais → Mover ou renomear e Desfazer', /Movida/.test(depois) && /Para Mover/.test((await api('GET', `/notes/${id}`)).path), `${depois} → ${(await api('GET', `/notes/${id}`)).path}`)
    },
    // Modelos: pela paleta e pelo menu Kurisu.
    async modelos() {
      for (const via of ['paleta', 'menu']) {
        const p = await abrir(`/nota/${rascunho}`)
        if (via === 'paleta') { await p.keyboard.press('Control+k'); await p.keyboard.type('modelo'); await espera(p, 300); await p.getByRole('option', { name: /a partir de modelo/ }).click() }
        else {
          await p.locator('.ds-side').getByRole('button', { name: /abrir a navegação/ }).click(); await espera(p, 400)
          const item = p.getByRole('button', { name: 'Modelos…' })
          if (!await item.count()) { await p.keyboard.press('Escape'); const nomes = await p.locator('.ds-side button').evaluateAll((l) => l.map((e) => e.getAttribute('aria-label') || e.textContent.trim())); conferir('modelo no menu do cabeçalho', false, nomes.join('|')); await p.context().close(); continue }
          await item.click()
        }
        await p.getByRole('list', { name: 'Modelos' }).getByText('Nota de leitura').click(); await espera(p, 1500)
        conferir(`nova nota a partir de modelo (${via})`, /## Ideia principal/.test(await texto(p)), await texto(p))
        await p.context().close()
      }
    },
    // Preferências: perfil novo nasce lisa/1,5; perfil antigo mantém as escolhas e vira versão 4.
    async prefs() {
      const lisa = async (p) => p.evaluate(() => { const l = [...document.querySelectorAll('.kr-workspace .cm-line')].find((e) => e.textContent.startsWith('texto')); const s = getComputedStyle(l); return { fam: s.fontFamily.split(',')[0], lh: (parseFloat(s.lineHeight) / parseFloat(s.fontSize)).toFixed(2), v: JSON.parse(localStorage.getItem('ds:prefs:kurisu') || '{}') } })
      let p = await abrir(`/nota/${alvo}`); await espera(p, 800)
      const novo = await lisa(p)
      conferir('perfil novo: letra lisa, entrelinha 1,5, versão 4', !/newsreader/i.test(novo.fam) && novo.lh === '1.50' && novo.v.v === 4, JSON.stringify(novo))
      await p.context().close()
      p = await abrir(`/nota/${alvo}`, { antes: () => { if (!sessionStorage.getItem('x')) { sessionStorage.setItem('x', '1'); localStorage.setItem('ds:prefs:kurisu', JSON.stringify({ font: 'serif', leading: 1.8, listView: 'titles', dailyGoal: 100, v: 3 })) } } }); await espera(p, 800)
      const velho = await lisa(p)
      conferir('perfil antigo: escolhas mantidas e versão 4', /newsreader/i.test(velho.fam) && velho.lh === '1.80' && velho.v.v === 4 && velho.v.listView === 'titles' && velho.v.dailyGoal === 100, JSON.stringify(velho))
    },
    // Grafo, Estatísticas e Sincronização abrem com o servidor real.
    async telas() {
      let p = await abrir('/grafo'); await espera(p, 1500)
      const g = await p.getByRole('main').innerText()
      conferir('grafo abre com modos e filtros', await p.getByRole('main').locator('svg, canvas').count() > 0, g)
      await p.context().close(); p = await abrir('/estatisticas'); await espera(p, 800)
      conferir('estatísticas abrem', /palavras/i.test(await p.getByRole('main').innerText()))
      await p.context().close(); p = await abrir(`/nota/${alvo}`)
      await p.keyboard.press('Control+k'); await p.keyboard.type('Obsidian'); await espera(p, 800); await p.getByRole('option', { name: /Sincronizar com o Obsidian/ }).click(); await espera(p, 1500)
      const d = p.getByRole('dialog')
      conferir('sincronização abre', await d.count() === 1 && /obsidian|git/i.test(await d.innerText()), await p.locator('body').innerText())
    },
    // Laboratório do Design System continua montando o editor compartilhado.
    async laboratorio() {
      const p = await abrir(''); await p.goto(`${BASE}/design`, { waitUntil: 'networkidle' })
      await p.getByRole('button', { name: /caderno|notebook|nota/i }).first().click(); await espera(p, 1500)
      conferir('laboratório monta o editor', await p.locator('.cm-editor').count() > 0, await p.locator('body').innerText())
    },
  }

  for (const [nome, grupo] of Object.entries(grupos)) {
    if (SO.length && !SO.includes(nome)) continue
    try { await grupo() } catch (e) { conferir(`grupo ${nome}`, false, e.message.split('\n').slice(0, 4).join(' ')) }
    for (const c of b.contexts()) await c.close()
  }
  await b.close()
  console.log(falhas.length ? `${falhas.length} falha(s).` : 'Tudo certo.')
  process.exit(falhas.length ? 1 : 0)
})()
