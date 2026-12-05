// Cliente de la API FastAPI (reto3 servir) con respaldo en la instantánea exportada (reto3 exportar).
// El resto de la app no sabe de dónde vienen los datos: siempre recibe los mismos tipos.
// Con la API, todo se pide por corrida: /corridas/{id}/... ('base' = el modelo vigente, el envío de Kaggle).
import instantanea from './datos/instantanea.json'

// ------------------------------------------------------------------ respuestas del Servicio
export interface Salud {
  estado: string; version: string; modelo_creado?: string; huella_config?: string; clientes: number; lotes: number
  corte_prueba?: string | null; origen?: string; corrida_activa?: string; corridas?: boolean; detalle?: string
}
export interface Mes { mes: string; tasa: number; normal: boolean }
export interface Nivel {
  mes_base: string; tasa_base: number; factor_composicion: number; tasa_estimada: number
  pico_historico: number | null; umbral_atipico: number; mediana: number; corte_prueba?: string | null; meses: Mes[]
}
export interface Escenario { escenario: string; regla: string; tasa: number; total: number; oficial: boolean }
export interface Lote { lote: string; clientes: number; esperado: number; total: number; incertidumbre: number; tasa_lote: number }
export interface Lotes { escenario: string; tasa: number; total: number; incertidumbre_total: number; lotes: Lote[] }
export interface PuntoCobertura { clientes: number; pct_clientes: number; desembolsos: number; pct_desembolsos: number }
export interface Cobertura { escenario: string; tasa: number; clientes: number; esperados: number; curva: PuntoCobertura[]; pct_cubierto?: number }
export interface Motivo { variable: string; etiqueta: string; valor: string; aporte: number }
export interface Cliente { id: string; lote: string; probabilidad: number; ranking: number; decil: number; motivos: Motivo[]; edad?: number | null; ingreso?: number | null }
export interface Prioridad { escenario: string; tasa: number; lote: string | null; clientes: Cliente[] }
export interface Variable { variable: string; etiqueta: string; importancia_pct: number }
export interface Kaggle { escenario: string; publico: number; privado: number; seleccionado?: boolean }
export interface Validacion {
  backtest_modelo: { mes_corte: string; tasa_real: number; auc: number; MAE_uniforme: number; MAE_modelo: number; MAE_corte_0_5: number; piso_azar: number }[]
  backtest_regla: { mes_corte: string; base: string; regla: string; tasa_usada: number; tasa_real: number; error_pts: number; MAE_lote: number }[]
  lotes_aleatorios: { dispersion_real: number; dispersion_azar: number; cociente: number }
  kaggle: Kaggle[]
}
export interface Rejilla { lotes: string[]; filas: { tasa: number; totales: number[]; incertidumbre: number[]; esperados?: number[] }[] }
export interface Instantanea {
  salud: Salud; nivel: Nivel; escenarios: Escenario[]; lotes: Record<string, Lotes>; cobertura: Cobertura
  variables: Variable[]; validacion: Validacion; prioridad: Record<string, Prioridad>; rejilla: Rejilla
  personal?: Personal; segmentos?: Segmentos
}

