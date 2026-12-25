import { AgentPortrait } from '../../design/ui/AgentPortrait'
// MaiShell — shell principal do módulo Mai Sakurajima (séries de TV).
// Controla: navegação interna, modais globais, tweaks visuais e NextBar.

import { useState, useEffect, useCallback, useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import type { MaiView, Tweaks, UpcomingEpisode, MaiStatus } from './types'
import { maiApi } from './maiApi'
import { navFromSub, subFromNav } from './lib/routes'
import { usePublishPrimary } from '../../design/headless/shellPrimary'
import { useShellRoute } from '../../design/headless/useShellRoute'

// Telas
import { HomeScreen }      from './screens/HomeScreen'
import { CatalogScreen }   from './screens/CatalogScreen'
import { DiaryScreen }     from './screens/DiaryScreen'
import { WatchlistScreen } from './screens/WatchlistScreen'
import { UpcomingScreen }  from './screens/UpcomingScreen'
import { StatsScreen }     from './screens/StatsScreen'
import { DetailScreen }    from './screens/DetailScreen'

// Componentes
import { NextBar }  from './components/NextBar'
import { Toast }    from './components/Toast'
import { ToastHost } from '../../design'
import {
  IconHome, IconGrid, IconBook, IconList,
  IconCalendar, IconBarChart, IconPlus, IconSettings,
} from './components/MaiIcons'

// Modais
import { LogWatchModal } from './modals/LogWatchModal'
import { AddSeriesModal } from './modals/AddSeriesModal'
import { TweaksModal }   from './modals/TweaksModal'

// CSS
import './mai.css'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { AGENT_TABS } from '../../lib/agentTabs'

// Chave do localStorage para persistir preferências visuais
const TWEAKS_KEY = 'mai-tweaks'

/** Lê tweaks salvas no localStorage ou retorna padrões. */
function loadTweaks(): Tweaks {
  try {
    const raw = localStorage.getItem(TWEAKS_KEY)
    if (raw) return JSON.parse(raw) as Tweaks
  } catch { /* nada */ }
  return { theme: 'dark', accent: 'periwinkle', density: 'medium' }
}

interface NavItem {
  view: MaiView
  icon: React.ReactNode
  label: string
}

const NAV_ITEMS: NavItem[] = [
  { view: 'home',      icon: <IconHome />,     label: 'Início'    },
  { view: 'catalog',   icon: <IconGrid />,     label: 'Catálogo'  },
  { view: 'diary',     icon: <IconBook />,     label: 'Diário'    },
  { view: 'watchlist', icon: <IconList />,     label: 'Watchlist' },
  { view: 'upcoming',  icon: <IconCalendar />, label: 'Próximos'  },
  { view: 'stats',     icon: <IconBarChart />, label: 'Stats'     },
]

/** MaiShell — raiz do módulo de séries de TV. */
export function MaiShell() {
  const navigate = useNavigate()
  useDocumentTitle(AGENT_TABS.mai.title, AGENT_TABS.mai.icon)

  // Navegação pela URL limpa (/mai/serie/<id>): qual tela + parâmetro (ex.: series_id)
  const { sub, goto: gotoSub } = useShellRoute('/mai')
  const nav = useMemo(() => navFromSub(sub), [sub])

  // Tweaks visuais (tema, acento, densidade)
  const [tweaks, setTweaks] = useState<Tweaks>(loadTweaks)

  // Próximo episódio para o NextBar
  const [nextEp, setNextEp] = useState<UpcomingEpisode | null>(null)

  // Toast de feedback
  const [toast, setToast] = useState<{ msg: string; key: number } | null>(null)

  // Modais abertos
  const [showLog,    setShowLog]    = useState(false)
  const [logPreId,   setLogPreId]   = useState<string | null>(null)
  const [logPreTitle,setLogPreTitle]= useState<string | null>(null)
  const [showAdd,    setShowAdd]    = useState(false)
  const [addQuery,   setAddQuery]   = useState('')   // busca já preenchida (vinda de Compartilhar → Makima)
  const [showTweaks, setShowTweaks] = useState(false)

  // "Compartilhar → Makima" (makima://mai/compartilhar/<busca> → /mai/compartilhar/<busca>): abre o adicionar série
  // já buscando o item compartilhado e volta ao início com replace, para não reabrir ao voltar ou recarregar.
  useEffect(() => {
    const m = sub.match(/^compartilhar\/([\w-]+)$/)
    if (!m) return
    gotoSub('', true)
    setAddQuery(m[1].replace(/-/g, ' '))
    setShowAdd(true)
  }, [sub, gotoSub])

  // Persiste tweaks no localStorage sempre que mudam
  useEffect(() => {
    try { localStorage.setItem(TWEAKS_KEY, JSON.stringify(tweaks)) } catch { /* nada */ }
  }, [tweaks])

  // Aplica atributos de dados ao shell para o CSS OKLCH reagir
  function handleTweaksChange(t: Tweaks) {
    setTweaks(t)
  }

  // Carrega próximo episódio ao montar
  useEffect(() => {
    maiApi.upcoming()
      .then(res => {
        const eps = (res as any).upcoming as UpcomingEpisode[] ?? []
        setNextEp(eps[0] ?? null)
      })
      .catch(() => setNextEp(null))
  }, [])

  // Navega para uma view e parâmetro
  // Aceita string genérico e converte para MaiView internamente
  function go(view: string, param?: string) {
    gotoSub(subFromNav(view, param))
  }

  // Abre modal de log com série pré-selecionada
  // Parâmetros opcionais para compatibilidade com as screens que chamam sem args
  function openLog(seriesId?: string, title?: string) {
    setLogPreId(seriesId ?? null)
    setLogPreTitle(title ?? null)
    setShowLog(true)
  }

  // A Mai ainda não usa o AppShell: publica a própria ação para `/mai?registrar=1` abrir o registro de episódio.
  usePublishPrimary({ agent: 'mai', label: 'Logar episódio', icon: 'episode', run: () => openLog() })

  // Mostra toast com mensagem
  const showToast = useCallback((msg: string) => {
    setToast({ msg, key: Date.now() })
  }, [])

  // Renderiza a tela ativa
  function renderScreen() {
    switch (nav.view) {
      case 'home':
        return (
          <HomeScreen
            onNav={go}
            onOpenLog={openLog}
          />
        )
      case 'catalog':
        return (
          <CatalogScreen
            key={nav.param ?? 'todas'}
            onNav={go}
            initialStatus={nav.param as MaiStatus | undefined}
          />
        )
      case 'diary':
        return <DiaryScreen onNav={go} onOpenLog={openLog} />
      case 'watchlist':
        return (
          <WatchlistScreen
            onNav={go}
            onOpenAdd={() => setShowAdd(true)}
          />
        )
      case 'upcoming':
        return <UpcomingScreen onNav={go} />
      case 'stats':
        return <StatsScreen />
      case 'detail':
        return nav.param ? (
          <DetailScreen
            seriesId={nav.param}
            onBack={() => go('catalog')}
            onOpenLog={openLog}
            onShowToast={showToast}
          />
        ) : null
      default:
        return null
    }
  }

  return (
    <div
      className="mai-shell"
      data-theme={tweaks.theme}
      data-accent={tweaks.accent}
      data-density={tweaks.density}
    >
      {/* Avisos do Design System (o campo de anotações da série usa o editor do Caderno, que avisa por eles) */}
      <ToastHost />
      {/* ── Sidebar ──────────────────────────────────────────────────── */}
      <aside className="mai-side">
        {/* Brand — clicável para ir ao Início */}
        <div className="side-brand" onClick={() => go('home')} style={{ cursor: 'pointer' }}>
          <div className="brand-mark">
            <AgentPortrait agent="mai" frame="avatar" alt="Mai" />
          </div>
          <div className="brand-text">
            <div className="brand-name">Mai <span className="bunny">🐰</span></div>
            <div className="brand-role">Séries · TV</div>
          </div>
        </div>

        {/* CTA principal — abre modal de registro de sessão */}
        <button className="side-log-btn" onClick={() => openLog()}>
          <span>📺</span>
          <span className="log-label">Registrar sessão</span>
        </button>

        {/* Itens de navegação */}
        <nav className="side-nav">
          {NAV_ITEMS.map(item => (
            <button
              key={item.view}
              className={`nav-item${nav.view === item.view ? ' active' : ''}`}
              onClick={() => go(item.view)}
              title={item.label}
            >
              <span className="nav-emoji">{item.icon}</span>
              <span className="nav-label">{item.label}</span>
            </button>
          ))}
        </nav>

        {/* Rodapé da sidebar */}
        <div className="side-foot">
          <div className="side-quote">
            <span className="q-mark">"</span>
            Série boa a gente revê.
            <span className="q-mark">"</span>
          </div>
          {/* Sem este botão não havia como sair da Mai (o CSS do link já existia, o JSX nunca foi escrito). */}
          <button type="button" className="back-makima" onClick={() => navigate('/')} title="Voltar à Makima" aria-label="Voltar à Makima">
            <span className="dot" />
            <span className="back-label">Voltar à Makima</span>
          </button>
          <button
            className="btn btn-ghost"
            style={{ fontSize: 12, width: '100%', justifyContent: 'center' }}
            onClick={() => setShowAdd(true)}
            title="Adicionar série"
          >
            <IconPlus style={{ width: 14, height: 14 }} />
            Adicionar série
          </button>
          <button
            className="btn btn-ghost"
            style={{ fontSize: 12, width: '100%', justifyContent: 'center' }}
            onClick={() => setShowTweaks(true)}
            title="Aparência"
          >
            <IconSettings style={{ width: 14, height: 14 }} />
            Aparência
          </button>
        </div>
      </aside>

      {/* ── Área principal ──────────────────────────────────────────── */}
      <div className="mai-main">
        {/* Topbar */}
        <header className="mai-topbar">
          <div className="topbar-title">
            {NAV_ITEMS.find(i => i.view === nav.view)?.label ?? 'Série'}
          </div>
          <div className="topbar-spacer" />
          <button
            className="topbar-add"
            onClick={() => setShowAdd(true)}
            title="Adicionar série"
          >
            <IconPlus />
          </button>
        </header>

        {/* Conteúdo da tela com scroll */}
        <div className="mai-scroll">
          {renderScreen()}
        </div>
      </div>

      {/* ── NextBar (footbar) — ocupa ambas as colunas ────────────────── */}
      <NextBar
        next={nextEp}
        onClick={nextEp ? () => go('detail', nextEp.series_id) : undefined}
      />

      {/* ── Toast de feedback ─────────────────────────────────────────── */}
      {toast && (
        <Toast
          key={toast.key}
          message={toast.msg}
          onDismiss={() => setToast(null)}
        />
      )}

      {/* ── Modais ───────────────────────────────────────────────────── */}
      {showLog && (
        <LogWatchModal
          prefilledSeriesId={logPreId}
          prefilledTitle={logPreTitle}
          onClose={() => { setShowLog(false); setLogPreId(null); setLogPreTitle(null) }}
          onSuccess={showToast}
        />
      )}

      {showAdd && (
        <AddSeriesModal
          initialQuery={addQuery}
          onClose={() => { setShowAdd(false); setAddQuery('') }}
          onSuccess={msg => { showToast(msg); go('catalog') }}
        />
      )}

      {showTweaks && (
        <TweaksModal
          tweaks={tweaks}
          onChange={handleTweaksChange}
          onClose={() => setShowTweaks(false)}
        />
      )}
    </div>
  )
}
