import { useEffect, useMemo, useState } from 'react'
import { Button, ErrorState, SegmentedControl, Select, useTheme } from '../../../design'
import type { Item, NoteType } from './api/cardsApi'
import { AudioBar } from './AudioBar'
import { CardStage } from './CardStage'
import { cardOrds } from './core/editor'
import { filenames, template, useMedia } from './media'
import { useAudioQueue } from './useAudioQueue'

const TYPING_MS = 250 // espera a digitação assentar antes de redesenhar o card
const nothing = () => {}

function useSettled<T>(value: T) {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), TYPING_MS)
    return () => clearTimeout(timer)
  }, [value])
  return settled
}

/** Mostra o card como ele vai aparecer na revisão: mesmo iframe isolado, frente ou verso, claro ou escuro. */
export function NotePreview({ type, fields, kurisuNotes, focus, start = 0 }: {
  type: NoteType; fields: Record<string, string>; kurisuNotes: string | null
  focus?: { ord?: number; side?: 'front' | 'back' } // o que está sendo editado no modelo; a prévia acompanha
  start?: number // card mostrado ao abrir, quando a nota tem mais de um
}) {
  const { resolved } = useTheme()
  const [chosen, setTheme] = useState<'light' | 'dark'>()
  const theme = chosen ?? resolved
  const [side, setSide] = useState<'front' | 'back'>(focus?.side ?? 'front')
  useEffect(() => { if (focus?.side) setSide(focus.side) }, [focus?.side, focus?.ord])
  const [picked, setPicked] = useState(start)
  const draft = useSettled(useMemo(() => ({ type, fields }), [type, fields]))
  const ords = useMemo(() => cardOrds(draft.type, draft.fields), [draft])
  const ord = focus?.ord !== undefined ? ords.find(n => n === focus.ord) : ords.includes(picked) ? picked : ords[0]
  const cloze = draft.type.kind !== 'standard'
  const item = useMemo<Item | null>(() => {
    const { id, name, kind, lang, css, templates } = draft.type
    const model = cloze ? templates[0] : templates.find(t => t.ord === ord)
    if (ord === undefined || !model) return null
    // O CardStage lê só a nota e o modelo; o agendamento de um card que ainda não existe fica vazio.
    return {
      card_id: 0, note_id: 0, deck_id: 0, deck_name: '', autoplay_audio: false, kind: 'new', template_ord: ord, notetype_id: id,
      notetype: { id, name, kind, lang, css, qfmt: model.qfmt, afmt: model.afmt }, fields: draft.fields, tags: [], kurisu_notes: kurisuNotes,
      card: { queue: 'new', stability: null, difficulty: null, interval_days: 0, reps: 0, lapses: 0, flag: 0, due_at: null, last_review_at: null },
      buttons: {}, buttons_4: {}, buttons_2: {},
    }
  }, [draft, ord, cloze, kurisuNotes])
  const card = useMemo(() => { try { return item && template(item) } catch { return undefined } }, [item])
  // As mídias só são buscadas de novo quando a lista de arquivos muda, e não a cada letra.
  const files = useMemo(() => { try { return item ? filenames(item).join('\n') : '' } catch { return '' } }, [item])
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const media = useMedia(useMemo(() => item && files ? [item] : [], [files]))
  const back = side === 'back'
  // A lista só muda quando os arquivos mudam: digitar não interrompe o áudio que está tocando.
  const names = (back ? card?.soundsBack : card?.soundsFront)?.join('\n') ?? ''
  const audio = useAudioQueue(useMemo(() => names ? names.split('\n') : [], [names]), media.assets, false)
  return <div className="kc-preview">
    <div className="kc-row">
      <SegmentedControl label="Lado do card" value={side} onChange={setSide}
        options={[{ value: 'front', label: 'Frente' }, { value: 'back', label: 'Verso' }]} />
      <SegmentedControl label="Tema da prévia" value={theme} onChange={setTheme}
        options={[{ value: 'light', icon: 'sun', ariaLabel: 'Prévia no claro' }, { value: 'dark', icon: 'moon', ariaLabel: 'Prévia no escuro' }]} />
    </div>
    {ords.length > 1 && focus?.ord === undefined && <Select aria-label="Card da prévia" value={ord} onChange={e => setPicked(+e.target.value)}>
      {ords.map(n => <option key={n} value={n}>{cloze ? 'Lacuna ' + (n + 1) : draft.type.templates.find(t => t.ord === n)?.name}</option>)}
    </Select>}
    {/* Sem animação: o texto muda enquanto a pessoa digita, e o card não pode piscar a cada pausa. */}
    <div className="kc-paper" data-ds-theme={theme} data-ds-motion="off">
      {!item ? <p>{cloze ? 'Marque uma lacuna para ver o card.' : 'O card aparece aqui quando a frente tiver texto.'}</p>
        : !card ? <ErrorState title="Não foi possível abrir o modelo" hint={'Cada seção {{#Campo}} do modelo precisa do seu {{/Campo}}.'} />
        : <CardStage key={draft.type.id} item={item} html={back ? card.htmlBack : card.htmlFront} lang={card.lang} assets={media.assets} back={back}
            onAnswer={nothing} onReplay={audio.play} onReveal={nothing} />}
    </div>
    {/* Antes de os arquivos baixarem, o toque em Ouvir não faria nada. */}
    {media.ready && <AudioBar queue={audio} />}
    {media.missing && <Button icon="refresh" variant="ghost" onClick={media.retry}>Recarregar mídias ausentes</Button>}
  </div>
}
