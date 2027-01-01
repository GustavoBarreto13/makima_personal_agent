import { useState } from 'react'
import {
  Button,
  Chip,
  DetailPage,
  EmptyState,
  Field,
  IconButton,
  Input,
  Menu,
  ProgressBar,
  RateInput,
  SectionHeader,
  Select,
  StatusChip,
  Tag,
  Textarea,
  confirm,
  hueFromName,
  type MenuItem,
  type Status,
} from '../../design'
import { ItemNoteField } from '../kurisu/components/ItemNoteField'
import { MediaEditor, MatchPicker } from './GameMedia'
import type { Actions } from './FutabaShell'
import { Rows, Data } from './Views'
import { get, post, remove, patch, statuses, platforms, duration, type Detail, type Game } from './games'
import { choices } from './Forms'

function statusChipFor(status: Game['status']) {
  if (status === 'jogando' || status === 'continuo') return <Tag pr>{statuses[status]}</Tag>
  const tone: Record<Exclude<Game['status'], 'jogando' | 'continuo'>, Status> = {
    zerado: 'done',
    pausado: 'paused',
    abandonado: 'dropped',
    backlog: 'planned',
    wishlist: 'planned',
    biblioteca: 'planned',
  }
  return <StatusChip status={tone[status]} label={statuses[status]} />
}

