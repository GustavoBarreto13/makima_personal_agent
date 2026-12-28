// Avisos do PWA no padrão visual do Design System (reaproveita o `.ds-toast`):
//   - "Nova versão disponível" com botão Atualizar;
//   - "Pronto para uso offline" (uma vez, some sozinho);
//   - "Sem conexão" enquanto o aparelho estiver offline;
//   - "N alterações aguardando internet", as que o servidor recusou e as notas com duas versões, com "Ver".
// Fica fora dos shells (montado em main.tsx) para valer em qualquer tela, inclusive no login.

import { useEffect, useState, useSyncExternalStore } from 'react'
import { Icon } from '../design/ui/Icon'
import { api } from '../lib/api'
import { usePendingWrites } from '../lib/offlineWrites'
import { servedFrom, watchServed } from '../offline/layer'
import { copyFrom } from '../offline/text'
import { showPending } from '../offline/PendingWrites'
import { openWork, type OpenWork } from './openWork'
import { applyUpdate, dismissPwaNotices, usePwaState } from './register'
import { isDesktop } from '../native/desktop'

/** Quanto tempo o aviso "pronto para uso offline" fica na tela (ms). */
const OFFLINE_READY_MS = 5000

/** Depois de uma semana, a cópia é velha. */
const OLD_MS = 7 * 86_400_000

export function PwaPrompt() {
  const { needRefresh, offlineReady, offline } = usePwaState()
  const from = useSyncExternalStore(watchServed, servedFrom)
  const { pending, checking, failed, conflicts } = usePendingWrites()
  // As janelas pequenas do programa não têm onde abrir a lista: lá o aviso só informa.
  const see = location.pathname.startsWith('/janela') ? null : <button type="button" onClick={showPending}>Ver</button>
  // Algo aberto que a atualização interromperia: pede confirmação antes de recarregar.
  const [holding, setHolding] = useState<OpenWork>(null)

  const update = async () => {
    const open = await openWork(async () => !!(await api.get('/api/tasks/focus/active')))
    if (open) setHolding(open)
    else applyUpdate()
  }
  const later = () => { setHolding(null); dismissPwaNotices() }

  // O aviso de "pronto offline" é só informativo: some sozinho.
  useEffect(() => {
    if (!offlineReady || needRefresh) return
    const t = setTimeout(dismissPwaNotices, OFFLINE_READY_MS)
    return () => clearTimeout(t)
  }, [offlineReady, needRefresh])

  if (!needRefresh && !offlineReady && !offline && pending === 0 && failed.length === 0 && conflicts.length === 0) return null

  return (
    // `.ds-toasts` é absoluto dentro dos shells; aqui ancoramos na janela inteira.
    <div className="ds-toasts" data-app style={{ position: 'fixed' }} aria-live="polite">
      {offline && (
        <div className="ds-toast" role="status">
          {/* No app a cópia tem data. Velha demais, o aviso diz isso: número antigo não pode parecer de agora. */}
          <span>{!from ? 'Sem conexão — mostrando o que está salvo neste aparelho.'
            : Date.now() - from > OLD_MS ? `Sem conexão. Estes dados são ${copyFrom(from)} e podem ter mudado.` : `Sem conexão. Cópia ${copyFrom(from)}.`}</span>
        </div>
      )}
      {checking && (
        <div className="ds-toast" role="status">
          <span>A conexão caiu no meio do envio. Conferindo se foi salvo…</span>
        </div>
      )}
      {pending > 0 && !checking && (
        <div className="ds-toast" role="status">
          <span>{pending} {pending > 1 ? 'alterações aguardam' : 'alteração aguarda'} a internet para ser enviada{pending > 1 ? 's' : ''}.</span>
          {see}
        </div>
      )}
      {failed.length > 0 && (
        <div className="ds-toast" role="alert">
          <span>{failed.length} {failed.length > 1 ? 'alterações feitas sem internet foram recusadas' : 'alteração feita sem internet foi recusada'} pelo servidor.</span>
          {see}
        </div>
      )}
      {conflicts.length > 0 && (
        <div className="ds-toast" role="status">
          <span>{conflicts.length > 1 ? `${conflicts.length} notas mudaram` : `“${conflicts[0].title}” mudou`} também em outro aparelho. As duas versões estão guardadas.</span>
          {see}
        </div>
      )}
      {needRefresh && (
        <div className="ds-toast" role="status">
          <span>{holding === 'writing' ? 'Há um texto que ainda não foi salvo. Atualizar agora pode apagá-lo.'
            : holding === 'focus' ? 'Você está em foco. O tempo continua contando depois de atualizar.'
              : 'Nova versão da Makima disponível.'}</span>
          <button type="button" onClick={holding ? applyUpdate : () => void update()}>{holding ? 'Atualizar mesmo assim' : 'Atualizar'}</button>
          <button type="button" className="ds-tx" aria-label="Agora não" onClick={later}>
            <Icon name="close" size={14} />
          </button>
        </div>
      )}
      {/* No programa do Windows este recado não ajuda: ele apareceria de novo em cada janelinha. */}
      {offlineReady && !needRefresh && !isDesktop() && (
        <div className="ds-toast" role="status">
          <span>Pronto: a Makima já abre sem internet.</span>
        </div>
      )}
    </div>
  )
}
