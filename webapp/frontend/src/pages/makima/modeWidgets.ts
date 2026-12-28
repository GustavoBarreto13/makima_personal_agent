// Widgets do celular que acompanham o modo (spec 101, FR-007). A pessoa escolhe quais; os outros nunca mudam.
// O ajuste de cada widget não é regravado: o modo entra por cima e, ao sair dele, o widget volta sozinho ao que era.

import { useEffect } from 'react'
import { phoneWidgets, type ModeOverlay } from '../../native/widgets'
import { isNativeApp } from '../../native/nativeAuth'
import { CALM, type Mode } from './modes'
import type { Modes } from './useModes'

/** Só estes têm o que mudar: a Captura rápida (botões) e Tarefas (a lista do projeto). */
export const FOLLOWERS: Record<string, string> = { captura: 'Captura rápida', tarefas: 'Tarefas' }

/** Atalho do Registrar → botão da Captura rápida. */
const BUTTONS: Record<string, string> = {
  task: 'tarefa', expense: 'gasto', note: 'nota', focus: 'foco', watch: 'filme', journal: 'diario', income: 'receita', reading: 'leitura', meal: 'refeicao', game: 'jogo', person: 'pessoa', trip: 'viagem',
}

/** O que o modo manda aos widgets ligados a ele. `null` = nenhum widget acompanha este modo. */
export function overlayOf(mode: Mode, shortcuts: string[], today: string): ModeOverlay | null {
  if (!mode.widgets?.length) return null
  return {
    widgets: mode.widgets,
    buttons: shortcuts.map((s) => BUTTONS[s]).filter(Boolean).slice(0, 4),
    ...(mode.ref?.kind === 'project' ? { project: { id: mode.ref.id, name: mode.ref.name } } : {}),
    // A Baixa energia acaba na virada do dia, mesmo que o app não abra.
    ...(mode.id === CALM ? { day: today } : {}),
  }
}

/** Mantém os widgets do celular em dia com o modo de agora. */
export function useModeWidgets({ mode, shortcuts, today }: Modes): void {
  const wanted = JSON.stringify(overlayOf(mode, shortcuts(mode), today))
  useEffect(() => {
    // App instalado antes desta versão não tem a função: nada muda nos widgets.
    if (isNativeApp()) void phoneWidgets.follow(JSON.parse(wanted) as ModeOverlay | null).catch(() => {})
  }, [wanted])
}
