import { describe, expect, it } from 'vitest'
import { memoryStorage, readJSON } from '../../../design/core/ports'
import { DEFAULT_PREFS, migratePrefs, PREFS_VERSION } from '../context'
import { appearanceStyle, effectiveAppearance } from './Appearance'

describe('migração da aparência', () => {
  it('preenche chaves ausentes antes de versionar um perfil novo ou legado parcial', () => {
    const storage = memoryStorage()
    expect(readJSON(storage, 'perfil', DEFAULT_PREFS)).toMatchObject({ font: 'sans', measure: 100 })
    storage.set('perfil', JSON.stringify({ font: 'serif', capsule: true, collapsed: ['folder:Diário'] }))
    const prefs = readJSON(storage, 'perfil', DEFAULT_PREFS)
    expect({ ...prefs, ...migratePrefs(prefs) }).toMatchObject({
      v: PREFS_VERSION, font: 'serif', measure: 100, capsule: true, collapsed: ['folder:Diário'],
    })
  })

  it('preserva qualquer escolha explícita, inclusive a antiga entrelinha padrão', () => {
    const legacy = {
      ...DEFAULT_PREFS, v: 3, font: 'serif', leading: 1.75, textSize: 19, measure: 68, smartTypography: false,
      listView: 'titles', dailyGoal: 100, art: 'caderno', space: 'work', capsule: true, collapsed: ['folder:Inbox'],
    } as const
    const saved = { ...legacy, collapsed: [...legacy.collapsed] }
    expect(migratePrefs(saved)).toEqual({ v: 4 })
    expect(effectiveAppearance(saved)).toEqual({ size: 19, leading: 1.75, measure: 68 })
    expect(migratePrefs({ ...saved, ...migratePrefs(saved) })).toBeNull()
    expect(migratePrefs({ v: 5 })).toBeNull()
  })

  it('usa as medidas novas em valores nulos sem trocar a fonte escolhida', () => {
    expect(effectiveAppearance({ ...DEFAULT_PREFS, font: 'serif' })).toEqual({ size: 17, leading: 1.5, measure: 100 })
    expect(appearanceStyle(DEFAULT_PREFS)).toEqual({ '--kr-note-size': '17px', '--kr-note-leading': '1.5', '--kr-measure': '100' })
    expect(appearanceStyle({ ...DEFAULT_PREFS, textSize: 20, leading: 1.8, measure: 80 })).toEqual({
      '--kr-note-size': '20px', '--kr-note-leading': '1.8', '--kr-measure': '80',
    })
  })
})
