// Ponto de entrada do React — inicializa a aplicação e a renderiza na página HTML.
// Este arquivo é o primeiro a ser executado quando o browser carrega o app.

import { StrictMode } from 'react'        // Modo estrito: detecta problemas em desenvolvimento
import { createRoot } from 'react-dom/client'  // Cria a raiz do React no DOM
import './index.css'                        // Importa os estilos globais (Tailwind)
import App from './App.tsx'                 // Componente principal da aplicação
import { initTheme } from './design/headless/useTheme'  // Tema global claro/escuro/sistema do Design System
import { PwaPrompt } from './pwa/PwaPrompt'         // Avisos de nova versão / sem conexão (PWA)
import { watchOpenWork } from './pwa/openWork'       // Sabe se há texto não salvo antes de recarregar
import { initPwa } from './pwa/register'            // Registra o service worker (só em produção)
import { initOfflineWrites } from './lib/offlineWrites' // Reenvia as escritas feitas sem internet quando a conexão volta
import { initNativeAuth } from './native/nativeAuth' // Login/token do app Android (inerte no site)
import { initOfflineVault } from './offline/boot'     // Cópia cifrada para usar sem internet (app Android)
import { initHaptics } from './native/haptics'      // Vibração nos avisos de sucesso/erro (app Android)

// App Android: registra quem fornece o token (bearer) antes de qualquer pedido. No site não faz nada.
initNativeAuth()
initOfflineVault()
initHaptics()

// Aplica o tema salvo (data-ds-theme no <html>) antes do primeiro render. O index.html já faz o mesmo
// em um script inline para não piscar; aqui garante o estado do hook.
initTheme()

// Registra o service worker (cache offline + aviso de nova versão). Não bloqueia o primeiro render.
void initPwa()
watchOpenWork()
initOfflineWrites()

// Busca o elemento <div id="root"> no HTML e monta o React dentro dele.
// O '!' no final diz ao TypeScript: "tenho certeza que este elemento existe"
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {/* StrictMode renderiza cada componente duas vezes em dev para detectar efeitos colaterais */}
    <App />
    <PwaPrompt />
  </StrictMode>,
)