// ------------------------------------------------------------------ corridas y validación previa
export type Rol = 'prueba' | 'mapa_lotes' | 'plantilla' | 'entrenamiento'
export type Modo = 'solo_prediccion' | 'completo'
export type NivelHallazgo = 'error' | 'advertencia' | 'info'
export interface Hallazgo { nivel: NivelHallazgo; archivo: Rol | 'general'; codigo: string; mensaje: string; detalle: string[] }
export interface FichaArchivo {
  nombre: string; filas: number; columnas: number; formato: 'csv' | 'xlsx'; separador: string | null; codificacion: string | null
  decimal: string; vista_previa: { columnas: string[]; filas: string[][] }; vacios: { variable: string; pct: number }[]
  fechas: string[]; huella?: string
}
export interface ReporteValidacion {
  modo: Modo; ok: boolean; resumen: string; errores: number; advertencias: number
  hallazgos: Hallazgo[]; archivos: Partial<Record<Rol, FichaArchivo>>
}
export type EstadoCorrida = 'en_cola' | 'procesando' | 'terminada' | 'fallida'
export type EstadoPaso = 'pendiente' | 'en_curso' | 'hecho' | 'fallido'
export interface PasoCorrida { clave: string; nombre: string; estado: EstadoPaso; inicio: number | null; fin: number | null; segundos: number | null }
export interface CorridaResumen {
  id: string; creada: string; modo: Modo; modo_nombre: string; estado: EstadoCorrida; avance: number; paso_nombre: string
  total_oficial: number | null; tasa_oficial: number | null; escenario_oficial: string; corte_prueba: string | null
  segundos: number | null; errores: string[]
}
export interface Corrida extends CorridaResumen {
  paso: string | null; pasos: PasoCorrida[]; advertencias: string[]; inicio: number | null; fin: number | null
  archivos: Partial<Record<Rol, { nombre: string; bytes: number; huella: string }>>; huellas: Partial<Record<Rol, string>>
  filas: Partial<Record<Rol, number>>; version: string; huella_config: string
}
export interface Historial { activa: string; corridas: CorridaResumen[] }
export interface GrupoSegmento { grupo: string; clientes: number; pct_clientes: number; esperados: number; tasa: number; participacion?: number; alerta_sbs?: boolean }
export interface Segmento { clave: string; titulo: string; variable: string | null; grupos: GrupoSegmento[] }
export interface Segmentos { escenario: string; tasa: number; tasa_general: number; segmentos: Segmento[] }
export interface InfoCorrida { id: string; modo: Modo | 'base'; modo_nombre: string; creada: string | null; estado?: EstadoCorrida }
/** Lo que devuelve /corridas/{id}/resultado: la misma forma que la instantánea, más segmentos y calidad. */
export interface ResultadoCorrida extends Instantanea {
  segmentos: Segmentos; calidad: ReporteValidacion | null; advertencias: string[]; corrida: InfoCorrida
}

export const respaldo = instantanea as unknown as Instantanea
export const BASE = (import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000').replace(/\/$/, '')
export const CORRIDA_BASE = 'base'

type Params = Record<string, string | number | undefined>

export class ErrorApi extends Error {
  constructor(public estado: number, mensaje: string, public cuerpo: unknown = null) { super(mensaje) }
}

const url = (ruta: string, params: Params = {}) => {
  const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)]))
  return `${BASE}${ruta}${q.size ? `?${q}` : ''}`
}

async function pedir<T>(ruta: string, params: Params = {}, ms = 8000, init: RequestInit = {}): Promise<T> {
  const ctl = new AbortController(); const t = setTimeout(() => ctl.abort(), ms)
  try {
    const r = await fetch(url(ruta, params), { ...init, signal: ctl.signal })
    const cuerpo: unknown = (r.headers.get('content-type') ?? '').includes('json') ? await r.json() : await r.text()
    if (!r.ok) {
      const det = typeof cuerpo === 'object' && cuerpo !== null && 'detail' in cuerpo ? String((cuerpo as { detail: unknown }).detail) : `HTTP ${r.status}`
      throw new ErrorApi(r.status, det, cuerpo)
    }
    return cuerpo as T
  } finally { clearTimeout(t) }
}

const prefijo = (corrida: string | null) => (corrida ? `/corridas/${encodeURIComponent(corrida)}` : '')

// ------------------------------------------------------------------ estado de la API
/** ¿Está la API? Devuelve la salud (con la corrida activa) o null si no responde. */
export async function salud(): Promise<Salud | null> {
  try { return await pedir<Salud>('/salud', {}, 5000) } catch { return null }
}

/** Resultado completo de una corrida ('base' = el modelo vigente). */
export function resultadoCorrida(id: string): Promise<ResultadoCorrida> {
  return pedir<ResultadoCorrida>(`/corridas/${encodeURIComponent(id)}/resultado`, {}, 60000)
}

/** Lotes para cualquier tasa: la API si está en vivo; si no, la fila más cercana de la rejilla. */
export async function lotesParaTasa(d: Instantanea, tasa: number, corrida: string | null): Promise<Lotes> {
  if (corrida) {
    try { return await pedir<Lotes>(`${prefijo(corrida)}/lotes`, { tasa: tasa.toFixed(4) }) } catch { /* sigue con la rejilla */ }
  }
  return lotesDeRejilla(d, tasa)
}

