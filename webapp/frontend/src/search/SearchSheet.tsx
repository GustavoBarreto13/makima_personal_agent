// Busca em tela cheia, desenho "B · Polegar" (spec 097, Entrega 4): o campo fica embaixo, logo acima do teclado, e tudo o
// que se toca fica perto do dedo. Vazia, mostra as buscas recentes e os itens fixados; escrevendo, os resultados por agente.

import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, Icon, IconButton, Modal, toast, Toggle, usePrefs } from '../design'
import { readJSON } from '../design/core/ports'
import { useProviders } from '../design/headless/commands'
import { webStorage } from '../design/headless/web'
import { friendly } from '../quick/actions'
import { useQuick, type QuickSeed } from '../quick/QuickProvider'
import { Pill } from '../quick/Review'
import { findActions, searchHere, type Doable } from './actions'
import { byAgent, contextOf, kindsOf, labelOf, MIN_CHARS, PERIODS, sinceOf } from './model'
import { Pins } from './Pins'
import { readRecents, rememberSearch, writeRecents } from './recents'
import { searchApi, type SearchAnswer, type SearchFilter, type SearchHit } from './searchApi'
import { usePins, useSearch } from './SearchProvider'
import '../quick/quick.css'
import './search.css'

const DEBOUNCE_MS = 250
/** Com um filtro ligado cabe mais de cada tipo. */
const FILTERED_LIMIT = 20

/** Camada global: só existe enquanto a busca está aberta, então cada abertura começa do zero. */
export function SearchSheet() {
  const { seed } = useSearch()
  return seed === null ? null : <Panel seed={seed} />
}

/** Busca com espera de um quarto de segundo. A resposta anterior continua na tela até a nova chegar. */
function useAnswer(term: string, filter: SearchFilter | null) {
  const key = term.length >= MIN_CHARS && filter ? JSON.stringify([term, filter]) : ''
  const [state, setState] = useState<{ key: string; answer?: SearchAnswer; error?: unknown }>({ key: '' })
  const [tries, setTries] = useState(0)
  useEffect(() => {
    if (!key) return
    const [q, f] = JSON.parse(key) as [string, SearchFilter]
    let live = true
    const timer = setTimeout(() => {
      searchApi.search(q, f).then((answer) => { if (live) setState({ key, answer }) }, (error) => { if (live) setState({ key, error }) })
    }, DEBOUNCE_MS)
    return () => { live = false; clearTimeout(timer) }
  }, [key, tries])
  return { answer: key ? state.answer : undefined, error: state.key === key ? state.error : undefined, ready: !!key && state.key === key, retry: () => setTries((n) => n + 1) }
}

