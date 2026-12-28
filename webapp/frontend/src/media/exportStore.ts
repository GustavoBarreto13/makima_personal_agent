// Pedido de exportação aberto (spec 099, história 9). Qualquer tela chama `openExport`; a janela é uma só, em ExportMenu.

import { useSyncExternalStore } from 'react'

export interface ExportFormat {
  id: string
  label: string
  /** Arquivos prontos para salvar ou compartilhar. */
  files?: () => File[] | Promise<File[]>
  /** Conteúdo em Markdown, para a impressão do sistema (que salva em PDF). */
  print?: () => string | Promise<string>
}
export interface ExportJob {
  /** O que está saindo, no título e no nome do PDF: "Nota: Ideias da horta". */
  title: string
  /** Assunto protegido: pede confirmação a cada vez. */
  sensitive?: 'diário' | 'saúde'
  formats: ExportFormat[]
}

let job: ExportJob | null = null
const listeners = new Set<() => void>()
const set = (next: ExportJob | null) => { job = next; listeners.forEach((l) => l()) }

export const openExport = (next: ExportJob): void => set(next)
export const closeExport = (): void => set(null)
export const useExportJob = (): ExportJob | null => useSyncExternalStore((cb) => { listeners.add(cb); return () => { listeners.delete(cb) } }, () => job)

/** Nome de arquivo sem os sinais que o sistema recusa. */
export const fileName = (title: string, ext: string): string => `${title.replace(/[\\/:*?"<>|]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 80) || 'Makima'}.${ext}`
/** Um texto como arquivo. */
export const textFile = (title: string, text: string, ext = 'md'): File => new File([text], fileName(title, ext), { type: ext === 'csv' ? 'text/csv' : 'text/plain' })
/** Os dois formatos de todo texto do app: PDF e texto. */
export const textFormats = (title: string, text: () => string | Promise<string>): ExportFormat[] => [
  { id: 'pdf', label: 'PDF', print: text },
  { id: 'text', label: 'Texto', files: async () => [textFile(title, await text())] },
]
