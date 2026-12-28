// De onde vem uma imagem (spec 102). O design/ não chama a rede: quem sabe buscar uma imagem guardada no aparelho, ou uma
// que precisa de login, se registra aqui. Sem ninguém registrado (o site), a imagem vem do endereço, como sempre.

import { useEffect, useState } from 'react'

export interface ImageSource {
  /** Esta imagem precisa passar por `find` antes de tentar o endereço? */
  first: (url: string) => boolean
  find: (url: string) => Promise<string | null>
}
let source: ImageSource | null = null
export function setImageSource(next: ImageSource | null): void { source = next }

/**
 * Endereço que a tag `<img>` deve usar.
 *
 * @param url - Endereço original.
 * @param broken - O endereço original já falhou (sem internet, por exemplo).
 * @returns O endereço; `undefined` enquanto procura; `null` se não há como mostrar.
 */
export function useImageSource(url: string | null | undefined, broken = false): string | null | undefined {
  const search = !!url && !!source && (broken || source.first(url))
  const [found, setFound] = useState<{ url: string; src: string | null }>()
  useEffect(() => {
    if (!search || !url) return
    let live = true
    source!.find(url).then((src) => { if (live) setFound({ url, src }) }, () => { if (live) setFound({ url, src: null }) })
    return () => { live = false }
  }, [search, url])
  if (!url) return null
  if (!search) return broken ? null : url
  return found?.url === url ? found.src : undefined
}
