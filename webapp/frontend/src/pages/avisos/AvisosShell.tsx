// Central de Avisos — tudo que os agentes enviam (digests, lembretes, alertas, newsletters), para ler com calma.
// Sobre o AppShell do Design System, arte "Papel de carta" por padrão. Rota `/avisos`; as telas vivem no hash
// (#notificacoes, #newsletters — cada uma com /lidas —, #arquivadas, #canais, #remetentes) e a leitura em
// #<aba>[/lidas]/ler/<id> (spec 078). Notificações e Newsletters são espaços separados; Arquivadas reúne os dois.

import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import '../../design'
import { AppShell, DEFAULT_READER_PREFS, ReaderFontChoice, SettingRow, toast, usePrefs, type NavGroup, type ReaderPrefs } from '../../design'
import { getAgent } from '../../design/core/agents'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { AGENT_TABS } from '../../lib/agentTabs'
import { hasReadFilter, hashFor, routeFromHash, type Route } from './lib'
import { avisosApi, notifyChanged } from './notificationsApi'
import { Channels } from './screens/Channels'
import { Inbox } from './screens/Inbox'
import { Senders } from './screens/Senders'
import type { ListView, View } from './types'
import { useUnreadCount } from './useUnreadCount'
import './avisos.css'

// A Central de Avisos pertence à Makima (não a um agente especialista): usa o retrato e as cores dela.
const AGENT = getAgent('makima')
const ART_OPTIONS = [{ value: 'default', label: 'Padrão' }, { value: 'papel', label: 'Papel de carta' }]

// Preferências salvas no aparelho: arte de fundo e o jeito de ler (fonte, tamanho) das newsletters.
interface AvisosPrefs {
  art: string
  reader: ReaderPrefs
}
const DEFAULT_PREFS: AvisosPrefs = { art: 'papel', reader: DEFAULT_READER_PREFS }

// Título e subtítulo da barra superior de cada tela.
const TITLES: Record<View, [string, string]> = {
  notifications: ['Notificações', 'Digests, lembretes e alertas dos agentes'],
  newsletters: ['Newsletters', 'Para ler com calma'],
  archived: ['Arquivadas', 'Notificações e newsletters que você guardou'],
  channels: ['Canais', 'Onde cada aviso deve chegar'],
  senders: ['Remetentes', 'Quem manda newsletter'],
}

// Telas de lista (com abas lidas/não lidas e leitura) × telas de configuração (canais, remetentes).
const isList = (v: View): v is ListView => v === 'notifications' || v === 'newsletters' || v === 'archived'

