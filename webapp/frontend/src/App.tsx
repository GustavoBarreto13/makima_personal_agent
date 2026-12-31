// Componente raiz da aplicação Makima.
// Gerencia o estado de autenticação e configura o roteamento de páginas.
// Ao carregar, verifica com o backend se o usuário está autenticado via cookie de sessão.
// Se autenticado, renderiza o layout completo com sidebar e as rotas de cada página.

import { LeaveGuard, type LeaveChoice } from './offline/LeaveGuard'
import { eraseVault, setVaultOwner } from './offline/boot'
import { Suspense, lazy, useEffect, useRef, useState, type ReactNode } from 'react'  // Hooks do React: efeito colateral, estado local e carregamento sob demanda
import { flushSync } from 'react-dom'
import { BrowserRouter, Navigate, Routes, Route } from 'react-router-dom'  // Roteamento de páginas SPA

import Login         from './pages/Login'               // Tela de login com botão "Entrar com Google"
import { FrierenShell } from './pages/frieren/FrierenShell'  // Shell de livros (Frieren, no Design System desde a spec 073)
import { VioletShell } from './pages/violet/VioletShell'     // Shell do diário Violet
import { NamiShell }   from './pages/nami/NamiShell'         // Shell completo da seção de finanças (redesign)
import { FocusScreen } from './foco/FocusScreen'
import { KaguyaShell } from './pages/kaguya/KaguyaShell'      // Shell de tarefas e agenda (Kaguya, no Design System desde a spec 075)
import { AkaneShell }  from './pages/akane/AkaneShell'         // Shell de filmes (cinemateca pessoal, spec 015; no Design System desde a spec 072)
import { MarinShell }  from './pages/marin/MarinShell'         // Shell de animes (catálogo Marin, spec 021)
import { FutabaShell } from './pages/futaba/FutabaShell'
import { MaomaoShell } from './pages/maomao/MaomaoShell'
import { MaiShell }   from './pages/mai/MaiShell'              // Shell de séries de TV (Mai Sakurajima, spec 022)
import { KomiShell }  from './pages/komi/KomiShell'            // Shell de pessoas e contatos (Komi, spec 014)
import { YatoShell }  from './pages/yato/YatoShell'            // Shell de viagens (Yato, spec 066)
import { MakimaShell } from './pages/makima/MakimaShell'        // Hub central da Makima — rota / em tela cheia (spec 023)
import { AvisosShell } from './pages/avisos/AvisosShell'        // Central de Avisos — digests, lembretes e newsletters para ler (spec 078)
import { MobileBar, StartPage } from './MobileBar'            // Barra de baixo do celular, itens globais do topo e página inicial (spec 097)
import { QuickProvider } from './quick/QuickProvider'         // Registrar de qualquer tela (spec 097)
import { SearchProvider } from './search/SearchProvider'      // Busca em todos os agentes e itens fixados (spec 097)
import { Button, ConfirmHost, LoadingState, OverlayRootContext, confirm } from './design'

// Referência viva do Design System (agente fictício). Carregada sob demanda: o CSS do padrão só vai
// para o navegador quando /design é aberta, então nada muda nos shells existentes.
// Caderno da Kurisu (spec 080): o CodeMirror pesa ~400 kB; carregado só em /kurisu (e o bundle principal fica abaixo do limite de 2 MiB do precache do PWA).
const KurisuShell = lazy(() => import('./pages/kurisu/KurisuShell').then((m) => ({ default: m.KurisuShell })))
// Janelas pequenas do programa do Windows (spec 093): fora dele ninguém chega aqui, então só carregam quando abertas.
const Janela = lazy(() => import('./janela/Janela').then((m) => ({ default: m.Janela })))
const DesignShell = lazy(() => import('./pages/design/DesignShell').then((m) => ({ default: m.DesignShell })))

