// miles con punto y decimales con coma, como en el informe
export const entero = (x: number) => String(Math.round(x)).replace(/\B(?=(\d{3})+(?!\d))/g, '.')
export const pct = (x: number, d = 2) => `${(x * 100).toFixed(d).replace('.', ',')} %`
export const dec = (x: number, d = 2) => x.toFixed(d).replace('.', ',')

const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre']
/** "2025-08-31" (corte) -> "agosto" */
export const mesCorte = (f: string) => MESES[Number(f.slice(5, 7)) - 1]
/** El mes que se predice a partir de un corte: el siguiente */
export const mesObjetivo = (f: string) => MESES[Number(f.slice(5, 7)) % 12]

export const NOMBRE_ESCENARIO: Record<string, string> = {
  principal: 'Regla pura', bajo: 'Prudente', medio: 'Medio', medio2: 'Nuestra estimación', alto: 'Optimista', pico: 'Repite julio',
}
export const nombreEscenario = (e: string) => NOMBRE_ESCENARIO[e] ?? e

/** "2026-12-05T14:30:12-05:00" -> "05/12/2026 14:30" */
export const fechaHora = (iso: string | null | undefined) => {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const dos = (n: number) => String(n).padStart(2, '0')
  return `${dos(d.getDate())}/${dos(d.getMonth() + 1)}/${d.getFullYear()} ${dos(d.getHours())}:${dos(d.getMinutes())}`
}
/** 26.214.400 bytes -> "25,0 MB" */
export const tamano = (b: number) =>
  b >= 1024 ** 2 ? `${dec(b / 1024 ** 2, 1)} MB` : b >= 1024 ? `${dec(b / 1024, 0)} KB` : `${b} B`
/** 75 -> "1 min 15 s" */
export const duracion = (s: number) => {
  const t = Math.max(0, Math.round(s))
  return t < 60 ? `${t} s` : `${Math.floor(t / 60)} min ${String(t % 60).padStart(2, '0')} s`
}
/** Nombre corto de una corrida para selectores: "05/12 14:30 · reentrenada" */
export const nombreCorrida = (c: { id: string; creada?: string | null; modo?: string }) =>
  c.id === 'base' ? 'Modelo vigente (envío a Kaggle)'
    : `${fechaHora(c.creada).slice(0, 16)} · ${c.modo === 'completo' ? 'reentrenada' : 'solo predicción'}`

/** Diferencias siempre con signo: +1.043 · −120 · ±0 */
export const signo = (x: number) => (x > 0 ? '+' : x < 0 ? '−' : '±') + entero(Math.abs(x))
/** Puntos porcentuales con signo: 0,0517 -> "+5,17 pts" */
export const pts = (x: number, d = 2) => `${x > 0 ? '+' : x < 0 ? '−' : '±'}${dec(Math.abs(x) * 100, d)} pts`
/** Porcentaje con signo: 0,438 -> "+43,8 %" */
export const pctSigno = (x: number, d = 1) => `${x > 0 ? '+' : x < 0 ? '−' : '±'}${pct(Math.abs(x), d)}`
