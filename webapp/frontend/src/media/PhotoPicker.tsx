// Escolher fotos (spec 099, história 8): galeria ou câmera, até 10, com prévia e ordem antes de qualquer envio.

import { useEffect, useRef, useState } from 'react'
import { Button, IconButton, Modal, toast } from '../design'
import { isNativeApp } from '../native/nativeAuth'
import { pickFromGallery } from '../native/files'
import './media.css'

export const MAX_PHOTOS = 10
const TYPES = 'image/jpeg,image/png,image/webp,image/heic,image/heif,image/avif'

/** Os dois caminhos, iguais em todo formulário que aceita foto. A câmera só aparece onde ela existe. */
export function PhotoButtons({ max = 1, onFiles, disabled, label = 'Galeria', size }: {
  max?: number; onFiles: (files: File[]) => void; disabled?: boolean; label?: string; size?: 'sm'
}) {
  const gallery = useRef<HTMLInputElement>(null)
  const camera = useRef<HTMLInputElement>(null)
  const touch = window.matchMedia?.('(pointer: coarse)').matches ?? false
  const take = (files: File[]) => {
    if (files.length > max) toast(max === 1 ? 'Fiquei com a primeira foto.' : `Fiquei com as ${max} primeiras.`)
    if (files.length) onFiles(files.slice(0, max))
  }
  const open = async () => {
    if (!isNativeApp()) { gallery.current?.click(); return }
    try { take(await pickFromGallery(max)) } catch { gallery.current?.click() /* app antigo, sem o seletor novo */ }
  }
  const input = (ref: typeof gallery, name: string, capture?: 'environment') => (
    // Na câmera tem de ser `image/*`: com a lista de formatos, o app Android abre o seletor de arquivos no lugar dela.
    <input ref={ref} type="file" accept={capture ? 'image/*' : TYPES} multiple={!capture && max > 1} capture={capture} hidden aria-label={name}
      onChange={(e) => { take([...(e.target.files ?? [])]); e.target.value = '' }} />
  )
  return (
    <>
      {input(gallery, 'Escolher foto')}
      {input(camera, 'Tirar foto', 'environment')}
      <Button size={size} icon="image" disabled={disabled} onClick={() => void open()}>{label}</Button>
      {touch && <Button size={size} icon="camera" disabled={disabled} onClick={() => camera.current?.click()}>Câmera</Button>}
    </>
  )
}

/** Fileira das fotos escolhidas, com ordem e retirada. */
export function PhotoStrip({ files, onChange }: { files: File[]; onChange: (files: File[]) => void }) {
  const [urls, setUrls] = useState<string[]>([])
  useEffect(() => {
    const made = files.map((f) => URL.createObjectURL(f))
    setUrls(made)
    return () => made.forEach((u) => URL.revokeObjectURL(u))
  }, [files])
  if (!files.length) return null
  const swap = (i: number) => { const next = [...files]; [next[i - 1], next[i]] = [next[i], next[i - 1]]; onChange(next) }
  return (
    <ol className="md-strip" aria-label="Fotos escolhidas">
      {files.map((_, i) => (
        <li key={urls[i] ?? i}>
          {urls[i] && <img src={urls[i]} alt={`Foto ${i + 1}`} />}
          <span>
            {i > 0 && <IconButton icon="left" label={`Mover a foto ${i + 1} para antes`} onClick={() => swap(i)} />}
            <IconButton icon="close" label={`Tirar a foto ${i + 1}`} onClick={() => { onChange(files.filter((_, n) => n !== i)); toast('Foto retirada', { undo: () => onChange(files) }) }} />
          </span>
        </li>
      ))}
    </ol>
  )
}

/** Tela de escolher várias. Quem chama diz o que acontece com elas (`action` é o destino, no botão). */
export function PhotoPicker({ action, max = MAX_PHOTOS, onDone, onClose }: { action: string; max?: number; onDone: (files: File[]) => void; onClose: () => void }) {
  const [files, setFiles] = useState<File[]>([])
  return (
    <Modal title="Fotos" onClose={onClose} footer={<>
      <Button variant="ghost" onClick={onClose}>Cancelar</Button>
      <Button variant="primary" disabled={!files.length} onClick={() => onDone(files)}>{action}</Button>
    </>}>
      <div className="md-pick">
        <PhotoStrip files={files} onChange={setFiles} />
        {files.length < max && <div className="md-row"><PhotoButtons max={max - files.length} onFiles={(more) => setFiles([...files, ...more])} /></div>}
        <p className="md-hint">{files.length ? 'Nada foi enviado ainda.' : `Até ${max} fotos. O local gravado pela câmera sai antes do envio.`}</p>
      </div>
    </Modal>
  )
}
