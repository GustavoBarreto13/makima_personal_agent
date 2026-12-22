import { useCallback, useEffect, useRef, useState } from 'react'
import { Button, Icon, IconButton, Menu, toast } from '../../../design'
import { mediaIn, spoken, speechLangs, type FieldMedia, type SpeechLang } from './core/fieldMedia'
import { load } from './media'
import { solo } from './solo'
import type { Working } from './uploads'
import { MAX_RECORDING_MS, type useFieldMedia } from './useFieldMedia'

type Media = ReturnType<typeof useFieldMedia>
const languages: Record<SpeechLang, string> = { ja: 'japonês', en: 'inglês', pt: 'português' }

function Sound({ name, label, field }: { name: string; label: string; field: string }) {
  const [playing, setPlaying] = useState(false)
  const player = useRef<HTMLAudioElement>(undefined)
  const file = useRef<Promise<string>>(undefined)
  const stop = useCallback(() => {
    player.current?.pause()
    player.current = undefined
    setPlaying(false)
  }, [])
  useEffect(() => stop, [stop])
  async function play() {
    solo(stop)
    const audio = new Audio()
    player.current = audio
    setPlaying(true)
    try {
      file.current ??= load(name).catch(err => { file.current = undefined; throw err })
      audio.src = await file.current
      if (player.current !== audio) return
      audio.onended = stop
      await audio.play()
    } catch (err) {
      if (player.current !== audio) return
      stop()
      toast(err instanceof DOMException && err.name === 'NotAllowedError' ? 'Toque de novo para ouvir.' : 'Este áudio não abriu. Tente de novo em instantes.')
    }
  }
  return <Button size="sm" icon={playing ? 'pause' : 'volume'} aria-label={`${playing ? 'Parar' : 'Ouvir'} ${label.toLowerCase()} de ${field}`}
    onClick={() => playing ? stop() : void play()}>{label}</Button>
}

function Picture({ name, label }: { name: string; label: string }) {
  const [src, setSrc] = useState<string>()
  useEffect(() => {
    let live = true
    load(name).then(url => { if (live) setSrc(url) }, () => {}) // sem miniatura, fica o ícone com o rótulo
    return () => { live = false }
  }, [name])
  return <span className="kc-thumb">{src ? <img src={src} alt="" /> : <Icon name="camera" size={16} />}{label}</span>
}

function Clock({ since }: { since: number }) {
  const [now, setNow] = useState(since)
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 500)
    return () => clearInterval(timer)
  }, [])
  const time = (ms: number) => { const s = Math.max(0, Math.floor(ms / 1000)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0') }
  return <span role="timer">{time(now - since)} de {time(MAX_RECORDING_MS)}</span>
}

function Progress({ working }: { working: Working }) {
  return <div className="kc-same">
    <Icon name={working.since ? 'mic' : 'upload'} size={16} />
    <p><span role="status">{working.text}</span> {working.since && <Clock since={working.since} />}</p>
    {working.finish && <Button size="sm" variant="primary" icon="check" autoFocus onClick={working.finish}>Parar e guardar</Button>}
    {working.cancel && <Button size="sm" variant="ghost" onClick={working.cancel}>Cancelar</Button>}
  </div>
}

/** Botão único de mídia do campo; as opções só aparecem no toque. */
export function MediaMenu({ field, text, lang, disabled, media }: { field: string; text: string; lang: string | null; disabled: boolean; media: Media }) {
  const [open, setOpen] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const words = open ? spoken(text) : ''
  const langs = speechLangs(words, lang)
  return <>
    <Button size="sm" variant="ghost" icon="add" aria-label={'Mídia de ' + field} aria-haspopup="menu" aria-expanded={open} disabled={disabled}
      onClick={() => setOpen(old => !old)}>Mídia</Button>
    <input ref={input} type="file" accept="image/*,audio/*" hidden aria-label={'Arquivo para ' + field}
      onChange={e => { const files = [...e.target.files ?? []]; e.target.value = ''; void media.send(field, files) }} />
    {open && <Menu label={'Mídia de ' + field} onClose={() => setOpen(false)} items={[
      { id: 'file', label: 'Escolher arquivo', onSelect: () => input.current?.click() },
      { id: 'mic', label: 'Gravar áudio', onSelect: () => void media.record(field) },
      ...words ? langs.map(id => ({ id, label: 'Gerar áudio em ' + languages[id], onSelect: () => media.speak(field, id) }))
        : [{ id: 'tts', label: 'Gerar áudio (escreva antes)', disabled: true, onSelect: () => {} }],
    ]} />}
  </>
}

/**
 * O botão tocado some quando a tarefa muda. Sem isto o foco cairia no início da página: ele fica no andamento e, no
 * fim, vai para o botão Mídia do campo.
 */
function useKeptFocus(busy: boolean, disabled: boolean) {
  const area = useRef<HTMLDivElement>(null)
  const inside = useRef(false)
  useEffect(() => {
    if (!inside.current || !area.current) return
    const active = document.activeElement
    if (active && active !== document.body && active !== area.current) { inside.current = area.current.contains(active); return }
    if (busy) return area.current.focus()
    if (disabled) return
    inside.current = false
    area.current.closest('.kc-field')?.querySelector<HTMLElement>('[aria-haspopup]')?.focus()
  })
  const enter = () => { inside.current = true }
  return { ref: area, tabIndex: -1, onFocus: enter, onClick: enter } // no Safari, tocar em um botão não dá foco a ele
}

/** Mídias do campo, a tarefa em andamento e os arquivos que não chegaram ao servidor. */
export function MediaList({ field, text, disabled, media, onRemove }: {
  field: string; text: string; disabled: boolean; media: Media; onRemove: (item: FieldMedia) => void
}) {
  const working = media.working && media.at(media.working.field) === field ? media.working : undefined
  const failed = media.failed.filter(f => media.at(f.job.field) === field)
  const focus = useKeptFocus(!!working || failed.length > 0, disabled)
  const count = { image: 0, audio: 0 }
  const items = mediaIn(text).map(item => ({ ...item, label: (item.kind === 'image' ? 'Imagem ' : 'Áudio ') + ++count[item.kind] }))
  return <>
    {items.length > 0 && <ul className="kc-media" aria-label={'Mídia de ' + field}>
      {items.map(item => <li key={item.label + item.name}>
        {item.kind === 'image' ? <Picture name={item.name} label={item.label} /> : <Sound name={item.name} label={item.label} field={field} />}
        <IconButton icon="close" size={14} label={`Remover ${item.label.toLowerCase()} de ${field}`} disabled={disabled} onClick={() => onRemove(item)} />
      </li>)}
    </ul>}
    <div className="kc-tasks" {...focus}>
      {working && <Progress working={working} />}
      {failed.map((item, i) => { const send = item.label ?? 'Tentar de novo'; return <div className="kc-same" role="alert" key={i}>
        <Icon name="info" size={16} /><p>{item.text}{item.blocking && ` Ele ainda não foi enviado: toque em “${send}” ou “Dispensar” antes de salvar.`}</p>
        <Button size="sm" icon={item.label ? 'upload' : 'refresh'} disabled={disabled} onClick={() => media.retry(item)}>{send}</Button>
        <Button size="sm" variant="ghost" disabled={disabled} onClick={() => media.dismiss(item)}>Dispensar</Button>
      </div> })}
    </div>
  </>
}
