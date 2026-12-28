// Itens e páginas de detalhe: Img, MediaCard, ListRow, Timeline, Tabs, DetailPage.
// MediaCard serve livro, filme, anime, série, treino…: capa com proporção fixa e, sem imagem,
// capa tipográfica (gradiente + ícone do domínio).

import { useImageSource } from '../headless/imageSource'
import { useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode } from 'react'
import { useIndicator } from '../headless/motion'
import { Icon } from './Icon'
import type { IconName } from './icons'
import { Stars } from './rating'
import { cx, StatusChip, type Status } from './primitives'

// ── Capas ────────────────────────────────────────────────────────────────────

/** Tamanho em que a capa aparece: `mini` (linha), `card` (grade) ou `full` (página do item). */
export type CoverSize = 'mini' | 'card' | 'full'

/**
 * Troca o endereço da capa pela versão do tamanho certo, nos serviços que oferecem várias (TMDB, IGDB e MyAnimeList).
 * Os outros endereços voltam iguais.
 *
 * @example coverUrl('https://image.tmdb.org/t/p/w500/a.jpg', 'card') // '…/w342/a.jpg'
 */
export function coverUrl(src: string, size: CoverSize): string {
  if (size === 'full') return src
  const mini = size === 'mini'
  if (src.includes('image.tmdb.org/')) return src.replace(/\/t\/p\/w(?:342|500|780)\//, mini ? '/t/p/w154/' : '/t/p/w342/')
  if (mini && src.includes('images.igdb.com/')) return src.replace('/t_cover_big/', '/t_cover_small_2x/')
  if (src.includes('cdn.myanimelist.net/')) return src.replace(/(\d)l(\.(?:jpg|webp))$/, '$1$2')
  return src
}

/**
 * Imagem de capa que ocupa um espaço já reservado: carrega só quando chega perto da tela, no tamanho certo, e mostra o
 * `fallback` (desenho neutro com o título) quando não há imagem ou ela falha.
 */
export function Cover({ src, size = 'card', alt = '', className, fallback }: { src?: string | null; size?: CoverSize; alt?: string; className?: string; fallback?: ReactNode }) {
  // Quantas tentativas falharam para este endereço: 1 = tenta o original; 2 = desiste.
  const [failed, setFailed] = useState({ src, times: 0 })
  const times = failed.src === src ? failed.times : 0
  const small = src ? coverUrl(src, size) : ''
  const url = times ? src : small
  const broken = times > (small === src ? 0 : 1)
  // Falhou pela internet: o app Android ainda pode ter a imagem guardada.
  const shown = useImageSource(url, broken)
  if (!src || !shown) return <>{fallback}</>
  return <img src={shown} alt={alt} className={cx('ds-cimg', className)} loading={size === 'full' ? undefined : 'lazy'} decoding="async" onError={() => setFailed({ src, times: times + 1 })} />
}

// Propriedades da imagem com carregamento preguiçoso e plano B.
export interface ImgProps {
  src?: string | null
  alt?: string
  /** Proporção reservada (sem pulo de layout). */
  ratio?: 'poster' | 'still' | 'square'
  /** Tamanho em que aparece, para baixar só o necessário. */
  size?: CoverSize
  /** Mostrado sem imagem ou se ela falhar. */
  fallback?: ReactNode
  className?: string
  style?: CSSProperties
}

/** Caixa com proporção fixa e uma imagem dentro; mostra o `fallback` quando não há endereço ou o carregamento falha. */
export function Img({ src, alt = '', ratio, size = 'card', fallback, className, style }: ImgProps) {
  return <div className={cx('ds-img', ratio && `ds-ratio-${ratio}`, className)} style={style}><Cover src={src} alt={alt} size={size} fallback={fallback} /></div>
}

// ── MediaCard ────────────────────────────────────────────────────────────────

// Propriedades do cartão de mídia (capa, título, nota e status).
export interface MediaCardProps {
  title: string
  /** Linha mono pequena (ex.: "Força · Smart Fit"). */
  subtitle?: string
  image?: string | null
  /** Ícone do domínio na capa tipográfica. */
  icon: IconName
  /** Matiz da capa tipográfica. */
  hue: number
  rating?: number | null
  status?: Status
  /** `poster`: capa retangular 2:3 (filmes, livros). Padrão: faixa baixa e larga. */
  cover?: 'poster'
  /** Selo no canto superior direito (ex.: PR). */
  badge?: ReactNode
  /** Linha de baixo, à esquerda e à direita. */
  meta?: ReactNode
  metaRight?: ReactNode
  /** Índice, para a entrada escalonada. */
  index?: number
  onOpen?: () => void
}

/** Cartão de capa (livro, filme, anime…): clicável e acessível por teclado. */
export function MediaCard({ title, subtitle, image, icon, hue, rating, status, cover, badge, meta, metaRight, index = 0, onOpen }: MediaCardProps) {
  // Enter ou Espaço abrem o cartão.
  const onKey = (e: KeyboardEvent) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onOpen?.() } }
  return (
    <article
      className="ds-mcard"
      tabIndex={0}
      role="button"
      aria-label={title}
      style={{ '--ds-i': Math.min(index, 7), '--ds-ch': hue } as CSSProperties}
      onClick={onOpen}
      onKeyDown={onKey}
    >
      <div className={cx('ds-cover', cover === 'poster' && 'ds-cover-poster')}>
        <Cover src={image} fallback={<Icon name={icon} size={38} strokeWidth={1.5} />} />
        {status && <span className="ds-cv-l"><StatusChip status={status} /></span>}
        {badge && <span className="ds-cv-r">{badge}</span>}
      </div>
      <div className="ds-mc-b">
        <h3>{title}</h3>
        {subtitle && <span className="ds-mono">{subtitle}</span>}
        {(rating !== undefined || metaRight) && (
          <div className="ds-mc-m">{rating !== undefined ? <Stars value={rating} /> : <span />}{metaRight}</div>
        )}
        {meta && <div className="ds-mc-m">{meta}</div>}
      </div>
    </article>
  )
}

