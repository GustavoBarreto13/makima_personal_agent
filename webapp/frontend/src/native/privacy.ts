// Privacidade das telas sensíveis: Diário (Violet), Finanças (Nami), Alimentação (Maomao) e E-mail (Lucy).
//
// Nessas rotas, nas de agentes que a pessoa protegeu e em toda tela de código, o app bloqueia print/gravação e esconde a
// prévia no seletor de "apps recentes". Nas outras o print funciona normalmente.

import { PrivacyScreen } from '@capacitor-community/privacy-screen'
import { AGENTS, type AgentId } from '../design/core/agents'

/** Primeiro segmento de rota considerado sensível (minúsculo). `books`, `journal`… são endereços antigos. */
const SENSITIVE_SEGMENTS = ['violet', 'journal', 'nami', 'maomao', 'lucy']

/**
 * Primeiro pedaço do caminho, do jeito que o React Router o entende: ele casa rotas sem diferenciar maiúsculas e
 * decodifica o caminho (/Violet e /%76iolet abrem o diário).
 */
function firstSegment(pathname: string): string {
  const first = pathname.split('/')[1] ?? ''
  try { return decodeURIComponent(first).toLowerCase() } catch { return first.toLowerCase() } // malformado: compara como veio
}

/**
 * A rota é sensível?
 *
 * @param pathname - Caminho atual (ex.: '/violet', '/nami/contas').
 *
 * @example
 *   isSensitiveRoute('/violet')   // true
 *   isSensitiveRoute('/Violet')   // true
 *   isSensitiveRoute('/violetx')  // false  (não confunde com prefixo parcial)
 */
export const isSensitiveRoute = (pathname: string): boolean => SENSITIVE_SEGMENTS.includes(firstSegment(pathname))

/** Agente dono da rota, ou `null` (Central de Avisos, endereço antigo). O Hoje é da Makima. */
export function routeAgent(pathname: string): AgentId | null {
  const first = `/${firstSegment(pathname)}`
  if (first === '/foco') return 'kaguya' // o relógio em tela inteira mostra o nome da tarefa
  return AGENTS.find((a) => a.route.toLowerCase() === first)?.id ?? null
}

// Quem está pedindo tela sem print agora. Só quando ninguém mais pede ela volta ao normal.
const holds = new Set<object>()

/** Liga ou desliga o bloqueio no Android, conforme alguém ainda peça ou não. */
export const applyPrivacy = (): void => void (holds.size ? PrivacyScreen.enable() : PrivacyScreen.disable()).catch(() => {})

/** Bloqueia print e prévia até chamar a função devolvida. */
export function holdPrivacy(): () => void {
  const me = {}
  holds.add(me)
  applyPrivacy()
  return () => { holds.delete(me); applyPrivacy() }
}