function Panel({ seed }: { seed: string }) {
  const { close } = useSearch()
  const quick = useQuick()
  const navigate = useNavigate()
  const providers = useProviders()
  const closer = useRef<(() => void) | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const body = useRef<HTMLDivElement>(null)

  const [text, setText] = useState(seed)
  const term = text.trim()
  const searching = term.length >= MIN_CHARS

  const [agent, setAgent] = useState<string>()
  const [kind, setKind] = useState<{ kind: string; group: string }>()
  const [days, setDays] = useState<number>()
  const [picking, setPicking] = useState(false) // escolhendo o período
  const since = days ? sinceOf(days) : undefined
  // Duas buscas: a geral diz que filtros existem; a filtrada (só com filtro ligado) traz mais de cada tipo.
  const base = useAnswer(term, { since })
  const narrow = useAnswer(term, agent || kind ? { agent, kind: kind?.kind, since, limit: FILTERED_LIMIT } : null)
  const filtered = !!(agent || kind)
  const passes = (h: SearchHit) => (!agent || h.agent === agent) && (!kind || h.kind === kind.kind)
  const now = filtered ? narrow : base
  // Enquanto a filtrada não chega, vale o que a geral já tem daquele filtro.
  const hits = ((filtered && !narrow.ready ? base.answer : now.answer)?.results ?? []).filter(passes)
  const groups = byAgent(hits)
  const all = base.answer?.results ?? []
  const kinds = kindsOf(all.filter((h) => !agent || h.agent === agent))
  if (kind && !kinds.some((k) => k.kind === kind.kind)) kinds.push(kind)

  const [prefs, setPrefs] = usePrefs('search', { keep: true })
  const [recents, setRecents] = useState(readRecents)
  /** Guarda a busca que deu certo. Assunto de saúde, ou busca sem resposta que diga se é, nunca é guardado. */
  const remember = () => { if (prefs.keep && base.ready && base.answer && !base.answer.private) rememberSearch(term) }
  const forget = (message: string, back?: () => void) => {
    const before = recents
    writeRecents([]); setRecents([])
    toast(message, { undo: () => { writeRecents(before); setRecents(before); back?.() } })
  }
  const keepRecents = (keep: boolean) => {
    setPrefs({ keep })
    if (!keep) forget('Buscas recentes desligadas', () => setPrefs({ keep: true }))
  }

  // A tela nova já entra no lugar, então a busca some sem animar.
  const leave = (href: string) => { remember(); close(); navigate(href) }
  // O painel Registrar abre depois de a busca sair, para os dois não disputarem o teclado.
  const register = (s: QuickSeed) => { remember(); close(); setTimeout(() => quick.open(s), 0) }

  // Resultado novo começa do começo da lista.
  useEffect(() => { body.current?.scrollTo?.({ top: 0 }) }, [term, agent, kind, days])

  const actions = searching ? findActions(term, leave, (k) => register({ kind: k })) : []
  // Busca do próprio agente: o que ele acha (o diário, por exemplo) aparece só na tela dele.
  const inside = searching ? searchHere(term, providers).map((a) => ({ ...a, run: () => { close(); a.run() } })) : []
  const create: Doable = { id: 'create', label: `Criar tarefa “${term}”`, icon: 'add', run: () => register({ text: term, kind: 'task' }) }
  const failure = now.error ?? base.error
  const errors = now.answer?.errors ?? []

  return (
    <Modal title="Buscar" bare closer={closer} onClose={close}>
      <div className="sr">
        <div className="sr-body" ref={body}>
          <div className="sr-in">
            {!searching && <Home recents={recents} keep={prefs.keep} onKeep={keepRecents} onClear={() => forget('Buscas recentes apagadas')}
              onPick={(r) => { setText(r); input.current?.focus() }} go={(href) => { close(); navigate(href) }} />}

            {searching && <>
              {/* Ação que combina com o texto vem primeiro: quem escreve "despesa" quer registrar uma. */}
              {actions.length > 0 && !filtered && <Actions list={actions} />}
              {groups.map((g) => (
                <section key={g.agent} data-agent={g.agent} aria-label={g.name}>
                  <h3>{agent ? g.name : <button type="button" aria-label={`Ver só ${g.name}`} onClick={() => setAgent(g.agent)}>{g.name}<Icon name="right" size={16} /></button>}</h3>
                  <ul>{g.hits.map((h) => <Hit key={h.id} hit={h} onOpen={() => leave(h.href)} />)}</ul>
                </section>
              ))}
              {failure !== undefined && (
                <p className="qk-hint" role="alert"><span className="sr-tx">{friendly(failure, 'A busca não respondeu agora.')}</span><Button size="sm" variant="ghost" onClick={() => { base.retry(); narrow.retry() }}>Tentar de novo</Button></p>
              )}
              {errors.length > 0 && (
                <p className="qk-hint" role="status"><Icon name="warning" size={16} /><span className="sr-tx">Não respondeu agora: {errors.join(', ')}.</span><Button size="sm" variant="ghost" onClick={now.retry}>Tentar de novo</Button></p>
              )}
              {now.ready && !failure && !hits.length && (filtered || !actions.length || base.answer?.private) && (
                <p className="qk-hint">{base.answer?.private ? 'Diário e saúde ficam fora da busca. Abra direto a Violet ou a Maomao.'
                  : filtered || days ? 'Nada com esses filtros.' : `Nada com “${term}”.`}</p>
              )}
              {!filtered && <Actions list={[...inside, create]} plain={actions.length > 0} />}
              <p className="ds-sr-only" role="status">{now.ready && !failure ? (hits.length === 1 ? '1 resultado' : `${hits.length} resultados`) : ''}</p>
            </>}
          </div>
        </div>

        <div className="sr-foot">
          {searching && (
            <div className="qk-strip" role="group" aria-label={picking ? 'Período' : 'Filtros'}>
              {picking ? <>
                <Pill on={!days} onClick={() => { setDays(undefined); setPicking(false) }}>Qualquer data</Pill>
                {PERIODS.map((p) => <Pill key={p.days} on={days === p.days} onClick={() => { setDays(p.days); setPicking(false) }}>{p.label}</Pill>)}
              </> : <>
                <Pill on={!filtered} aria-pressed={!filtered} onClick={() => { setAgent(undefined); setKind(undefined) }}>Tudo</Pill>
                {agent && <Pill on aria-label={`Tirar o filtro ${byAgent(all.filter((h) => h.agent === agent))[0]?.name ?? agent}`} onClick={() => setAgent(undefined)}>{byAgent(all.filter((h) => h.agent === agent))[0]?.name ?? agent}<Icon name="close" size={14} /></Pill>}
                {kinds.map((k) => <Pill key={k.kind} on={kind?.kind === k.kind} aria-pressed={kind?.kind === k.kind} onClick={() => setKind(kind?.kind === k.kind ? undefined : k)}>{k.group}</Pill>)}
                <Pill icon="calendar" on={!!days} open={false} onClick={() => setPicking(true)}>{PERIODS.find((p) => p.days === days)?.label ?? 'Período'}</Pill>
              </>}
            </div>
          )}
          {/* Enviar só recolhe o teclado, para ver mais resultados: a busca já aconteceu enquanto a pessoa escrevia. */}
          <form className="qk-bar" role="search" onSubmit={(e) => { e.preventDefault(); if (searching) { remember(); input.current?.blur() } }}>
            <IconButton className="ds-narrow-only" icon="back" label="Fechar a busca" onClick={() => closer.current?.()} />
            <input ref={input} data-autofocus="" value={text} onChange={(e) => setText(e.target.value)} placeholder="Buscar em tudo" aria-label="Buscar em tudo"
              type="text" inputMode="search" enterKeyHint="search" autoComplete="off" autoCapitalize="none" spellCheck={false} />
            {text && <IconButton icon="close" label="Limpar o texto" onClick={() => { setText(''); input.current?.focus() }} />}
          </form>
        </div>
      </div>
    </Modal>
  )
}

