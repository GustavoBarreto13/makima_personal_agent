// Primitivos do padrão: botões, chips, segmentado, status, tag, progresso, avatar, toggle, kbd.
// Regras: uma ação primária por contexto; ação destrutiva nunca é primária; cor nunca é o único sinal.

import { useId, useRef, useState, type ButtonHTMLAttributes, type ReactNode, type Ref } from 'react'
import { useImageSource } from '../headless/imageSource'
import { useIndicator } from '../headless/motion'
import { Icon } from './Icon'
import type { IconName } from './icons'

/** Junta classes CSS ignorando valores vazios (false, null, undefined). */
export const cx = (...parts: (string | false | null | undefined)[]): string => parts.filter(Boolean).join(' ')

// ── Button ───────────────────────────────────────────────────────────────────

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'default' | 'primary' | 'ghost' | 'danger'
  size?: 'md' | 'sm'
  block?: boolean
  icon?: IconName
  iconRight?: IconName
  /** Atalho exibido (já formatado, ex.: "N"). */
  kbd?: string
}

/** Botão padrão do Design System (variante, tamanho, ícones e dica de atalho). */
export function Button({ variant = 'default', size = 'md', block, icon, iconRight, kbd, className, children, type = 'button', ...rest }: ButtonProps) {
  return (
    <button
      type={type}
      className={cx('ds-btn', variant !== 'default' && `ds-${variant}`, size === 'sm' && 'ds-sm', block && 'ds-block', className)}
      {...rest}
    >
      {icon && <Icon name={icon} size={size === 'sm' ? 14 : 16} />}
      {children !== undefined && children !== null && <span className="ds-lbl">{children}</span>}
      {iconRight && <Icon name={iconRight} size={size === 'sm' ? 14 : 16} />}
      {kbd && <kbd className="ds-kbd ds-lbl">{kbd}</kbd>}
    </button>
  )
}

/** Botão só com ícone. `label` é obrigatório (acessibilidade e tooltip). */
export interface IconButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'aria-label'> {
  icon: IconName
  label: string
  primary?: boolean
  size?: number
  /** Referência ao botão (para devolver o foco a ele). */
  ref?: Ref<HTMLButtonElement>
}

/** Botão só de ícone; `label` é obrigatório para leitores de tela. */
export function IconButton({ icon, label, primary, size = 18, className, type = 'button', ...rest }: IconButtonProps) {
  return (
    <button type={type} className={cx('ds-iconbtn', primary && 'ds-primary', className)} aria-label={label} title={label} {...rest}>
      <Icon name={icon} size={size} />
    </button>
  )
}

// ── Chip (filtro/seleção) ────────────────────────────────────────────────────

export interface ChipProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  on?: boolean
  icon?: IconName
  /** Referência ao botão (para devolver o foco a ele). */
  ref?: Ref<HTMLButtonElement>
}

/** Chip alternável (aria-pressed): usado em filtros e escolhas. */
export function Chip({ on, icon, className, children, type = 'button', ...rest }: ChipProps) {
  return (
    <button type={type} className={cx('ds-chip', on && 'ds-on', className)} aria-pressed={on} {...rest}>
      {icon && <Icon name={icon} size={13} />}
      {children}
    </button>
  )
}

// ── SegmentedControl ─────────────────────────────────────────────────────────

// Uma opção do controle segmentado (texto, ícone ou ambos).
export interface SegmentOption<V extends string> {
  value: V
  label?: ReactNode
  icon?: IconName
  /** Obrigatório quando só há ícone. */
  ariaLabel?: string
}

// Propriedades do controle segmentado.
export interface SegmentedControlProps<V extends string> {
  value: V
  options: SegmentOption<V>[]
  onChange: (v: V) => void
  label: string
  className?: string
}

/** Escolha de uma opção entre poucas, com pílula deslizante. */
export function SegmentedControl<V extends string>({ value, options, onChange, label, className }: SegmentedControlProps<V>) {
  // Pílula deslizante atrás do segmento ativo (receita "tabs sliding", adaptada a --ds-*).
  const ref = useRef<HTMLDivElement>(null)
  useIndicator(ref, value)
  return (
    <div ref={ref} className={cx('ds-seg', className)} role="group" aria-label={label}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          className={cx(value === o.value && 'ds-on')}
          aria-pressed={value === o.value}
          aria-label={o.ariaLabel ?? (o.icon && typeof o.label === 'string' ? o.label : undefined)}
          title={o.ariaLabel ?? (o.icon && typeof o.label === 'string' ? o.label : undefined)}
          onClick={() => onChange(o.value)}
        >
          {o.icon && <Icon name={o.icon} size={15} />}
          <span className="ds-seg-l">{o.label}</span>
        </button>
      ))}
    </div>
  )
}

