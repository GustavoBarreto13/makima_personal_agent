// Uma foto guardada nos anexos do Caderno. Baixa com o login do app: um endereço comum de imagem não o levaria.

import { useEffect, useState } from 'react'
import { kurisuApi } from '../pages/kurisu/kurisuApi'
import './media.css'

export function StoredImage({ id, alt }: { id: string; alt: string }) {
  const [url, setUrl] = useState<string | null>('')
  useEffect(() => {
    let made = ''
    let live = true
    kurisuApi.attachmentById(id).then((b) => { if (live) setUrl(made = URL.createObjectURL(b)) }, () => { if (live) setUrl(null) })
    return () => { live = false; if (made) URL.revokeObjectURL(made) }
  }, [id])
  if (url === null) return <span className="md-hint">Foto indisponível</span>
  return url ? <img className="md-thumb" src={url} alt={alt} /> : <span className="md-thumb" aria-hidden="true" />
}
