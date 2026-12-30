// @vitest-environment jsdom
// A Central de Avisos de ponta a ponta no jsdom: o shell de verdade, com a API simulada (spec 078).
// Cobre: lista agrupada, abrir (marca lida e mostra o texto), arquivar com Desfazer, filtro por agente,
// newsletter (imagens bloqueadas, descadastrar), canais e o sino com contador.

import { ShellRouter } from '../../design/test-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'

const api = vi.hoisted(() => ({
  list: vi.fn(), unreadCount: vi.fn(), get: vi.fn(), setState: vi.fn(), bulk: vi.fn(), prefs: vi.fn(), setChannels: vi.fn(),
  senders: vi.fn(), hideSender: vi.fn(), unhideSender: vi.fn(), unsubscribe: vi.fn(), devicePrefs: vi.fn(), setDevicePrefs: vi.fn(),
}))
vi.mock('./notificationsApi', () => ({ avisosApi: api, AVISOS_CHANGED: 'avisos:changed', notifyChanged: vi.fn() }))

import { AvisosShell } from './AvisosShell'
import { NotificationBell } from './components/NotificationBell'

const now = new Date().toISOString()
const base = {
  kind_label: 'Digest da Kaguya', body_format: 'telegram_html' as const, link: 'makima://kaguya', sender_id: null,
  created_at: now, read_at: null, archived_at: null, read: false, archived: false,
}
const DIGEST = { ...base, id: 1, kind: 'kaguya_digest', agent: 'kaguya', title: 'Kaguya · Seu dia', summary: '3 vencidas e 2 para hoje' }
const NEWS = {
  ...base, id: 2, kind: 'newsletter', kind_label: 'Newsletters', agent: 'lucy', title: 'Edição 42', summary: 'Resumo da edição.',
  body_format: 'html' as const, link: null, sender_id: 9,
}
const FULL_DIGEST = { ...DIGEST, body: '<b>KAGUYA</b>\nBom dia' }
const FULL_NEWS = { ...NEWS, body: '<p>Texto da newsletter</p><img data-src="https://x/a.jpg" alt="capa">' }

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => {
  Object.values(api).forEach((m) => m.mockReset())
  // Os que esperam resposta vêm de um pedido à parte (spec 100): aqui, nenhum.
  api.list.mockImplementation(async (_view: string, opts?: { state?: string }) => ({ items: opts?.state ? [] : [DIGEST, NEWS], next_cursor: null }))
  api.devicePrefs.mockRejectedValue(new Error('site'))
  api.unreadCount.mockResolvedValue({ total: 2, by_agent: { kaguya: 1, lucy: 1 }, newsletters: 4 })
  api.get.mockImplementation(async (id: number) => (id === 2 ? FULL_NEWS : FULL_DIGEST))
  api.setState.mockResolvedValue({})
  api.bulk.mockResolvedValue({ ids: [], count: 0 })
  api.prefs.mockResolvedValue({
    channels: ['push', 'whatsapp', 'discord', 'telegram'],
    kinds: [{ kind: 'kaguya_digest', agent: 'kaguya', label: 'Digest da Kaguya', description: 'Resumo das 07:00.', long: true, channels: ['discord'], customized: false }],
  })
  api.setChannels.mockResolvedValue({ kind: 'kaguya_digest', channels: [] })
  api.senders.mockResolvedValue({ senders: [] })
  window.location.hash = ''
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); setMockWidth(1200) })

const open = (hash = '') => {
  window.location.hash = hash
  const user = userEvent.setup()
  render(<ShellRouter base="/avisos"><AvisosShell /></ShellRouter>)
  return user
}

