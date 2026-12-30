// Biblioteca viva do padrão: tokens, componentes e estados. É a referência visual para toda tela nova.

import { useState, type ReactNode } from 'react'
import { confirm } from '../../../design/headless/confirm'
import { toast } from '../../../design/headless/toast'
import { useCollection } from '../../../design/headless/useCollection'
import {
  Avatar, Button, Chip, Collapse, CollectionFilters, collectionChips, countLabel, DataTable, DatePicker, EmptyState, ErrorState, Field, FilterBar, FilterSplit, HelpTerm, Icon, ICONS, Input, ListRow, LoadingState, Modal, MoneyInput, NumberInput, Page,
  ListPicker, PersonPicker, ProgressBar, ProgressRing, RateInput, SegmentedControl, SegmentedMenu, Select, SettingRow, Sheet, Slider, StatusChip, Stars, Swap, Tag, TagInput, TextReveal, TimePicker, Toggle, IconButton,
  useFilterPanel, type IconName, type PersonOption,
} from '../../../design'
import { TYPE_META, type Workout, workoutSchema } from '../demoData'

// Amostras de cor da vitrine: [nome mostrado, sufixo do token]; o token real é `--ds-<sufixo>` (definido em `tokens.json`).
const SWATCHES: [string, string][] = [
  ['Papel', 'paper'], ['Cartão', 'card'], ['Névoa', 'mist'], ['Linha', 'line'], ['Tinta', 'ink-1'], ['Acento', 'accent'], ['Acento suave', 'accent-tint'],
  ['Sucesso', 'success'], ['Alerta', 'warn'], ['Perigo', 'danger'], ['Info', 'info'], ['Estrela', 'star'],
]

// Pessoas de exemplo para demonstrar o `PersonPicker` (nomes parecidos de propósito, para mostrar a desambiguação).
const PEOPLE: PersonOption[] = [
  { id: '1', name: 'Ana Souza', hint: 'Amiga' }, { id: '2', name: 'Ana Beatriz Lima', hint: 'Trabalho' }, { id: '3', name: 'Carlos Mendes', hint: 'Família' }, { id: '4', name: 'Lia Cardoso' },
]

// Cartão com título que agrupa uma seção da vitrine.
function Block({ title, children }: { title: string; children: ReactNode }) {
  return <section className="ds-panel ds-card"><h3>{title}</h3>{children}</section>
}

// Os quatro estados que toda lista deve tratar: carregando, vazia, com erro e com dados.
type DemoState = 'load' | 'empty' | 'error' | 'data'

// O painel de filtros com as peças soltas, para tela que tem barra própria. A tela Treinos mostra o pronto (`CollectionLayout`).
const filterDemo = { ...workoutSchema, scope: 'design:filters' }
const NOUN: [string, string] = ['treino', 'treinos']
function FiltersDemo({ workouts }: { workouts: Workout[] }) {
  const c = useCollection(filterDemo, workouts)
  const panel = useFilterPanel(filterDemo.scope)
  const label = countLabel(c.result.count, c.result.total, NOUN)
  return (
    <>
      <p>Um só jeito de filtrar em todos os agentes. O botão Filtros abre a coluna à direita; em área estreita, uma folha. O que está ligado aparece na linha, com x para tirar.</p>
      <FilterBar panel={panel} chips={collectionChips(c)} count={label} onClear={c.clearAll} />
      <FilterSplit panel={panel} action={`Ver ${c.result.count} ${c.result.count === 1 ? NOUN[0] : NOUN[1]}`} filters={<CollectionFilters schema={filterDemo} c={c} items={workouts} />}>
        {c.result.count > 0
          ? <div className="ds-list">{c.result.items.slice(0, 5).map((w) => <ListRow key={w.id} title={w.title} meta={`${w.type} · ${w.place}`} icon={TYPE_META[w.type].icon} hue={TYPE_META[w.type].hue} rating={w.rating} onOpen={() => toast(`Exemplo: ${w.title}`)} />)}</div>
          : <EmptyState icon="filter" title="Os filtros esconderam tudo" hint="Tire um deles ou limpe para ver a lista de novo." action={<Button onClick={c.clearAll}>Limpar filtros</Button>} />}
      </FilterSplit>
    </>
  )
}

