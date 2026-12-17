// AgentPortrait — retrato de uma personagem com a "arte do dia" (spec 087, FR-011/FR-012).
//
// Como funciona, em linguagem simples:
// - Cada personagem pode ter várias ilustrações em `src/design/portraits/<agentId>/` (PNG, WebP ou AVIF).
//   Para incluir uma arte nova basta COPIAR o arquivo para a pasta e publicar a web/APK: o Vite descobre
//   os arquivos sozinho na hora do build (import.meta.glob), sem precisar mexer em código.
// - O retrato original de `agents.json` (ex.: /kaguya.png) também entra no sorteio, como mais uma variante.
// - O sorteio usa personagem + quantidade de artes + data de São Paulo. Por isso o celular e o computador
//   mostram a mesma arte no mesmo dia, e recarregar a página não troca a arte.
// - Opcionalmente, `portraits/<agentId>/framing.json` ajusta o enquadramento (CSS object-position) de cada
//   arquivo por uso: avatar (bolinha), portrait (cartão da galeria) e hero (destaque grande).
// - Se a imagem falhar ao carregar, tenta o retrato original; se ele também falhar, mostra a silhueta padrão.

import { useState, useSyncExternalStore, type ImgHTMLAttributes } from 'react'
import { AGENTS, ACTIVE_AGENTS } from '../core/agents'
import { readJSON } from '../core/ports'
import { webStorage } from '../headless/web'

// Todas as imagens das pastas por personagem, já como URL final do build.
// `eager: true` = resolve na hora (só a URL, não baixa a imagem); o navegador só baixa a arte que for exibida.
const assets = import.meta.glob<string>('../portraits/*/*.{png,webp,avif}', { eager: true, import: 'default', query: '?url' })
// Enquadramentos opcionais, um JSON por pasta: { "arquivo.png": { "avatar": "50% 10%", "hero": "center bottom" } }.
const framingFiles = import.meta.glob<Partial<Record<string, Partial<Record<Frame, string>>>>>('../portraits/*/framing.json', { eager: true, import: 'default' })

// Formatador que devolve a data de São Paulo no formato AAAA-MM-DD ("sv-SE" usa exatamente esse formato).
// Usar o fuso explícito evita o bug de "virar o dia" às 21h (horário em que UTC já é o dia seguinte).
const calendar = new Intl.DateTimeFormat('sv-SE', { timeZone: 'America/Sao_Paulo' })
/** Data local de São Paulo (AAAA-MM-DD). */
export const localDay = () => calendar.format(new Date())

// ── relógio compartilhado da "arte do dia" ───────────────────────────────────
// Um único timer para todos os retratos da tela: dispara à meia-noite de São Paulo e quando o app
// volta do segundo plano (visibilitychange). Assim a arte muda sozinha no novo dia (história 5, cenário 2).
const subscribers = new Set<() => void>()
let timer: ReturnType<typeof setTimeout>
function refreshDay() {
  clearTimeout(timer)
  // Avisa todos os retratos montados para relerem a data.
  subscribers.forEach(update => update())
  // Próxima meia-noite em São Paulo (UTC-3 fixo; o Brasil não tem mais horário de verão).
  const midnight = Date.parse(localDay() + 'T00:00:00-03:00') + 86400000
  // Mínimo de 1s para nunca entrar em laço apertado caso o relógio do aparelho esteja estranho.
  timer = setTimeout(refreshDay, Math.max(1000, midnight - Date.now()))
}
// Inscrição usada pelo useSyncExternalStore: liga o relógio no primeiro retrato e desliga no último.
function subscribe(update: () => void) {
  if (!subscribers.size) {
    document.addEventListener('visibilitychange', refreshDay)
    refreshDay()
  }
  subscribers.add(update)
  return () => {
    subscribers.delete(update)
    if (!subscribers.size) {
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', refreshDay)
    }
  }
}

// Hash FNV-1a de 32 bits: transforma um texto num número sempre igual para o mesmo texto.
// Serve para "embaralhar" de forma previsível (mesmo resultado em qualquer aparelho).
function hash(key: string) {
  let value = 2166136261
  for (const c of key) value = Math.imul(value ^ c.charCodeAt(0), 16777619)
  return value >>> 0
}

/**
 * Índice da arte do dia para uma personagem.
 *
 * Os dias são divididos em ciclos do tamanho do catálogo; dentro de cada ciclo, cada arte aparece
 * exatamente uma vez (história 5, cenário 1). A primeira posição de todo ciclo é sempre a mesma arte
 * e as demais são embaralhadas só entre si: como o último dia de um ciclo nunca é essa arte fixa,
 * a virada de ciclo também não repete a arte do dia anterior.
 */
export function dailyIndex(agent: string, count: number, date: string) {
  if (count < 2) return 0
  // Número do dia desde 1970; a data já vem em São Paulo, então a conta é estável no dia local.
  const day = Math.floor(Date.parse(date) / 86400000)
  const order = Array.from({ length: count }, (_, i) => i)
  // Arte fixa da primeira posição de cada ciclo (escolhida pelo nome da personagem).
  const first = hash(agent) % count
  ;[order[0], order[first]] = [order[first], order[0]]
  const cycle = Math.floor(day / count)
  // Fisher–Yates nas posições 1..n-1, com "sorteio" determinístico por personagem + ciclo.
  for (let i = count - 1; i > 1; i--) {
    const j = 1 + hash(agent + '/' + cycle + '/' + i) % i
    ;[order[i], order[j]] = [order[j], order[i]]
  }
  return order[day % count]
}

