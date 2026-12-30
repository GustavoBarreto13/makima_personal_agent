// Guardrail (spec 090): todo aviso com Desfazer também precisa aparecer em "Desfazer ações recentes", senão a volta some
// quando o aviso fecha ou a página recarrega. O caminho normal é `toastUndo`, que usa o registro do servidor.

import { describe, expect, it } from 'vitest'

const sources = import.meta.glob<string>(['../**/*.{ts,tsx}', '!../**/*.test.*', '!../cards/**'], { query: '?raw', import: 'default', eager: true })

/** Quem monta o próprio Desfazer, e por que a ação não se perde. */
const OWN: Record<string, string> = {
  './undo.ts': 'é o toastUndo/runUndo: os ids são do servidor',
  '../components/NoteWorkspace.tsx': 'propriedade: grava com `mark`, e o servidor registra (test_kurisu_undo_db.py)',
  '../components/Appearance.tsx': 'fica em prefs.appearanceUndo, que o UndoDialog lista',
  '../components/explorer/Explorer.tsx': 'recolher pastas é só vista: nada foi gravado na nota',
  '../screens/Graph.tsx': 'filtros e aparência do mapa são só vista: ficam no aparelho, nada muda nas notas',
}

describe('Desfazer do Caderno', () => {
  it('nenhum aviso novo cria um Desfazer que só existe no aviso', () => {
    const found = Object.keys(sources).filter((f) => /\btoast\([^\n]*\bundo:/.test(sources[f]))
    expect(found.sort(), 'Use toastUndo com o undo_id da resposta').toEqual(Object.keys(OWN).sort())
  })

  it('a aparência e as ações do servidor estão na mesma lista', () => {
    expect(sources['../components/UndoDialog.tsx']).toMatch(/undoList\(\)[\s\S]*appearanceUndo/)
  })
})
