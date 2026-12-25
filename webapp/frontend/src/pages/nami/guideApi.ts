// Guia da Nami (spec 092, US 8): lembrar, no servidor, que o passeio já apareceu.

import { api } from '../../lib/api'

export const guideApi = {
  get: (): Promise<{ tour_visto: boolean }> => api.get('/api/finances/guide'),
  tourSeen: (): Promise<{ tour_visto: boolean }> => api.post('/api/finances/guide/tour-seen', {}),
}
