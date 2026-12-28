// Página da série: registrar, situação, nota, temporadas, sessões, anotações e ficha.

import { useState } from 'react'
import { fmtDate } from '../../../design/core/format'
import { confirm } from '../../../design/headless/confirm'
import { toast } from '../../../design/headless/toast'
import { Button, DetailPage, EmptyState, ErrorState, Icon, IconButton, InfoRow, LoadingState, Menu, Page, ProgressBar, RateInput, SectionHeader, Select, Stars, StatusChip, Tag, hueFromName } from '../../../design'
import { ItemNoteField } from '../../kurisu/components/ItemNoteField'
import { Seasons } from '../components/Seasons'
import { AdvanceButton } from '../components/Shelves'
import { useMai } from '../context'
import { logLabel, progressOf, progressText, years } from '../lib/log'
import { AIRING, STATUS, STATUS_ORDER } from '../lib/status'
import { useLoad } from '../lib/useLoad'
import { maiApi } from '../maiApi'
import type { MaiStatus } from '../types'
import { SessionActions } from './Diary'

export function SeriesPage({ id }: { id: string }) {
  const mai = useMai()
  const { state, retry } = useLoad(() => maiApi.detail(id), [id, mai.rev])
  const [tab, setTab] = useState('temporadas')
  const [menu, setMenu] = useState(false)
  if (state.status === 'loading') return <Page><LoadingState variant="card" count={2} /></Page>
  if (state.status === 'error') return <Page><ErrorState title="Não foi possível abrir a série" hint="Ela pode ter sido removida, ou a conexão falhou." onRetry={retry} /></Page>

  const { seasons, recent_logs: logs } = state.data
  // O próximo episódio só vem na lista; o resto, no detalhe, está mais completo.
  const s = { ...mai.series.find((x) => x.id === id), ...state.data.series }
  const progress = progressOf(s)
  const tone = STATUS[s.status].tone

  const remove = async () => {
    if (!await confirm({ title: `Remover “${s.title}”?`, body: 'Ela sai do catálogo. As sessões ficam guardadas, e dá para desfazer logo depois.', confirmLabel: 'Remover', danger: true })) return
    try {
      await maiApi.remove(id)
      mai.reload()
      mai.goto('catalog')
      toast(`${s.title} saiu do catálogo`, { undo: () => { void maiApi.restore(id).then(mai.reload).catch(() => toast('Não foi possível desfazer.', { tone: 'error' })) } })
    } catch { toast('Não foi possível remover a série.', { tone: 'error' }) }
  }
  const sync = async () => {
    try { await maiApi.sync(id); mai.reload(); toast('Dados atualizados', { tone: 'success' }) } catch { toast('O TMDB não respondeu. O que já estava salvo continua aqui.', { tone: 'error' }) }
  }

  const facts = ([
    ['Canal', s.network], ['Anos', years(s)], ['Na TV', AIRING[s.series_status ?? '']], ['Temporadas', s.seasons_count], ['Episódios', s.episodes_count],
    ['Começou em', s.date_started && fmtDate(s.date_started)], ['Terminou em', s.date_finished && fmtDate(s.date_finished)],
    ['Largou em', s.date_abandoned && fmtDate(s.date_abandoned)], ['Reassistida', s.rewatch_count ? `${s.rewatch_count}×` : null],
  ] as const).filter(([, v]) => v)

  return (
    <Page>
      <DetailPage
        backLabel="Catálogo"
        onBack={() => mai.goto('catalog')}
        title={s.title}
        subtitle={[s.title_original !== s.title ? s.title_original : null, s.network, years(s)].filter(Boolean).join(' · ')}
        chips={<>{s.is_rewatching ? <Tag pr><Icon name="rewatch" size={12} /> Reassistindo · {s.current_cycle}ª vez</Tag> : tone ? <StatusChip status={tone} label={STATUS[s.status].label} /> : <Tag pr>{STATUS[s.status].label}</Tag>}{(s.genres ?? []).slice(0, 3).map((g) => <Tag key={g}>{g}</Tag>)}</>}
        image={s.poster_url}
        icon="series"
        hue={hueFromName(s.title)}
        tab={tab}
        onTab={setTab}
        actions={
          <>
            <span className="ma-actions">
              {(s.status !== 'concluida' || s.is_rewatching) && <AdvanceButton series={s} />}
              <Button icon="episode" onClick={() => mai.openLog(s.id)}>Registrar sessão</Button>
              {s.status === 'concluida' && !s.is_rewatching && <Button icon="rewatch" onClick={() => void mai.change(id, () => maiApi.startRewatch(id), `Reassistindo ${s.title}`)}>Reassistir</Button>}
              <span className="ma-menu">
                <IconButton icon="more" label="Mais ações da série" onClick={() => setMenu((v) => !v)} />
                {menu && <Menu label="Ações da série" onClose={() => setMenu(false)} items={[
                  ...(s.is_rewatching ? [{ id: 'cancel', label: 'Parar de reassistir', onSelect: () => { void mai.change(id, () => maiApi.cancelRewatch(id), 'Reassistida encerrada. As sessões continuam no diário') } }] : []),
                  { id: 'sync', label: 'Atualizar dados', disabled: !s.tmdb_id, onSelect: () => { void sync() } },
                  { id: 'remove', label: 'Remover do catálogo', onSelect: () => { void remove() } },
                ]} />}
              </span>
            </span>
            <span className="ma-actions">
              <Select className="ma-select" aria-label="Situação da série" value={s.status} onChange={(e) => { const v = e.target.value as MaiStatus; void mai.change(id, () => maiApi.updateStatus(id, v), `${s.title}: ${STATUS[v].label.toLowerCase()}`) }}>
                {STATUS_ORDER.map((v) => <option key={v} value={v}>{STATUS[v].label}</option>)}
              </Select>
              <RateInput value={s.rating ?? 0} onChange={(v) => void mai.change(id, () => maiApi.rate(id, v || null), v ? `Nota ${v.toLocaleString('pt-BR')}` : 'Nota removida')} />
            </span>
          </>
        }
        tabs={[
          {
            id: 'temporadas', label: 'Temporadas',
            content: (
              <>
                {progress !== null && <div className="ma-prog"><ProgressBar value={progress * 100} label={`${Math.round(progress * 100)}% assistido`} /><span className="ds-mono">{progressText(s)} episódios</span></div>}
                {seasons.length ? <Seasons key={`${id}-${s.current_cycle}`} seriesId={id} seasons={seasons} /> : <EmptyState icon="episode" title="Sem lista de temporadas" hint="“Atualizar dados”, no menu, busca no TMDB." />}
              </>
            ),
          },
          {
            id: 'sessoes', label: 'Sessões e anotações',
            content: (
              <div className="ma-split">
                <section aria-labelledby="ma-sessoes">
                  <SectionHeader title="Sessões recentes" id="ma-sessoes" />
                  {logs.length === 0 ? <p className="ds-hint">Nenhuma sessão ainda.</p> : (
                    <div className="ds-list">
                      {logs.map((l) => (
                        <div key={l.id} className="ds-lrow ma-srow">
                          <span className="ds-t"><b>{fmtDate(l.watched_date)}{l.is_rewatch ? ` · ${l.cycle ?? 2}ª vez` : ''}</b><span>{logLabel(l)}</span>{l.review && <span>{l.review}</span>}</span>
                          <span className="ma-dright">{l.rating ? <Stars value={l.rating} /> : null}<SessionActions log={{ ...l, series_title: s.title }} /></span>
                        </div>
                      ))}
                    </div>
                  )}
                </section>
                <section aria-labelledby="ma-caderno">
                  <SectionHeader title="Caderno" id="ma-caderno" />
                  <ItemNoteField agent="mai" type="series" id={id} section="resenha" label="Anotações sobre a série" placeholder="Soltas, só suas." />
                </section>
              </div>
            ),
          },
          {
            id: 'ficha', label: 'Sobre',
            content: (
              <>
                {s.backdrop_url && <img className="ma-banner" src={s.backdrop_url} alt="" loading="lazy" decoding="async" />}
                <p>{s.overview || 'Sem sinopse.'}</p>
                <div className="ds-list">{facts.map(([k, v]) => <InfoRow key={k} title={k} value={String(v)} />)}</div>
              </>
            ),
          },
        ]}
      />
    </Page>
  )
}
