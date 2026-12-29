// @vitest-environment jsdom
// A foto sai sem o local da câmera; se não der para limpar, não sai.
import { afterEach, expect, it, vi } from 'vitest'
import { cleanImage } from './prepareImage'

afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks() })
// Começo de um JPEG de câmera: os dados com o local vêm logo depois.
const photo = () => new File(['\xff\xd8\xff\xe1 Exif GPSLatitude -22.9'], 'IMG_1.jpg', { type: 'image/jpeg' })

it('manda uma cópia redesenhada, nunca a original', async () => {
  vi.stubGlobal('createImageBitmap', async () => ({ width: 5120, height: 2560, close: () => {} }))
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({ fillRect() {}, drawImage() {} } as never)
  let size: number[] = []
  vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation(function (this: HTMLCanvasElement, done) { size = [this.width, this.height]; done(new Blob(['pontos'])) })
  const out = await cleanImage(photo())
  expect(await out.text()).toBe('pontos')
  expect(out.name).toBe('IMG_1.jpg')
  expect(size).toEqual([2560, 1280])
})

it('se não der para redesenhar, recusa em vez de mandar a original', async () => {
  vi.stubGlobal('createImageBitmap', async () => { throw new Error('formato') })
  await expect(cleanImage(photo())).rejects.toThrow('Não consegui preparar')
})

it('foto da galeria do app sem formato no endereço ainda conta como foto, e passa pela limpeza', async () => {
  vi.resetModules()
  vi.doMock('@capacitor/core', () => ({
    Capacitor: { convertFileSrc: (u: string) => u, isNativePlatform: () => true },
    registerPlugin: () => ({ pickImages: async () => ({ uris: ['a', 'b'], types: ['image/webp', ''] }) }),
  }))
  vi.stubGlobal('fetch', async () => ({ blob: async () => new Blob(['x']) }))
  const { pickFromGallery } = await import('../native/files')
  expect((await pickFromGallery(2)).map((f) => f.type)).toEqual(['image/webp', 'image/jpeg'])
})