export function lotesDeRejilla(d: Instantanea, tasa: number): Lotes {
  const f = d.rejilla.filas.reduce((a, b) => (Math.abs(b.tasa - tasa) < Math.abs(a.tasa - tasa) ? b : a))
  const base = d.lotes[Object.keys(d.lotes)[0]].lotes
  const lotes = d.rejilla.lotes.map((l, i) => {
    const c = base.find(x => x.lote === l)?.clientes ?? 0
    const esp = f.esperados?.[i] ?? f.totales[i]
    return { lote: l, clientes: c, esperado: esp, total: f.totales[i], incertidumbre: f.incertidumbre[i], tasa_lote: c ? esp / c : 0 }
  })
  const total = f.totales.reduce((a, b) => a + b, 0)
  return { escenario: 'personalizado', tasa: f.tasa, total, incertidumbre_total: Math.sqrt(f.incertidumbre.reduce((a, b) => a + b * b, 0)), lotes }
}

export async function prioridadLote(d: Instantanea, lote: string | null, corrida: string | null): Promise<Prioridad> {
  const clave = lote ?? 'todos'
  if (corrida) {
    try { return await pedir<Prioridad>(`${prefijo(corrida)}/clientes/prioridad`, { top: lote ? 25 : 60, lote: lote ?? undefined }) } catch { /* respaldo */ }
  }
  return d.prioridad[clave]
}

// ------------------------------------------------------------------ carga de datos
function formulario(modo: Modo, archivos: Partial<Record<Rol, File>>): FormData {
  const f = new FormData()
  f.append('modo', modo)
  for (const [rol, archivo] of Object.entries(archivos)) if (archivo) f.append(rol, archivo, archivo.name)
  return f
}

export function validarArchivos(modo: Modo, archivos: Partial<Record<Rol, File>>): Promise<ReporteValidacion> {
  return pedir<ReporteValidacion>('/corridas/validar', {}, 300000, { method: 'POST', body: formulario(modo, archivos) })
}

export type ResultadoCrear = { ok: true; id: string; estado: Corrida } | { ok: false; reporte: ReporteValidacion | null; mensaje: string }

export async function crearCorrida(modo: Modo, archivos: Partial<Record<Rol, File>>): Promise<ResultadoCrear> {
  try {
    const r = await pedir<{ id: string; estado: Corrida }>('/corridas', {}, 300000, { method: 'POST', body: formulario(modo, archivos) })
    return { ok: true, id: r.id, estado: r.estado }
  } catch (e) {
    if (e instanceof ErrorApi) {
      const c = e.cuerpo
      const reporte = typeof c === 'object' && c !== null && 'reporte' in c ? (c as { reporte: ReporteValidacion }).reporte : null
      return { ok: false, reporte, mensaje: e.message }
    }
    return { ok: false, reporte: null, mensaje: 'No se pudo conectar con la API. ¿Está corriendo reto3 servir?' }
  }
}

export const estadoCorrida = (id: string) => pedir<Corrida>(`/corridas/${encodeURIComponent(id)}`, {}, 5000)
export const historial = () => pedir<Historial>('/corridas', {}, 5000)
export const eliminarCorrida = (id: string) => pedir<{ eliminada: string }>(`/corridas/${encodeURIComponent(id)}`, {}, 10000, { method: 'DELETE' })

// ------------------------------------------------------------------ descargas
export const urlInforme = (id: string, formato: 'html' | 'xlsx', descargar = false) =>
  url(`/corridas/${encodeURIComponent(id)}/informe.${formato}`, descargar ? { descargar: 'true' } : {})
export const urlEnvio = (id: string, escenario?: string) => url(`/corridas/${encodeURIComponent(id)}/envio.csv`, { escenario })
export const urlClientes = (id: string) => url(`/corridas/${encodeURIComponent(id)}/clientes.csv`)
export const urlPlantilla = (rol: Rol) => url(`/plantillas/${rol}.csv`)
export const urlDocs = `${BASE}/docs`

