// Formulário de logar episódio (o "Mais detalhes" da linha rápida; substitui o LogWatchModal do shell antigo).
// Escolher o anime (busca + carrossel de pôsteres), o intervalo de episódios (com "próximo" e "+1"), o dia, a
// nota e uma linha sobre a sessão. Ctrl+Enter salva.

import { useEffect, useMemo, useRef, useState } from 'react'
import { Button, CancelButton, DatePicker, Field, Input, Modal, NumberInput, RateInput } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { SessionTextField } from '../../kurisu/components/SessionTextField'
import { useMarin } from '../context'
import { nextEpisode, searchAnimes, validateDraft, type LogDraft } from '../lib/log'
import { malLabel } from '../lib/score'
import { STATUS } from '../lib/status'
import { Poster } from './Poster'

/** Modal "Logar episódio": escolhe o anime, o intervalo de episódios, o dia, a nota e uma linha sobre a sessão. */
export function LogForm({ initial, onClose }: { initial: LogDraft; onClose: () => void }) {
  const marin = useMarin()
  const [d, setD] = useState<LogDraft>(initial)  // rascunho da sessão; `initial` vem da linha rápida
  // A busca começa com o que foi digitado na linha rápida quando o anime não foi reconhecido.
  const [query, setQuery] = useState(initial.animeId ? '' : initial.title)
  const [error, setError] = useState<{ field: string; message: string } | null>(null)
  const [saving, setSaving] = useState(false)
  // Referência ao carrossel de pôsteres (precisamos dela para ligar a roda do mouse).
  const stripRef = useRef<HTMLDivElement>(null)

  // Anime escolhido (null enquanto nenhum foi selecionado).
  const anime = marin.animes.find((a) => a.id === d.animeId) ?? null
  // Atualiza campos do rascunho e apaga o erro anterior (o usuário já está corrigindo).
  const set = (patch: Partial<LogDraft>) => { setD((cur) => ({ ...cur, ...patch })); setError(null) }

  // Carrossel: resultados da busca (ou os candidatos), com o anime escolhido sempre visível no começo.
  const list = useMemo(() => {
    const found = searchAnimes(query, marin.animes).slice(0, 30)
    return anime && !found.some((a) => a.id === anime.id) ? [anime, ...found] : found
  }, [query, marin.animes, anime])

  // A roda do mouse rola o carrossel na horizontal (sem isso, só trackpad/toque rolariam).
  // O listener precisa ser "não passivo" para poder impedir a página de rolar junto.
  useEffect(() => {
    const el = stripRef.current
    if (!el) return
    const onWheel = (e: WheelEvent) => {
      if (e.deltaX !== 0 || el.scrollWidth <= el.clientWidth) return
      e.preventDefault()
      el.scrollLeft += e.deltaY
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [])

  // Trocar de anime pré-preenche o episódio com o próximo dele (fica fácil só confirmar).
  const choose = (id: string) => {
    const a = marin.animes.find((x) => x.id === id)
    const ep = a ? (nextEpisode(a) ?? (a.status === 'completo' ? 1 : null)) : null
    set({ animeId: id, epStart: ep, epEnd: ep })
  }

  // Logar um anime já completo inicia um rewatch (novo ciclo de assistir); o formulário avisa isso na dica.
  const willStartRewatch = !!anime && anime.status === 'completo' && !anime.isRewatching
  // Próximo episódio sugerido pelo botão; em rewatch recomeça do 1.
  const nextEp = anime ? (nextEpisode(anime) ?? (willStartRewatch ? 1 : null)) : null

  // Quantos episódios a sessão cobre (fim - início + 1); null se o intervalo está vazio ou invertido.
  const count = d.epStart !== null && d.epEnd !== null && d.epEnd >= d.epStart ? d.epEnd - d.epStart + 1 : null
  // Comparar como JSON é o jeito simples de saber se algo mudou em relação ao rascunho inicial.
  // Devolve a mensagem de erro só se ela for do campo pedido (cada Field mostra o seu).
  const err = (field: string) => (error?.field === field ? error.message : null)
  // Converte o texto do campo em inteiro; vazio vira null (= sem número de episódio).
  const int = (v: string): number | null => (v === '' ? null : Math.round(Number(v)))

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('episodio', d, setD, { title: (v) => v.notes.trim() || 'uma sessão' })
  // Valida o rascunho (anime, episódios, data, nota) e só então salva; erro do servidor aparece no rodapé.
  const submit = async () => {
    const bad = validateDraft(d, anime, marin.today)
    if (bad) { setError(bad); return }
    setSaving(true)
    try {
      await marin.saveLog(d)
      kept.done()
      onClose()
    } catch (e) {
      kept.failed(e)
      setError({ field: 'form', message: e instanceof Error ? e.message : 'Não foi possível salvar. Tente de novo.' })
      setSaving(false)
    }
  }

  return (
    <Modal
      title="Logar episódio"
      size="lg"
      draft={kept}
      onClose={onClose}
      footer={
        <>
          <CancelButton draft={kept} onClose={onClose} />
          <Button variant="primary" icon="check" kbd="Ctrl+↵" disabled={saving} onClick={() => void submit()}>Salvar</Button>
        </>
      }
    >
      <div className="ds-stack" onKeyDown={(e) => { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); void submit() } }}>
        <Field label="Qual anime?" error={err('anime')} hint={anime ? `${anime.title}${anime.studio ? ` · ${anime.studio}` : ''} · ${anime.isRewatching ? `Reassistindo (${anime.currentCycle}ª vez)` : STATUS[anime.status].label}${willStartRewatch ? ' · salvar inicia um rewatch' : ''}` : 'Busque pelo título e toque no pôster.'}>
          {(a) => <Input {...a} value={query} placeholder="Buscar por título ou estúdio…" autoComplete="off" onChange={(e) => setQuery(e.target.value)} />}
        </Field>
        <div className="mr-pick" ref={stripRef} role="listbox" aria-label="Animes">
          {list.map((a) => (
            <div key={a.id} className="mr-pick-i" role="option" aria-selected={a.id === d.animeId}>
              <Poster title={a.title} src={a.poster} selected={a.id === d.animeId} label={`Escolher ${a.title}`} onOpen={() => choose(a.id)} />
            </div>
          ))}
          {list.length === 0 && <p className="ds-hint">Nenhum anime encontrado. Adicione-o ao catálogo primeiro.</p>}
        </div>

        <Field label="Episódios" error={err('eps')} hint={count ? `${count} ${count === 1 ? 'episódio' : 'episódios'} nessa sessão${anime?.total ? ` · o anime tem ${anime.total}` : ''}` : 'Deixe vazio para registrar a sessão sem número de episódio.'}>
          {() => (
            <div className="ds-inline mr-eprow">
              <NumberInput aria-label="Primeiro episódio" min={1} max={anime?.total ?? undefined} value={d.epStart ?? ''} onChange={(e) => { const n = int(e.target.value); set({ epStart: n, epEnd: d.epEnd === null || (n !== null && d.epEnd < n) ? n : d.epEnd }) }} />
              <span aria-hidden="true">até</span>
              <NumberInput aria-label="Último episódio" min={1} max={anime?.total ?? undefined} value={d.epEnd ?? ''} onChange={(e) => set({ epEnd: int(e.target.value) })} />
              <Button size="sm" disabled={!anime || nextEp === null} onClick={() => set({ epStart: nextEp, epEnd: nextEp })}>{willStartRewatch ? 'ep 1 (rewatch)' : 'próximo ep'}</Button>
              <Button size="sm" disabled={d.epEnd === null || (anime?.total != null && d.epEnd >= anime.total)} onClick={() => set({ epEnd: (d.epEnd ?? 0) + 1 })}>+1</Button>
            </div>
          )}
        </Field>

        <div className="ds-cols2">
          <Field label="Quando você assistiu?" error={err('date')}>{(a) => <DatePicker {...a} value={d.date} onChange={(date) => set({ date })} />}</Field>
          <Field label="Sua nota" error={err('rating')} hint={malLabel(d.rating) ? `Nota ${malLabel(d.rating)} no MyAnimeList` : 'Opcional. Cada meia estrela vale 1 ponto.'}>
            {() => (
              <div className="ds-inline">
                <RateInput value={d.rating ?? 0} onChange={(v) => set({ rating: v || null })} />
                {d.rating !== null && <Button size="sm" variant="ghost" onClick={() => set({ rating: null })}>limpar</Button>}
              </div>
            )}
          </Field>
        </div>

        <Field label="Uma linha sobre a sessão" hint="Opcional.">
          {() => <SessionTextField label="Uma linha sobre a sessão" onSubmit={() => void submit()} value={d.notes} placeholder="O que ficou da sessão?" onChange={(notes) => set({ notes })} />}
        </Field>

        {error?.field === 'form' && <p className="ds-errmsg" role="alert">{error.message}</p>}
      </div>
    </Modal>
  )
}
