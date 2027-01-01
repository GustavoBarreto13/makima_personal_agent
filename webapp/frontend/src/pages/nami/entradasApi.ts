// Entradas da Nami: boletos do e-mail, conta que chegou e importação de fatura/extrato (spec 092, US 2, 9 e 11).
// Fica fora do namiApi.ts para não disputar o arquivo com as outras frentes. Os textos vêm de fora: são só dado.

import { saveFile, type Saved } from '../../native/files'
import { api, authFetch, errorFromResponse } from '../../lib/api'

export interface Boleto {
  id: string
  cobrador: string | null
  valor: number | null
  vencimento: string | null
  /** 'duvida' é tratado como saúde: o PDF não sai da Makima. */
  saude: 'sim' | 'nao' | 'duvida'
  conta_fixa: { id: string; name: string } | null
  tem_pdf: boolean
  /** Uma linha pronta sobre onde o PDF está (ou por que não vai ao Drive). */
  aviso: string | null
}

export type BoletoPatch = Partial<Pick<Boleto, 'cobrador' | 'valor' | 'vencimento' | 'saude'>>

export interface Entradas {
  boletos: Boleto[]
  boletos_total: number
  drive_ligado: boolean
  /** Contas fixas que ganharam o valor deste mês, com o recibo para voltar atrás. */
  contas: { name: string; valor: number; mes: string; undo_token: string }[]
}

export interface ImportResult {
  novas: number
  talvez: number
  ja_estavam: number
  /** Linhas que não entram, e quantas por motivo: nada some sem dizer. */
  fora: number
  fora_motivos: Partial<Record<'fatura' | 'no_saldo' | 'propria' | 'saldo' | 'futura' | 'registrada' | 'ilegivel', number>>
  /** Pagamentos da fatura: entram direto, como transferência. `conta`: de onde saiu; `abateu`: quanto a dívida do cartão caiu. */
  pagamentos: { quantos: number; total: number; conta: string | null; abateu: number }
  /** Compras que vieram do e-mail e passam a ter o valor que o banco cobrou (compra internacional). */
  corrigidas: { nome: string | null; antes: number; depois: number }[]
  amostra: { nome: string | null; valor: number; data: string; kind: 'gasto' | 'entrada' | 'estorno' }[]
  /** Vem quando a leitura merece uma conferida: a soma não bateu, ou a IA leu sem um total para comparar. */
  aviso: string | null
  undo_token: string | null
}

const BASE = '/api/finances'

export const entradasApi = {
  get: (): Promise<Entradas> => api.get(`${BASE}/entradas?limit=1`),
  editBoleto: (id: string, body: BoletoPatch): Promise<{ item: Boleto; antes: BoletoPatch }> => api.patch(`${BASE}/boletos/${id}`, body),
  acceptBoleto: (id: string): Promise<{ message: string; undo_id: string }> => api.post(`${BASE}/boletos/${id}/accept`, {}),
  ignoreBoleto: (id: string): Promise<{ undo_id: string }> => api.post(`${BASE}/boletos/${id}/ignore`, {}),
  undoBoleto: (undo_token: string): Promise<{ changed: boolean }> => api.post(`${BASE}/boletos/undo`, { undo_token }),
  /** Os que já foram aceitos e ainda não venceram há muito, os mais próximos primeiro. */
  savedBoletos: (): Promise<{ items: Boleto[] }> => api.get(`${BASE}/boletos?limit=3`),
  /** Baixa pelo mesmo caminho autenticado do resto: um link comum não levaria o login do app no celular. */
  downloadPdf: async (id: string): Promise<Saved> => {
    const res = await authFetch(`${BASE}/boletos/${id}/pdf`)
    if (!res.ok) throw await errorFromResponse(res)
    return saveFile(new File([await res.blob()], 'boleto.pdf', { type: 'application/pdf' }))
  },
  /** Valor de conta, importação ou "ignorar as antigas". */
  undo: (undo_token: string): Promise<{ changed: boolean; message: string }> => api.post(`${BASE}/entradas/undo`, { undo_token }),
  ignoreOld: (antes_de: string): Promise<{ ignored: number; undo_token: string | null }> => api.post(`${BASE}/inbox/ignore-old`, { antes_de }),

  /** `gravar: false` só mostra o que aconteceria. O arquivo vai de novo na confirmação: nada fica guardado no meio. */
  importar: async (file: File, source: { account_id?: string; card_id?: string }, gravar: boolean): Promise<ImportResult> => {
    const form = new FormData()
    form.append('arquivo', file)
    Object.entries(source).forEach(([k, v]) => v && form.append(k, v))
    form.append('gravar', String(gravar))
    const res = await authFetch(`${BASE}/importar`, { method: 'POST', body: form })
    if (!res.ok) throw await errorFromResponse(res)
    return res.json() as Promise<ImportResult>
  },
}
