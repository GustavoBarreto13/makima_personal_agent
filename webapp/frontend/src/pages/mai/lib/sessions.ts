// Tirar uma sessão do diário. Não pede confirmação: o Desfazer devolve tudo.

import type { MaiCtx } from '../context'
import { maiApi } from '../maiApi'
import type { WatchLog } from '../types'
import { logLabel } from './log'

export const deleteSession = (mai: MaiCtx, l: WatchLog): Promise<boolean> =>
  mai.change(l.series_id, () => maiApi.deleteLog(l.id), `${logLabel(l)} saiu do diário`)
