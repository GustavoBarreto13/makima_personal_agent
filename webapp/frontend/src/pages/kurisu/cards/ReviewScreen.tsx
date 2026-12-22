import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Button, EmptyState, ErrorState, Icon, LoadingState, Page, SegmentedControl, Select, SettingRow, Sheet, TextReveal, Toggle } from '../../../design'
import type { Item, Mode } from './api/cardsApi'
import { AudioBar } from './AudioBar'
import { CardInfoDrawer } from './CardInfoDrawer'
import { CardStage, type MouseStep } from './CardStage'
import { Hinted } from './Hinted'
import { template, useMedia } from './media'
import NoteEditorScreen from './NoteEditorScreen'
import { undo, useUndo } from './undo'
import { UndoButton } from './UndoButton'
import { resetCard, resetTilt, reward, startTilt, tilt } from './overdrive'
import { cardHaptic } from '../../../native/haptics'
import { useAudioQueue } from './useAudioQueue'
import { actions, useCardHotkeys } from './useCardHotkeys'
import { useReviewSession } from './useReviewSession'
import { swipeDistance, useSwipe, useSwipeSetting, useZoomed, type SwipeSetting } from './useSwipe'
import { WhiteboardOverlay } from './whiteboard'
import { useConnection } from './offline/useConnection'
import './cards.css'

const grades = ['Errei', 'Difícil', 'Bom', 'Fácil']
const silent: string[] = []
const SAVING_NOTICE_MS = 400 // abaixo disso o aviso só piscaria na tela

export default function ReviewScreen({ mode, deckId }: { mode: Mode; deckId?: number }) {
  const navigate = useNavigate()
  const session = useReviewSession(mode, deckId)
  const { status, item, busy, prefs, delta } = session
  const online = useConnection()
  const offline = session.local || !online
  const media = useMedia(session.items)
  const canvas = useRef<HTMLCanvasElement>(null)
  const [auto, setAuto] = useState<boolean>()
  const swipe = useSwipeSetting()
  const close = () => navigate('/kurisu/cards')
  // O editor abre por cima (?editar=<nota>), sem desmontar a revisão: o bloco e o Desfazer continuam de onde estavam.
  const [params, setParams] = useSearchParams()
  const editing = Number(params.get('editar')) || undefined
  const edit = (id: number) => setParams({ editar: String(id) })
  // Ao fechar o editor ou desfazer uma edição, a fila recarrega com o texto atual dos cards.
  const { edits } = useUndo()
  const seen = useRef({ editing, edits })
  useEffect(() => {
    const before = seen.current
    if (editing || busy || session.pending || (before.editing === editing && before.edits === edits)) {
      if (editing) seen.current = { editing, edits: before.edits }
      return
    }
    seen.current = { editing, edits }
    session.retry()
  }, [editing, edits, busy, session])
  if (editing && !offline) return <NoteEditorScreen key={editing} noteId={editing} onOpenNote={edit} />
  return <Page className="kc-review">
    <canvas ref={canvas} className="kc-particles" aria-hidden="true" />
    <div className="kc-row">
      <Button icon="left" variant="ghost" onClick={close}>Baralhos</Button>
      {/* Com um card na tela, o Ctrl+Z é dos atalhos da revisão. */}
      <UndoButton hotkey={status !== 'ready'} />
    </div>
    {offline && <p className="kc-offline-hint" role="status">{online
      ? 'Fila do aparelho. As respostas são sincronizadas quando a conexão está disponível.'
      : 'Estudo offline. As respostas guardadas aqui serão enviadas quando a conexão voltar.'}
      {(session.skippedOcclusion > 0 || item?.notetype.kind === 'image_occlusion') && <> Os cards com partes da imagem escondidas ficam para quando você tiver internet.</>}
    </p>}
    {status === 'loading' && <LoadingState variant="stat" count={2} />}
    {status === 'error' && <ErrorState onRetry={session.retry} />}
    {status === 'empty' && <EmptyState icon="cards" title={offline ? 'Nenhum card disponível offline agora' : 'Tudo em dia por aqui'}
      hint={offline ? 'Quando tiver internet, você pode baixar mídia e atualizar a fila em Baralhos.' : 'Não há cards disponíveis agora.'} action={<Button onClick={close}>Ver baralhos</Button>} />}
    {status === 'complete' && <section className="kc-glass kc-finish">
      <Icon name="check" size={44} /><TextReveal as="h2" text="Bloco concluído" />
      {delta > 0 && <p>Estabilidade do último card +{delta} d</p>}
      <Button icon="check" variant="primary" onClick={close}>Encerrar</Button>
      <Button onClick={session.again}>Outro bloco</Button>
    </section>}
    {status === 'ready' && offline && item?.notetype.kind === 'image_occlusion' &&
      <Button onClick={session.retry}>Ver fila offline</Button>}
    {status === 'ready' && item && (!offline || item.notetype.kind !== 'image_occlusion') && <Active offline={offline} key={item.card_id + ':' + item.card.reps} item={item} session={session} media={media} edit={() => edit(item.note_id)}
      auto={auto ?? item.autoplay_audio} setAuto={setAuto} swipe={swipe}
      celebrate={(el, rating, playing) => reward(el, canvas.current, rating, session.done + 1 >= session.goal || session.items.length === 1,
        prefs.sound_fx_enabled && !playing, playing)} />}
  </Page>
}

