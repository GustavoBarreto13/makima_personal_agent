// Leitura confortável: escolha de fonte, tamanho, largura e papel pautado — pensada para textos longos
// (avisos, newsletters, revisões). Só desenha e devolve as preferências; quem usa guarda em `usePrefs`.
// Variáveis: --ds-read-font / --ds-read-size / --ds-read-lh / --ds-read-w (aplicadas por `readerStyle`).

import { useRef, useState, type CSSProperties } from 'react'
import { useDismissable } from '../headless/overlay'
import { Button, cx, SegmentedControl, SettingRow, Toggle } from './primitives'

export type ReaderFont = 'sans' | 'serif' | 'script' | 'hand'
export type ReaderSize = 'sm' | 'md' | 'lg'
export type ReaderWidth = 'narrow' | 'normal' | 'wide'

export interface ReaderPrefs {
  font: ReaderFont
  size: ReaderSize
  width: ReaderWidth
  /** Fundo de papel pautado atrás do texto. */
  ruled: boolean
}

export const DEFAULT_READER_PREFS: ReaderPrefs = { font: 'serif', size: 'md', width: 'normal', ruled: false }

export const READER_FONTS: { value: ReaderFont; label: string; hint: string }[] = [
  { value: 'sans', label: 'Limpa', hint: 'sem serifa' },
  { value: 'serif', label: 'Serifada', hint: 'de livro' },
  { value: 'script', label: 'Máquina', hint: 'de escrever' },
  { value: 'hand', label: 'À mão', hint: 'cursiva' },
]

const FONT_VAR: Record<ReaderFont, string> = {
  sans: 'var(--ds-font-sans)',
  serif: 'var(--ds-font-serif)',
  script: 'var(--ds-font-script)',
  hand: 'var(--ds-font-hand)',
}
const SIZE_REM: Record<ReaderSize, number> = { sm: 0.94, md: 1.04, lg: 1.2 }
const WIDTH_CH: Record<ReaderWidth, string> = { narrow: '52ch', normal: '68ch', wide: '86ch' }

/** Variáveis CSS da leitura para pôr no elemento `.ds-reader`. A fonte cursiva pede corpo maior e entrelinha menor. */
export function readerStyle(p: ReaderPrefs): CSSProperties {
  const hand = p.font === 'hand'
  return {
    '--ds-read-font': FONT_VAR[p.font],
    '--ds-read-size': `${(SIZE_REM[p.size] * (hand ? 1.3 : 1)).toFixed(3)}rem`,
    '--ds-read-lh': hand ? 1.4 : 1.7,
    '--ds-read-w': WIDTH_CH[p.width],
  } as CSSProperties
}

/** Classe do contêiner de leitura (`ds-reader`, mais `ds-ruled` se o papel for pautado). */
export const readerClass = (p: ReaderPrefs, extra?: string): string => cx('ds-reader', p.ruled && 'ds-ruled', extra)

/** As fontes lado a lado, cada uma escrita nela mesma. */
export function ReaderFontChoice({ value, onChange, label = 'Fonte de leitura' }: { value: ReaderFont; onChange: (f: ReaderFont) => void; label?: string }) {
  return (
    <div className="ds-rfonts" role="radiogroup" aria-label={label}>
      {READER_FONTS.map((f) => (
        <button
          key={f.value}
          type="button"
          role="radio"
          aria-checked={f.value === value}
          className={cx('ds-rfont', f.value === value && 'ds-on')}
          style={{ '--ds-sample-font': FONT_VAR[f.value] } as CSSProperties}
          onClick={() => onChange(f.value)}
        >
          <span className="ds-rfont-aa">Aa</span>
          <span className="ds-rfont-name">{f.label}</span>
        </button>
      ))}
    </div>
  )
}

/** Botão "Aa" que abre o painel de leitura (fonte, tamanho, largura, pautado). */
export function ReaderSettings({ value, onChange }: { value: ReaderPrefs; onChange: (patch: Partial<ReaderPrefs>) => void }) {
  const [open, setOpen] = useState(false)
  const wrap = useRef<HTMLSpanElement>(null)
  const pop = useRef<HTMLDivElement>(null)
  useDismissable(pop, () => setOpen(false), open, wrap)
  return (
    <span ref={wrap} className="ds-rset-wrap">
      <Button size="sm" variant="ghost" icon="font" aria-haspopup="dialog" aria-expanded={open} title="Ajustar a leitura" onClick={() => setOpen((o) => !o)}>
        Aa
      </Button>
      {open && (
        <div ref={pop} className="ds-rset" role="dialog" aria-label="Ajustes de leitura">
          <ReaderFontChoice value={value.font} onChange={(font) => onChange({ font })} />
          <SettingRow title="Tamanho">
            <SegmentedControl label="Tamanho do texto" value={value.size} onChange={(size) => onChange({ size })}
              options={[{ value: 'sm', label: 'A-' }, { value: 'md', label: 'A' }, { value: 'lg', label: 'A+' }]} />
          </SettingRow>
          <SettingRow title="Largura">
            <SegmentedControl label="Largura da coluna" value={value.width} onChange={(width) => onChange({ width })}
              options={[{ value: 'narrow', label: 'Estreita' }, { value: 'normal', label: 'Normal' }, { value: 'wide', label: 'Larga' }]} />
          </SettingRow>
          <SettingRow title="Papel pautado">
            <Toggle label="Papel pautado" checked={value.ruled} onChange={(ruled) => onChange({ ruled })} />
          </SettingRow>
        </div>
      )}
    </span>
  )
}
