// O que os modos não podem errar: perder a organização que já existia, não voltar atrás e não acabar na virada do dia.

import { describe, expect, it } from 'vitest'
import { ACTIONS } from '../../quick/catalog'
import { BLOCKS, blockList, moveBlock, setBlockMode, type HomePrefs } from './lib'
import { CALM, DAY, allModes, convert, createMode, currentMode, dropMode, editMode, modeId, modeShortcuts, showsJournal, switchTo, undoSwitch } from './modes'

const TODAY = '2026-12-27'
const TOMORROW = '2026-12-28'
/** Hoje já personalizado, de antes dos modos existirem. */
const OLD: HomePrefs = { order: [], hidden: [], blocks: { order: ['numeros', 'agora'], hidden: ['continuar'], collapsed: [] } }

describe('o que o modo muda por fora só com aceite', () => {
  it('sem widget ligado nada é enviado; ligado, vão os atalhos e o projeto, e a Baixa energia vale só hoje', async () => {
    const { overlayOf } = await import('./modeWidgets')
    const work = currentMode({ ...OLD, mode: 'trabalho' }, TODAY)
    expect(overlayOf(work, work.shortcuts, TODAY)).toBeNull()
    expect(overlayOf({ ...work, widgets: [7], ref: { kind: 'project', id: '3', name: 'Casa' } }, work.shortcuts, TODAY))
      .toEqual({ widgets: [7], buttons: ['tarefa', 'nota', 'foco', 'pessoa'], project: { id: '3', name: 'Casa' } })
    const calm = currentMode({ ...OLD, mode: CALM, modeUntil: TODAY }, TODAY)
    expect(overlayOf({ ...calm, widgets: [7] }, calm.shortcuts, TODAY)?.day).toBe(TODAY)
  })
  it('o silêncio vai até a meia-noite de São Paulo', async () => {
    const { minutesLeft } = await import('./modeQuiet')
    expect(minutesLeft(Date.parse('2026-12-27T22:30:00-03:00'))).toBe(90)
  })
})

describe('modos do Hoje', () => {
  it('a organização que já existia vira Meu dia, sem mostrar os blocos novos', () => {
    const prefs = { ...OLD, ...convert(OLD, TODAY) }
    expect(modeId(prefs, TODAY)).toBe(DAY)
    const shown = blockList(currentMode(prefs, TODAY).blocks).filter((b) => b.mode !== 'hidden').map((b) => b.id)
    expect(shown).toEqual(['numeros', 'agora', 'prioridades', 'compromissos', 'atencao', 'fixados'])
    expect(convert(prefs, TODAY)).toBeNull()
    // Mexer num bloco antigo não faz os novos aparecerem de surpresa.
    const moved = moveBlock(setBlockMode(OLD.blocks, 'continuar', 'open'), 'agora', -1)
    expect(blockList(moved).filter((b) => b.mode !== 'hidden')).toHaveLength(7)
  })

  it('o Dia leve de hoje vira Baixa energia; o de ontem não', () => {
    expect(modeId({ ...OLD, ...convert({ ...OLD, lightDay: TODAY }, TODAY) }, TODAY)).toBe(CALM)
    expect(modeId({ ...OLD, ...convert({ ...OLD, lightDay: '2026-12-26' }, TODAY) }, TODAY)).toBe(DAY)
  })

  it('Baixa energia acaba na virada do dia e devolve o modo de antes', () => {
    const work = { ...OLD, ...switchTo(OLD, 'trabalho', TODAY) }
    const calm = { ...work, ...switchTo(work, CALM, TODAY) }
    expect([modeId(calm, TODAY), modeId(calm, TOMORROW)]).toEqual([CALM, 'trabalho'])
    // Ligar de novo o que já está ligado não esquece para onde voltar.
    expect(modeId({ ...calm, ...switchTo(calm, CALM, TODAY) }, TOMORROW)).toBe('trabalho')
  })

  it('Desfazer devolve exatamente o que era, e trocar só mexe no modo', () => {
    const calm = { ...OLD, ...convert(OLD, TODAY), ...switchTo(OLD, CALM, TODAY) }
    const change = switchTo(calm, 'lazer', TODAY)
    expect(Object.keys(change).sort()).toEqual(['mode', 'modeBefore', 'modeUntil'])
    expect({ ...calm, ...change, ...undoSwitch(calm) }).toEqual(calm)
  })

  it('cria até três modos, e apagar o que está em uso volta para Meu dia', () => {
    let prefs: HomePrefs = { ...OLD, ...convert(OLD, TODAY) }
    const ids = [1, 2, 3].map((n) => { const made = createMode(prefs, `Meu ${n}`, currentMode(prefs, TODAY), n)!; prefs = { ...prefs, ...made.change }; return made.id })
    expect(createMode(prefs, 'Mais um', currentMode(prefs, TODAY), 4)).toBeNull()
    prefs = { ...prefs, ...switchTo(prefs, ids[0], TODAY) }
    expect(currentMode(prefs, TODAY).name).toBe('Meu 1')
    expect(modeId({ ...prefs, ...dropMode(prefs, ids[0]) }, TODAY)).toBe(DAY)
  })

  it('restaurar um modo pronto tira só as mudanças dele', () => {
    const edited = { ...OLD, ...editMode(OLD, 'trabalho', { shortcuts: ['trip'] }) }
    expect(currentMode({ ...edited, mode: 'trabalho' }, TODAY).shortcuts).toEqual(['trip'])
    expect(currentMode({ ...edited, ...dropMode(edited, 'trabalho'), mode: 'trabalho' }, TODAY).shortcuts).toContain('task')
  })

  it('nenhum modo pronto leva à saúde ou ao diário', () => {
    // Maomao é saúde e Violet é o diário. Meu dia fica de fora: os atalhos dele são os que a pessoa escolheu.
    const forbidden = ACTIONS.filter((a) => a.owner === 'maomao' || a.owner === 'violet').map((a) => a.id)
    for (const mode of allModes({ order: [], hidden: [] }).filter((m) => m.id !== DAY)) {
      expect(modeShortcuts(mode, []).filter((id) => forbidden.includes(id))).toEqual([])
      expect(showsJournal(mode)).toBe(false)
    }
    expect(BLOCKS.some((b) => /sa[uú]de|di[aá]rio|sintoma/i.test(b.label))).toBe(false)
  })
})