export function GameDetail(a: Actions & { id: string }) {
  // Qual editor está aberto: capa e fundo, trocar jogo, ou o menu de ações.
  const [dialog, setDialog] = useState<null | 'media' | 'match'>(null)
  const [menu, setMenu] = useState(false)
  const [tab, setTab] = useState('geral')
  const path = '/' + encodeURIComponent(a.id)
  return (
    <Data load={() => get<Detail>(path)}>
      {({ game: g, play_logs, game_runs, vault_items }) => {
        const removeGame = async () => {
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
              () => post(path + '/restore'),
            )
        }
        const menuItems: MenuItem[] = [
          { id: 'media', label: 'Capa e fundo', onSelect: () => setDialog('media') },
          { id: 'match', label: 'Trocar jogo (outro título do IGDB)', onSelect: () => setDialog('match') },
          {
            id: 'refresh',
            label: 'Buscar dados no IGDB',
            onSelect: () => a.run(() => post(path + '/refresh-metadata'), 'Dados atualizados'),
          },
          { id: 'remove', label: 'Remover jogo', onSelect: () => void removeGame() },
        ]
        const runsCount = game_runs?.length || g.current_cycle || 1
        const vaultCount = vault_items?.length ?? 0
        return (
          <>
            <DetailPage
              backLabel="Catálogo"
              onBack={() => a.go('catalogo')}
              title={g.title}
              subtitle={[g.release_year, ...(g.developers ?? [])].filter(Boolean).join(' · ') || undefined}
              chips={
                <>
                  {statusChipFor(g.status)}
                  <Tag>{platforms[g.platform_played]}</Tag>
                  {g.completed_100 && <Tag pr>100% / 1000G</Tag>}
                  {g.genres?.slice(0, 3).map((genre) => (
                    <Tag key={genre}>{genre}</Tag>
                  ))}
                </>
              }
              rating={g.rating ?? 0}
              image={g.cover_url}
              icon="game"
              hue={hueFromName(g.title)}
              tab={tab}
              onTab={setTab}
              actions={
                <>
                  <Button
                    variant="primary"
                    icon="add"
                    onClick={() =>
                      a.open({ kind: 'log', draft: { game_id: g.id, title: g.title, platform: g.platform_played } })
                    }
                  >
                    Nova sessão
                  </Button>
                  <Select
                    aria-label="Status do jogo"
                    className="ft-status-select"
                    value={g.status}
                    onChange={(e) =>
                      a.run(
                        () => patch(path, { status: e.target.value }),
                        'Status: ' + statuses[e.target.value as keyof typeof statuses],
                      )
                    }
                  >
                    {choices(statuses)}
                  </Select>
                  <Chip
                    on={g.liked}
                    icon="heart"
                    aria-pressed={g.liked}
                    onClick={() => a.run(() => patch(path, { liked: !g.liked }), g.liked ? 'Curtida removida' : 'Curtido')}
                  >
                    {g.liked ? 'Curtido' : 'Curtir'}
                  </Chip>
                  <Button icon="edit" onClick={() => a.open({ kind: 'edit', game: g })}>
                    Editar
                  </Button>
                  <span className="ft-menu">
                    <IconButton icon="more" label="Mais ações do jogo" onClick={() => setMenu((v) => !v)} />
                    {menu && <Menu label="Ações do jogo" onClose={() => setMenu(false)} items={menuItems} />}
                  </span>
                </>
              }
              tabs={[
                {
                  id: 'geral',
                  label: 'Visão geral',
                  content: (
                    <>
                      <div className="ds-card ft-stack">
                        <strong className="ft-count">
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
                          <span className="ft-count">
                            Conquistas · {g.achievements_unlocked} de {g.achievements_total}
                          </span>
                        )}
                        <Field label="Sua nota">
                          {() => (
                            <RateInput
                              value={g.rating ?? 0}
                              onChange={(v) =>
                                a.run(() => patch(path, { rating: v || null }), v ? 'Nota salva' : 'Nota removida')
                              }
                            />
                          )}
                        </Field>
                      </div>
                      {g.backdrop_url && <img className="ft-backdrop" loading="lazy" alt="" src={g.backdrop_url} />}
                      {(g.overview || g.tags?.length) && (
                        <div className="ft-stack">
                          {g.overview && <p>{g.overview}</p>}
                          {!!g.tags?.length && (
                            <div className="ft-actions">
                              {g.tags.map((t) => (
                                <Tag key={t}>#{t}</Tag>
                              ))}
                            </div>
                          )}
                        </div>
                      )}
                      <section>
                        <SectionHeader title="Resenha" />
                        <ItemNoteField
                          agent="futaba"
                          type="game"
                          id={g.id}
                          section="resenha"
                          label="Resenha"
                          placeholder="O que esse jogo deixou em você?"
                        />
                      </section>
                      <section>
                        <SectionHeader title="Anotações" />
                        <ItemNoteField
                          agent="futaba"
                          type="game"
                          id={g.id}
                          section="anotacoes"
                          label="Anotações sobre o jogo"
                          placeholder="Soltas, só suas: dicas, builds, onde parou. A anotação de cada sessão fica em Diário."
                        />
                      </section>
                      <section>
                        <SectionHeader
                          title="Diário"
                          mono={play_logs?.length ? String(play_logs.length) : undefined}
                        />
                        {play_logs?.length ? (
                          <Rows logs={play_logs} a={a} />
                        ) : (
                          <EmptyState
                            icon="journal"
                            title="Nenhuma sessão registrada"
                            hint="Registre quando você jogou para acompanhar horas, runs e marcos."
                            action={
                              <Button
                                variant="primary"
                                icon="add"
                                onClick={() =>
                                  a.open({
                                    kind: 'log',
                                    draft: { game_id: g.id, title: g.title, platform: g.platform_played },
                                  })
                                }
                              >
                                Nova sessão
                              </Button>
                            }
                          />
                        )}
                      </section>
                    </>
                  ),
                },
                {
                  id: 'runs',
                  label: `Runs (${runsCount})`,
                  content: (
                    <div className="ft-stack">
                      {game_runs?.length ? (
                        game_runs.map((r) => (
                          <form
                            className="ds-card ft-stack"
                            // Texto na chave: depois de um Desfazer, os campos são montados de novo com o valor que voltou.
                            key={JSON.stringify([r.cycle, r.label, r.build_notes])}
                            onSubmit={(e) => {
                              e.preventDefault()
                              const d = new FormData(e.currentTarget)
                              a.run(
                                () =>
                                  patch(path + '/runs/' + r.cycle, { label: d.get('label'), build_notes: d.get('notes') }),
                                'Run atualizada',
                              )
                            }}
                          >
                            <Field label={`Run ${r.cycle}`}>
                              {(ctrl) => <Input {...ctrl} name="label" placeholder="Ex.: First playthrough, NG+ difícil" defaultValue={r.label ?? ''} />}
                            </Field>
                            <Field label="Build e anotações">
                              {(ctrl) => (
                                <Textarea
                                  {...ctrl}
                                  name="notes"
                                  placeholder="Classe, build, decisões desta run…"
                                  defaultValue={r.build_notes ?? ''}
                                />
                              )}
                            </Field>
                            <div className="ft-actions">
                              <Button type="submit" disabled={a.busy}>
                                Salvar run
                              </Button>
                            </div>
                          </form>
                        ))
                      ) : (
                        <EmptyState
                          icon="game"
                          title={`Run ${g.current_cycle ?? 1} ativa`}
                          hint="Inicie um New Game+ quando quiser registrar uma nova jornada do zero."
                        />
                      )}
                      <div className="ft-actions">
                        <Button
                          disabled={a.busy}
                          onClick={() => a.run(() => post(path + '/runs/start'), 'Run iniciada')}
                        >
                          New Game+
                        </Button>
                        {g.current_cycle > 1 && (
                          <Button
                            variant="ghost"
                            disabled={a.busy}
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
                    </div>
                  ),
                },
                {
                  id: 'cofre',
                  label: `Cofre${vaultCount ? ` (${vaultCount})` : ''}`,
                  content: (
                    <div className="ft-stack">
                      {vault_items?.length ? (
                        <div className="ft-stack">
                          {vault_items.map((v) => (
                            <div key={v.id} className="ds-card ft-row">
                              {/^https?:\/\//i.test(v.url) ? (
                                <a href={v.url} target="_blank" rel="noopener noreferrer">
                                  {v.title}
                                </a>
                              ) : (
                                <span>{v.title}</span>
                              )}
                              <IconButton
                                icon="delete"
                                label="Excluir link"
                                onClick={() =>
                                  a.run(
                                    () => remove('/vault/' + v.id),
                                    'Link excluído',
                                    undefined,
                                    // Desfazer: o servidor só marcou o link como excluído; aqui ele volta.
                                    () => post('/vault/' + v.id + '/restore'),
                                  )
                                }
                              />
                            </div>
                          ))}
                        </div>
                      ) : (
                        <EmptyState
                          icon="library"
                          title="Cofre vazio"
                          hint="Guarde guias, wikis, vídeos de build e mods úteis para este jogo."
                        />
                      )}
                      <form
                        className="ds-card ft-stack"
                        onSubmit={(e) => {
                          e.preventDefault()
                          const formEl = e.currentTarget
                          const d = new FormData(formEl)
                          let id = '' // só existe depois de gravar; o Desfazer tira este link do Cofre
                          a.run(
                            async () => {
                              const body = { title: d.get('title'), url: d.get('url'), kind: d.get('kind') }
                              id = (await post<{ item: { id: string } }>(path + '/vault', body)).item.id
                            },
                            'Link salvo',
                            () => formEl.reset(),
                            () => remove('/vault/' + id),
                          )
                        }}
                      >
                        <Field label="Título do link">
                          {(ctrl) => <Input {...ctrl} required name="title" placeholder="Ex.: Guia de troféus" />}
                        </Field>
                        <div className="ft-pair">
                          <Field label="Endereço">
                            {(ctrl) => <Input {...ctrl} required name="url" type="url" pattern="https?://.+" placeholder="https://…" />}
                          </Field>
                          <Field label="Tipo">
                            {(ctrl) => (
                              <Select {...ctrl} name="kind">
                                {choices({ build: 'Build', guia: 'Guia', wiki: 'Wiki', video: 'Vídeo', mod: 'Mod', outro: 'Outro' })}
                              </Select>
                            )}
                          </Field>
                        </div>
                        <div className="ft-actions">
                          <Button type="submit" variant="primary" disabled={a.busy}>
                            Guardar link
                          </Button>
                        </div>
                      </form>
                    </div>
                  ),
                },
              ]}
            />
            {dialog === 'media' && <MediaEditor game={g} run={a.run} busy={a.busy} close={() => setDialog(null)} />}
            {dialog === 'match' && <MatchPicker game={g} run={a.run} busy={a.busy} close={() => setDialog(null)} />}
          </>
        )
      }}
    </Data>
  )
}