// ------------------------------------------------------------------ informe de un lote
/** Lo que está mirando el analista: un escenario o, si movió la línea, una tasa. */
export interface VistaTasa { escenario: string | null; tasa: number }
export type FormatoLote = 'html' | 'xlsx' | 'csv'

const paramsVista = (v: VistaTasa): Params => (v.escenario ? { escenario: v.escenario } : { tasa: v.tasa.toFixed(4) })
const rutaCorrida = (corrida: string) => `/corridas/${encodeURIComponent(corrida)}`

export const urlInformeLote = (corrida: string, lote: string, formato: FormatoLote, v: VistaTasa) =>
  url(`${rutaCorrida(corrida)}/lotes/${encodeURIComponent(lote)}/${formato === 'csv' ? 'clientes.csv' : `informe.${formato}`}`, paramsVista(v))
export const urlInformesLotes = (corrida: string, v: VistaTasa) => url(`${rutaCorrida(corrida)}/lotes/informes.zip`, paramsVista(v))

/** Descarga un archivo de la API con el nombre que ella propone. Si falla, lanza un Error con un mensaje legible. */
export async function descargar(href: string, nombre: string): Promise<void> {
  let r: Response
  try {
    r = await fetch(href)
  } catch {
    throw new Error('No se pudo conectar con la API. ¿Está corriendo reto3 servir?')
  }
  if (!r.ok) {
    let detalle = `HTTP ${r.status}`
    try { const c: unknown = await r.json(); if (typeof c === 'object' && c !== null && 'detail' in c) detalle = String((c as { detail: unknown }).detail) } catch { /* sin cuerpo JSON */ }
    throw new ErrorApi(r.status, detalle)
  }
  const propuesto = /filename="([^"]+)"/.exec(r.headers.get('content-disposition') ?? '')?.[1]
  const a = document.createElement('a')
  a.href = URL.createObjectURL(await r.blob())
  a.download = propuesto ?? nombre
  document.body.appendChild(a); a.click(); a.remove()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}

// ------------------------------------------------------------------ A contra B
export interface Capacidad { asesores: number; llamadas: number; dias: number }
export interface CoberturaLado {
  contactos: number; desembolsos_cubiertos: number; pct_cubierto: number; contactos_50: number; contactos_80: number; asesores_80: number
}
/** cobertura = null mientras se arrastra (la calcula la API al soltar) */
export interface LadoComparacion { tasa: number; total: number; margen: number; esperados: number; cobertura: CoberturaLado | null }
export interface LoteComparado { lote: string; a: number; b: number; delta: number; delta_pct: number | null; azar: number; supera_azar: boolean }
export interface DiferenciaComparacion {
  tasa: number; total: number; margen: number; veces_margen: number; cambio_real: boolean; lectura: string; costo_por_lote: number
  pct_cubierto: number | null; contactos_50: number | null; contactos_80: number | null; asesores_80: number | null; lotes_sobre_azar: number
}
export interface Comparacion {
  modo: 'tasas' | 'corridas'; a: LadoComparacion; b: LadoComparacion; diferencia: DiferenciaComparacion
  lotes: LoteComparado[]; capacidad: Capacidad & { contactos: number }
  /** true si viene de la API (exacta); false si es la vista previa con la rejilla local */
  exacta?: boolean
}

const paramsComparar = (ta: number, tb: number, cap: Capacidad, otra?: string | null): Params =>
  ({ tasa_a: String(ta), tasa_b: String(tb), asesores: cap.asesores, llamadas: cap.llamadas, dias: cap.dias, otra: otra ?? undefined })

export async function compararTasas(corrida: string, ta: number, tb: number, cap: Capacidad, otra?: string | null): Promise<Comparacion> {
  const c = await pedir<Comparacion>(`${rutaCorrida(corrida)}/comparar`, paramsComparar(ta, tb, cap, otra), 30000)
  return { ...c, exacta: true }
}
export const urlComparacion = (corrida: string, formato: 'csv' | 'xlsx', ta: number, tb: number, cap: Capacidad, otra?: string | null) =>
  url(`${rutaCorrida(corrida)}/comparar.${formato}`, paramsComparar(ta, tb, cap, otra))