function Active({ session: s, item, media, edit, auto, setAuto, celebrate, offline, swipe: [reach, setReach] }: {
  offline: boolean; swipe: ReturnType<typeof useSwipeSetting>
  session: ReturnType<typeof useReviewSession>; item: Item; media: ReturnType<typeof useMedia>
  auto: boolean; setAuto: (on: boolean) => void; edit: () => void
  celebrate: (el: HTMLElement | null, rating: number, playing: boolean) => Promise<void>
}) {
  const [panel, setPanel] = useState<'info' | 'tools'>()
  const [practicing, setPracticing] = useState(false) // quadro para treinar o traço por cima do card
  const [answer, setAnswer] = useState<string>()
  const typed = useRef('')
  const sheet = useRef<HTMLElement>(null)
  const back = answer !== undefined
  const card = useMemo(() => {
    try { return template(item, answer) } catch { return null }
  }, [item, answer])
  const sounds = card ? (back ? card.soundsBack : card.soundsFront) : silent
  const audio = useAudioQueue(sounds, media.assets, auto)
  const { prefs, busy, pending, saving } = s
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    if (!busy) return
    const timer = setTimeout(() => setSlow(true), SAVING_NOTICE_MS)
    return () => { clearTimeout(timer); setSlow(false) }
  }, [busy])
  const binary = prefs.two_button_mode
  const labels = (binary ? item.buttons_2 : item.buttons_4) ?? item.buttons
  function reveal() {
    if (back || busy || !media.ready || !card) return
    const el = sheet.current
    if (el?.contains(document.activeElement)) el.focus({ preventScroll: true })
    if (!audio.isPlaying()) void cardHaptic('flip')
    setAnswer(typed.current)
  }
  function rate(rating: number) {
    if (!back || busy || saving) return
    s.rate(rating, () => celebrate(sheet.current, rating, audio.playing || audio.isPlaying()),
      () => resetCard(sheet.current))
  }
  // Uma resposta que não foi salva é repetida igual pelo botão; por isso o gesto espera.
  const zoomed = useZoomed()
  const swipe = useSwipe(sheet, back && !zoomed && !busy && !saving && !pending && !practicing ? swipeDistance[reach] : 0, right => rate(right ? 3 : 1))
  const gradeName = (rating: number) => binary && rating === 3 ? 'Lembrei' : grades[rating - 1]
  // O mouse está sobre a moldura? Os avisos do iframe chegam com um pequeno atraso: um movimento antigo pode vir depois
  // de o mouse sair do card. Quando o iframe avisa a saída e a moldura também já saiu, o card volta a ficar reto.
  const over = useRef(false)
  const mouse: MouseStep = at => {
    const el = sheet.current
    if (!el || busy) return
    if (at) tilt(el, at.x, at.y, at.frame)
    else if (!over.current) resetTilt(el)
  }
  function action(key: string) {
    if (offline && !['r', 'ctrl+z', ' ', 'enter', '1', '2', '3', '4'].includes(key)) return
    if (busy || (pending && key !== 'ctrl+z')) return
    setPanel(undefined)
    if (key === 'i') setPanel('info')
    else if (key === 'e') edit()
    else if (key === 'r') audio.play()
    else if (key === 'ctrl+z') void undo()
    else if (key === ' ' || key === 'enter') back ? rate(3) : reveal()
    else if (/^[1-4]$/.test(key)) {
      if (!binary || key === '1' || key === '3') rate(+key)
      else if (key === '2') rate(3)
    } else s.manage(key)
  }
  useCardHotkeys((offline ? panel !== 'tools' : !panel) && !busy, action)
  const modeControl = <SegmentedControl label="Modo de avaliação" value={binary ? '2' : '4'}
    options={[{ value: '2', label: '2 botões' }, { value: '4', label: '4 botões' }]}
    onChange={v => { if (!saving && !pending && !busy) void s.configure({ two_button_mode: v === '2' }) }} />
  return <>
    <div className="kc-head">
      <div className="kc-row"><strong>{item.deck_name.split('::').join(' / ')}</strong>
        <span className="kc-counter">{s.done + 1} / {s.goal}</span></div>
      <div className="kc-meter" aria-label="Progresso do bloco">{Array.from({ length: s.goal }, (_, i) =>
        <i key={i} data-lit={i <= s.done} />)}</div>
      {item.reschedule === false && <small className="kc-gain">Só treino: as datas de revisão não mudam.</small>}
      {s.delta > 0 && <small className="kc-gain">Estabilidade anterior +{s.delta} d</small>}
    </div>
    {/* Praticar só desenha na tela, então funciona sem internet; modo e a maioria das ações precisam do servidor. */}
    <div className="kc-controls">{!offline && modeControl}
      <div className="kc-extras">
        <Button icon="edit" variant={practicing ? 'default' : 'ghost'} aria-pressed={practicing} disabled={!card || !media.ready} onClick={() => setPracticing(on => !on)}>Praticar</Button>
        <Button icon="sliders" variant="ghost" onClick={() => setPanel('tools')}>Ações</Button>
      </div>
    </div>
    <div className="kc-stage kc-board-host">
      {!card ? <ErrorState title="Não foi possível abrir o modelo" hint="Confira os campos e as seções do modelo no Anki." /> :
        !media.ready ? <LoadingState variant="stat" count={2} /> :
        <article className="kc-sheet" ref={sheet} tabIndex={-1} data-zoomed={zoomed || undefined}
          onPointerEnter={e => { over.current = true; if (!busy && e.pointerType === 'mouse') startTilt(e.currentTarget) }}
          {...swipe.handlers}
          onPointerMove={e => { swipe.move(e); if (!busy && e.pointerType === 'mouse') tilt(e.currentTarget, e.clientX, e.clientY) }}
          onPointerLeave={e => { over.current = false; if (!busy) resetTilt(e.currentTarget) }}>
          <div className="kc-side" data-aim={swipe.aim}><Icon name="cards" size={16} /> {swipe.aim ? 'Solte: ' + gradeName(swipe.aim === 'right' ? 3 : 1) : back ? 'Resposta' : 'Pergunta'} {item.card.flag > 0 && ' · Bandeira ' + item.card.flag}</div>
          <CardStage item={item} html={back ? card.htmlBack : card.htmlFront} lang={card.lang} assets={media.assets}
            back={back} onAnswer={v => { typed.current = v }} onReveal={reveal} onDrag={swipe.drag} onMouse={mouse} zoomed={zoomed} onReplay={() => audio.play()} />
          <AudioBar queue={audio} />
          {media.missing && <Button icon="refresh" variant="ghost" onClick={media.retry}>Recarregar mídias ausentes</Button>}
        </article>}
      {practicing && <WhiteboardOverlay cardKey={item.card_id} onClose={() => setPracticing(false)} />}
    </div>
    <div className="kc-actions">
      {/* O aviso entra no lugar dos botões travados: nunca cobre o card, mesmo quando ele fica parado na tela.
          A região fica sempre montada: leitores de tela só anunciam texto que entra em uma região já existente. */}
      <div className="kc-saving" role="status">{slow && <><Icon name="refresh" size={16} /> Salvando…</>}</div>
      {slow ? null : pending ? <Button block icon="refresh" onClick={() => rate('rating' in pending ? pending.rating : pending.answer === 'errei' ? 1 : 3)}
        disabled={busy}>Tentar registrar de novo</Button> :
        !back ? <Button block icon="eye" variant="primary" onClick={reveal} disabled={!media.ready || !card || busy}>Mostrar resposta</Button> :
        (binary ? [1, 3] : [1, 2, 3, 4]).map(rating =>
          <Button key={rating} variant={rating === 3 ? 'primary' : 'default'} disabled={busy || saving} onClick={() => rate(rating)}>
            <span>{gradeName(rating)}
              {prefs.show_intervals_on_buttons && item.reschedule !== false && <small>{labels?.[rating]?.label}</small>}
            </span>
          </Button>)}
    </div>
    {!offline && panel === 'info' && <CardInfoDrawer item={item} onClose={() => setPanel(undefined)} />}
    {panel === 'tools' && <Sheet title="Ações da revisão" onClose={() => setPanel(undefined)}>
      <SettingRow title="Arrastar para responder" help={`Direita: ${gradeName(3)}. Esquerda: ${gradeName(1)}.`}>
        <SegmentedControl label="Arrastar para responder" value={reach} onChange={v => setReach(v as SwipeSetting)}
          options={[{ value: 'off', label: 'Desligado' }, { value: 'short', label: 'Curto' }, { value: 'long', label: 'Longo' }]} />
      </SettingRow>
      {!offline && <>
      <SettingRow title="Intervalos nos botões"><Toggle label="Mostrar intervalos" checked={prefs.show_intervals_on_buttons} onChange={v => s.configure({ show_intervals_on_buttons: v })} /></SettingRow>
      <SettingRow title="Reproduzir automaticamente"><Toggle label="Áudio automático" checked={auto} onChange={setAuto} /></SettingRow>
      <SettingRow title="Sons de avaliação"><Toggle label="Sons de avaliação" checked={prefs.sound_fx_enabled} onChange={v => s.configure({ sound_fx_enabled: v })} /></SettingRow>
      <div className="kc-tools">
        {actions.map(([key, label, hint]) => <Hinted key={key} hint={hint} kbd={key.toUpperCase()} disabled={busy || !!pending || (key === 'r' && !sounds.length)} onClick={() => action(key)}>{label}</Hinted>)}
        <label>Bandeira · Ctrl + 1 a 7<Select value={item.card.flag} onChange={e => action('ctrl+' + e.target.value)}>
          {Array.from({ length: 8 }, (_, n) => <option key={n} value={n}>{n ? 'Bandeira ' + n : 'Sem bandeira'}</option>)}
        </Select></label>
      </div>
      </>}
    </Sheet>}
  </>
}
