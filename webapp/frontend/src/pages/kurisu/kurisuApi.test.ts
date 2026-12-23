// O explorador (spec 090) pede a árvore com todos os arquivos; quem usa a árvore antiga não pode passar a pagar por isso.
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../../lib/api'
import { kurisuApi } from './kurisuApi'

describe('árvore do Caderno', () => {
  beforeEach(() => { vi.restoreAllMocks() })

  it('pede os arquivos só no método do explorador, respeitando o espaço', async () => {
    const get = vi.spyOn(api, 'get').mockResolvedValue({} as never)
    await kurisuApi.explorerTree('work')
    await kurisuApi.explorerTree('all')
    await kurisuApi.tree('work')
    expect(get.mock.calls.map(([url]) => url)).toEqual([
      '/api/kurisu/tree?space=work&include_files=true',
      '/api/kurisu/tree?include_files=true',
      '/api/kurisu/tree?space=work',
    ])
  })
})
