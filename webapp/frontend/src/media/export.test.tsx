// @vitest-environment jsdom
// Diário e saúde não saem sem confirmação, e a planilha leva só o que está na tela, sem virar fórmula.
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const files = vi.hoisted(() => ({ saveFile: vi.fn(async () => ({})), shareFiles: vi.fn(), printHtml: vi.fn(), canShareFiles: () => true }))
vi.mock('../native/files', () => files)

import { ConfirmHost } from '../design'
import { defineCollection } from '../design/core/collection'
import { mockLayoutApis, mockMatchMedia } from '../design/test-utils'
import { listCsv } from './csv'
import { ExportMenu } from './ExportMenu'
import { closeExport, openExport, textFormats } from './exportStore'

beforeEach(() => { mockMatchMedia(false); mockLayoutApis() })
afterEach(() => { closeExport(); cleanup(); vi.clearAllMocks() })

it('diário pede confirmação a cada vez', async () => {
  render(<><ExportMenu /><ConfirmHost /></>)
  openExport({ title: 'Carta', sensitive: 'diário', formats: textFormats('Carta', () => 'oi').slice(1) })
  fireEvent.click(await screen.findByRole('button', { name: 'Compartilhar' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Manter aqui' }))
  await waitFor(() => expect(screen.queryByRole('button', { name: 'Manter aqui' })).toBeNull())
  expect(files.shareFiles).not.toHaveBeenCalled()
})

it('monta a planilha pelo esquema da lista', () => {
  const schema = defineCollection<{ n: string; v: number; ok: boolean }>({
    scope: 'x:y', search: (i) => [i.n], groups: [], sorts: [{ id: 'v', label: 'Valor', value: (i) => i.v }],
    facets: [{ kind: 'flag', id: 'ok', label: 'Paga', get: (i) => i.ok }],
  })
  expect(listCsv(schema, [{ n: '=soma; "x"', v: 1.5, ok: true }])).toBe('\uFEFFNome;Paga;Valor\r\n"\'=soma; ""x""";Sim;1,5\r\n')
})
