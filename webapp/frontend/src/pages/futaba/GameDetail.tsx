import { useState } from 'react'
import { Button, IconButton, Input, Menu, RateInput, Select, Textarea, SectionHeader, ProgressBar, confirm, type MenuItem } from '../../design'
import { ItemNoteField } from '../kurisu/components/ItemNoteField'
import { MediaEditor, MatchPicker } from './GameMedia'
import type { Actions } from './FutabaShell'
import { Cover, Rows, Data } from './Views'
import { get, post, remove, patch, statuses, platforms, duration, type Detail } from './games'
import { choices } from './Forms'
export function GameDetail(a: Actions & { id: string }) {
  // Qual editor está aberto: capa e fundo, trocar jogo, ou o menu de ações.
  const [dialog, setDialog] = useState<null | 'media' | 'match'>(null)
  const [menu, setMenu] = useState(false)
  const path = '/' + encodeURIComponent(a.id)
  return (
    <Data load={() => get<Detail>(path)}>
      {({ game: g, play_logs, game_runs, vault_items }) => (
        <>
          <div className="ft-actions">
            <Button icon="left" variant="ghost" onClick={() => a.go('catalogo')}>
              Catálogo
            </Button>
            <Button icon="edit" onClick={() => a.open({ kind: 'edit', game: g })}>
              Editar
            </Button>
            <span style={{ position: 'relative' }}>
              <IconButton icon="more" label="Mais ações do jogo" onClick={() => setMenu((v) => !v)} />
              {menu && (
                <Menu
                  label="Ações do jogo"
                  onClose={() => setMenu(false)}
                  items={
                    [
                      { id: 'media', label: 'Capa e fundo', onSelect: () => setDialog('media') },
                      { id: 'match', label: 'Trocar jogo (outro título do IGDB)', onSelect: () => setDialog('match') },
                      {
                        id: 'refresh',
                        label: 'Buscar dados no IGDB',
                        onSelect: () => a.run(() => post(path + '/refresh-metadata'), 'Dados atualizados'),
                      },
                    ] as MenuItem[]
                  }
                />
              )}
            </span>
          </div>
          {dialog === 'media' && <MediaEditor game={g} run={a.run} close={() => setDialog(null)} />}
          {dialog === 'match' && <MatchPicker game={g} run={a.run} close={() => setDialog(null)} />}
          <section className="ft-detail">
            <Cover game={g} />
            <div className="ft-stack">
              <small>{[g.release_year, ...(g.developers ?? [])].filter(Boolean).join(' · ')}</small>
              <h2>{g.title}</h2>
              <div className="ft-actions">
                <Select
                  aria-label="Status do jogo"
                  value={g.status}
                  onChange={(e) =>
                    a.run(
                      () => patch(path, { status: e.target.value }),
                      'Status: ' + statuses[e.target.value as keyof typeof statuses],
                      undefined,
                      () => a.run(() => patch(path, { status: g.status }), 'Status desfeito'),
                    )
                  }
                >
                  {choices(statuses)}
                </Select>
                <small>
                  {platforms[g.platform_played]}
                  {g.completed_100 ? ' · 100% / 1000G' : ''}
                </small>
              </div>
              <RateInput
                value={g.rating ?? 0}
                onChange={(v) => a.run(() => patch(path, { rating: v || null }), v ? 'Nota salva' : 'Nota removida')}
              />
              <div className="ft-actions">
                <Button
                  variant="primary"
                  icon="add"
                  onClick={() =>
                    a.open({ kind: 'log', draft: { game_id: g.id, title: g.title, platform: g.platform_played } })
                  }
                >
                  Sessão
                </Button>
                <Button aria-pressed={g.liked} onClick={() => a.run(() => patch(path, { liked: !g.liked }))}>
                  {g.liked ? 'Curtido' : 'Curtir'}
                </Button>
              </div>
            </div>
          </section>
          <div className="ds-card ft-stack">
            <strong>
              {duration(g.total_minutes)} de jogo{' '}
              {g.via_gamepass
                ? '· Game Pass'
                : g.cost_per_hour != null
                  ? '· R$ ' + g.cost_per_hour.toFixed(2) + '/h'
                  : ''}
            </strong>
            {!!g.hltb_main_hours && (
              <ProgressBar
                label="Tempo jogado em relação à história"
                value={Math.min(g.total_minutes / 60, g.hltb_main_hours)}
                max={g.hltb_main_hours}
              />
            )}
            <small>
              {[
                g.hltb_main_hours && 'História ' + g.hltb_main_hours + 'h',
                g.hltb_extra_hours && 'Com extras ' + g.hltb_extra_hours + 'h',
                g.hltb_completionist_hours && 'Completo ' + g.hltb_completionist_hours + 'h',
              ]
                .filter(Boolean)
                .join(' · ') || 'Sem estimativa de duração'}
            </small>
            {g.achievements_total > 0 && (
              <span>
                Conquistas · {g.achievements_unlocked} de {g.achievements_total}
              </span>
            )}
          </div>
          {g.backdrop_url && <img className="ft-backdrop" alt="" src={g.backdrop_url} />}
          <div>
            {g.genres?.join(' · ')}
            <p>{g.overview}</p>
            <small>{g.tags?.map((t) => '#' + t).join(' ')}</small>
          </div>
          <section>
            <SectionHeader title="Resenha" />
            <ItemNoteField agent="futaba" type="game" id={g.id} section="resenha" label="Resenha" placeholder="O que esse jogo deixou em você?" />
          </section>
          <section>
            <SectionHeader title="Anotações" />
            <ItemNoteField agent="futaba" type="game" id={g.id} section="anotacoes" label="Anotações sobre o jogo" placeholder="Soltas, só suas: dicas, builds, onde parou. A anotação de cada sessão fica em Diário." />
          </section>
          <details>
            <summary>Runs · Atual {g.current_cycle ?? 1}</summary>
            {game_runs?.map((r) => (
              <form
                className="ft-stack"
                key={r.cycle}
                onSubmit={(e) => {
                  e.preventDefault()
                  const d = new FormData(e.currentTarget)
                  a.run(() =>
                    patch(path + '/runs/' + r.cycle, { label: d.get('label'), build_notes: d.get('notes') }),
                  )
                }}
              >
                <label>
                  Run {r.cycle}
                  <Input name="label" defaultValue={r.label ?? ''} />
                </label>
                <Textarea aria-label="Build" name="notes" defaultValue={r.build_notes ?? ''} />
                <Button type="submit">Salvar run</Button>
              </form>
            ))}
            <div className="ft-actions">
              <Button
                onClick={async () => {
                  if (await confirm({ title: 'Começar outra run?', body: g.title, confirmLabel: 'Começar' }))
                    a.run(() => post(path + '/runs/start'), 'Run iniciada')
                }}
              >
                New Game+
              </Button>
              {g.current_cycle > 1 && (
                <Button
                  onClick={async () => {
                    if (
                      await confirm({
                        title: 'Cancelar run atual?',
                        body: g.title,
                        confirmLabel: 'Cancelar run',
                        danger: true,
                      })
                    )
                      a.run(() => remove(path + '/runs/current'), 'Run cancelada')
                  }}
                >
                  Cancelar run
                </Button>
              )}
            </div>
          </details>
          <details>
            <summary>Cofre de links · {vault_items?.length ?? 0}</summary>
            {vault_items?.map((v) => (
              <div key={v.id} className="ft-row">
                {/^https?:\/\//i.test(v.url) ? (
                  <a href={v.url} target="_blank" rel="noopener noreferrer">
                    {v.title}
                  </a>
                ) : (
                  v.title
                )}
                <IconButton
                  icon="delete"
                  label="Excluir link"
                  onClick={() => a.run(() => remove('/vault/' + v.id), 'Link excluído')}
                />
              </div>
            ))}
            <form
              className="ft-stack"
              onSubmit={(e) => {
                e.preventDefault()
                const d = new FormData(e.currentTarget)
                a.run(
                  () => post(path + '/vault', { title: d.get('title'), url: d.get('url'), kind: d.get('kind') }),
                  'Link salvo',
                )
              }}
            >
              <Input required name="title" placeholder="Título" aria-label="Título do link" />
              <Input required name="url" type="url" pattern="https?://.+" aria-label="URL" placeholder="https://…" />
              <Select name="kind" aria-label="Tipo de link">
                {choices({ build: 'Build', guia: 'Guia', wiki: 'Wiki', video: 'Vídeo', mod: 'Mod', outro: 'Outro' })}
              </Select>
              <Button type="submit">Guardar link</Button>
            </form>
          </details>
          {!!play_logs?.length && (
            <section>
              <SectionHeader title="Diário" />
              <Rows logs={play_logs} a={a} />
            </section>
          )}
          <div className="ft-actions">
            <Button
              icon="refresh"
              disabled={a.busy}
              onClick={() => a.run(() => post(path + '/refresh-metadata'), 'Dados atualizados')}
            >
              Buscar dados
            </Button>
            <Button
              variant="ghost"
              icon="delete"
              onClick={async () => {
                if (
                  await confirm({
                    title: 'Remover do catálogo?',
                    body: g.title,
                    confirmLabel: 'Remover',
                    danger: true,
                  })
                )
                  a.run(
                    () => remove(path),
                    'Jogo removido',
                    () => a.go('catalogo'),
                    () => a.run(() => post(path + '/restore'), 'Jogo restaurado'),
                  )
              }}
            >
              Remover jogo
            </Button>
          </div>
        </>
      )}
    </Data>
  )
}
