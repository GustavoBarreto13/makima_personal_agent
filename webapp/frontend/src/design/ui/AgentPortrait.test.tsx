// @vitest-environment jsdom
// Testes da "arte do dia" (spec 087, história 5): ciclos sem repetição, favoritos e reservas de imagem.
import { fireEvent, render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { AgentPortrait, dailyIndex, favoriteAgents } from './AgentPortrait'

describe('Artes do Hub', () => {
  // Cada ciclo mostra todas as artes uma vez e a virada de ciclo não repete a arte do dia anterior.
  it.each([1, 2, 3, 4, 7])('percorre ciclos com %i variantes sem repetir na virada', count => {
    const days = Array.from({ length: count * 4 }, (_, i) =>
      dailyIndex('makima', count, new Date(i * 86400000).toISOString()))
    for (let i = 0; i < days.length; i += count) {
      expect(new Set(days.slice(i, i + count)).size).toBe(count)
      if (i && count > 1) expect(days[i]).not.toBe(days[i - 1])
    }
  })

  // Mesma personagem, catálogo e data → mesma arte (é o que garante desktop = Android).
  it('é determinística para a mesma data', () => {
    expect(dailyIndex('kaguya', 5, '2027-01-04')).toBe(dailyIndex('kaguya', 5, '2027-01-04'))
  })

  it('descarta agentes ausentes e duplicados sem alterar a ordem', () => {
    expect(favoriteAgents(['mai', 'ausente', 'mai', 'nami']).map(a => a.id)).toEqual(['mai', 'nami'])
  })

  // Imagem indisponível: cai no retrato original e, se ele também falhar, na silhueta padrão.
  it('usa o retrato original e depois a silhueta quando as imagens falham', () => {
    const { container } = render(<AgentPortrait agent="nami" src="/original.png" alt="Nami" />)
    const img = container.querySelector('img')!
    expect(img.getAttribute('src')).toBe('/original.png')
    fireEvent.error(img)
    expect(container.querySelector('img')).toBeNull()
    expect(container.querySelector('svg')).not.toBeNull()
    expect(container.querySelector('[role="img"]')?.getAttribute('aria-label')).toBe('Nami')
  })
})
