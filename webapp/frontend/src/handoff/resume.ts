// Continuar do mesmo ponto em outro aparelho (spec 103, história 1): guardar onde a pessoa parou e buscar o ponto do outro.

import { api } from '../lib/api'

export type ResumeKind = 'note' | 'chat'
/** Nota: letra do topo e um trecho. Conversa: mensagem do topo; `end` = a pessoa já estava no fim. */
export interface Position { pos?: number; snippet?: string; message_id?: number; end?: boolean }
export interface ResumePoint { position: Position; device_name: string; updated_at: string }

const BASE = '/api/devices/resume'

export const resumeApi = {
  /** `null` quando o ponto é deste aparelho ou não existe. */
  get: (kind: ResumeKind, ref: string) => api.get<ResumePoint | null>(`${BASE}?${new URLSearchParams({ kind, ref })}`),
  put: (kind: ResumeKind, ref: string, position: Position) => api.put(BASE, { kind, ref, position }),
}

/** Os dois pontos são, para quem lê, o mesmo lugar? Nota: menos de 200 letras de diferença. */
export function samePlace(a: Position, b: Position | null): boolean {
  if (a.end) return true // já tinha lido tudo: não há para onde voltar
  if (!b) return false
  if (a.message_id !== undefined) return a.message_id === b.message_id
  return Math.abs((a.pos ?? 0) - (b.pos ?? 0)) < 200
}

/** Trecho curto a partir de uma letra do texto, sem marcas de Markdown, para a pessoa reconhecer o lugar. */
export function snippetAt(text: string, pos: number): string {
  const line = text.slice(pos, pos + 400).split('\n').map((l) => l.replace(/!?\[\[|\]\]|[#>*_`~]/g, '').replace(/^\s*[-+]\s/, '').trim()).find((l) => l.length > 2) ?? ''
  return line.length > 60 ? `${line.slice(0, 60).trimEnd()}…` : line
}