/** Shell da Central de Avisos: a rota vive no hash (`#notificacoes`, `#newsletters/lidas/ler/<id>`…). */
export function AvisosShell() {
  useDocumentTitle('Avisos · Makima', AGENT_TABS.makima.icon)
  const navigate = useNavigate()
  const [prefs, setPrefs] = usePrefs<AvisosPrefs>('avisos', DEFAULT_PREFS)
  const [route, setRoute] = useState<Route>(() => routeFromHash(window.location.hash))
  const [rev, setRev] = useState(0)
  // Contadores do sino e da aba Newsletters (atualizam quando algo muda, via `notifyChanged`).
  const { total, newsletters } = useUnreadCount()

  // Voltar/avançar do navegador e links com # trocam a tela sem recarregar a página.
  useEffect(() => {
    const on = () => setRoute(routeFromHash(window.location.hash))
    window.addEventListener('hashchange', on)
    window.addEventListener('popstate', on)
    return () => { window.removeEventListener('hashchange', on); window.removeEventListener('popstate', on) }
  }, [])

  // `replace` troca a entrada do histórico (usado ao abrir/fechar a leitura, para o voltar não passar por estados intermediários).
  const goto = useCallback((to: Route, replace = false) => {
    setRoute(to)
    const hash = `#${hashFor(to)}`
    if (window.location.hash !== hash) {
      const url = `${window.location.pathname}${hash}`
      if (replace) window.history.replaceState(window.history.state, '', url)
      else window.history.pushState(window.history.state, '', url)
    }
    window.scrollTo?.({ top: 0 })
  }, [])

  // Mescla só o que mudou nas preferências de leitura, mantendo o resto.
  const onReader = useCallback((patch: Partial<ReaderPrefs>) => setPrefs({ reader: { ...prefs.reader, ...patch } }), [prefs.reader, setPrefs])

  // Ação principal: marcar tudo como lido (na visão atual), com Desfazer.
  const markAllRead = useCallback(async () => {
    const view: ListView = isList(route.view) && route.view !== 'archived' ? route.view : 'notifications'
    try {
      const { ids, count } = await avisosApi.bulk({ action: 'read', view })
      if (!count) { toast('Nada para marcar: já está tudo lido.'); return }
      notifyChanged()
      setRev((n) => n + 1)
      toast(`${count} ${count === 1 ? 'aviso lido' : 'avisos lidos'}.`, {
        undo: () => { void avisosApi.bulk({ action: 'unread', ids }).then(() => { notifyChanged(); setRev((n) => n + 1) }) },
      })
    } catch {
      toast('Não consegui marcar como lidos.', { tone: 'error' })
    }
  }, [route.view])

  const nav: NavGroup[] = useMemo(() => [
    {
      label: 'Avisos',
      items: [
        { id: 'notifications', label: 'Notificações', icon: 'bell', key: 'n', count: total || undefined },
        { id: 'newsletters', label: 'Newsletters', icon: 'mail', key: 'l', count: newsletters || undefined },
        { id: 'archived', label: 'Arquivadas', icon: 'archive', key: 'a' },
      ],
    },
    {
      label: 'Configurar',
      items: [
        { id: 'channels', label: 'Canais', icon: 'prefs', key: 'c' },
        { id: 'senders', label: 'Remetentes', icon: 'tag', key: 'r' },
      ],
    },
  ], [total, newsletters])

  const [title, subtitle] = TITLES[route.view]

  return (
    <AppShell
      agent={{ id: 'makima', name: 'Avisos', subtitle: 'Central de avisos', portrait: AGENT.portrait }}
      nav={nav}
      active={route.view}
      onNavigate={(id) => goto({ view: id as View, filter: hasReadFilter(id as View) ? 'unread' : undefined })}
      mobileTabs={['notifications', 'newsletters', 'archived']}
      primary={{ label: 'Marcar tudo como lido', icon: 'check', key: 'm', onClick: () => void markAllRead() }}
      title={title}
      subtitle={subtitle}
      onGoAgent={(to) => navigate(to)}
      art={{ value: prefs.art, options: ART_OPTIONS, onChange: (art) => setPrefs({ art }) }}
      artValue={prefs.art}
      commands={[
        { id: 'avisos.notifications', label: 'Ver notificações', icon: 'bell', keywords: 'avisos notificações central não lidas', run: () => goto({ view: 'notifications', filter: 'unread' }) },
        { id: 'avisos.newsletters', label: 'Ler newsletters', icon: 'mail', keywords: 'newsletter lucy email', run: () => goto({ view: 'newsletters', filter: 'unread' }) },
        { id: 'avisos.channels', label: 'Canais dos avisos', icon: 'prefs', keywords: 'whatsapp discord digest push', run: () => goto({ view: 'channels' }) },
      ]}
      preferences={
        <SettingRow title="Fonte de leitura" help="Vale para todos os avisos. Dentro de um aviso, o botão “Aa” ajusta também tamanho, largura e o papel pautado.">
          <ReaderFontChoice value={prefs.reader.font} onChange={(font) => onReader({ font })} />
        </SettingRow>
      }
    >
      {isList(route.view)
        ? <Inbox view={route.view} filter={route.filter ?? 'unread'} selectedId={route.id} goto={goto} rev={rev} prefs={prefs.reader} onPrefs={onReader} />
        : route.view === 'channels' ? <Channels /> : <Senders />}
    </AppShell>
  )
}
