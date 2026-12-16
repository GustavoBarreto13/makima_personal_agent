// CatalogScreen — grid de pôsteres com filtros de status e gênero.

import { useState, useEffect } from 'react'
import type { Series, MaiStatus } from '../types'
import { maiApi } from '../maiApi'
import { PosterCard } from '../components/PosterCard'
import { STATUS_LABELS } from '../components/StatusChip'
import { Stars } from '../components/Stars'

// Chips de filtro. 'rewatching' não é um status do banco (é a flag is_rewatching), por isso é filtrado no cliente.
const STATUS_CHIPS: { id: MaiStatus | 'all' | 'rewatching'; label: string }[] = [
  { id: 'all',           label: 'Todas' },
  { id: 'assistindo',    label: 'Assistindo' },
  { id: 'rewatching',    label: 'Reassistindo' },
  { id: 'concluida',     label: 'Concluídas' },
  { id: 'quero_assistir',label: 'Quero assistir' },
  { id: 'pausada',       label: 'Pausadas' },
  { id: 'abandonada',    label: 'Abandonadas' },
]

interface Props {
  /** Status inicial pré-selecionado (ex.: vindo da HomeScreen). */
  initialStatus?: MaiStatus
  onNav: (view: string, param?: string) => void
}

/** CatalogScreen — grid filtrado com pôsteres 2:3. */
export function CatalogScreen({ initialStatus, onNav }: Props) {
  // Filtro ativo; começa no status vindo da Home, se houver.
  const [statusFilter, setStatusFilter] = useState<MaiStatus | 'all' | 'rewatching'>(initialStatus ?? 'all')
  const [series, setSeries]             = useState<Series[]>([])
  const [loading, setLoading]           = useState(true)

  // Refaz a busca sempre que o filtro muda.
  useEffect(() => {
    setLoading(true)
    // 'Todas' e 'Reassistindo' não enviam status à API (traz tudo); o segundo filtra depois, aqui.
    const apiStatus = statusFilter === 'all' || statusFilter === 'rewatching' ? undefined : statusFilter
    maiApi.list(apiStatus)
      .then(res => {
        const list: Series[] = (res as any).series ?? []
        setSeries(statusFilter === 'rewatching' ? list.filter(s => !!s.is_rewatching) : list)
      })
      .catch(() => setSeries([]))
      .finally(() => setLoading(false))
  }, [statusFilter])

  return (
    <div className="page">
      {/* ── Toolbar: chips de filtro ──────────────────────────────────────── */}
      <div className="cat-toolbar" style={{ marginTop: 28 }}>
        <div className="chips">
          {STATUS_CHIPS.map(c => (
            <button
              key={c.id}
              className={`chip${statusFilter === c.id ? ' active' : ''}`}
              onClick={() => setStatusFilter(c.id)}
            >
              {c.label}
            </button>
          ))}
        </div>
        <div className="toolbar-spacer" />
        <span className="result-count">{series.length} séries</span>
      </div>

      {/* ── Grid de pôsteres ─────────────────────────────────────────────── */}
      {loading ? (
        <div className="empty-state" style={{ marginTop: 48 }}>Carregando…</div>
      ) : series.length === 0 ? (
        <div className="empty-state" style={{ marginTop: 48 }}>
          Nenhuma série {statusFilter === 'rewatching' ? 'sendo reassistida no momento' : statusFilter !== 'all' ? `com status "${STATUS_LABELS[statusFilter as MaiStatus]}"` : 'no catálogo'}.
        </div>
      ) : (
        <div className="poster-grid" style={{ marginTop: 24 }}>
          {series.map(s => (
            <div
              key={s.id}
              className="poster-link"
              onClick={() => onNav('detail', s.id)}
            >
              <PosterCard series={s} />
              <div className="poster-meta">
                <div className="pm-title">{s.title}</div>
                <div className="pm-sub">
                  {s.rating && (
                    <span className="sc">
                      <Stars rating={s.rating} size="sm" />
                      {s.rating.toFixed(1)}
                    </span>
                  )}
                  {/* Em reassistida mostra a rodada atual; fora dela, só quantas vezes já foi reassistida. */}
                  {s.is_rewatching && <span title="Reassistindo">↻ {s.current_cycle ?? 2}ª</span>}
                  {!s.is_rewatching && (s.rewatch_count ?? 0) > 0 && <span title={`Reassistida ${s.rewatch_count}×`}>↻ {s.rewatch_count}×</span>}
                  {s.first_air_date && (
                    <span>{new Date(s.first_air_date + 'T00:00:00').getFullYear()}</span>
                  )}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