// ── ListRow ──────────────────────────────────────────────────────────────────

// Propriedades da linha de lista compacta (sempre clicável; para linha estática, usar `InfoRow`).
export interface ListRowProps {
  title: string
  meta?: string
  icon: IconName
  hue: number
  rating?: number | null
  trailing?: ReactNode
  /** Ação obrigatória: evita botões falsos com seta sem destino (use `InfoRow` para itens estáticos). */
  onOpen: () => void
}

/** Linha compacta de lista (miniatura, título, metadados e algo à direita). */
export function ListRow({ title, meta, icon, hue, rating, trailing, onOpen }: ListRowProps) {
  return (
    <button type="button" className="ds-lrow" style={{ '--ds-ch': hue } as CSSProperties} onClick={onOpen}>
      <span className="ds-lead"><Icon name={icon} size={18} /></span>
      <span className="ds-t"><b>{title}</b>{meta && <span>{meta}</span>}</span>
      {trailing}
      {rating !== undefined && <Stars value={rating} />}
      <Icon name="right" size={16} />
    </button>
  )
}

/** Linha estática (não clicável) de rótulo/valor, para listas de exercícios, parciais, etc. */
export function InfoRow({ title, detail, value }: { title: string; detail?: string; value?: string }) {
  return (
    <div className="ds-lrow" style={{ cursor: 'default' }}>
      <span className="ds-t"><b>{title}</b>{detail && <span>{detail}</span>}</span>
      {value && <span className="ds-num" style={{ fontWeight: 600 }}>{value}</span>}
    </div>
  )
}

// ── Timeline ─────────────────────────────────────────────────────────────────

// Um item da linha do tempo: título e detalhe opcional.
export interface TimelineEntry {
  title: string
  detail?: string
}

/** Linha do tempo vertical. */
export function Timeline({ entries }: { entries: TimelineEntry[] }) {
  return (
    <div className="ds-tl" role="list">
      {entries.map((e, i) => (
        <div key={i} className="ds-tli" role="listitem">
          <div><b>{e.title}</b>{e.detail && <><br /><span>{e.detail}</span></>}</div>
        </div>
      ))}
    </div>
  )
}

// ── Tabs (roving tabindex, setas) ────────────────────────────────────────────

// Definição de uma aba.
export interface TabDef {
  id: string
  label: string
}

