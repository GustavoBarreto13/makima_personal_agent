// Entrada só de desenvolvimento: monta o /design (agente fictício Hayate) direto, sem App, login nem backend.
// Aberta em `npm run dev` → http://localhost:5173/design-preview.html. Não faz parte do build de produção.

import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import '../../index.css'
import { initTheme } from '../../design/headless/useTheme'
import { DesignShell } from './DesignShell'

initTheme()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <DesignShell />
    </BrowserRouter>
  </StrictMode>,
)