// ── StatusChip: mapa de tons ÚNICO para todos os domínios ────────────────────

// Estados possíveis de um item (um mapa de cores único para todos os domínios).
export type Status = 'done' | 'planned' | 'paused' | 'dropped'
const STATUS_LABEL: Record<Status, string> = { done: 'Concluído', planned: 'Planejado', paused: 'Pausado', dropped: 'Abandonado' }

/** Selo colorido do status. */
export function StatusChip({ status, label }: { status: Status; label?: string }) {
  return <span className={`ds-st ds-${status}`}>{label ?? STATUS_LABEL[status]}</span>
}

/** Etiqueta pequena (`pr` = destaque na cor do agente). */
export function Tag({ children, pr }: { children: ReactNode; pr?: boolean }) {
  return <span className={cx('ds-tag', pr && 'ds-pr')}>{children}</span>
}

// ── Progresso ────────────────────────────────────────────────────────────────

/** Barra de progresso (limita o valor entre 0 e o máximo). */
export function ProgressBar({ value, max = 100, label }: { value: number; max?: number; label?: string }) {
  const pct = max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0
  return (
    <div className="ds-bar" role="progressbar" aria-valuenow={value} aria-valuemin={0} aria-valuemax={max} aria-label={label}>
      <i style={{ width: `${pct}%` }} />
    </div>
  )
}

/** Anel de progresso (vem do ProgressRing da Kaguya). */
export function ProgressRing({ value, size = 30, label }: { value: number; size?: number; label?: string }) {
  const r = (size - 6) / 2
  const c = 2 * Math.PI * r
  const pct = Math.max(0, Math.min(1, value))
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={label ?? `${Math.round(pct * 100)}%`}>
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--ds-line-2)" strokeWidth={3} />
      <circle
        cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--ds-success)" strokeWidth={3} strokeLinecap="round"
        strokeDasharray={c} strokeDashoffset={c * (1 - pct)} transform={`rotate(-90 ${size / 2} ${size / 2})`}
      />
    </svg>
  )
}

// ── Avatar ───────────────────────────────────────────────────────────────────

/** Iniciais do nome para o avatar sem foto. */
export function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (!parts.length) return '?'
  return (parts[0][0] + (parts.length > 1 ? parts[parts.length - 1][0] : '')).toUpperCase()
}

/** Matiz estável derivado do nome. */
export function hueFromName(name: string): number {
  let h = 0
  for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) % 360
  return h
}

/** Foto redonda da pessoa, ou iniciais com cor derivada do nome. */
export function Avatar({ name, src, size = 34 }: { name: string; src?: string | null; size?: number }) {
  const [broken, setBroken] = useState<string>()
  const shown = useImageSource(src, !!src && broken === src)
  const style = { '--ds-ah': hueFromName(name), width: size, height: size, fontSize: Math.round(size * 0.36) } as React.CSSProperties
  return shown ? (
    <img src={shown} alt="" className="ds-avatar" style={{ ...style, objectFit: 'cover' }} onError={() => setBroken(src ?? undefined)} />
  ) : (
    <span className="ds-avatar" style={style} aria-hidden="true">{initials(name)}</span>
  )
}

// ── Toggle ───────────────────────────────────────────────────────────────────

/** Interruptor liga/desliga acessível (role=switch). */
export function Toggle({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return <button type="button" role="switch" className="ds-tgl" disabled={disabled} aria-checked={checked} aria-label={label} onClick={() => onChange(!checked)} />
}

/** Linha de configuração: título, ajuda e controle à direita. */
export function SettingRow({ title, help, children }: { title: ReactNode; help?: ReactNode; children: ReactNode }) {
  return (
    <div className="ds-setrow">
      <div className="ds-setrow-t">
        <span>{title}</span>
        {help && <p>{help}</p>}
      </div>
      <div className="ds-setrow-c">{children}</div>
    </div>
  )
}

/** Desenha uma tecla de atalho. */
export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="ds-kbd">{children}</kbd>
}

/** Id estável para ligar label ↔ campo. */
export function useFieldId(prefix = 'f'): string {
  return `${prefix}-${useId().replace(/:/g, '')}`
}

// ── Badge (contador / ponto de "não lido") ───────────────────────────────────

/** Contador numérico (com teto `max`, ex.: "99+") ou, sem `count`, um ponto de aviso. Some quando `count` é 0. */
export function Badge({ count, max = 99, label, className }: { count?: number; max?: number; label?: string; className?: string }) {
  if (count !== undefined && count <= 0) return null
  const text = count === undefined ? undefined : count > max ? `${max}+` : String(count)
  return (
    <span className={cx('ds-badge', text === undefined && 'ds-dot', className)} role={label ? 'status' : undefined} aria-label={label}>
      {text}
    </span>
  )
}
