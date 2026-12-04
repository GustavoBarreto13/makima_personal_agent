// Instante ISO do servidor → dia local do navegador (YYYY-MM-DD). `slice(0, 10)` daria o dia em UTC,
// que depois das 21h (UTC-3) já é o dia seguinte.
export function localDay(iso: string): string {
  const d = new Date(iso)
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}