import { ExactRedirect, LEGACY_EXACT, LEGACY_PREFIXES, LegacyRedirect } from './lib/legacyRoutes' // Endereços antigos → rotas por nome do agente
import { ApiError, api } from './lib/api'                        // Wrapper de fetch com cookie de sessão automático
import { checkSession, LAST_USER_KEY, readLastUser, signOutWeb } from './pwa/session'
import { clearPropertyDrafts } from './pages/kurisu/lib/propertyDrafts'
import { clearAccountDrafts } from './lib/drafts'
import { forgetPlaces } from './lib/navMemory'
import { NavMemory } from './lib/NavMemoryObserver'
import { clearTabSessions } from './pages/kurisu/lib/tabs'             // Sessão que entende "sem conexão" (PWA/app)
import { clearOfflineWrites, flushOfflineWrites, setOfflineOwner, unsentWrites } from './lib/offlineWrites' // Fila do que foi feito sem internet
import { clearOfflineData } from './pwa/register'        // Apaga do aparelho os dados em cache ao sair
import { webStorage } from './design/headless/web'       // Porta de armazenamento do Design System
import { ACCESS_LOST, clearNativeSession, isNativeApp, signOut, storedUser } from './native/nativeAuth' // Sessão do app Android
import { clearDesktopData, isDesktop, signOutDesktop } from './native/desktop' // Sessão do programa do Windows (spec 093)
import { ErrorState } from './design/ui/feedback'        // Estado de erro padrão (tela "sem conexão")
import { AreaLock } from './native/AreaLock'             // Trava dos agentes protegidos (app Android)
import { AppLock } from './native/AppLock'              // Bloqueio por biometria ao abrir o app Android
import { DesktopGo } from './native/DesktopGo'          // Pedidos de tela vindos do programa do Windows
import { FocusBell } from './focusBell/FocusBell'        // Sinal do fim do foco e da pausa, em qualquer tela (spec 111)
import { FocusLock } from './focusLock/FocusLock'       // Tela travada do foco no celular (spec 112)
import { NativeBridge } from './native/NativeBridge'    // Deep links, botão voltar, privacidade e push (app Android)

// Tipo que representa os dados do usuário retornados pelo endpoint /auth/me
interface User {
  email: string  // Email da conta Google autenticada
  name: string   // Nome completo da conta Google
}

/**
 * Tela do Design System sem o menu lateral, usada ao encerrar a sessão.
 * As regras de celular e o visual dos diálogos dependem da moldura `.ds-frame`; a coluna única tira o
 * espaço que a `.ds-app` reserva para o menu.
 */
function StandaloneScreen({ children }: { children: ReactNode }) {
  // Elemento onde os diálogos são desenhados, para também ficarem dentro da moldura.
  const [root, setRoot] = useState<HTMLDivElement | null>(null)
  return (
    <div className="ds-frame">
      <div ref={setRoot} className="ds-app" style={{ gridTemplateColumns: 'minmax(0, 1fr)', placeItems: 'center', padding: 'var(--ds-space-4)' }}>
        <OverlayRootContext.Provider value={root}>
          <ConfirmHost />
          <div>{children}</div>
        </OverlayRootContext.Provider>
      </div>
    </div>
  )
}