// Vitrine de componentes: cada seção mostra um componente real do Design System com estado local de demonstração (nada é salvo).
export function ComponentsView({ workouts, onNew }: { workouts: Workout[]; onNew: () => void }) {
  const [state, setState] = useState<DemoState>('data')
  const [rate, setRate] = useState(3.5)
  const [title, setTitle] = useState('')
  const [money, setMoney] = useState<number | null>(87.5)
  const [tags, setTags] = useState<string[]>(['peito'])
  const [date, setDate] = useState('2026-10-02')
  const [time, setTime] = useState('18:00')
  const [people, setPeople] = useState<PersonOption[]>([])
  const [listId, setListId] = useState<string | null>('inbox')
  const [toggle, setToggle] = useState(true)
  const [slide, setSlide] = useState(68)
  const [seg, setSeg] = useState<'week' | 'month' | 'year'>('week')
  const [modal, setModal] = useState(false)
  const [sheet, setSheet] = useState(false)
  const [pop, setPop] = useState(false)
  const [open, setOpen] = useState(false)
  const [count, setCount] = useState(12)
  const [reveal, setReveal] = useState(0)
  // Validação de exemplo do `Field`: só acusa erro depois que a pessoa começou a digitar (nada de erro em campo virgem).
  const bad = title.length > 0 && title.trim().length < 3

  // Corpo da demo de estados; no erro, "Tentar de novo" simula uma recarga de ~1 s.
  const stateBody = state === 'load' ? <LoadingState count={3} />
    : state === 'empty' ? <EmptyState icon="workout" title="Nenhum treino ainda" hint="Registre o primeiro pela captura rápida ou pelo botão abaixo." action={<Button variant="primary" icon="add" onClick={onNew}>Registrar treino</Button>} />
    : state === 'error' ? <ErrorState onRetry={() => { setState('load'); setTimeout(() => setState('data'), 900) }} />
    : <div className="ds-list">{workouts.filter((w) => w.status === 'done').slice(0, 3).map((w) => <ListRow key={w.id} title={w.title} meta={w.place} icon={TYPE_META[w.type].icon} hue={TYPE_META[w.type].hue} rating={w.rating} onOpen={() => toast(`Exemplo: ${w.title}`)} />)}</div>

  return (
    <Page>
      <Block title="Fundamentos: cores, raios, sombras, vidro">
        <div className="dp-sw">
          {SWATCHES.map(([n, v]) => <div key={v} className="dp-swc"><i style={{ background: `var(--ds-${v})` }} />{n}<code className="ds-mono" style={{ textTransform: 'none' }}>--ds-{v}</code></div>)}
        </div>
        <div className="dp-srow">
          {(['xs', 'sm', 'md', 'lg'] as const).map((r) => <div key={r} className="ds-card" style={{ width: 84, height: 54, display: 'grid', placeItems: 'center', borderRadius: `var(--ds-r-${r})` }}><span className="ds-mono">{r}</span></div>)}
          <div className="ds-glass" style={{ padding: '14px 18px', borderRadius: 'var(--ds-r-md)' }}><span className="ds-mono">vidro</span></div>
          <div className="ds-card" style={{ padding: '14px 18px', boxShadow: 'var(--ds-shadow-lg)' }}><span className="ds-mono">sombra lg</span></div>
        </div>
        <div>
          <span className="ds-mono">Hanken Grotesk 800 · títulos</span>
          <h2 style={{ fontFamily: 'var(--ds-font-display)', fontWeight: 800, fontSize: 28, letterSpacing: '-.025em' }}>Seu ano em treino</h2>
          <p>DM Sans no corpo do texto, com <span className="ds-mono">DM Mono</span> nos rótulos e metadados.</p>
        </div>
      </Block>

      <Block title="Botões">
        <div className="dp-row">
          <Button variant="primary">Registrar treino</Button><Button>Secundário</Button><Button variant="ghost">Discreto</Button><Button variant="danger">Excluir</Button>
          <Button disabled>Desabilitado</Button><Button size="sm">Pequeno</Button><IconButton primary icon="add" label="Adicionar" /><IconButton icon="more" label="Mais ações" />
        </div>
        <p className="ds-hint">Uma ação primária por contexto. Ação destrutiva nunca é primária.</p>
      </Block>

      <Block title="Chips, status e segmentos">
        <div className="dp-row">
          <Chip>Neutro</Chip><Chip on>Selecionado</Chip><StatusChip status="done" /><StatusChip status="planned" /><StatusChip status="paused" /><StatusChip status="dropped" /><Tag>#peito</Tag><Tag pr>PR</Tag>
        </div>
        <div className="dp-row">
          <SegmentedControl label="Período" value={seg} onChange={setSeg} options={[{ value: 'week', label: 'Semana' }, { value: 'month', label: 'Mês' }, { value: 'year', label: 'Ano' }]} />
          {/* Mesma escolha para a barra do topo: no celular vira um botão com menu, sem espremer o título. */}
          <SegmentedMenu label="Período no topo" value={seg} onChange={setSeg} options={[{ value: 'week', label: 'Semana' }, { value: 'month', label: 'Mês' }, { value: 'year', label: 'Ano' }]} />
          <Toggle label="Exemplo de interruptor" checked={toggle} onChange={setToggle} />
          <ProgressBar value={65} label="Meta" /><ProgressRing value={0.65} />
          <Avatar name="Hayate Yuki" /><Avatar name="Ana Souza" /><Avatar name="Lia Cardoso" />
        </div>
      </Block>

      <Block title="Barra deslizante (Slider)">
        <div className="dp-row" style={{ maxWidth: 340 }}>
          <Slider label="Largura do texto" value={slide} min={45} max={110} onChange={setSlide} format={(v) => `${v} letras por linha`} ends={['Mais margem', 'Mais largo']} magnetic />
        </div>
      </Block>

      <Block title="Avaliação: 0 a 5 estrelas, com meia estrela">
        <div className="dp-row"><span className="ds-lbl-f">Edite:</span><RateInput value={rate} onChange={setRate} /></div>
        <div className="dp-srow">
          {[0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5].map((v) => <div key={v} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}><Stars value={v} /><span className="ds-mono">{v.toFixed(1)}</span></div>)}
        </div>
        <p className="ds-hint">Clique na metade esquerda ou direita da estrela. Teclado: setas movem de 0,5 em 0,5, Home zera, End vai a 5, números de 1 a 5.</p>
      </Block>

      <Block title="Formulário">
        <div className="ds-cols2">
          <Field label="Título" error={bad ? 'Use pelo menos 3 letras.' : null} hint="Obrigatório. Mínimo de 3 letras.">{(a) => <Input {...a} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Ex.: Pernas pesadas" />}</Field>
          <Field label="Local">{(a) => <Select {...a}><option>Smart Fit Paulista</option><option>Em casa</option></Select>}</Field>
          <Field label="Valor">{(a) => <MoneyInput {...a} value={money} onChange={setMoney} />}</Field>
          <Field label="Repetições">{(a) => <NumberInput {...a} defaultValue={8} min={1} max={50} />}</Field>
          <Field label="Data (sem input nativo)">{(a) => <DatePicker {...a} value={date} onChange={setDate} />}</Field>
          <Field label="Hora (relógio 24 h)">{(a) => <TimePicker id={a.id} value={time} onChange={setTime} />}</Field>
          <Field label="Etiquetas">{(a) => <TagInput id={a.id} value={tags} onChange={setTags} />}</Field>
          <Field label="Lista (busca, grupos, ícone e cor)">
            {(a) => <ListPicker id={a.id} value={listId} onChange={setListId} options={[
              { id: 'inbox', label: 'Inbox' },
              { id: 'casa', label: 'Casa', group: 'Pessoal', glyph: 'C' },
              { id: 'reuniao', label: 'Reuniões', group: 'Trabalho', color: 'var(--ds-accent)' },
            ]} />}
          </Field>
          <Field label="Pessoas (smart-match da Komi)" hint="Digite “Ana”: 2 resultados, escolha uma. Digite “Zeca”: oferece cadastrar.">
            {(a) => (
              <PersonPicker id={a.id} value={people} onChange={setPeople} search={(q) => PEOPLE.filter((p) => p.name.toLowerCase().includes(q.toLowerCase()))} onCreate={(name) => ({ id: `n-${name}`, name })} />
            )}
          </Field>
        </div>
        <SettingRow title="Destacar recordes" help="Mostra o selo PR nos cartões."><Toggle label="Destacar recordes" checked={toggle} onChange={setToggle} /></SettingRow>
      </Block>

      <Block title="Palavra explicada (HelpTerm)">
        <p>A <HelpTerm title="Série" text="Um grupo de repetições feitas sem parar. Depois dela vem o descanso.">série</HelpTerm> de hoje tem 8 repetições.</p>
        <div className="dp-row"><HelpTerm icon title="Carga" text="O peso usado no exercício.">O que é carga?</HelpTerm></div>
        <p className="ds-hint">No máximo uma por bloco, onde a palavra aparece pela primeira vez. Uma ou duas frases.</p>
      </Block>

      <Block title="Feedback e camadas">
        <div className="dp-row">
          <Button onClick={() => toast('Alterações salvas', { tone: 'success' })}>Aviso de sucesso</Button>
          <Button onClick={() => toast('Treino excluído', { undo: () => toast('Treino restaurado') })}>Aviso com desfazer</Button>
          <Button onClick={() => toast('Não foi possível salvar. Verifique a conexão e tente de novo.', { tone: 'error' })}>Aviso de erro</Button>
          <Button onClick={() => setModal(true)}>Abrir modal</Button>
          <Button onClick={() => setSheet(true)}>Painel lateral</Button>
          <Button variant="danger" onClick={async () => { if (await confirm({ title: 'Excluir todos os treinos?', body: 'Esta ação não pode ser desfeita. O foco começa em Cancelar de propósito.', confirmLabel: 'Excluir tudo', danger: true })) toast('Exemplo: nada foi excluído') }}>Confirmação perigosa</Button>
          <Button className={pop ? 'ds-pop' : undefined} onClick={() => { setPop(false); requestAnimationFrame(() => setPop(true)) }}>Animação check-pop</Button>
        </div>
        <p className="ds-hint">Ctrl+Z desfaz a última ação do aviso. Ctrl+Enter salva um formulário aberto. Esc fecha.</p>
      </Block>

      <Block title="Movimento (v2)">
        <div className="dp-motion-row">
          <Button icon={open ? 'up' : 'down'} aria-expanded={open} aria-controls="dp-collapse" onClick={() => setOpen((o) => !o)}>{open ? 'Fechar detalhes' : 'Ver detalhes'}</Button>
          <Button onClick={() => setCount((n) => n + 1)}>Somar um treino</Button>
          <span className="ds-mono">Total: <Swap k={count}>{count}</Swap></span>
          <Button variant="ghost" icon="refresh" onClick={() => setReveal((n) => n + 1)}>Repetir o título</Button>
        </div>
        <Collapse open={open} id="dp-collapse">
          <p className="ds-hint">Collapse anima a altura (0fr → 1fr): abre em --ds-dur-fast e fecha em --ds-dur-quick. Fechado, fica fora do Tab.</p>
        </Collapse>
        <TextReveal key={reveal} as="h2" className="dp-lab-t" text="Seu ano em treino" />
        <SegmentedControl label="Período (indicador deslizante)" value={seg} onChange={setSeg} options={[{ value: 'week', label: 'Semana' }, { value: 'month', label: 'Mês' }, { value: 'year', label: 'Ano' }]} />
        <p className="ds-hint">Modal: abre em 250 ms, fecha em 150 ms. Painel lateral: 400/350 ms. Campo com erro treme uma vez. Tudo para com "Reduzir animações".</p>
      </Block>

      <Block title="Filtros ao lado da lista"><FiltersDemo workouts={workouts} /></Block>

      <Block title="Os 4 estados de toda tela">
        <SegmentedControl label="Estado da tela" value={state} onChange={setState} options={[{ value: 'load', label: 'Carregando' }, { value: 'empty', label: 'Vazio' }, { value: 'error', label: 'Erro' }, { value: 'data', label: 'Com dados' }]} />
        {stateBody}
      </Block>

      <Block title="Tabela que vira lista de cartões no celular">
        <DataTable
          caption="Últimos treinos"
          rows={workouts.filter((w) => w.status === 'done').slice(0, 4)}
          rowKey={(w) => w.id}
          columns={[
            { id: 't', header: 'Treino', render: (w) => <b>{w.title}</b> },
            { id: 'ty', header: 'Tipo', render: (w) => w.type },
            { id: 'p', header: 'Local', render: (w) => w.place },
            { id: 'r', header: 'Nota', render: (w) => <Stars value={w.rating} />, align: 'right' },
          ]}
        />
      </Block>

      <Block title={`Ícones: um vocabulário só (${Object.keys(ICONS).length})`}>
        <div className="dp-icons">
          {(Object.keys(ICONS) as IconName[]).map((n) => <div key={n} className="dp-ic"><Icon name={n} size="lg" /><span className="ds-mono" style={{ textTransform: 'none' }}>{n}</span></div>)}
        </div>
        <p className="ds-hint">Emoji só como conteúdo escolhido pelo usuário, nunca como ícone de interface.</p>
      </Block>

      {modal && (
        <Modal title="Exemplo de modal" onClose={() => setModal(false)} footer={<><Button onClick={() => setModal(false)}>Cancelar</Button><Button variant="primary" onClick={() => { setModal(false); toast('Salvo') }}>Salvar</Button></>}>
          <p>No celular, este modal vira um painel que sobe de baixo. Esc ou clicar fora fecha; com alterações pendentes, pede confirmação.</p>
        </Modal>
      )}
      {sheet && <Sheet title="Exemplo de painel" onClose={() => setSheet(false)}><p>Painel lateral de vidro. Usado pelos filtros e pelas preferências.</p></Sheet>}
    </Page>
  )
}
