// Laboratório: "3 direções antes de construir". A pele nova (Apple + Liquid Glass máximo) já foi escolhida e está
// no padrão (design/ui/components.css). Experimento atual: LISTA + DETALHE lado a lado (ver LabSplit).
// Também aqui, à espera da escolha: trocar de modo (LabModes), as telas das specs 099, 100, 102 e 104 (LabScreens) e a arte
// da Mai e do Yato (LabArts). Depois da escolha, o desenho sai daqui.
// Quando o usuário aprovar, vira o componente SplitView do design/ e este arquivo é esvaziado.

import { Page } from '../../../design'
import { LabArts } from './LabArts'
import { LabModes } from './LabModes'
import { LabScreens } from './LabScreens'
import { LabSplit } from './LabSplit'
import '../lab/lab.css'

export function LabView() {
  return (
    <Page>
      <LabModes />
      <LabArts />
      <LabScreens />
      <LabSplit />
    </Page>
  )
}
