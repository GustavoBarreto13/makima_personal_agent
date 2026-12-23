// O canvas do Excalidraw com o menu enxuto da Makima. Fica num arquivo à parte porque o pacote é grande (~1 MB): o
// `DrawingEditor` só o baixa (import dinâmico) quando a primeira nota de desenho abre. O CSS do Excalidraw vem junto.

import { Excalidraw, MainMenu } from '@excalidraw/excalidraw'
import '@excalidraw/excalidraw/index.css'
import { Icon } from '../../../design'
import type { CanvasFile, CanvasFiles } from '../lib/drawingImages'

interface Props {
  /** Desenho que abre na tela (só vale na montagem: depois o canvas é o dono do desenho). */
  initialData: unknown
  theme: 'light' | 'dark'
  /** Tela cheia ligada? Muda o rótulo do item do menu. */
  full: boolean
  onToggleFull: () => void
  onChange: (elements: readonly unknown[], appState: Record<string, unknown>, files: CanvasFiles) => void
  /** O canvas está pronto para receber as imagens guardadas como anexo. `measure` relê a posição dele na página. */
  onReady: (addFiles: (files: CanvasFile[]) => void, measure: () => void) => void
}

export default function ExcalidrawCanvas({ initialData, theme, full, onToggleFull, onChange, onReady }: Props) {
  return (
    <Excalidraw
      initialData={initialData as never}
      theme={theme}
      langCode="pt-BR"
      // Fora do menu o que não faz sentido numa nota: abrir arquivo e salvar "no arquivo atual" (o desenho já é a nota),
      // e trocar o tema (ele segue o do app).
      UIOptions={{ canvasActions: { loadScene: false, saveToActiveFile: false, toggleTheme: false } }}
      onChange={(els, st, files) => onChange(els, st as unknown as Record<string, unknown>, files as unknown as CanvasFiles)}
      excalidrawAPI={(api) => onReady((files) => api.addFiles(files as never), () => api.refresh())}
    >
      <MainMenu>
        <MainMenu.Item icon={<Icon name={full ? 'zen-exit' : 'zen'} size={16} />} onSelect={onToggleFull}>
          {full ? 'Sair da tela cheia' : 'Tela cheia'}
        </MainMenu.Item>
        <MainMenu.Separator />
        <MainMenu.DefaultItems.SaveAsImage />
        <MainMenu.DefaultItems.Export />
        <MainMenu.DefaultItems.ClearCanvas />
        <MainMenu.Separator />
        <MainMenu.DefaultItems.ChangeCanvasBackground />
        <MainMenu.DefaultItems.Help />
      </MainMenu>
    </Excalidraw>
  )
}
