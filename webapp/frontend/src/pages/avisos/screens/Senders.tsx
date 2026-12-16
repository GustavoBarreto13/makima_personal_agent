// Remetentes de newsletter: ver quem manda, reexibir o que foi ocultado, ocultar ou descadastrar.

import { useCallback, useEffect, useState } from 'react'
import { Button, confirm, EmptyState, ErrorState, LoadingState, toast } from '../../../design'
import { avisosApi, notifyChanged } from '../notificationsApi'
import type { Sender } from '../types'

// Texto mostrado para cada estado do remetente.
const STATE_LABEL: Record<Sender['state'], string> = { active: 'Ativa', hidden: 'Oculta', unsubscribed: 'Descadastrada' }

export function Senders() {
  const [senders, setSenders] = useState<Sender[] | null>(null)
  const [error, setError] = useState(false)

  // Busca os remetentes; em falha mostra o estado de erro com "Tentar de novo".
  const load = useCallback(() => {
    setError(false)
    avisosApi.senders().then((r) => setSenders(r.senders)).catch(() => setError(true))
  }, [])
  useEffect(load, [load])

  // Executa uma ação simples (ocultar/mostrar), avisa o resultado, atualiza o sino de avisos e recarrega a lista.
  const run = async (action: () => Promise<unknown>, done: string) => {
    try {
      await action()
      toast(done)
      notifyChanged()
      load()
    } catch {
      toast('Não consegui concluir.', { tone: 'error' })
    }
  }

  // Descadastrar pede confirmação (é uma ação que o remetente pode não desfazer).
  const unsubscribe = async (s: Sender) => {
    const ok = await confirm({
      title: `Descadastrar de ${s.from_name}?`,
      body: 'A Makima pede o descadastro ao remetente e oculta as edições. Se ele exigir um passo manual, abro o link para você concluir.',
      confirmLabel: 'Descadastrar',
      danger: true,
    })
    if (!ok) return
    try {
      const res = await avisosApi.unsubscribe(s.id)
      toast(res.message)
      if (res.action === 'open' && res.url) {
        // 'mailto:' abre o app de e-mail; link web abre em outra aba sem dar acesso à nossa página (noopener).
        if (res.url.startsWith('mailto:')) window.location.href = res.url
        else window.open(res.url, '_blank', 'noopener,noreferrer')
      }
      notifyChanged()
      load()
    } catch {
      toast('Não consegui descadastrar.', { tone: 'error' })
    }
  }

  if (error) return <ErrorState onRetry={load} />
  if (!senders) return <LoadingState variant="row" count={5} />
  if (!senders.length) {
    return <EmptyState icon="mail" title="Nenhuma newsletter ainda" hint="Quando a Lucy encontrar newsletters na sua caixa de entrada, os remetentes aparecem aqui." />
  }

  return (
    <ul className="av-senders">
      {senders.map((s) => (
        <li key={s.id} className="av-sender" data-state={s.state}>
          <div className="av-sender-txt">
            <b>{s.from_name}</b>
            <span className="ds-mono">{s.from_addr} · {s.editions} {s.editions === 1 ? 'edição' : 'edições'}</span>
          </div>
          <span className="av-state ds-mono">{STATE_LABEL[s.state]}</span>
          <span className="av-sender-act">
            {s.state === 'active'
              ? <Button size="sm" icon="eye-off" onClick={() => void run(() => avisosApi.hideSender(s.id), 'Newsletter oculta.')}>Ocultar</Button>
              : <Button size="sm" icon="eye" onClick={() => void run(() => avisosApi.unhideSender(s.id), 'Newsletter volta a aparecer.')}>Mostrar de novo</Button>}
            {s.state !== 'unsubscribed' && s.can_unsubscribe && <Button size="sm" variant="danger" onClick={() => void unsubscribe(s)}>Descadastrar</Button>}
          </span>
        </li>
      ))}
    </ul>
  )
}
