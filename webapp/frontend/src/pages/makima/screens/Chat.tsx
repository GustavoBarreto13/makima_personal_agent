// Aba "Conversar": chat com a Makima (Hermes). Conversa própria do app, resposta em tempo real, texto formatado,
// cartões em português do que os agentes fizeram, Parar, tentar de novo e rolagem que não puxa quem subiu para ler.
// Fotos (spec 099): até 10 por mensagem, já sem o local da câmera, com um aviso na primeira vez.
// A memória de longo prazo do Hermes é a mesma do WhatsApp; só o histórico mostrado aqui é do app.

import { ResumeOffer } from '../../../handoff/ResumeOffer'
import type { Position } from '../../../handoff/resume'
import { Fragment, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Button, EmptyState, ErrorState, Icon, LoadingState, Page, RichText, confirm, toast } from '../../../design'
import { haptic } from '../../../native/haptics'
import { AgentPortrait } from '../../../design/ui/AgentPortrait'
import { AGENTS } from '../../../design/core/agents'
import { useKeyboardInset } from '../../../design/headless/useKeyboardInset'
import { canSpeak, speak as speakAloud, spoken, stopSpeaking } from '../../../native/speaker'
import { useVoiceProvider } from '../../../design/headless/voice'
import { onQuestion, takeQuestion } from '../../../quick/actions'
import { HoldToTalk } from '../../../native/HoldToTalk'
import { carried, dropCarried } from '../../../incoming/carry'
import { askOnce } from '../../../media/consent'
import { MAX_PHOTOS, PhotoPicker, PhotoStrip } from '../../../media/PhotoPicker'
import { cleanImage } from '../../../media/prepareImage'
import { StoredImage } from '../../../media/StoredImage'
import { kurisuApi } from '../../kurisu/kurisuApi'
import { makimaApi } from '../makimaApi'
import { actionText, formatClock, prefersTouchKeyboard, useLoad } from '../lib'
import type { ChatAction, ChatMessage, ChatSession } from '../types'

// Sugestões mostradas no chat do dia vazio: um toque e a pergunta já é enviada.
const SUGGESTIONS = ['O que eu tenho hoje?', 'Quanto posso gastar este mês?', 'Resumo da minha semana']
// Conversa dedicada a um aviso (spec 082): perguntas que fazem sentido sobre o que a Makima acabou de escrever.
const THREAD_SUGGESTIONS = ['Por que você sugeriu isso?', 'Resume em duas linhas', 'Cria uma tarefa com isso']
/** Distância do fim (px) até onde ainda consideramos que o usuário está "acompanhando" a conversa. */
const NEAR_BOTTOM = 96

// Última conversa vista: reabrir a aba mostra isso na hora e atualiza em silêncio (sem piscar esqueleto).
let cache: { enabled: boolean; messages: ChatMessage[] } | null = null
/** Só para testes: limpa o cache entre casos. */
export const __resetChatCache = () => { cache = null }

