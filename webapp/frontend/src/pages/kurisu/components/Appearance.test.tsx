// Aparência do texto do Caderno: migração das preferências antigas, valores efetivos e variáveis CSS.

import { describe, expect, it } from 'vitest'
import { DEFAULT_PREFS, migratePrefs, PREFS_VERSION, type KurisuPrefs } from '../context'
import { appearanceStyle, effectiveAppearance } from './Appearance'

const prefs = (over: Partial<KurisuPrefs> = {}): KurisuPrefs => ({ ...DEFAULT_PREFS, ...over })

describe('migratePrefs', () => {
  it('leva quem tinha a letra lisa gravada (preferência antiga, sem versão) para a letra de livro, uma vez', () => {
    expect(migratePrefs(prefs({ font: 'sans', v: 0 }))).toEqual({ font: 'serif', capsule: false, v: PREFS_VERSION })
    // quem já estava na v2 (e pode ter escolhido a letra lisa) só recebe a cápsula recolhida
    expect(migratePrefs(prefs({ font: 'sans', capsule: true, v: 2 }))).toEqual({ capsule: false, v: PREFS_VERSION })
  })
  it('não mexe em quem já está na versão atual (a escolha pela letra lisa depois disso é respeitada)', () => {
    expect(migratePrefs(prefs({ font: 'sans', v: PREFS_VERSION }))).toBeNull()
  })
})

describe('effectiveAppearance', () => {
  it('sem escolha, usa o padrão de cada fonte', () => {
    expect(effectiveAppearance(prefs({ font: 'serif' }))).toMatchObject({ size: 19, leading: 1.75 })
    expect(effectiveAppearance(prefs({ font: 'sans' }))).toMatchObject({ size: 17, leading: 1.7 })
  })
  it('com escolha, usa o valor escolhido', () => {
    expect(effectiveAppearance(prefs({ textSize: 21, leading: 1.9, measure: 80 }))).toEqual({ size: 21, leading: 1.9, measure: 80 })
  })
})

describe('appearanceStyle', () => {
  it('só põe tamanho e entrelinha quando a pessoa escolheu (o editor cuida do padrão)', () => {
    expect(appearanceStyle(prefs())).toEqual({ '--kr-measure': '68' })
    expect(appearanceStyle(prefs({ textSize: 20, leading: 1.8 }))).toEqual({ '--ds-note-size': '20px', '--ds-note-leading': '1.8', '--kr-measure': '68' })
  })
})
