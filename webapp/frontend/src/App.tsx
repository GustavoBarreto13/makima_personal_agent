// Componente raiz da aplicação Makima.
// Gerencia o estado de autenticação e configura o roteamento de páginas.
// Ao carregar, verifica com o backend se o usuário está autenticado via cookie de sessão.
// Se autenticado, renderiza o layout completo com sidebar e as rotas de cada página.

import { Suspense, lazy, useEffect, useState } from 'react'  // Hooks do React: efeito colateral, estado local e carregamento sob demanda
import { BrowserRouter, Navigate, Routes, Route, useLocation } from 'react-router-dom'  // Roteamento de páginas SPA

import Login         from './pages/Login'               // Tela de login com botão "Entrar com Google"
import { FrierenShell } from './pages/frieren/FrierenShell'  // Shell de livros (Frieren, no Design System desde a spec 073)
import { VioletShell } from './pages/violet/VioletShell'     // Shell do diário Violet
import { NamiShell }   from './pages/nami/NamiShell'         // Shell completo da seção de finanças (redesign)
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
import { NotificationBell } from './pages/avisos/components/NotificationBell' // Sino com contador na topbar de todas as páginas
import { ShellExtrasProvider } from './design'                     // Itens globais da topbar do AppShell

// Referência viva do Design System (agente fictício). Carregada sob demanda: o CSS do padrão só vai
// para o navegador quando /design é aberta, então nada muda nos shells existentes.
// Caderno da Kurisu (spec 080): o CodeMirror pesa ~400 kB; carregado só em /kurisu (e o bundle principal fica abaixo do limite de 2 MiB do precache do PWA).
const KurisuShell = lazy(() => import('./pages/kurisu/KurisuShell').then((m) => ({ default: m.KurisuShell })))
const DesignShell = lazy(() => import('./pages/design/DesignShell').then((m) => ({ default: m.DesignShell })))

import { ApiError, api } from './lib/api'                        // Wrapper de fetch com cookie de sessão automático
import { checkSession } from './pwa/session'             // Sessão que entende "sem conexão" (PWA/app)
import { clearOfflineData } from './pwa/register'        // Apaga do aparelho os dados em cache ao sair
import { webStorage } from './design/headless/web'       // Porta de armazenamento do Design System
import { clearNativeSession, isNativeApp, storedUser } from './native/nativeAuth' // Sessão do app Android
import { ErrorState } from './design/ui/feedback'        // Estado de erro padrão (tela "sem conexão")
import { AppLock } from './native/AppLock'              // Bloqueio por biometria ao abrir o app Android
import { NativeBridge } from './native/NativeBridge'    // Deep links, botão voltar, privacidade e push (app Android)

// Tipo que representa os dados do usuário retornados pelo endpoint /auth/me
interface User {
  email: string  // Email da conta Google autenticada
  name: string   // Nome completo da conta Google
}