function App() {
  // Estado do usuário: null = não autenticado, objeto User = autenticado
  const [user, setUser] = useState<User | null>(null)

  // Estado de carregamento: true enquanto verificamos a sessão com o backend
  // Evita "flash" de tela de login antes de confirmar que o usuário está autenticado
  const [loading, setLoading] = useState(true)

  // Sem sessão confirmada E sem nenhum login anterior neste aparelho: não há o que mostrar offline.
  const [offlineNoUser, setOfflineNoUser] = useState<false | 'network' | 'server'>(false)

  // Verifica a sessão uma vez ao abrir (e de novo quando o usuário toca em "Tentar de novo").
  // `checkSession` separa três casos: logado, não logado (401) e sem conexão — neste último,
  // se já houve login neste aparelho, abrimos o app para ele ver o que está salvo em cache.
  const [attempt, setAttempt] = useState(0)
  const [closing, setClosing] = useState<'logout' | 'expired'>()
  const [finishing, setFinishing] = useState(false)
  const [closeError, setCloseError] = useState(false)
  const closeLock = useRef(false)
  // Há registros que só existem aqui: a pessoa escolhe o que fazer antes de sair.
  const [leaving, setLeaving] = useState<{ left: number; busy: boolean; choose: (choice: LeaveChoice) => void } | null>(null)
  // A pessoa já confirmou que quer apagar as respostas? Vale também para "Tentar de novo" se a limpeza falhar.
  const discardPending = useRef(false)
  // O mesmo para as imagens de desenho que ainda não subiram.
  const discardImages = useRef(false)

  /** Mostra o login. O que ficou guardado no aparelho é enviado depois que a pessoa entrar. */
  function showLogin() {
    discardPending.current = false
    discardImages.current = false
    setCloseError(false)
    setClosing(undefined)
    setUser(null)
    setOfflineNoUser(false)
  }

  async function endSession(reason: 'logout' | 'expired') {
    if (closeLock.current) return
    closeLock.current = true
    // Desmonta a revisão antes de conferir as respostas guardadas.
    flushSync(() => { setClosing(reason); setFinishing(true); setCloseError(false) })
    let signedOut = reason === 'expired'
    let finished = false
    try {
      const [runtime, { clearOfflineCards }, history, images] = await Promise.all([
        import('./pages/kurisu/cards/offline/runtime'),
        import('./pages/kurisu/cards/offline/clearOfflineCards'),
        import('./pages/kurisu/cards/undo'),
        import('./pages/kurisu/lib/drawingKeep'),
      ])
      await Promise.all([history.settled(), history.whenIdle()])
      await runtime.pauseOfflineCards()
      // Só quem escolhe sair decide sobre as respostas. Sessão expirada nunca apaga: elas esperam o próximo login.
      if (reason === 'logout') {
        // Última chance de enviar o que esperava internet. Só o que sobrar vira pergunta.
        await flushOfflineWrites()
        for (let left = unsentWrites(); left > 0; left = unsentWrites()) {
          const choice = await new Promise<LeaveChoice>((resolve) => setLeaving({ left, busy: false, choose: resolve }))
          if (choice === 'back') return
          if (choice === 'discard') break
          setLeaving({ left, busy: true, choose: () => {} })
          await flushOfflineWrites()
        }
        setLeaving(null)
      }
      if (reason === 'logout' && globalThis.indexedDB) {
        const { db } = await runtime.offlineCards()
        const pending = (await db.getAll('revlog_outbox')).length
        if (pending) {
          discardPending.current = await confirm({
            title: 'Sair e apagar as respostas deste aparelho?',
            body: `Há ${pending === 1 ? '1 resposta guardada só neste aparelho' : `${pending} respostas guardadas só neste aparelho`}. Se você apagar, elas não poderão ser recuperadas.`,
            confirmLabel: 'Apagar respostas',
            cancelLabel: 'Manter respostas',
            danger: true,
          })
          if (!discardPending.current) return
        }
        const count = await images.countKeptImages()
        if (count && !(await confirm({
          title: 'Sair e apagar as imagens deste aparelho?',
          body: `Há ${count === 1 ? '1 imagem de desenho que ainda não foi salva' : `${count} imagens de desenho que ainda não foram salvas`} no servidor. Se você apagar, não dá para recuperar.`,
          confirmLabel: 'Apagar imagens',
          cancelLabel: 'Manter imagens',
          danger: true,
        }))) return
        discardImages.current = true
      }
      if (reason === 'logout') {
        if (isNativeApp()) await signOut()
        else {
          await signOutWeb()
          // Programa do Windows: apaga também a credencial guardada no cofre
          if (isDesktop()) await signOutDesktop()
        }
        signedOut = true
      } else if (isNativeApp()) {
        await clearNativeSession()
        // Aparelho desconectado ou sem acesso: nada desta conta fica nele, nem o que esperava envio (spec 102, FR-010).
        discardPending.current = true
        discardImages.current = true
      }
      // A sessão acabou: sem o último usuário e o cache da API, o modo sem internet não reabre os dados.
      // As abas do Caderno guardam só IDs, mas são da conta que está saindo.
      const account = readLastUser(webStorage)?.email
      const wipe = reason === 'logout' || isNativeApp()
      if (wipe) forgetPlaces()
      if (wipe && account) { clearTabSessions(window.sessionStorage, account); clearAccountDrafts(account) }
      // Valores de propriedade ainda não salvos são texto da pessoa: não ficam para quem entrar depois.
      if (wipe) clearPropertyDrafts(window.sessionStorage)
      if (wipe) clearOfflineWrites()
      if (account) await eraseVault(account)
      webStorage.remove(LAST_USER_KEY)
      await clearOfflineData()
      if (discardImages.current) await images.clearKeptImages()
      let cleared = true
      try {
        if (globalThis.indexedDB) ({ cleared } = await clearOfflineCards({ discardPending: discardPending.current }))
      } finally { runtime.resetOfflineCards() }
      if (!cleared && reason === 'logout') throw new Error('Chegaram respostas novas em outra aba.')
      // Com respostas guardadas, o Desfazer delas continua valendo.
      if (cleared) history.clearCardUndo()
      // Computador que outras pessoas usam: ao sair, a janela esquece tudo. Se falhar, os dados da conta
      // já foram apagados acima, então não vale prender a pessoa nesta tela.
      if (reason === 'logout' && isDesktop()) await clearDesktopData().catch(() => {})
      showLogin()
      finished = true
    } catch {
      setCloseError(true)
    } finally {
      closeLock.current = false
      setLeaving(null)
      setFinishing(false)
      setClosing(finished || !signedOut ? undefined : 'expired')
    }
  }

  useEffect(() => {
    if (!user || closing) return
    let active = true
    let stop: (() => void) | undefined
    void import('./pages/kurisu/cards/offline/runtime').then(async ({ offlineCards }) => {
      const runtime = await offlineCards()
      if (active) stop = runtime.start()
    }).catch(() => {})
    return () => { active = false; stop?.() }
  }, [user, closing])
  // App Android: o cofre do uso sem internet só abre com a conta conhecida (e a trava aberta).
  useEffect(() => { if (user && !closing) setVaultOwner(user.email) }, [user, closing])
  // O servidor deixou de aceitar este aparelho com o app aberto.
  const lost = useRef(() => {})
  lost.current = () => { if (user && !closing) void endSession('expired') }
  useEffect(() => {
    const on = () => lost.current()
    window.addEventListener(ACCESS_LOST, on)
    return () => window.removeEventListener(ACCESS_LOST, on)
  }, [])
  useEffect(() => {
    let cancelado = false
    setLoading(true)
    checkSession(
      async () => {
        // App sem nenhum login guardado no aparelho: não há o que perguntar ao servidor.
        // Vai direto para a tela de login (em vez de confundir uma falha de rede com "sem sessão").
        if (isNativeApp() && !(await storedUser())) throw new ApiError('Sem sessão neste aparelho.', 401)
        const me = await api.get<User>('/auth/me')
        // No app, o token renovado não carrega o nome: usamos o que ficou guardado no aparelho.
        if (!me.name && isNativeApp()) return { ...me, name: (await storedUser())?.name ?? '' }
        return me
      },
      webStorage,
    )
      .then((res) => {
        if (cancelado) return
        if (res.kind === 'anonymous') void endSession('expired')
        if (res.kind === 'user') { setOfflineOwner(res.user.email); void flushOfflineWrites(); setUser(res.user) }
        else if (res.kind === 'offline' && res.user) setUser(res.user)
        else setUser(null)
        setOfflineNoUser(res.kind === 'offline' && !res.user ? res.reason : false)
      })
      .finally(() => {
        if (!cancelado) setLoading(false)
      })
    return () => {
      cancelado = true
    }
  }, [attempt]) // roda de novo só quando o usuário pede para tentar outra vez

  if (closing) {
    if (leaving) return <StandaloneScreen><LeaveGuard left={leaving.left} busy={leaving.busy} onChoose={leaving.choose} /></StandaloneScreen>
    return <StandaloneScreen>
      {finishing || !closeError ? <LoadingState variant="stat" count={1} /> : <>
        <ErrorState title="A limpeza ficou pendente"
          hint={discardPending.current
            ? 'Sua sessão terminou, mas as respostas que você escolheu apagar ainda não foram apagadas por completo. Feche outras abas da Makima e tente de novo. Se entrar antes disso, as que restarem podem ser enviadas.'
            : 'Sua sessão terminou, mas parte dos dados continua neste aparelho. Feche outras abas da Makima e tente de novo. Se preferir, entre agora: as respostas guardadas serão enviadas.'}
          onRetry={() => void endSession(closing)} />
        <Button variant="ghost" block onClick={showLogin}>Ir para o login</Button>
      </>}
    </StandaloneScreen>
  }

  // Enquanto verifica a sessão, mostra uma tela de carregamento neutra.
  // Isso evita que o usuário veja um flash da tela de login antes de ser redirecionado.
  if (loading) {
    return (
      // Tela de carregamento: fundo escuro com spinner centralizado
      <div className="min-h-screen flex items-center justify-center bg-bg-app text-t1">
        {/* Spinner animado: borda com cor parcial que gira */}
        <div className="w-8 h-8 border-2 border-border-base border-t-t3 rounded-full animate-spin" />
      </div>
    )
  }

  // Sem internet e sem nenhum login anterior neste aparelho: tela de "sem conexão" (não a de login)
  if (!user && offlineNoUser) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-bg-app">
        <ErrorState
          title={offlineNoUser === 'server' ? 'A Makima está com problema' : 'Sem conexão'}
          hint={offlineNoUser === 'server'
            ? 'O servidor não respondeu direito. Tente de novo em instantes.'
            : 'Não deu para falar com a Makima. Confira a internet e tente de novo.'}
          onRetry={() => setAttempt((n) => n + 1)}
        />
      </div>
    )
  }

  // Se o usuário não está autenticado, mostra a tela de login
  if (!user) {
    // No app, o login acontece sem sair da tela: ao terminar, conferimos a sessão de novo.
    return <Login onLoggedIn={() => setAttempt((n) => n + 1)} />
  }

  // Usuário autenticado: configura o roteamento com BrowserRouter.
  // BrowserRouter habilita navegação SPA usando a History API do navegador (sem recarregamento de página).
  // Layout envolve todas as rotas, garantindo que sidebar e header apareçam em todas as páginas.
  return (
    <BrowserRouter>
      {/* App Android: ponte com o celular (links, voltar, privacidade, push). No site não faz nada. */}
      <NativeBridge />
      <DesktopGo />
      <NavMemory />
      <FocusBell />
      {/* App Android: tela travada do foco, por cima de tudo menos do bloqueio de entrada. */}
      <FocusLock />
      {/* App Android: bloqueio por biometria ao abrir; cobre a tela sem desmontar o que está aberto. */}
      <AppLock />
      {/* Página inicial escolhida em Preferências, só na abertura do app. */}
      <StartPage />
      {/* Barra de baixo do celular, Registrar e sino de avisos em todo AppShell, sem cada shell conhecê-los.
          O painel Registrar é desenhado dentro da tela aberta, por cima do que a pessoa estava fazendo. */}
      <Routes>
      {/* Janelas pequenas: sem barra de baixo, sem atalhos de navegação e sem o painel Registrar por cima. */}
      <Route path="/janela/*" element={<Suspense fallback={null}><Janela /></Suspense>} />
      <Route path="*" element={<QuickProvider>
      <SearchProvider>
      <MobileBar>
      {/* App Android: agente protegido pede a trava antes de mostrar qualquer coisa. No site não faz nada. */}
      <AreaLock>
      <Routes>
        {/* Rotas canônicas por nome do agente (/frieren, /kaguya…). A tela e o item aberto vivem no caminho
            (/frieren/livro/12); o #hash antigo é convertido pelo useShellRoute. Todas antes do catch-all. */}
        <Route path="/frieren/*" element={<FrierenShell />} />
        <Route path="/violet/*" element={<VioletShell />} />
        <Route path="/nami/*" element={<NamiShell />} />
        <Route path="/kaguya/*" element={<KaguyaShell />} />
        <Route path="/akane/*" element={<AkaneShell />} />
        <Route path="/marin/*" element={<MarinShell />} />
        <Route path="/futaba/*" element={<FutabaShell />} />
        <Route path="/maomao/*" element={<MaomaoShell />} />
        <Route path="/mai/*" element={<MaiShell />} />
        <Route path="/komi/*" element={<KomiShell />} />
        {/* Kurisu · Caderno — notas em Markdown (spec 080). */}
        <Route path="/kurisu/*" element={<Suspense fallback={null}><KurisuShell /></Suspense>} />
        <Route path="/yato/*" element={<YatoShell />} />
        {/* O relógio do foco em tela inteira, sem menu. */}
        <Route path="/foco" element={<FocusScreen />} />
        {/* Central de Avisos (spec 078) — /avisos/notificacoes, /avisos/newsletters, /avisos/notificacoes/ler/12… */}
        <Route path="/avisos/*" element={<AvisosShell />} />

        {/* Design System Makima — página de referência (tokens, componentes, estados) com agente fictício. */}
        <Route path="/design" element={<Suspense fallback={null}><DesignShell /></Suspense>} />

        {/* Makima · Hub — Centro de Controle em tela cheia (spec 023). Rota exata `/`. */}
        <Route path="/" element={<MakimaShell onSignOut={() => void endSession('logout')} signOutError={closeError} />} />

        {/* Endereços antigos (/books, /tasks, /journal…): levam à rota nova mantendo subcaminho, ?query e #hash. */}
        {LEGACY_PREFIXES.map((r) => (
          <Route key={r.from} path={`${r.from}/*`} element={<LegacyRedirect from={r.from} to={r.to} bookNumbers={r.bookNumbers} />} />
        ))}
        {/* Endereços antigos das finanças (antes da nova Nami): levam à tela equivalente. */}
        {LEGACY_EXACT.map((r) => <Route key={r.from} path={r.from} element={<ExactRedirect to={r.to} />} />)}

        {/* Qualquer outro endereço volta para o Hub. */}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      </AreaLock>
      </MobileBar>
      </SearchProvider>
      </QuickProvider>} />
      </Routes>
    </BrowserRouter>
  )
}

// Exporta o componente para ser usado em main.tsx
export default App