/** `threadId` (ex.: `aviso-41`) abre a conversa dedicada a um aviso; sem ele, é o chat do dia. */
// (abaixo: carrega status do chat, histórico e, se for conversa de aviso, abre a sessão dedicada)
export function Chat({ go, threadId, active, session, context, clearContext, onMenu, branch }: {
  go: (href: string) => void; threadId?: string; active: boolean; session?: ChatSession
  context: string; clearContext: () => void; onMenu: () => void; branch: (id: number) => void
}) {
  const aviso = threadId?.startsWith('aviso-')
  const [older, setOlder] = useState(false)
  const [quote, setQuote] = useState('')
  useEffect(() => {
    if (context && active) { setQuote(context); setFailed(null); clearContext() }
  }, [context, active, clearContext])
  const { state, retry } = useLoad(async () => {
    // Na conversa de um aviso, abrir a sessão (fork do cron) é parte do carregamento; é idempotente.
    const avisoId = aviso && threadId ? Number(threadId.replace('aviso-', '')) : null
    const [status, hist, thread] = await Promise.all([
      makimaApi.chatStatus(),
      makimaApi.chatHistory(threadId),
      avisoId ? makimaApi.chatThreadOpen(avisoId).catch(() => null) : Promise.resolve(null),
    ])
    return { enabled: status.enabled, messages: hist.messages, title: thread?.title, session: hist.session }
  })
  // messages: o que aparece na tela (histórico + o que está sendo escrito agora); começa pelo cache para reabrir sem piscar.
  const [messages, setMessages] = useState<ChatMessage[]>(() => (threadId ? [] : cache?.messages ?? []))
  const [text, setText] = useState('')  // conteúdo da caixa de mensagem
  const [photos, setPhotos] = useState<File[]>([])  // fotos que vão com a próxima mensagem
  const [picking, setPicking] = useState(false)
  // Fotos que vieram do Registrar ou do "Compartilhar": entram na caixa, sem enviar.
  useEffect(() => {
    const files = active ? carried('chat')?.files : undefined
    if (files) { setPhotos((old) => [...old, ...files].slice(0, MAX_PHOTOS)); dropCarried('chat') }
  }, [active])
  // Pergunta escrita no painel Registrar: entra na caixa do chat do dia, sem enviar.
  useEffect(() => {
    if (!active || threadId) return
    const take = () => { const q = takeQuestion(); if (q) setText((t) => (t ? `${t}\n${q}` : q)) }
    take()
    return onQuestion(take)
  }, [active, threadId])
  const [sending, setSending] = useState(false)  // true enquanto a resposta está chegando (troca Enviar por Parar)
  // Última mensagem que falhou (guardamos o texto para o botão "Tentar de novo").
  const [failed, setFailed] = useState<{ text: string; message: string } | null>(null)
  const [unseen, setUnseen] = useState(0)  // mensagens novas chegadas enquanto o usuário lia lá em cima
  // Referências a elementos da tela e a valores que não devem causar novo desenho:
  const log = useRef<HTMLDivElement>(null)
  const area = useRef<HTMLTextAreaElement>(null)
  const nearBottom = useRef(true)  // o usuário está perto do fim? (se sim, a tela acompanha a resposta)
  const abort = useRef<AbortController | null>(null)  // permite cancelar a resposta em andamento (botão Parar)
  const voice = useVoiceProvider()  // ditado por voz, quando o aparelho oferece
  const inset = useKeyboardInset()  // altura do teclado do celular, para a barra de envio não ficar escondida

  // enabled: o servidor do chat está ligado? (undefined = ainda não sabemos)
  const enabled = state.status === 'ok' ? state.data.enabled : threadId ? undefined : cache?.enabled
  const threadTitle = state.status === 'ok' ? state.data.title : undefined
  // O histórico do servidor entra UMA vez por carga, e nunca por cima de uma conversa em andamento
  // (senão, ao terminar a resposta, a tela voltaria ao histórico antigo e apagaria as mensagens novas).
  const sendingRef = useRef(false)
  sendingRef.current = sending
  const appliedAt = useRef(0)
  useEffect(() => {
    if (state.status === 'ok' && state.at !== appliedAt.current && !sendingRef.current) {
      appliedAt.current = state.at
      setMessages(state.data.messages)
      setOlder(state.data.messages.length === 60)
    }
  }, [state])
  // O cache de reabertura é só do chat do dia: a conversa de um aviso sempre recarrega do servidor.
  useEffect(() => { if (!threadId && enabled !== undefined) cache = { enabled, messages } }, [enabled, messages, threadId])
  useEffect(() => () => abort.current?.abort(), [])

  // Rola até a última mensagem e zera o aviso de "mensagens novas".
  const toBottom = useCallback((smooth = false) => {
    const el = log.current
    if (!el) return
    el.scrollTo?.({ top: el.scrollHeight, behavior: smooth ? 'smooth' : 'auto' })
    nearBottom.current = true
    setUnseen(0)
  }, [])

  // Novas mensagens: segue o fim só se o usuário já estava perto dele; senão avisa com um botão.
  const lastLen = useRef(0)
  const priorHeight = useRef(0)
  useLayoutEffect(() => {
    const grew = messages.length > lastLen.current
    lastLen.current = messages.length
    if (priorHeight.current && log.current) {
      log.current.scrollTop += log.current.scrollHeight - priorHeight.current
      priorHeight.current = 0
      return
    }
    if (active && nearBottom.current) toBottom()
    else if (grew) setUnseen((n) => n + 1)
  }, [messages, toBottom, active])

  const logHeight = useRef(0)
  // A abertura do teclado e as quebras de linha mudam a altura do histórico.
  // Acompanhar o fim só quando o usuário já estava lá.
  useLayoutEffect(() => {
    const el = log.current
    if (!active || !el || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(() => {
      logHeight.current = el.clientHeight
      if (nearBottom.current && el.clientHeight) el.scrollTop = el.scrollHeight
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [active, enabled])

  // Caixa de texto que cresce com o que se escreve (até o limite do CSS).
  useLayoutEffect(() => {
    const el = area.current
    if (!active || !el || window.CSS?.supports?.('field-sizing', 'content')) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px`
  }, [text, active, enabled])

  // Ao rolar, recalcula se o usuário ainda está perto do fim (limite NEAR_BOTTOM).
  const onScroll = () => {
    const el = log.current
    if (!el) return
    // O navegador pode emitir scroll pelo redimensionamento antes do ResizeObserver.
    if (logHeight.current && logHeight.current !== el.clientHeight) return
    nearBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_BOTTOM
    if (nearBottom.current) setUnseen(0)
  }

  // Onde a leitura está, para continuar em outro aparelho (spec 103): a primeira mensagem à vista.
  const readPlace = () => {
    const el = log.current
    if (!el) return null
    const top = el.getBoundingClientRect().top
    const rows = [...el.querySelectorAll<HTMLElement>('.mk-msg[data-id]')]
    const row = nearBottom.current ? rows.at(-1) : rows.find((r) => r.getBoundingClientRect().bottom > top + 8)
    const id = Number(row?.dataset.id)
    return id > 0 ? { message_id: id, end: nearBottom.current } : null // mensagem ainda sem id do servidor não serve
  }
  const goToPlace = ({ message_id }: Position) => {
    const row = log.current?.querySelector<HTMLElement>(`.mk-msg[data-id="${Number(message_id)}"]`)
    if (!row) return false
    nearBottom.current = false
    row.scrollIntoView({ block: 'start' })
    return true
  }

  // Envia a mensagem: mostra já a bolha do usuário e uma bolha vazia da Makima que vai sendo preenchida pelo streaming.
  const send = useCallback(async (raw: string) => {
    const words = raw.trim() || (photos.length ? 'O que você vê aqui?' : '')
    const msg = (quote ? '> ' + quote.slice(0, 800).replaceAll('\n', '\n> ') + '\n\n' : '') + words
    if (msg.length > 4000) { toast('A mensagem com citação ultrapassa 4000 caracteres.'); return }
    if (!words || sending) return
    let images: string[] = []
    if (photos.length) {
      const ok = await askOnce('chat-photos', { title: 'As fotos vão para a IA do Chat', body: 'A Makima usa um serviço de IA de fora para ler as fotos. Elas também ficam nos anexos do Caderno. Vou perguntar só desta vez.', confirmLabel: 'Pode mandar' })
      if (!ok) return
      setSending(true)
      try { images = await Promise.all(photos.map(async (f) => (await kurisuApi.uploadAttachment(await cleanImage(f, 1600))).id)) }
      catch (e) { setSending(false); toast(e instanceof Error ? e.message : 'Não consegui mandar as fotos. Elas continuam aqui.', { tone: 'error' }); return }
      setPhotos([])
    }
    setQuote('')
    setFailed(null)
    setSending(true)
    setText('')
    nearBottom.current = true // quem manda uma mensagem quer ver a resposta
    void haptic('light')
    const stamp = Date.now()
    const iso = new Date(stamp).toISOString()
    const botId = `a${stamp}`
    setMessages((m) => [...m, { id: `u${stamp}`, role: 'user', content: msg, actions: [], images, created_at: iso }, { id: botId, role: 'assistant', content: '', actions: [], created_at: iso }])
    // patchBot altera só a bolha da Makima em andamento; dropEmptyBot a remove se nada chegou (erro ou parada).
    const patchBot = (fn: (m: ChatMessage) => ChatMessage) => setMessages((all) => all.map((m) => (m.id === botId ? fn(m) : m)))
    const dropEmptyBot = () => setMessages(all => all.filter(m => m.id !== botId || m.content || m.actions.some(a => a.state)))
    abort.current = new AbortController()
    try {
      await makimaApi.chatStream(msg, {
        onDelta: (t) => patchBot((m) => ({ ...m, content: m.content + t })),
        onAction: (a) => patchBot((m) => ({ ...m, actions: [...m.actions.filter(old => !a.call_id || old.call_id !== a.call_id), a] })),
        onDone: (id, userId) => setMessages(all => all.map(m => {
          if (m.id === botId && id) return { ...m, id }
          if (m.id === `u${stamp}` && userId) return { ...m, id: userId }
          return m
        })),
        onError: (message) => { setFailed({ text: msg, message }); dropEmptyBot() },
      }, abort.current.signal, { threadId, ...(images.length ? { images } : {}) })
    } catch (e) {
      if ((e as Error).name === 'AbortError') {
        patchBot((m) => ({ ...m, stopped: true }))
        dropEmptyBot()
      } else {
        setFailed({ text: msg, message: e instanceof Error ? e.message : 'Não consegui falar com a Makima agora.' })
        dropEmptyBot()
      }
    } finally {
      setSending(false)
      abort.current = null
    }
  }, [sending, threadId, quote, photos])

  // Botão Parar: cancela a requisição; o catch acima trata o AbortError como parada normal, não como falha.
  const stop = () => abort.current?.abort()

  // Apaga o histórico do chat do dia (só o do app; a memória da Makima continua), com confirmação.
  const clear = async () => {
    const ok = await confirm({ title: 'Limpar a conversa do app?', body: 'O histórico daqui será apagado. O que a Makima sabe sobre você continua com ela.', confirmLabel: 'Limpar', danger: true })
    if (!ok) return
    try {
      await makimaApi.chatClear()
      setMessages([]); setFailed(null); setOlder(false); setQuote('')
      toast('Conversa limpa', { tone: 'success' })
    } catch {
      toast('Não foi possível limpar agora. Tente de novo.', { tone: 'error' })
    }
  }

  // Ditado: o texto falado é acrescentado ao que já estava digitado.
  const speak = async () => {
    if (!voice) return
    try { const said = (await voice()).trim(); if (said) setText((t) => (t ? `${t} ${said}` : said)) } catch { /* o provedor já avisa */ }
  }

  // Celular: Enter quebra a linha e o botão envia. Computador: Enter envia, Shift+Enter quebra a linha.
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && !prefersTouchKeyboard()) { e.preventDefault(); void send(text) }
  }
  const submit = (e: FormEvent) => { e.preventDefault(); void send(text) }

  // Digitar no compositor não precisa renderizar todo o histórico e o Markdown.
  const historyRows = useMemo(() => messages.map((m, i) => {
    const day = messageDay(m)
    const newDay = day && day !== messageDay(messages[i - 1])
    return <Fragment key={m.id}>
      {newDay && <small className="mk-date">{day}</small>}
      <Bubble m={m} go={go} branch={branch} busy={sending && i === messages.length - 1}
        grouped={!newDay && messages[i - 1]?.role === m.role}
        reply={() => { setQuote(m.content); area.current?.focus() }} />
    </Fragment>
  }), [messages, sending, branch, go])

  if (enabled === undefined) {
    if (state.status === 'error') return <Page fill={active}><div className="mk-chat"><ErrorState onRetry={retry} /></div></Page>
    return <Page fill={active}><div className="mk-chat"><LoadingState variant="row" count={4} label="Abrindo a conversa…" /></div></Page>
  }
  const metadata = state.status === 'ok' ? state.data.session : undefined
  const current = session ?? metadata
  const loadEarlier = async () => {
    const first = messages[0]?.id
    if (typeof first !== 'number') return
    try {
      const result = await makimaApi.chatHistory(threadId, first)
      nearBottom.current = false
      priorHeight.current = log.current?.scrollHeight ?? 0
      setOlder(result.messages.length === 60)
      setMessages(all => [...result.messages.filter(m => !all.some(old => old.id === m.id)), ...all])
    } catch { toast('Não foi possível carregar o histórico.') }
  }

  return (
    <Page fill={active}>
      <div className="mk-chat" style={inset ? { paddingBottom: inset } : undefined}>
        <div className="mk-tools mk-conversation">
          <Button className="mk-mobile-menu" size="sm" onClick={onMenu}>Conversas</Button>
          <strong>{current?.title ?? 'Makima'}</strong>
          {messages.length > 0 && !threadId && <Button variant="ghost" size="sm" icon="delete"
            aria-label="Limpar conversa" title="Limpar conversa" onClick={() => void clear()} disabled={sending} />}
          {current?.archived && <span>Arquivada</span>}
        </div>
        {aviso && (
          <div className="mk-chat-top">
            <Button variant="ghost" size="sm" icon="left" onClick={() => go('/#conversar')}>Chat do dia</Button>
            <strong>{threadTitle ? `Sobre: ${threadTitle}` : 'Sobre o aviso'}</strong>
          </div>
        )}
        {active && enabled && messages.length > 0 && <ResumeOffer kind="chat" refId={threadId ?? 'dia'} box={log} read={readPlace} goTo={goToPlace} />}
        <div className="mk-chat-main">
          <div className="mk-chat-log" ref={log} onScroll={onScroll} role="log" aria-live="polite" aria-label="Conversa com a Makima">
            {older && <Button onClick={loadEarlier}>Mensagens anteriores</Button>}
            {!enabled && <p>O chat ainda não está ligado</p>}
            {metadata?.seed && !older && <blockquote>{metadata.seed}</blockquote>}
            {enabled && messages.length === 0 && !current?.archived && (
              <div className="mk-chat-empty">
                <AgentPortrait agent="makima" frame="hero" className="mk-welcome" />
                <EmptyState title={aviso ? 'Converse sobre este aviso' : 'Converse com a Makima'} hint={aviso ? 'Ela lembra do que leu para escrever o aviso. Pergunte o porquê ou peça para agir.' : 'Peça, pergunte ou registre. Ela usa os mesmos dados do app.'} />
                <div className="mk-ideas">{(aviso ? THREAD_SUGGESTIONS : SUGGESTIONS).map((s) => <button key={s} type="button" className="mk-idea" onClick={() => void send(s)}>{s}</button>)}</div>
              </div>
            )}
            {historyRows}
            {failed && (
              <div className="mk-msg" data-role="error" role="alert">
                <p>{failed.message}</p>
                <p>Confira o histórico antes de repetir uma operação.</p>
                <Button size="sm" onClick={retry}>Consultar histórico</Button>
                <Button size="sm" onClick={() => { setText(failed.text); setQuote(''); setFailed(null); area.current?.focus() }}>Revisar e reenviar</Button>
              </div>
            )}
          </div>
          {unseen > 0 && <button type="button" className="mk-chat-new" onClick={() => toBottom(true)}><Icon name="down" size={14} /> Ir para o fim</button>}
        </div>

        {quote && <div className="mk-tools"><span>{quote.slice(0, 120)}</span>
          <Button size="sm" onClick={() => setQuote('')}>Remover citação</Button></div>}
        {photos.length > 0 && <PhotoStrip files={photos} onChange={setPhotos} />}
        {picking && <PhotoPicker action="Pôr na mensagem" max={MAX_PHOTOS - photos.length} onClose={() => setPicking(false)} onDone={(files) => { setPicking(false); setPhotos([...photos, ...files]) }} />}
        {enabled && !current?.archived && <form className="mk-chat-bar" onSubmit={submit}
          // O blur antes do click recoloca a navegação sob o dedo e desloca o botão.
          // Preserva o foco existente sem reabrir o teclado se ele já foi fechado.
          onMouseDown={e => {
            if (document.activeElement === area.current && (e.target as Element).closest('button')) e.preventDefault()
          }}>
          {!sending && photos.length < MAX_PHOTOS && <Button type="button" variant="ghost" icon="image" aria-label="Pôr fotos" onClick={() => setPicking(true)} />}
          <textarea
            ref={area}
            className="mk-chat-in"
            aria-label="Mensagem para a Makima" maxLength={4000}
            placeholder="Mensagem…"
            rows={1}
            enterKeyHint="enter"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={onKey}
          />
          {!sending && <HoldToTalk onText={(said) => { setText((t) => (t ? `${t} ${said}` : said)); area.current?.focus() }}
            fallback={voice && <Button type="button" variant="ghost" icon="mic" aria-label="Falar" onClick={() => void speak()} />} />}
          {sending
            ? <Button type="button" icon="close" onClick={stop}>Parar</Button>
            : <Button type="submit" variant="primary" icon="send" aria-label="Enviar" disabled={!text.trim() && !photos.length} />}
        </form>}
      </div>
    </Page>
  )
}

const dates = new Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Sao_Paulo', dateStyle: 'long' })
function messageDay(m?: ChatMessage) {
  return m?.created_at ? dates.format(new Date(m.created_at)) : ''
}

function Bubble({ m, go, reply, branch, busy, grouped }: {
  m: ChatMessage; go: (href: string) => void; reply: () => void
  branch: (id: number) => void; busy: boolean; grouped: boolean
}) {
  const [expanded, setExpanded] = useState(false)
  const touch = useRef([0, 0])
  const hold = useRef<number | undefined>(undefined)
  const cancelHold = () => window.clearTimeout(hold.current)
  useEffect(() => () => window.clearTimeout(hold.current), [])
  const thinking = busy && !m.content
  const pending = thinking ? consultedAgents(m.actions, true) : []
  const confirming = pending.length > 0
  const consulted = confirming ? pending : consultedAgents(m.actions)
  // Cabeçalho na 1ª resposta de uma sequência, ou sempre que a resposta consultou alguém.
  const header = m.role === 'assistant' && (!grouped || consulted.length > 0)
  return <div className="mk-msg" data-id={m.id} data-role={m.role} data-grouped={grouped && !header}
    onTouchStart={e => {
      cancelHold()
      touch.current = [e.touches[0].clientX, e.touches[0].clientY]
      if (!busy && e.touches.length === 1 && !(e.target as Element).closest('button,a')) {
        hold.current = window.setTimeout(() => setExpanded(true), 500)
      }
    }}
    onTouchMove={cancelHold} onTouchCancel={cancelHold}
    onKeyDown={e => { if (e.key === 'Escape') setExpanded(false) }}
    onTouchEnd={e => {
      cancelHold()
      const finger = e.changedTouches[0]
      if (m.content && finger.clientX - touch.current[0] > 64 && Math.abs(finger.clientY - touch.current[1]) < 32) reply()
    }}>
    {header && <div className="mk-author-row">
      <span className="mk-faces" aria-hidden="true">
        {['makima', ...consulted.map(a => a.id)].map(id => <AgentPortrait key={id} agent={id} className="mk-face" />)}
      </span>
      <strong className="mk-author">{authorLabel(consulted.map(a => a.name), confirming)}</strong>
    </div>}
    {!!m.images?.length && <div className="md-strip">{m.images.map((id, i) => <StoredImage key={id} id={id} alt={`Foto ${i + 1}`} />)}</div>}
    {thinking ? <p className="mk-dots" role="status" aria-label="A Makima está respondendo"><i /><i /><i /></p>
      : m.role === 'assistant' ? <RichText text={m.content} /> : <p>{m.content}</p>}
    {m.actions.filter(a => !a.read && a.state).map((a, i) => <ActionCard key={a.call_id ?? i} action={a} go={go} />)}
    {m.stopped && <p className="mk-msg-note">Resposta interrompida.</p>}
    {!busy && <div className="mk-tools mk-meta">
      <Button variant="ghost" size="sm" icon="down" aria-expanded={expanded} onClick={() => setExpanded(!expanded)} aria-label="Opções da mensagem" />
      {m.created_at && <time className="mk-msg-time" dateTime={m.created_at}>{formatClock(m.created_at)}</time>}
    </div>}
    {expanded && <div className="mk-tools">
      {m.role === 'assistant' && m.content && <Listen text={m.content} />}
      <Button size="sm" onClick={reply}>Responder</Button>
      <Button size="sm" onClick={async () => {
        try { await navigator.clipboard.writeText(m.content); toast('Copiado') }
        catch { toast('Não foi possível copiar.') }
      }}>Copiar</Button>
      {typeof m.id === 'number' && <Button size="sm" onClick={() => branch(Number(m.id))}>Continuar em nova sessão</Button>}
    </div>}
  </div>
}

/** Ouvir a resposta com a voz do aparelho. Só fala a pedido, e o mesmo botão para. */
function Listen({ text }: { text: string }) {
  const [on, setOn] = useState(false)
  useEffect(() => () => { if (on) stopSpeaking() }, [on])
  if (!canSpeak()) return null
  const say = async () => {
    if (on) { setOn(false); return }
    setOn(true)
    try { await speakAloud(spoken(text)) } catch (e) { toast(e instanceof Error ? e.message : 'Não consegui ler em voz alta.', { tone: 'error' }) } finally { setOn(false) }
  }
  return <Button size="sm" aria-pressed={on} onClick={() => void say()}>{on ? 'Parar de ler' : 'Ouvir'}</Button>
}

type Agent = (typeof AGENTS)[number]

/** Quem a Makima chamou: durante a resposta, o que está em andamento; depois, consultas e resultados
 * confirmados (falhas ficam só no alerta do cartão, sem crédito na autoria). */
export function consultedAgents(actions: ChatAction[], pending = false): Agent[] {
  const ids = [...new Set(actions
    .filter(a => pending ? !a.state : a.read || a.state === 'confirmed')
    .flatMap(a => a.tool === 'complete_payment_task' && a.state === 'confirmed'
      ? ['kaguya', 'nami'] : a.agent && a.agent !== 'makima' ? [a.agent] : []))]
  return ids.map(id => AGENTS.find(a => a.id === id)).filter((a): a is Agent => !!a).slice(0, 3)
}

/** "Makima", "Makima · com Kaguya", "Makima · com Kaguya e Nami"; enquanto responde, "consultando". */
export function authorLabel(names: string[], thinking: boolean): string {
  if (!names.length) return 'Makima'
  const list = names.length === 1 ? names[0] : `${names.slice(0, -1).join(', ')} e ${names[names.length - 1]}`
  return `Makima · ${thinking ? 'consultando' : 'com'} ${list}`
}

// Cartão de resultado de uma operação (spec 087, história 3). Só existe comprovante quando o backend
// recebeu um resultado estruturado de sucesso (`state: 'confirmed'`); falha vira alerta; sem resultado
// conhecido, nada é mostrado depois da resposta (o texto do Hermes fica sem selo).
// Pagamento conjunto (Kaguya + Nami): UM cartão com os dois retratos e os dois resultados.
function ActionCard({ action, go }: { action: ChatAction; go: (href: string) => void }) {
  const agent = AGENTS.find(a => a.id === action.agent)
  if (action.state === 'failed') return <p role="alert">Falha na operação · {agent?.name ?? 'Makima'}</p>
  if (action.state !== 'confirmed') return null
  const payment = action.tool === 'complete_payment_task'
  const agents = payment ? AGENTS.filter(a => a.id === 'nami' || a.id === 'kaguya') : agent ? [agent] : []
  return <div className="mk-receipt">
    {agents.map(a => <button key={a.id} className="mk-row" data-agent={a.id} onClick={() => go(a.route)}>
      <AgentPortrait className="mk-avatar" agent={a.id} />
      <span className="mk-row-t"><strong>{payment ? (a.id === 'nami' ? 'Despesa registrada' : 'Tarefa concluída') : actionText(action, a.domain)}</strong>
        <span>Abrir {a.name}</span></span><Icon name="check" size={16} />
    </button>)}
    {action.label && !/^[A-Za-z_ ]+$/.test(action.label) && <small>{action.label}</small>}
  </div>
}