describe('lista', () => {
  it('mostra os avisos do dia com agente, resumo e não lida', async () => {
    open()
    expect(await screen.findByText('Kaguya · Seu dia')).toBeTruthy()
    expect(screen.getByText('3 vencidas e 2 para hoje')).toBeTruthy()
    expect(screen.getByText('Hoje')).toBeTruthy()
    expect(screen.getAllByRole('img', { name: 'Não lida' })).toHaveLength(2)
    expect(api.list).toHaveBeenCalledWith('notifications', { group: true, read: false })
  })

  it('lista vazia mostra o estado "Tudo lido"', async () => {
    api.list.mockResolvedValue({ items: [], next_cursor: null })
    open()
    expect(await screen.findByText('Tudo lido')).toBeTruthy()
  })

  it('erro de rede mostra "tentar de novo" e recarrega', async () => {
    api.list.mockRejectedValueOnce(new Error('x')).mockRejectedValueOnce(new Error('x'))
    const user = open()
    await user.click(await screen.findByRole('button', { name: 'Tentar de novo' }))
    expect(await screen.findByText('Kaguya · Seu dia')).toBeTruthy()
  })

  it('junta avisos do mesmo assunto e destaca o que espera resposta (spec 100)', async () => {
    const older = { ...DIGEST, id: 3, title: 'Tarefa · 10h', subject: 'task:7' }
    const newest = { ...older, id: 9, title: 'Tarefa · 11h', more: 1 }
    const waiting = { ...DIGEST, id: 5, title: 'Compra para conferir', decision: true }
    api.list.mockImplementation(async (_view: string, o: { state?: string; subject?: string }) => ({
      items: o.state ? [waiting] : o.subject ? [newest, older] : [newest, waiting], next_cursor: null,
    }))
    const user = open()
    expect(await screen.findByText('Esperando você')).toBeTruthy()
    expect(screen.getAllByText('Compra para conferir')).toHaveLength(1)
    expect(screen.queryByText('Tarefa · 10h')).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Mais 1 sobre isto' }))
    expect(await screen.findByText('Tarefa · 10h')).toBeTruthy()
  })

  it('filtra por agente', async () => {
    const user = open()
    await screen.findByText('Kaguya · Seu dia')
    await user.click(screen.getByRole('button', { name: 'Filtros' }))
    await user.click(screen.getByRole('checkbox', { name: 'Lucy 1' }))
    expect(screen.queryByText('Kaguya · Seu dia')).toBeNull()
    expect(screen.getByText('Edição 42')).toBeTruthy()
    // Limpar tem volta.
    await user.click(screen.getByRole('button', { name: 'Limpar' }))
    expect(screen.getByText('Kaguya · Seu dia')).toBeTruthy()
    await user.click(screen.getByRole('button', { name: /Desfazer/ }))
    expect(screen.queryByText('Kaguya · Seu dia')).toBeNull()
  })
})

describe('separação Notificações × Newsletters', () => {
  it('Notificações e Newsletters têm contadores próprios na navegação', async () => {
    open()
    await screen.findByText('Kaguya · Seu dia')
    expect(await screen.findAllByText('4')).not.toHaveLength(0)
  })

  it('trocar para Lidas pede só as lidas ao servidor e muda o endereço', async () => {
    const user = open()
    await screen.findByText('Kaguya · Seu dia')
    await user.click(screen.getByRole('button', { name: 'Lidas' }))
    await waitFor(() => expect(api.list).toHaveBeenCalledWith('notifications', { group: true, read: true }))
    expect(window.location.hash).toBe('#notificacoes/lidas')
  })

  it('aba Newsletters pede só newsletters (não lidas por padrão)', async () => {
    open('#newsletters')
    await waitFor(() => expect(api.list).toHaveBeenCalledWith('newsletters', { read: false }))
  })

  it('Arquivadas não tem filtro de leitura', async () => {
    open('#arquivadas')
    await waitFor(() => expect(api.list).toHaveBeenCalledWith('archived', {}))
    expect(screen.queryByRole('button', { name: 'Lidas' })).toBeNull()
  })

  it('link curto de uma newsletter troca para a aba Newsletters', async () => {
    open('#ler/2')
    expect(await screen.findByRole('article', { name: 'Edição 42' })).toBeTruthy()
    await waitFor(() => expect(window.location.hash).toBe('#newsletters/ler/2'))
  })

  it('links antigos #nao-lidas e #todas abrem Notificações', async () => {
    open('#todas')
    await waitFor(() => expect(api.list).toHaveBeenCalledWith('notifications', { group: true, read: false }))
  })
})

describe('leitura', () => {
  it('abrir mostra o texto inteiro e marca como lida', async () => {
    const user = open()
    await user.click(await screen.findByText('Kaguya · Seu dia'))
    const article = await screen.findByRole('article', { name: 'Kaguya · Seu dia' })
    expect(within(article).getByText(/Bom dia/)).toBeTruthy()
    await waitFor(() => expect(api.setState).toHaveBeenCalledWith(1, { read: true }))
    expect(window.location.hash).toBe('#notificacoes/ler/1')
  })

  it('link curto #ler/<id> abre direto no aviso', async () => {
    open('#ler/2')
    expect(await screen.findByRole('article', { name: 'Edição 42' })).toBeTruthy()
    expect(api.get).toHaveBeenCalledWith(2)
  })

  it('newsletter começa com as imagens bloqueadas e libera sob demanda', async () => {
    const user = open('#newsletters/ler/2')
    const article = await screen.findByRole('article', { name: 'Edição 42' })
    // O cabeçalho pode exibir o retrato local da Lucy mesmo com as imagens do e-mail bloqueadas.
    const body = within(article).getByText('Texto da newsletter').parentElement!
    expect(body.querySelector('img[data-src="https://x/a.jpg"]')).toBeTruthy()
    expect(body.querySelector('img[src]')).toBeNull()
    await user.click(within(article).getByRole('button', { name: /Carregar imagens/ }))
    expect(body.querySelector('img[src="https://x/a.jpg"]')).not.toBeNull()
  })

  it('"Abrir no Kaguya" só aparece quando o aviso aponta para o app', async () => {
    open('#ler/1')
    expect(await screen.findByRole('button', { name: /Abrir no Kaguya/ })).toBeTruthy()
    cleanup()
    open('#ler/2')
    await screen.findByRole('article', { name: 'Edição 42' })
    expect(screen.queryByRole('button', { name: /Abrir no/ })).toBeNull()
  })
})

