// Widgets da tela inicial do Android: MOCKUPS para aprovar o visual antes de escrever Kotlin/Glance.
// Só usa src/design/ e dados fictícios (widgets/widgetData.ts). Segue o tema global (botão de tema do app); o acento
// é o da Kaguya, e cada widget de outro agente (Makima, Frieren, Nami…) usa o acento dele.
//
// Para o mockup não prometer o que o widget nativo não faz (Jetpack Glance / RemoteViews):
//  - fundo SÓLIDO (--ds-card): sem blur/vidro; sem animação; sem fontes do DS (fonte do sistema);
//  - raio ≈ 24 (o do Android 12+); tamanho real em dp (célula ≈ 80×96, menos 16 de margem);
//  - listas rolam só no corpo; áreas de toque grandes (a linha inteira, o dia de hoje do hábito);
//  - cor do hábito/fonte = só um matiz sobre o mesmo L/C do acento → no Android vira par de cores dia/noite.

import { useMemo, useState } from 'react'
import { Chip, Page, SectionHeader, SegmentedControl, SettingRow, Toggle } from '../../../design'
import { ChatWidget } from '../widgets/ChatWidget'
import { CinemaWidget } from '../widgets/CinemaWidget'
import { DiaryWidget, FocusWidget, PeopleWidget, PlanWidget, WatchWidget } from '../widgets/ExtraWidgets'
import { HabitGridWidget, HabitRingWidget, HabitWeekWidget } from '../widgets/HabitWidgets'
import { ReadingBook, ReadingList, ReadingRow, ReadingSmall, type Last } from '../widgets/ReadingWidgets'
import { PrincipalWidgets } from '../widgets/principais'
import { AgendaWidget, ListWidget, kindsAll, type AgendaCfg, type ListCfg } from '../widgets/TaskWidgets'
import { BOOKS, HABITS, KIND_LABEL, SOURCES, nowHM, type AgendaKind, type SourceGroup, type WidgetState } from '../widgets/widgetData'
import '../widgets/widgets.css'
import '../widgets/widgets-more.css'

// Papel de parede simulado atrás dos widgets (liso claro, colorido ou foto) — para ver o contraste nos três casos.
type Wall = 'soft' | 'color' | 'photo'
// Tipos de widget configuráveis na tela de configuração.
type Kind = 'list' | 'agenda' | 'habit'
// Formato do widget de hábito: anel de progresso ou semana em bolinhas.
type HabitShape = 'ring' | 'week'

// O modo discreto é de cada widget (no Android, fica na configuração dele). Aqui agrupamos por tipo para a galeria.
const DISCREET_GROUPS = [
  { id: 'tasks', label: 'Tarefas' },
  { id: 'agenda', label: 'Agenda' },
  { id: 'habits', label: 'Hábitos' },
  { id: 'chat', label: 'Makima' },
  { id: 'reading', label: 'Leitura' },
  { id: 'extras', label: 'Sugestões' },
] as const
type DiscreetId = (typeof DISCREET_GROUPS)[number]['id']

// Ordem dos grupos de fontes no seletor (visões prontas, listas, filtros salvos e tags).
const GROUPS: SourceGroup[] = ['Visões', 'Listas', 'Filtros salvos', 'Tags']
// Liga/desliga um item num conjunto sem alterar o original (o React precisa de um conjunto novo para re-renderizar).
const flip = <T,>(set: ReadonlySet<T>, id: T) => { const n = new Set(set); if (n.has(id)) n.delete(id); else n.add(id); return n }

// Ideias de widgets futuros, só listadas na galeria; ainda não existem.
const IDEAS = [
  'Viagem (Yato): contagem para a próxima viagem e prontidão do dossiê.',
  'Metas (Kaguya): anel de progresso de uma meta, com o próximo marco.',
  'Experimentos (Kaguya): check-in rápido do experimento de hoje.',
  'Avisos: não lidos da Central de Avisos, com toque para abrir.',
  'Lucy: e-mails importantes do digest da manhã.',
]

