import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../kurisuApi', () => ({
  kurisuApi: {
    attachmentBlob: vi.fn(),
    uploadAttachment: vi.fn(),
  },
}))
vi.mock('../../../design/headless/toast', () => ({ toast: vi.fn() }))

import { toast } from '../../../design/headless/toast'
import { kurisuApi } from '../kurisuApi'
import { attachmentProblem, MAX_ATTACHMENT_BYTES, openAttachment, sendAttachment } from './attachments'

const png = (name = 'foto.png') => new File([new Uint8Array([137, 80, 78, 71])], name, { type: 'image/png' })

beforeEach(() => {
  vi.clearAllMocks()
  URL.createObjectURL = vi.fn(() => 'blob:fake')
})

describe('attachmentProblem', () => {
  it('aceita imagem e PDF', () => {
    expect(attachmentProblem({ name: 'a.png', type: 'image/png', size: 10 })).toBeNull()
    expect(attachmentProblem({ name: 'a.pdf', type: 'application/pdf', size: 10 })).toBeNull()
  })
  it('recusa vazio, grande demais e tipo não aceito, com o motivo em português', () => {
    expect(attachmentProblem({ name: 'a.png', type: 'image/png', size: 0 })).toMatch(/vazio/)
    expect(attachmentProblem({ name: 'grande.png', type: 'image/png', size: MAX_ATTACHMENT_BYTES + 1 })).toMatch(/20 MB/)
    expect(attachmentProblem({ name: 'x.svg', type: 'image/svg+xml', size: 5 })).toMatch(/não é aceito/)
    expect(attachmentProblem({ name: 'x.exe', type: 'application/x-msdownload', size: 5 })).toMatch(/não é aceito/)
  })
})

describe('sendAttachment', () => {
  it('devolve o caminho do vault quando o servidor guarda', async () => {
    vi.mocked(kurisuApi.uploadAttachment).mockResolvedValue({ id: '1', path: 'anexos/foto.png', mime: 'image/png', size: 4, sha256: 'x', created_at: '' })
    expect(await sendAttachment(png())).toBe('anexos/foto.png')
    expect(toast).not.toHaveBeenCalled()
  })
  it('não envia o que o cliente já sabe que será recusado e avisa', async () => {
    expect(await sendAttachment(new File(['x'], 'a.svg', { type: 'image/svg+xml' }))).toBeNull()
    expect(kurisuApi.uploadAttachment).not.toHaveBeenCalled()
    expect(toast).toHaveBeenCalledWith(expect.stringMatching(/não é aceito/), { tone: 'error' })
  })
  it('mostra a mensagem do servidor quando o envio falha', async () => {
    vi.mocked(kurisuApi.uploadAttachment).mockRejectedValue(new Error('Os anexos ainda não estão configurados.'))
    expect(await sendAttachment(png())).toBeNull()
    expect(toast).toHaveBeenCalledWith('Os anexos ainda não estão configurados.', { tone: 'error' })
  })
})

describe('openAttachment', () => {
  it('baixa uma vez só por caminho (sem diferenciar caixa) e devolve o blob URL', async () => {
    vi.mocked(kurisuApi.attachmentBlob).mockResolvedValue(new Blob(['x'], { type: 'image/png' }))
    const a = await openAttachment('anexos/Cache.png')
    const b = await openAttachment('ANEXOS/cache.PNG')
    expect(a).toEqual({ url: 'blob:fake', mime: 'image/png', name: 'Cache.png' })
    expect(b).toBe(a)
    expect(kurisuApi.attachmentBlob).toHaveBeenCalledTimes(1)
  })
  it('anexo que não abre devolve null e não fica preso no cache', async () => {
    vi.mocked(kurisuApi.attachmentBlob).mockRejectedValueOnce(new Error('404'))
    expect(await openAttachment('anexos/sumiu.png')).toBeNull()
    vi.mocked(kurisuApi.attachmentBlob).mockResolvedValueOnce(new Blob(['x'], { type: 'image/png' }))
    expect(await openAttachment('anexos/sumiu.png')).not.toBeNull()
  })
})
