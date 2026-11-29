// Laboratório: "3 direções antes de construir". A pele nova (Apple + Liquid Glass máximo) já foi escolhida e está
// no padrão (design/ui/components.css). Experimento atual: LISTA + DETALHE lado a lado (ver LabSplit).
// Quando o usuário aprovar, vira o componente SplitView do design/ e este arquivo é esvaziado.

import { Page } from '../../../design'
import { LabSplit } from './LabSplit'
import '../lab/lab.css'

export function LabView() {
  return (
    <Page>
      <LabSplit />
    </Page>
  )
}
