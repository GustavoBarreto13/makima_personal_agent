// Registro de comandos e buscas da paleta (Ctrl+K). Cada shell registra um provedor
// { commands, search }; a paleta junta todos. Sem shell aberto, busca em todos os provedores.

import { useEffect, useSyncExternalStore } from 'react'

// Ação executável exibida na paleta de comandos (Ctrl+K).
export interface Command {
  id: string
  label: string
  group?: string
  /** Nome de ícone do registro (ui/icons). */
  icon?: string
  /** Atalho exibido (ex.: 'n', 'g h', 'mod+k'). */
  shortcut?: string
  keywords?: string
  run: () => void
}

// Item retornado pela busca de domínio dentro da paleta de comandos.
export interface SearchResult {
  id: string
  label: string
  group: string
  icon?: string
  run: () => void
}

/** Id do item "Buscar “texto” em <agente>", que todo AppShell com busca própria oferece. */
export const AGENT_SEARCH = 'agent-search'

// Provedor registrado por um shell com seus comandos e busca local.
export interface CommandProvider {
  id: string
  commands?: Command[]
  /** Busca por texto (itens do domínio). Deve ser síncrona e barata. */
  search?: (query: string) => SearchResult[]
}

// Lista global de provedores ativos na paleta de comandos.
let providers: CommandProvider[] = []
// Ouvintes inscritos para reagir ao registro ou remoção de provedores.
const listeners = new Set<() => void>()
// Notifica todos os ouvintes após mudança na lista de provedores.
const emit = () => listeners.forEach((l) => l())

// Registra um provedor de comandos (substituindo por ID) e retorna função de limpeza.
export function registerProvider(p: CommandProvider): () => void {
  providers = [...providers.filter((x) => x.id !== p.id), p]
  emit()
  return () => {
    providers = providers.filter((x) => x !== p)
    emit()
  }
}

// Inscreve um ouvinte na store de provedores para o useSyncExternalStore.
const subscribe = (l: () => void) => {
  listeners.add(l)
  return () => listeners.delete(l)
}
// Retorna o snapshot atual de provedores registrados.
const snapshot = () => providers

// Hook reativo que expõe todos os provedores de comandos ativos.
export function useProviders(): CommandProvider[] {
  return useSyncExternalStore(subscribe, snapshot, snapshot)
}

/** Registra um provedor enquanto o componente estiver montado. */
export function useCommandProvider(provider: CommandProvider): void {
  useEffect(() => registerProvider(provider), [provider])
}

/** Tira acentos e maiúsculas, para "japao" achar "Japão". */
export const foldText = (s: string): string => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()

/** Filtra comandos por texto (rótulo + palavras-chave), sem acentos. */
export function filterCommands<T extends Pick<Command, 'label' | 'keywords'>>(commands: T[], query: string): T[] {
  const q = foldText(query.trim())
  if (!q) return commands
  return commands.filter((c) => foldText(`${c.label} ${c.keywords ?? ''}`).includes(q))
}