/** /tasks-next → /tasks levando o hash junto (#lista/12, #kanban/3…); o Navigate puro o descartaria. */
function TasksNextRedirect() {
  const { hash } = useLocation()
  return <Navigate to={{ pathname: '/tasks', hash }} replace />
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
      () => {
        void clearOfflineData()
        if (isNativeApp()) void clearNativeSession() // o servidor recusou: esquece os tokens daqui
      },
    )
      .then((res) => {
        if (cancelado) return
        if (res.kind === 'user') setUser(res.user)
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
      {/* App Android: bloqueio por biometria ao abrir; cobre a tela sem desmontar o que está aberto. */}
      <AppLock />
      {/* O sino de avisos aparece na topbar de todo AppShell, sem cada shell conhecê-lo. */}
      <ShellExtrasProvider extra={<NotificationBell />}>
      <Routes>
        {/* Frieren (livros) sobre o AppShell do Design System; a tela e o livro aberto vivem no hash (#livro/<id>). */}
        <Route path="/books/*" element={<FrierenShell />} />
        {/* A prévia /books-next virou o shell oficial (spec 073): quem tinha o link salvo cai em /books. */}
        <Route path="/books-next/*" element={<Navigate to="/books" replace />} />

        {/* Violet · Diário tem seu próprio shell com sidebar e tokens OKLCH isolados. */}
        <Route path="/journal/*" element={<VioletShell />} />

        {/* Nami (redesign) tem seu próprio shell com sidebar temática, tweaks e navegação por hash.
            Deve vir ANTES da rota /* para não ser capturado pelo catch-all. */}
        <Route path="/nami/*" element={<NamiShell />} />

        {/* Kaguya · Tarefas — shell próprio com sidebar do domínio e navegação por estado.
            Antes do catch-all /* para o shell assumir as sub-rotas de /tasks. */}
        <Route path="/tasks/*" element={<KaguyaShell />} />
        {/* A prévia /tasks-next virou o shell oficial (spec 075): quem tinha o link salvo cai em /tasks, mantendo a tela (#hash). */}
        <Route path="/tasks-next/*" element={<TasksNextRedirect />} />

        {/* Akane · Filmes — cinemateca pessoal estilo Letterboxd (spec 015).
            Antes do catch-all /* para o shell assumir as sub-rotas de /movies. */}
        <Route path="/movies/*" element={<AkaneShell />} />
        {/* A prévia /movies-next virou o shell oficial (spec 072): quem tinha o link salvo cai em /movies. */}
        <Route path="/movies-next/*" element={<Navigate to="/movies" replace />} />

        {/* Marin · Animes — catálogo de animes com sync MAL e diário de episódios (spec 021).
            Antes do catch-all /* para o shell assumir as sub-rotas de /animes. */}
        <Route path="/animes/*" element={<MarinShell />} />

        <Route path="/games/*" element={<FutabaShell />} />
        <Route path="/maomao/*" element={<MaomaoShell />} />
        {/* Mai · Séries de TV — catálogo com TMDB e diário de episódios (spec 022).
            Antes do catch-all /* para o shell assumir as sub-rotas de /series. */}
        <Route path="/series/*" element={<MaiShell />} />

        {/* Komi · Pessoas — identidade canônica de pessoas e contatos (spec 014).
            Antes do catch-all /* para o shell assumir as sub-rotas de /people. */}
        <Route path="/people/*" element={<KomiShell />} />
        {/* Kurisu · Caderno — notas em Markdown (spec 080). Antes do catch-all /*. */}
        <Route path="/kurisu/*" element={<Suspense fallback={null}><KurisuShell /></Suspense>} />

        {/* Yato · Viagens — roteiro, dossiê de mobilidade e orçamento (spec 066).
            Antes do catch-all /* para o shell assumir as sub-rotas de /travel. */}
        <Route path="/travel/*" element={<YatoShell />} />

        {/* Design System Makima — página de referência (tokens, componentes, estados) com agente fictício.
            Antes do catch-all /* para não ser capturada por ele. */}
        <Route path="/design" element={<Suspense fallback={null}><DesignShell /></Suspense>} />

        {/* Central de Avisos (spec 078) — tela por hash (#notificacoes, #newsletters, #canais, #notificacoes/ler/12).
            Antes do catch-all para o shell assumir as sub-rotas de /avisos. */}
        <Route path="/avisos/*" element={<AvisosShell />} />

        {/* Makima · Hub — Centro de Controle em tela cheia (spec 023).
            Rota exata `/`, renderizada SEM o Layout/sidebar global. Deve vir
            antes do catch-all /* para não ser capturada por ele. */}
        <Route path="/" element={<MakimaShell />} />

        {/* Endereços antigos das finanças (antes da nova Nami): levam à tela equivalente, para não quebrar atalhos salvos. */}
        <Route path="/transactions" element={<Navigate to="/nami#lancamentos" replace />} />
        <Route path="/accounts" element={<Navigate to="/nami#contas" replace />} />
        <Route path="/cards" element={<Navigate to="/nami#cartoes" replace />} />
        <Route path="/loans" element={<Navigate to="/nami#emprestimos" replace />} />
        <Route path="/budgets" element={<Navigate to="/nami#orcamentos" replace />} />
        <Route path="/subscriptions" element={<Navigate to="/nami#recorrentes" replace />} />

        {/* Qualquer outro endereço volta para o Hub. */}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      </ShellExtrasProvider>
    </BrowserRouter>
  )
}

// Exporta o componente para ser usado em main.tsx
export default App