/** Abas com setas, Home e End (foco que anda entre elas). */
export function Tabs({ tabs, value, onChange, label }: { tabs: TabDef[]; value: string; onChange: (id: string) => void; label: string }) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({})
  // Sublinhado que desliza até a aba ativa.
  const bar = useRef<HTMLDivElement>(null)
  useIndicator(bar, value)
  // Setas/Home/End movem a seleção e o foco para outra aba (circular).
  const onKey = (e: KeyboardEvent) => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft' && e.key !== 'Home' && e.key !== 'End') return
    e.preventDefault()
    const i = tabs.findIndex((t) => t.id === value)
    const n = e.key === 'Home' ? 0 : e.key === 'End' ? tabs.length - 1 : (i + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length
    onChange(tabs[n].id)
    refs.current[tabs[n].id]?.focus()
  }
  return (
    <div ref={bar} className="ds-tabs" role="tablist" aria-label={label} onKeyDown={onKey}>
      {tabs.map((t) => (
        <button
          key={t.id}
          ref={(el) => { refs.current[t.id] = el }}
          type="button"
          role="tab"
          id={`ds-tab-${t.id}`}
          aria-selected={t.id === value}
          aria-controls={`ds-panel-${t.id}`}
          tabIndex={t.id === value ? 0 : -1}
          onClick={() => onChange(t.id)}
        >
          {t.label}
        </button>
      ))}
    </div>
  )
}

// ── DetailPage ───────────────────────────────────────────────────────────────

// Aba da página de detalhe, com o conteúdo dela.
export interface DetailTab extends TabDef {
  content: ReactNode
}

// Propriedades da página de detalhe.
export interface DetailPageProps {
  /** Rótulo do voltar, ex.: "Treinos". Volta preservando os filtros da lista de origem. */
  backLabel: string
  onBack: () => void
  title: string
  subtitle?: ReactNode
  /** Chips de status/tipo acima do título. */
  chips?: ReactNode
  rating?: number | null
  image?: string | null
  icon: IconName
  hue: number
  /** Ação primária + secundárias (editar, menu ⋯). */
  actions?: ReactNode
  tabs: DetailTab[]
  tab?: string
  onTab?: (id: string) => void
}

/** Página de detalhe: cabeçalho com capa, título e ações, e abas de conteúdo. */
export function DetailPage({ backLabel, onBack, title, subtitle, chips, rating, image, icon, hue, actions, tabs, tab, onTab }: DetailPageProps) {
  // Aba interna usada quando o pai não controla a aba (`tab`).
  const [inner, setInner] = useState(tabs[0]?.id ?? '')
  const current = tab ?? inner
  // Troca de aba e avisa o pai.
  const set = (id: string) => { setInner(id); onTab?.(id) }
  const active = tabs.find((t) => t.id === current) ?? tabs[0]
  return (
    <>
      <div>
        <button type="button" className="ds-back-l" onClick={onBack}><Icon name="left" size={16} /> {backLabel}</button>
      </div>
      <section className="ds-glass ds-dhead" style={{ '--ds-ch': hue } as CSSProperties}>
        <div className="ds-dcover"><Cover src={image} size="full" fallback={<Icon name={icon} size={44} strokeWidth={1.4} />} /></div>
        <div className="ds-dh-b">
          {chips && <div className="ds-inline">{chips}</div>}
          <h2>{title}</h2>
          {rating !== undefined && (
            <div className="ds-inline"><Stars value={rating} lg /><span className="ds-mono">{rating ? `${snapLabel(rating)} / 5` : 'sem nota'}</span></div>
          )}
          {subtitle && <p style={{ color: 'var(--ds-ink-3)' }}>{subtitle}</p>}
          {actions && <div className="ds-dh-act">{actions}</div>}
        </div>
      </section>
      <Tabs tabs={tabs} value={active.id} onChange={set} label={`Seções de ${title}`} />
      <div role="tabpanel" id={`ds-panel-${active.id}`} aria-labelledby={`ds-tab-${active.id}`} className="ds-stack" style={{ gap: 20 }}>
        {active.content}
      </div>
    </>
  )
}

// Arredonda a nota para meia estrela e mostra com uma casa decimal.
const snapLabel = (v: number): string => (Math.round(v * 2) / 2).toFixed(1)
