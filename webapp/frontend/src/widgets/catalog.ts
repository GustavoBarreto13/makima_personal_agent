// Os nove widgets da tela inicial do Android, na ordem da galeria (spec 098, US6).
// Os ids são os mesmos do código nativo (`WidgetUpdater.kt`): native/widgets.test.ts compara os dois.

export interface WidgetModel {
  id: string
  name: string
  /** Para que serve, em uma frase. */
  purpose: string
  /** Aparece aberto na galeria; os outros ficam em "Mais 5 widgets". */
  main?: boolean
  /** `pequeno` = 2×2; a prévia ocupa só metade da largura. */
  size: 'largo' | 'pequeno'
}

export const WIDGETS: WidgetModel[] = [
  { id: 'captura', name: 'Captura rápida', purpose: 'Escreva uma tarefa, um gasto ou uma nota sem abrir o app.', main: true, size: 'largo' },
  { id: 'tarefas', name: 'Tarefas', purpose: 'Seu dia ou uma lista com filtros. Um toque conclui, outro desfaz.', main: true, size: 'largo' },
  { id: 'agenda', name: 'Agenda', purpose: 'Seus próximos dias em lista ou o mês inteiro.', main: true, size: 'largo' },
  { id: 'maomao', name: 'Maomao', purpose: 'Refeições e água, com um toque.', main: true, size: 'largo' },
  { id: 'agora', name: 'Agora', purpose: 'Uma sugestão por vez e 15 minutos de foco.', size: 'largo' },
  { id: 'continuar', name: 'Continuar', purpose: 'O que você está lendo, vendo ou jogando.', size: 'largo' },
  { id: 'habitos', name: 'Hábitos', purpose: 'Os hábitos de hoje. Um toque marca.', size: 'largo' },
  { id: 'habito', name: 'Um hábito', purpose: 'Um hábito só: o cartão inteiro é o botão.', size: 'pequeno' },
  { id: 'nami', name: 'Nami', purpose: 'Quanto está livre e um botão para registrar gasto.', size: 'largo' },
]