// Galeria de mockups dos widgets do Android, com controles de fundo/estado e a tela de configuração.
export function WidgetsView() {
  const [wall, setWall] = useState<Wall>('photo')
  const [state, setState] = useState<WidgetState>('normal')
  const [discreetSet, setDiscreetSet] = useState<ReadonlySet<DiscreetId>>(() => new Set())
  const allDiscreet = discreetSet.size === DISCREET_GROUPS.length
  const [done, setDone] = useState<ReadonlySet<string>>(() => new Set(['t7']))
  const [checked, setChecked] = useState<ReadonlySet<string>>(() => new Set())
  const [pos, setPos] = useState<Record<string, number>>(() => Object.fromEntries(BOOKS.map((b) => [b.id, b.pos])))
  const [last, setLast] = useState<Last | null>(null)
  // Hora fixa durante a visita, para os widgets não "andarem" a cada re-render.
  const time = useMemo(() => nowHM(), [])

  const step = (id: string, delta: number) => {
    const b = BOOKS.find((x) => x.id === id)
    if (!b) return
    const next = Math.min(b.total, pos[id] + delta)
    setPos((p) => ({ ...p, [id]: next }))
    setLast({ id, delta: next - pos[id] })
  }
  const undo = () => {
    if (!last) return
    setPos((p) => ({ ...p, [last.id]: p[last.id] - last.delta }))
    setLast(null)
  }

  const withD = (id: DiscreetId) => ({ state, discreet: discreetSet.has(id), time })
  const tasks = { ...withD('tasks'), done, toggle: (id: string) => setDone((s) => flip(s, id)) }
  const habits = { ...withD('habits'), checked, toggle: (id: string) => setChecked((s) => flip(s, id)) }
  const reading = { ...withD('reading'), pos, last, step, undo }
  const lc = (sourceId: string, groupByDay = false): ListCfg => ({ sourceId, groupByDay, showDone: true })
  const ac = (days: number, kinds: ReadonlySet<AgendaKind> = kindsAll): AgendaCfg => ({ days, kinds })

  return (
    <Page wide>
      <section className="wg-intro" aria-label="Sobre os widgets">
        <h3>Widgets do Android</h3>
        <p>Os quatro principais da spec 098, no tamanho real. Toque nas caixinhas e nos botões para ver o comportamento: nada é gravado. O tema segue o botão de tema do app.</p>
      </section>

      <PrincipalWidgets />

      <section className="wg-intro wg-older" aria-label="Desenhos anteriores">
        <h3>Desenhos anteriores</h3>
        <p>Estudos antigos. Tarefas, Agenda e hábitos daqui foram substituídos pelos de cima. Os demais ficam como referência.</p>
      </section>

      <div className="wg-controls">
        <SegmentedControl<Wall> label="Papel de parede" value={wall} onChange={setWall} options={[{ value: 'soft', label: 'Suave' }, { value: 'color', label: 'Cor' }, { value: 'photo', label: 'Foto' }]} />
        <SegmentedControl<WidgetState> label="Estado dos widgets" value={state} onChange={setState} options={[{ value: 'normal', label: 'Normal' }, { value: 'empty', label: 'Vazio' }, { value: 'loading', label: 'Carregando' }, { value: 'login', label: 'Sem login' }, { value: 'stale', label: 'Desatualizado' }]} />
        <SettingRow title="Modo discreto" help="Esconde títulos e nomes; mostra só contagens. Cada widget tem o seu, então a Nami pode esconder mais que os livros.">
          <Toggle label="Modo discreto em todos" checked={allDiscreet} onChange={(on) => setDiscreetSet(on ? new Set(DISCREET_GROUPS.map((g) => g.id)) : new Set())} />
        </SettingRow>
        <div className="wg-dchips" role="group" aria-label="Modo discreto por widget">
          {DISCREET_GROUPS.map((g) => <Chip key={g.id} on={discreetSet.has(g.id)} onClick={() => setDiscreetSet((s) => flip(s, g.id))}>{g.label}</Chip>)}
        </div>
      </div>

      <ConfigPanel wall={wall} state={state} time={time} done={done} toggle={tasks.toggle} checked={checked} toggleHabit={habits.toggle} />

      <div className="wg-wall" data-wall={wall} data-agent="kaguya">
        <SectionHeader title="Lista de tarefas" mono="qualquer visão, lista, filtro ou tag" />
        <div className="wg-set">
          <ListWidget cols={2} rows={2} cfg={lc('myday')} {...tasks} />
          <ListWidget cols={4} rows={2} cfg={lc('today')} {...tasks} />
          <ListWidget cols={2} rows={4} cfg={lc('inbox')} {...tasks} />
          <ListWidget cols={4} rows={4} cfg={lc('f-alta', true)} {...tasks} />
        </div>

        <SectionHeader title="Agenda" mono="período e tipos de item à escolha" />
        <div className="wg-set">
          <AgendaWidget cols={2} rows={2} cfg={ac(7)} {...withD('agenda')} />
          <AgendaWidget cols={4} rows={2} cfg={ac(1, new Set<AgendaKind>(['task', 'event']))} {...withD('agenda')} />
          <AgendaWidget cols={4} rows={3} cfg={ac(7)} {...withD('agenda')} />
          <AgendaWidget cols={4} rows={4} cfg={ac(7)} {...withD('agenda')} />
        </div>

        <SectionHeader title="Hábitos" mono="um toque marca hoje" />
        <div className="wg-set">
          <HabitGridWidget rows={2} {...habits} />
          <HabitGridWidget rows={3} {...habits} />
          <HabitRingWidget {...habits} />
          <HabitWeekWidget {...habits} />
        </div>

        <SectionHeader title="Makima · chat" mono="chat geral e captura rápida → makima://makima/conversar" />
        <div className="wg-set">
          <ChatWidget cols={4} rows={1} {...withD('chat')} />
          <ChatWidget cols={2} rows={2} {...withD('chat')} />
          <ChatWidget cols={4} rows={3} {...withD('chat')} />
        </div>

        <SectionHeader title="Frieren · leitura" mono="marcar o progresso sem abrir o app" />
        <div className="wg-set">
          <ReadingSmall {...reading} />
          <ReadingRow {...reading} />
          <ReadingBook {...reading} />
          <ReadingList {...reading} />
        </div>

        <SectionHeader title="Sugestões" mono="com dados que já existem nos agentes" />
        <div className="wg-set">
          <FocusWidget cols={2} {...withD('extras')} />
          <FocusWidget cols={4} {...withD('extras')} />
          <PlanWidget cols={2} {...withD('extras')} />
          <PlanWidget cols={4} {...withD('extras')} />
          <CinemaWidget cols={2} {...withD('extras')} />
          <CinemaWidget cols={4} {...withD('extras')} />
          <WatchWidget {...withD('extras')} />
          <DiaryWidget {...withD('extras')} />
          <PeopleWidget {...withD('extras')} />
        </div>
      </div>

      <section className="wg-ideas" aria-label="Outras ideias">
        <h4>Ainda sem desenho</h4>
        <ul>{IDEAS.map((i) => <li key={i}>{i}</li>)}</ul>
      </section>
    </Page>
  )
}