const miles = (x: number) => String(Math.round(Math.abs(x))).replace(/\B(?=(\d{3})+(?!\d))/g, '.')
const conSigno = (x: number) => (x > 0 ? '+' : x < 0 ? '−' : '±') + miles(x)

/** Vista previa mientras se arrastra: solo resta los totales de la rejilla precalculada (no calcula probabilidades).
 *  Al soltar, la reemplaza la respuesta exacta de la API. Las reglas de la lectura son las mismas del backend. */
export function compararLocal(d: Instantanea, ta: number, tb: number, cap: Capacidad): Comparacion {
  const la = lotesDeRejilla(d, ta), lb = lotesDeRejilla(d, tb)
  const enB = Object.fromEntries(lb.lotes.map(l => [l.lote, l]))
  const lotes = la.lotes.filter(l => enB[l.lote]).map(l => {
    const b = enB[l.lote], delta = b.total - l.total, azar = Math.max(l.incertidumbre, b.incertidumbre)
    return { lote: l.lote, a: l.total, b: b.total, delta, delta_pct: l.total ? delta / l.total : null, azar, supera_azar: Math.abs(delta) > azar }
  })
  const diff = lb.total - la.total, margen = Math.max(la.incertidumbre_total, lb.incertidumbre_total)
  const veces = margen ? Math.abs(diff) / margen : 0
  const lectura = diff === 0 ? 'A y B dan el mismo total: no hay diferencia.'
    : veces >= 2 ? `La diferencia de ${conSigno(diff)} clientes es ${Math.round(veces)} veces el margen por azar (±${miles(margen)}): es otro escenario, no ruido.`
    : veces > 1 ? `La diferencia de ${conSigno(diff)} clientes es ${veces.toFixed(1).replace('.', ',')} veces el margen por azar (±${miles(margen)}): supera el ruido, pero por poco.`
    : `La diferencia de ${conSigno(diff)} clientes es menor que el margen por azar (±${miles(margen)}): está dentro del ruido.`
  const lado = (l: Lotes): LadoComparacion => ({ tasa: l.tasa, total: l.total, margen: l.incertidumbre_total, esperados: l.total, cobertura: null })
  return {
    modo: 'tasas', a: { ...lado(la), tasa: ta }, b: { ...lado(lb), tasa: tb }, lotes, exacta: false,
    capacidad: { ...cap, contactos: cap.asesores * cap.llamadas * cap.dias },
    diferencia: { tasa: tb - ta, total: diff, margen, veces_margen: veces, cambio_real: veces > 1, lectura,
                  costo_por_lote: lotes.length ? lotes.reduce((s, l) => s + Math.abs(l.delta), 0) / lotes.length : 0,
                  pct_cubierto: null, contactos_50: null, contactos_80: null, asesores_80: null,
                  lotes_sobre_azar: lotes.filter(l => l.supera_azar).length },
  }
}

export interface SupuestosCampana {
  pct_asesor: number; minutos: number; horas: number; dias: number
}
export interface Personal {
  supuestos: SupuestosCampana; desembolsos_por_punto: number; asesores_por_punto: number
  escenarios: (Escenario & { asesores: number; diferencia: number })[]
}
export const personalCorrida = (id: string, supuestos: SupuestosCampana) =>
  pedir<Personal>(rutaCorrida(id) + '/personal', { ...supuestos })
export const segmentosCampana = (id: string, tasa: number) =>
  pedir<Segmentos>(rutaCorrida(id) + '/segmentos', { tasa })
export const coberturaCampana = (id: string, tasa: number, contactos: number) =>
  pedir<Cobertura>(rutaCorrida(id) + '/cobertura', { tasa, contactos })
export const prioridadCampana = (id: string, tasa: number, top: number) =>
  pedir<Prioridad>(rutaCorrida(id) + '/clientes/prioridad', { tasa, top })
export const urlPrioridadCampana = (id: string, tasa: number, top: number, formato: 'csv' | 'xlsx') =>
  url(rutaCorrida(id) + '/clientes/prioridad.' + formato, { tasa, top })

export const urlInformePdf = (id: string, vista: VistaTasa, supuestos: SupuestosCampana) =>
  url(rutaCorrida(id) + '/informe.pdf', { ...paramsVista(vista), ...supuestos })