// ── favoritos do Hub ─────────────────────────────────────────────────────────
/** Favoritos iniciais (premissa da spec 087). */
export const defaultFavorites = ['kaguya', 'nami', 'violet', 'kurisu']
/** Converte ids em agentes ativos: ignora ids obsoletos e repetidos, mantém a ordem e limita a quatro. */
export function favoriteAgents(ids = defaultFavorites) {
  return [...new Set(ids)].flatMap(id => ACTIVE_AGENTS.filter(a => a.id === id)).slice(0, 4)
}
/** Favoritos salvos neste aparelho (mesma chave do usePrefs('makima')), para o seletor das páginas internas. */
export function storedFavorites() {
  return favoriteAgents(readJSON(webStorage, 'ds:prefs:makima', { favorites: defaultFavorites }).favorites)
}

// ── catálogo ─────────────────────────────────────────────────────────────────
// Usos possíveis do retrato; cada um pode ter um enquadramento próprio.
type Frame = 'avatar' | 'portrait' | 'hero'
// Enquadramento por URL final da imagem (montado a partir dos framing.json de cada pasta).
const framing: Record<string, Partial<Record<Frame, string>>> = {}
for (const [file, table] of Object.entries(framingFiles)) {
  const folder = file.slice(0, -'framing.json'.length)
  for (const [name, frames] of Object.entries(table ?? {})) {
    const url = assets[folder + name]
    if (url && frames) framing[url] = frames
  }
}
// Lista ordenada de artes por personagem. A ordem alfabética garante o mesmo catálogo em todo aparelho.
const catalog = new Map(AGENTS.map(a => [a.id as string,
  Object.keys(assets).filter(k => k.startsWith('../portraits/' + a.id + '/')).sort()]))
/** Quantidade de artes extras de uma personagem (exportado para testes e diagnóstico). */
export const variantCount = (agent: string) => catalog.get(agent)?.length ?? 0

/** Silhueta usada quando o agente ainda não tem retrato ou quando nenhuma imagem carregou. */
export function PortraitArt({ size = 34 }: { size?: number }) {
  return (
    <svg viewBox="0 0 120 140" width={size} height={Math.round(size * 1.17)} aria-hidden="true">
      <defs>
        <linearGradient id="ds-pg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" className="ds-pa-s1" />
          <stop offset="1" className="ds-pa-s2" />
        </linearGradient>
      </defs>
      <path d="M6 140c0-36 22-54 54-54s54 18 54 54z" fill="url(#ds-pg)" />
      <circle cx="60" cy="47" r="25" fill="url(#ds-pg)" />
      <path d="M33 44c3-24 51-28 56 0-13-9-42-9-56 0z" className="ds-pa-hair" />
    </svg>
  )
}

// Props: as de um <img> comum + qual personagem e qual enquadramento usar.
type Props = ImgHTMLAttributes<HTMLImageElement> & { agent: string; frame?: Frame }

/** Retrato da personagem com a arte do dia, enquadramento por uso e reservas em caso de falha. */
export function AgentPortrait({ agent, frame = 'avatar', src, alt = '', style, className, ...props }: Props) {
  // Data de São Paulo "ao vivo": muda à meia-noite e ao voltar do segundo plano.
  const date = useSyncExternalStore(subscribe, localDay)
  // URLs que já falharam nesta montagem (para não tentar de novo e pular para a próxima reserva).
  const [failed, setFailed] = useState<string[]>([])
  const variants = catalog.get(agent) ?? []
  // Retrato original: o `src` explícito ou o de agents.json. Entra no sorteio como mais uma variante.
  const original = src ?? AGENTS.find(a => a.id === agent)?.portrait
  const index = dailyIndex(agent, variants.length + Number(!!original), date)
  const key = variants[index]
  // Ordem de tentativa: arte do dia → retrato original. A primeira que não falhou vence.
  const url = [assets[key], original].find(u => u && !failed.includes(u))
  // Nenhuma imagem disponível: silhueta padrão do Design System (história 5, cenário 3).
  if (!url) return <span className={className} role={alt ? 'img' : undefined} aria-label={alt || undefined} aria-hidden={alt ? undefined : true}
    style={{ display: 'grid', placeItems: 'center', ...style }}><PortraitArt size={frame === 'hero' ? 230 : 34} /></span>
  // Enquadramento: o do framing.json, senão rosto no topo para avatar e corpo apoiado embaixo nos demais.
  const position = framing[url]?.[frame] ?? (frame === 'avatar' ? 'center top' : 'center bottom')
  return <img {...props} className={className} alt={alt} src={url} decoding="async"
    onError={() => setFailed(old => [...old, url])}
    style={{ objectPosition: position, ...style }} />
}
