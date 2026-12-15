// "Aparência" do texto do Caderno: fonte (letra de livro ou lisa), tamanho, entrelinha e largura da coluna de texto.
// Os mesmos controles aparecem em dois lugares: nas preferências do Caderno e num popover na barra da nota, para
// ajustar vendo o texto mudar ao vivo. Tudo vira variáveis CSS (`appearanceStyle`) lidas pelo editor e pela folha.

import { useRef, useState, type CSSProperties } from 'react'
import { createPortal } from 'react-dom'
import { Button, IconButton, SegmentedControl, Slider, Toggle, useBreakpoint, usePortalRoot } from '../../../design'
import { useDismissable } from '../../../design/headless/overlay'
import { usePresence } from '../../../design/headless/motion'
import { DEFAULT_PREFS, FONT_DEFAULTS, LEADING, MEASURE, TEXT_SIZE, type KurisuPrefs } from '../context'

/** Opções da fonte com nomes que dizem o que são (em vez de "serifa"/"sem serifa"). */
const FONT_OPTIONS = [{ value: 'serif' as const, label: 'Letra de livro' }, { value: 'sans' as const, label: 'Letra lisa' }]

/** Tamanho e entrelinha efetivos: o valor escolhido, ou o padrão da fonte quando a pessoa nunca mexeu. */
export function effectiveAppearance(p: KurisuPrefs): { size: number; leading: number; measure: number } {
  const base = FONT_DEFAULTS[p.font]
  return { size: p.textSize ?? base.size, leading: p.leading ?? base.leading, measure: p.measure }
}

/**
 * Variáveis CSS para pôr no contêiner do Caderno. Tamanho e entrelinha só entram quando a pessoa escolheu um valor:
 * sem eles o editor usa o padrão de cada fonte (e o ajuste de celular do próprio editor continua valendo).
 */
export function appearanceStyle(p: KurisuPrefs): CSSProperties {
  return {
    ...(p.textSize != null ? { '--ds-note-size': `${p.textSize}px` } : {}),
    ...(p.leading != null ? { '--ds-note-leading': String(p.leading) } : {}),
    '--kr-measure': String(p.measure),
  } as CSSProperties
}

interface ControlsProps {
  prefs: KurisuPrefs
  setPrefs: (patch: Partial<KurisuPrefs>) => void
}

/** Os quatro controles, sem moldura: a tela decide onde ficam (preferências ou popover). */
export function AppearanceControls({ prefs, setPrefs }: ControlsProps) {
  const eff = effectiveAppearance(prefs)
  // Algo diferente do padrão? Só então aparece "Voltar ao padrão".
  const custom = prefs.textSize != null || prefs.leading != null || prefs.measure !== DEFAULT_PREFS.measure || prefs.font !== DEFAULT_PREFS.font
  return (
    <div className="kr-appear">
      <SegmentedControl label="Fonte do texto" value={prefs.font} options={FONT_OPTIONS} onChange={(font) => setPrefs({ font })} />
      <Slider label="Tamanho da letra" value={eff.size} min={TEXT_SIZE.min} max={TEXT_SIZE.max} step={0.5}
        format={(v) => `${String(v).replace('.', ',')} px`} ends={['Menor', 'Maior']} onChange={(v) => setPrefs({ textSize: v })} />
      <Slider label="Espaço entre linhas" value={eff.leading} min={LEADING.min} max={LEADING.max} step={0.05}
        format={(v) => v.toFixed(2).replace('.', ',')} ends={['Junto', 'Arejado']} onChange={(v) => setPrefs({ leading: Math.round(v * 100) / 100 })} />
      <Slider label="Largura do texto" value={eff.measure} min={MEASURE.min} max={MEASURE.max} step={1}
        format={(v) => `${v} letras por linha`} ends={['Mais margem', 'Mais largo']} onChange={(v) => setPrefs({ measure: v })} />
      <label className="kr-appear-toggle">
        <span>
          <b>Tipografia esperta</b>
          <small>Aspas “curvas”, -- vira —, ... vira …, -&gt; vira →. Ctrl+Z logo depois volta ao que foi digitado.</small>
        </span>
        <Toggle label="Tipografia esperta" checked={prefs.smartTypography} onChange={(smartTypography) => setPrefs({ smartTypography })} />
      </label>
      {custom && (
        <Button size="sm" variant="ghost" icon="refresh"
          onClick={() => setPrefs({ font: DEFAULT_PREFS.font, textSize: null, leading: null, measure: DEFAULT_PREFS.measure })}>
          Voltar ao padrão
        </Button>
      )}
    </div>
  )
}

/**
 * Botão "Aparência" da barra da nota, com os controles num painel de vidro. Fecha com Esc ou clique fora.
 * No computador o painel abre embaixo do botão. No celular ele vira uma folha de baixo (sem véu, de propósito): o texto
 * continua à vista e muda ao vivo enquanto se arrasta a barra; um popover preso ao botão ficaria cortado numa tela estreita.
 */
export function AppearanceButton({ prefs, setPrefs }: ControlsProps) {
  const [open, setOpen] = useState(false)
  const boxRef = useRef<HTMLDivElement>(null)
  const btnRef = useRef<HTMLSpanElement>(null)
  const root = usePortalRoot()
  const sheet = useBreakpoint() === 'sm'
  // `usePresence` mantém o painel na tela durante a animação de saída (fechar é mais rápido que abrir).
  const { show, closing } = usePresence(open, boxRef)
  useDismissable(boxRef, () => setOpen(false), open, btnRef)
  const panel = (
    <div ref={boxRef} className="kr-pop" data-sheet={sheet ? 'true' : undefined} data-closing={closing ? 'true' : undefined} role="dialog" aria-label="Aparência do texto">
      <div className="kr-pop-head">
        <p className="kr-pop-title">Aparência do texto</p>
        {sheet && <IconButton icon="close" label="Fechar" onClick={() => setOpen(false)} />}
      </div>
      <AppearanceControls prefs={prefs} setPrefs={setPrefs} />
    </div>
  )
  return (
    <span className="kr-menu kr-appear-wrap" ref={btnRef}>
      <IconButton icon="font" label="Aparência do texto" aria-expanded={open} onClick={() => setOpen((v) => !v)} />
      {show && (sheet && root ? createPortal(panel, root) : panel)}
    </span>
  )
}
