// Testes de lib/deepLink.ts: makima://<agente>/<caminho> → rota do React Router.

import { describe, expect, it } from 'vitest'
import { parseDeepLink } from './deepLink'

describe('parseDeepLink', () => {
  it.each([
    ['makima://kaguya', '/kaguya'],
    ['makima://kaguya/', '/kaguya'],
    ['makima://nami', '/nami'],
    ['makima://makima', '/'],
    ['makima://makima/conversar', '/#conversar'], // o hub ainda navega por #hash
    ['makima://kaguya/novo', '/kaguya/novo'],
    ['makima://futaba/jogo/5', '/futaba/jogo/5'],
    ['makima://frieren/livro/12', '/frieren/livro/12'],
    ['makima://kaguya/lista/7', '/kaguya/lista/7'],
    ['makima://violet/hoje', '/violet/hoje'],
    ['makima://violet/naodito/novo', '/violet/naodito/novo'], // atalho do ícone: registrar um não dito
    ['MAKIMA://Yato/viagem/3', '/yato/viagem/3'], // esquema e agente sem diferenciar maiúsculas
    ['makima://avisos/41', '/avisos/ler/41'], // Central de Avisos (spec 078): abre o aviso na leitura
    ['makima://avisos', '/avisos'],
    ['makima://frieren/registrar', '/frieren?registrar=1'], // botões do widget de Captura (spec 098)
    ['makima://makima/registrar', '/?registrar=1'],
    ['makima://kurisu', '/kurisu'], // Caderno (spec 080)
    ['makima://capturar', '/?registrar=1'], // blocos do painel rápido (spec 100)
    ['makima://capturar/expense', '/?registrar=1&tipo=expense'],
    ['makima://foco', '/kaguya/foco'],
    ['makima://falar', '/?falar=1'],
  ])('%s → %s', (link, rota) => {
    expect(parseDeepLink(link)).toBe(rota)
  })

  it('ignora query e fragmento que vierem no link', () => {
    expect(parseDeepLink('makima://akane/filme/9?utm=x#abc')).toBe('/akane/filme/9')
  })

  it.each([
    ['https://makima.exemplo.com/kaguya'], // esquema errado
    ['javascript:alert(1)'],
    ['makima://'],
    ['makima:///'],
    ['makima://agente-inexistente/x'],
    ['makima://lucy/x'], // agente ainda "em breve" (sem tela)
    ['makima://kaguya/../../etc/passwd'],
    ['makima://capturar/a/b'],
    ['makima://kaguya/<script>'],
    ['makima://kaguya/a b'],
    [`makima://kaguya/${'a'.repeat(400)}`],
  ])('recusa %j', (link) => {
    expect(parseDeepLink(link)).toBeNull()
  })
})