/** Antes de escrever: buscas recentes e fixados. */
function Home({ recents, keep, onKeep, onClear, onPick, go }: { recents: string[]; keep: boolean; onKeep: (on: boolean) => void; onClear: () => void; onPick: (term: string) => void; go: (href: string) => void }) {
  const pins = usePins()
  const { reloadPins } = useSearch()
  return <>
    <section aria-label="Buscas recentes">
      <div className="sr-head"><h3>Buscas recentes</h3><Toggle label="Guardar buscas recentes" checked={keep} onChange={onKeep} /></div>
      {recents.length > 0 ? (
        <div className="qk-pills">
          {recents.map((r) => <Pill key={r} icon="history" onClick={() => onPick(r)}><span className="sr-term">{r}</span></Pill>)}
          <Pill onClick={onClear}>Limpar</Pill>
        </div>
      ) : <p className="qk-hint">{keep ? 'O que você buscar aparece aqui.' : 'Desligado: nenhuma busca fica guardada.'}</p>}
    </section>
    <section aria-label="Fixados">
      <h3>Fixados</h3>
      {pins.status === 'error' ? <p className="qk-hint"><span className="sr-tx">Os fixados não carregaram.</span><Button size="sm" variant="ghost" onClick={reloadPins}>Tentar de novo</Button></p>
        : pins.status === 'ok' && !pins.list.length ? <p className="qk-hint"><Icon name="pin" size={16} />Toque no alfinete de um resultado para deixá-lo aqui.</p>
          : <Pins go={go} limit={6} hide={readJSON(webStorage, 'ds:prefs:makima', { discreet: false }).discreet} />}
    </section>
  </>
}

function Actions({ list, plain }: { list: Doable[]; plain?: boolean }) {
  return (
    <section aria-label={plain ? 'Mais ações' : 'Fazer'}>
      {!plain && <h3>Fazer</h3>}
      <ul>{list.map((a) => <li key={a.id} className="qk-row"><button type="button" className="qk-go" onClick={a.run}><span className="qk-lead"><Icon name={a.icon} size={18} /></span><span className="sr-tx"><b>{a.label}</b></span></button></li>)}</ul>
    </section>
  )
}

/** Um resultado. O alfinete só existe nos tipos que podem ser fixados. */
function Hit({ hit, onOpen }: { hit: SearchHit; onOpen: () => void }) {
  const { pins, pin, unpin } = useSearch()
  const fixed = pins.list.find((p) => p.kind === hit.kind && p.ref_id === hit.ref_id)
  const label = labelOf(hit)
  return (
    <li className="qk-row">
      <button type="button" className="qk-go" onClick={onOpen}>
        <span className="qk-lead"><Icon name={hit.icon} size={18} /></span>
        <span className="sr-tx"><b>{label}</b><small>{contextOf(hit)}</small></span>
      </button>
      {hit.pinnable && <IconButton icon="pin" className={fixed ? 'qk-pinned' : undefined} label={fixed ? `Retirar ${label} dos fixados` : `Fixar ${label}`} aria-pressed={!!fixed} onClick={() => (fixed ? unpin(fixed) : pin(hit))} />}
    </li>
  )
}
