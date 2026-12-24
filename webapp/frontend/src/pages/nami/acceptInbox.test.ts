// O que "Tá certo", "É essa" e "É outra" mandam de verdade para o servidor (corpo do POST /inbox/accept).

import { expect, it, vi } from 'vitest'

const post = vi.hoisted(() => vi.fn(async () => ({})))
vi.mock('../../lib/api', async (original) => ({ ...(await original<object>()), api: { post } }))

import { namiApi } from './namiApi'

it('manda só as decisões que a pessoa tomou', async () => {
  await namiApi.acceptInbox(['a'])
  expect(post).toHaveBeenLastCalledWith('/api/finances/inbox/accept', { ids: ['a'] })
  await namiApi.acceptInbox(['a'], { recurrence_ids: { a: 'r1' } })
  expect(post).toHaveBeenLastCalledWith('/api/finances/inbox/accept', { ids: ['a'], recurrence_ids: { a: 'r1' } })
  await namiApi.acceptInbox(['a'], { force_ids: ['a'] })
  expect(post).toHaveBeenLastCalledWith('/api/finances/inbox/accept', { ids: ['a'], force_ids: ['a'] })
  await namiApi.acceptInbox(['a'], { force_ids: ['a'], installment_refund_ids: { a: 'g1' } })
  expect(post).toHaveBeenLastCalledWith('/api/finances/inbox/accept', { ids: ['a'], force_ids: ['a'], installment_refund_ids: { a: 'g1' } })
})
