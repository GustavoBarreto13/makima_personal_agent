// Ponte entre o app Android e o React Router. Fica DENTRO do <BrowserRouter> (precisa do `navigate`).
// Liga: deep links `makima://…`, botão voltar, privacidade por rota, barra de status e notificações push.
// No site não faz nada (`isNativeApp()` é falso).

import { useEffect } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { App as CapApp } from '@capacitor/app'
import { parseDeepLink } from '../lib/deepLink'
import { toast } from '../design/headless/toast'
import { useTheme } from '../design/headless/useTheme'
import { isNativeApp } from './nativeAuth'
import { closeTopOverlay, decideBack, hasOpenOverlay } from './backButton'
import { syncFocusNotice } from './focusNotice'
import { applyPrivacy, holdPrivacy, isSensitiveRoute } from './privacy'
import { applyStatusBar } from './statusBar'
import { flushOfflineWrites } from '../lib/offlineWrites'
import { initPush } from './push'
import { initShare } from './share'
import { initVoice } from './voice'
import { syncWidgetToken } from './widgets'

export function NativeBridge() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const { resolved } = useTheme()

  // Abre a tela de um deep link (`makima://kaguya/lista/7` → `/kaguya/lista/7`). Link inválido é ignorado.
  useEffect(() => {
    if (!isNativeApp()) return
    const open = (url: string) => {
      const rota = parseDeepLink(url)
      if (!rota) {
        // Link de uma versão mais nova, ou quebrado: abre o Hoje e diz por quê. O endereço de login não é um link de tela.
        if (url.toLowerCase().startsWith('makima://')) { navigate('/'); toast('Este link não abre nenhuma tela desta versão. Fiquei no Hoje.') }
        return
      }
      // Os shells leem a rota do React Router: navegar basta para trocar de tela ou abrir o formulário do atalho.
      navigate(rota)
    }
    // App fechado e aberto por um link (ou toque numa notificação): o link de abertura.
    void CapApp.getLaunchUrl().then((r) => r?.url && open(r.url))
    // App já aberto e recebendo um link.
    const sub = CapApp.addListener('appUrlOpen', (e) => open(e.url))
    // Toque numa notificação push traz o link no campo `data.link`.
    void initPush(open)
    // "Compartilhar → Makima": o que veio de outros apps aparece numa prévia (src/incoming).
    const stopShare = initShare()
    return () => {
      void sub.then((h) => h.remove())
      stopShare()
    }
  }, [navigate])

  // Voltou para o app: reenvia o que foi escrito sem internet (o evento "online" nem sempre dispara no celular).
  useEffect(() => {
    if (!isNativeApp()) return
    // Os widgets da tela inicial não têm a sessão do app: ao abrir e a cada volta, renova o token deles.
    void syncWidgetToken().then(syncFocusNotice)
    const sub = CapApp.addListener('appStateChange', ({ isActive }) => {
      if (isActive) {
        void flushOfflineWrites()
        void syncWidgetToken().then(syncFocusNotice)
      }
    })
    return () => {
      void sub.then((h) => h.remove())
    }
  }, [])

  // Microfone da captura rápida (reconhecimento de voz do sistema).
  useEffect(() => {
    initVoice()
  }, [])

  // Botão voltar do Android: fecha modal → volta de tela → minimiza o app.
  useEffect(() => {
    if (!isNativeApp()) return
    const sub = CapApp.addListener('backButton', ({ canGoBack }) => {
      const acao = decideBack({ overlayOpen: hasOpenOverlay(), canGoBack })
      if (acao === 'close-overlay') closeTopOverlay()
      else if (acao === 'history-back') window.history.back()
      else void CapApp.minimizeApp()
    })
    return () => {
      void sub.then((h) => h.remove())
    }
  }, [])

  // Diário, Finanças, Alimentação e E-mail: sem print e sem prévia em "apps recentes". Os agentes protegidos pedem o mesmo
  // na trava deles (AreaLock).
  const secure = isSensitiveRoute(pathname)
  useEffect(() => {
    if (!isNativeApp()) return
    if (secure) return holdPrivacy()
    applyPrivacy()
  }, [secure])

  // Ícones da barra de status acompanham o tema.
  useEffect(() => {
    void applyStatusBar(resolved === 'dark')
  }, [resolved])

  return null
}