describe('ações', () => {
  it('arquivar tira da lista e oferece Desfazer', async () => {
    const user = open()
    await screen.findByText('Kaguya · Seu dia')
    const row = screen.getByText('Kaguya · Seu dia').closest('li') as HTMLElement
    await user.click(within(row).getByRole('button', { name: 'Arquivar' }))
    await waitFor(() => expect(api.setState).toHaveBeenCalledWith(1, { archived: true }))
    expect(screen.queryByText('Kaguya · Seu dia')).toBeNull()
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.setState).toHaveBeenCalledWith(1, { archived: false }))
  })

  it('marcar como lida pelo botão da linha', async () => {
    const user = open()
    await screen.findByText('Kaguya · Seu dia')
    const row = screen.getByText('Kaguya · Seu dia').closest('li') as HTMLElement
    await user.click(within(row).getByRole('button', { name: 'Marcar como lida' }))
    await waitFor(() => expect(api.setState).toHaveBeenCalledWith(1, { read: true }))
    expect(within(row).getByRole('button', { name: 'Marcar como não lida' })).toBeTruthy()
  })

  it('marcar tudo como lido (ação principal) oferece Desfazer pelos ids afetados', async () => {
    api.bulk.mockResolvedValueOnce({ ids: [1, 2], count: 2 })
    const user = open()
    await screen.findByText('Kaguya · Seu dia')
    await user.click(screen.getAllByRole('button', { name: 'Marcar tudo como lido' })[0])
    await waitFor(() => expect(api.bulk).toHaveBeenCalledWith({ action: 'read', view: 'notifications' }))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.bulk).toHaveBeenCalledWith({ action: 'unread', ids: [1, 2] }))
  })

  it('descadastrar pede confirmação, usa a API e some com as edições do remetente', async () => {
    api.unsubscribe.mockResolvedValue({ action: 'done', message: 'Descadastro enviado ao remetente.' })
    const user = open('#newsletters/ler/2')
    const article = await screen.findByRole('article', { name: 'Edição 42' })
    await user.click(within(article).getByRole('button', { name: 'Descadastrar' }))
    expect(api.unsubscribe).not.toHaveBeenCalled() // antes da confirmação nada acontece
    await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Descadastrar' }))
    await waitFor(() => expect(api.unsubscribe).toHaveBeenCalledWith(9))
    expect(await screen.findByText('Descadastro enviado ao remetente.')).toBeTruthy()
  })
})

describe('canais', () => {
  it('lista os tipos com a central sempre ligada e salva a troca de canal', async () => {
    const user = open('#canais')
    expect(await screen.findByText('Digest da Kaguya')).toBeTruthy()
    const central = screen.getByRole('switch', { name: 'Central (sempre ligada)' })
    expect(central.getAttribute('aria-checked')).toBe('true')
    const discord = screen.getByRole('switch', { name: 'Discord para Digest da Kaguya' })
    expect(discord.getAttribute('aria-checked')).toBe('true')
    await user.click(discord)
    await waitFor(() => expect(api.setChannels).toHaveBeenCalledWith('kaguya_digest', []))
  })

  it('falha ao salvar desfaz a troca na tela', async () => {
    api.setChannels.mockRejectedValue(new Error('x'))
    const user = open('#canais')
    const discord = await screen.findByRole('switch', { name: 'Discord para Digest da Kaguya' })
    await user.click(discord)
    await waitFor(() => expect(screen.getByRole('switch', { name: 'Discord para Digest da Kaguya' }).getAttribute('aria-checked')).toBe('true'))
  })
})

describe('sino', () => {
  it('mostra o contador de não lidas', async () => {
    render(<ShellRouter base="/avisos"><NotificationBell /></ShellRouter>)
    expect(await screen.findByRole('button', { name: 'Avisos: 2 não lidos' })).toBeTruthy()
  })

  it('sem não lidas não mostra número e nunca quebra se a API falhar', async () => {
    api.unreadCount.mockRejectedValue(new Error('x'))
    render(<ShellRouter base="/avisos"><NotificationBell /></ShellRouter>)
    expect(await screen.findByRole('button', { name: 'Avisos' })).toBeTruthy()
  })
})