// ── Tela de configuração (a que o Android abre ao soltar o widget na tela inicial) ──────────────────

// O que a tela de configuração recebe da galeria: fundo, estado simulado e os conjuntos de tarefas/hábitos marcados.
interface ConfigProps { wall: Wall; state: WidgetState; time: string; done: ReadonlySet<string>; toggle: (id: string) => void; checked: ReadonlySet<string>; toggleHabit: (id: string) => void }

// Réplica da tela que o Android abre ao soltar o widget: escolher tipo, fonte, opções e ver a prévia ao vivo.
function ConfigPanel({ wall, state, time, done, toggle, checked, toggleHabit }: ConfigProps) {
  const [kind, setKind] = useState<Kind>('list')
  const [sourceId, setSourceId] = useState('f-alta')
  const [groupByDay, setGroupByDay] = useState(true)
  const [showDone, setShowDone] = useState(true)
  const [days, setDays] = useState(7)
  const [kinds, setKinds] = useState<ReadonlySet<AgendaKind>>(kindsAll)
  const [habitId, setHabitId] = useState('h5')
  const [shape, setShape] = useState<HabitShape>('ring')
  const [discreet, setDiscreet] = useState(false)
  const source = SOURCES.find((s) => s.id === sourceId)
  const common = { state, discreet, time }

  return (
    <section className="wg-cfg" aria-label="Configurar um widget">
      <div className="wg-cfg-form">
        <h4>Configurar widget</h4>
        <p>O Android abre esta tela ao soltar o widget na tela inicial (e ao tocar na engrenagem). Cada widget guarda a própria configuração.</p>
        <SegmentedControl<Kind> label="Tipo de widget" value={kind} onChange={setKind} options={[{ value: 'list', label: 'Lista de tarefas', icon: 'task' }, { value: 'agenda', label: 'Agenda', icon: 'calendar' }, { value: 'habit', label: 'Hábito', icon: 'habit' }]} />
        {kind === 'list' ? (
          <>
            {GROUPS.map((g) => (
              <fieldset key={g} className="wg-cfg-g">
                <legend>{g}</legend>
                <div>{SOURCES.filter((s) => s.group === g).map((s) => <Chip key={s.id} icon={s.icon} on={s.id === sourceId} onClick={() => setSourceId(s.id)}>{s.label}</Chip>)}</div>
              </fieldset>
            ))}
            <SettingRow title="Agrupar por dia"><Toggle label="Agrupar por dia" checked={groupByDay} onChange={setGroupByDay} /></SettingRow>
            <SettingRow title="Mostrar concluídas"><Toggle label="Mostrar concluídas" checked={showDone} onChange={setShowDone} /></SettingRow>
            {source && <p className="wg-cfg-r">Fonte: <code>{source.route}</code></p>}
          </>
        ) : kind === 'habit' ? (
          <>
            <fieldset className="wg-cfg-g">
              <legend>Formato</legend>
              <SegmentedControl<HabitShape> label="Formato do hábito" value={shape} onChange={setShape} options={[{ value: 'ring', label: 'Anel 2×2' }, { value: 'week', label: 'Semana 4×1' }]} />
            </fieldset>
            <fieldset className="wg-cfg-g">
              <legend>Qual hábito</legend>
              <div>{HABITS.map((h) => <Chip key={h.id} icon={h.icon} on={h.id === habitId} onClick={() => setHabitId(h.id)}>{h.name}</Chip>)}</div>
            </fieldset>
            <p className="wg-cfg-r">Fonte: <code>GET /api/widgets/habits</code> (a criar)</p>
          </>
        ) : (
          <>
            <fieldset className="wg-cfg-g">
              <legend>Período</legend>
              <SegmentedControl<string> label="Período" value={String(days)} onChange={(v) => setDays(Number(v))} options={[{ value: '1', label: 'Hoje' }, { value: '3', label: '3 dias' }, { value: '7', label: '7 dias' }]} />
            </fieldset>
            <fieldset className="wg-cfg-g">
              <legend>Mostrar</legend>
              <div>{(Object.keys(KIND_LABEL) as AgendaKind[]).map((k) => <Chip key={k} on={kinds.has(k)} onClick={() => setKinds((s) => flip(s, k))}>{KIND_LABEL[k]}</Chip>)}</div>
            </fieldset>
            <p className="wg-cfg-r">Fontes: <code>GET /api/tasks/calendar</code> + <code>/calendar/aggregate</code></p>
          </>
        )}
        <SettingRow title="Modo discreto neste widget" help="Só este widget esconde títulos e nomes."><Toggle label="Modo discreto neste widget" checked={discreet} onChange={setDiscreet} /></SettingRow>
      </div>
      <div className="wg-wall wg-cfg-pv" data-wall={wall} data-agent="kaguya">
        <span className="wg-cfg-l">Prévia ao vivo</span>
        {kind === 'list' && <ListWidget cols={4} rows={3} cfg={{ sourceId, groupByDay, showDone }} {...common} done={done} toggle={toggle} />}
        {kind === 'agenda' && <AgendaWidget cols={4} rows={3} cfg={{ days, kinds }} {...common} />}
        {kind === 'habit' && (shape === 'ring'
          ? <HabitRingWidget habitId={habitId} {...common} checked={checked} toggle={toggleHabit} />
          : <HabitWeekWidget habitId={habitId} {...common} checked={checked} toggle={toggleHabit} />)}
      </div>
    </section>
  )
}
