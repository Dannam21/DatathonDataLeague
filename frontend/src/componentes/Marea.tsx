import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import type { Lote } from '../api'
import { dec, entero, pct, pts, signo } from '../formato'

export type Marcador = 'A' | 'B'

/** Modo «Comparar dos tasas»: A es la tasa de la línea (los tubos se llenan hasta A); B es la otra. */
export interface DosTasas {
  /** null en «corrida contra corrida»: B es la otra corrida a la tasa A (sin marcador propio) */
  tasaB: number | null
  /** total de cada lote en B (rejilla local mientras se arrastra; la API al soltar) */
  totalesB: Record<string, number>
  etiquetaB?: string
  activo: Marcador
  onMoverB: (t: number, final: boolean) => void
  onActivo: (m: Marcador) => void
  onSalir: () => void
}

interface Props {
  lotes: Lote[]
  tasa: number
  pico: number | null
  picoEtiqueta: string
  seleccionado: string | null
  onTasa: (t: number, final: boolean) => void
  onSeleccion: (lote: string | null) => void
  /** mes que se estima (para lectores de pantalla) */
  mes?: string
  /** total por lote de otra corrida, superpuesto como una marca punteada */
  comparar?: { etiqueta: string; totales: Record<string, number> } | null
  dos?: DosTasas | null
}

const W = 1000, H = 470, X0 = 116, X1 = 932, Y0 = 26, Y1 = 404
const MIN = 0.15, MAX = 0.30
const ASA_W = 100, ASA_H = 30, ASA_X = X0 - ASA_W - 6        // asas a la izquierda, sobre el eje de tasa
const SEPARACION = ASA_H + 4                                    // dos asas nunca a menos de esto (no se enciman)
const limitar = (t: number) => Math.min(MAX, Math.max(MIN, t))

type Arrastre = 'nivel' | Marcador | null

export default function Marea({ lotes, tasa, pico, picoEtiqueta, seleccionado, onTasa, onSeleccion, mes = 'el próximo mes', comparar = null, dos = null }: Props) {
  const svg = useRef<SVGSVGElement>(null)
  const [arrastre, setArrastre] = useState<Arrastre>(null)
  const [lleno, setLleno] = useState(false)
  useEffect(() => { const t = setTimeout(() => setLleno(true), 120); return () => clearTimeout(t) }, [])

  const prom = lotes.reduce((a, l) => a + l.clientes, 0) / Math.max(lotes.length, 1)
  const maxOtros = Math.max(0, ...lotes.map(l => Math.max(comparar?.totales[l.lote] ?? 0, dos?.totalesB[l.lote] ?? 0)))
  const ymax = Math.max(0.32 * prom, maxOtros * 1.1)
  const y = (c: number) => Y1 - (c / ymax) * (Y1 - Y0)
  const yTasa = (t: number) => y(t * prom)
  const tasaDeY = (py: number) => limitar(((Y1 - py) / (Y1 - Y0)) * ymax / prom)

  const paso = (X1 - X0) / lotes.length
  const ancho = paso * 0.58

  const aSvg = (e: PointerEvent) => new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.current!.getScreenCTM()!.inverse()).y
  const mover = (q: Arrastre, t: number, final: boolean) => {
    if (q === 'B') dos?.onMoverB(t, final)
    else if (q) onTasa(t, final)
  }
  const alMover = (e: PointerEvent<SVGElement>) => { if (arrastre) mover(arrastre, tasaDeY(aSvg(e)), false) }
  const alSoltar = (e: PointerEvent<SVGElement>) => {
    if (!arrastre) return
    const q = arrastre
    setArrastre(null); mover(q, tasaDeY(aSvg(e)), true)
  }
  const empezar = (q: Exclude<Arrastre, null>) => (e: PointerEvent<SVGElement>) => {
    e.stopPropagation()
    svg.current?.setPointerCapture?.(e.pointerId)
    if (q !== 'nivel') dos?.onActivo(q)
    setArrastre(q)
  }
  const teclado = (q: Exclude<Arrastre, null>, actual: number) => (e: KeyboardEvent) => {
    if (e.key === 'Escape' && dos) { e.preventDefault(); dos.onSalir(); return }
    const dir = e.key === 'ArrowUp' || e.key === 'ArrowRight' ? 1 : e.key === 'ArrowDown' || e.key === 'ArrowLeft' ? -1 : 0
    if (!dir) return
    e.preventDefault()
    // flecha: 0,05 pts; Shift: al siguiente múltiplo de 0,5 pts (así se llega a 25,00 % exacto)
    const g = 0.005
    const t = e.shiftKey ? (dir > 0 ? Math.floor(actual / g + 1e-6) + 1 : Math.ceil(actual / g - 1e-6) - 1) * g : actual + dir * 0.0005
    mover(q, limitar(Math.round(t * 1e6) / 1e6), true)
  }

  // ------------------------------------------------ posiciones de líneas y asas
  const enDos = dos !== null
  const tasaB = dos?.tasaB ?? null
  const yA = yTasa(tasa)
  const yB = tasaB !== null ? yTasa(tasaB) : null
  let asaA = yA, asaB = yB
  if (yB !== null && Math.abs(yA - yB) < SEPARACION) {         // muy juntas: se separan alrededor del punto medio
    const medio = (yA + yB) / 2, arriba = yA <= yB ? 'A' : 'B'
    asaA = medio + (arriba === 'A' ? -1 : 1) * SEPARACION / 2
    asaB = medio + (arriba === 'B' ? -1 : 1) * SEPARACION / 2
  }
  const asas = [asaA, ...(asaB !== null ? [asaB] : [])]
  // un texto del eje se oculta si un asa pasa por encima (antes el asa de 21,36 % tapaba «20 %»)
  const tapado = (yt: number) => asas.some(a => Math.abs(a - yt) < ASA_H / 2 + 8)

  const ticksTasa = [0.15, 0.20, 0.25, 0.30]
  const ticksCli = [0, 250, 500, 750, 1000].filter(c => c <= ymax)
  const deltaTasa = tasaB !== null ? tasaB - tasa : 0
  const yPico = pico ? yTasa(pico) : null
  // etiqueta de la diferencia (eje derecho): centrada en la franja; si la franja es angosta, junto a ella sin salirse
  const yDif = yB !== null ? Math.min(Y1 - 12, Math.max(Y0 + 4, (yA + yB) / 2)) : 0
  const chocaConDiferencia = (yt: number) => yB !== null && Math.abs(deltaTasa) > 0.00001 && yt > yDif - 18 && yt < yDif + 20

  const asa = (cual: 'nivel' | Marcador, yLinea: number, yAsa: number, t: number, etiqueta: string, total: number | null) => (
    <g className={`marcador ${cual === 'nivel' ? 'nivel' : `m-${cual}`} ${dos && cual !== 'nivel' && dos.activo === cual ? 'activo' : ''}`}
       tabIndex={0} role="slider" aria-orientation="vertical"
       aria-label={cual === 'nivel' ? `Tasa de ${mes}` : `Marcador ${cual}: tasa de ${mes}${cual === 'B' && dos?.etiquetaB ? ` (${dos.etiquetaB})` : ''}`}
       aria-valuemin={MIN * 100} aria-valuemax={MAX * 100} aria-valuenow={+(t * 100).toFixed(2)}
       aria-valuetext={`${cual === 'nivel' ? '' : `${cual}: `}${pct(t)}${total !== null ? `, ${entero(total)} clientes` : ''}`}
       onKeyDown={teclado(cual, t)} onFocus={() => { if (cual !== 'nivel') dos?.onActivo(cual) }}
       onPointerDown={empezar(cual)}>
      <line x1={X0 - 6} x2={X1} y1={yLinea} y2={yLinea} className="marcador-golpe" />
      <line x1={X0 - 6} x2={X1} y1={yLinea} y2={yLinea} className="marcador-linea" />
      {Math.abs(yAsa - yLinea) > 1 && <path d={`M${ASA_X + ASA_W} ${yAsa} L${X0 - 6} ${yLinea}`} className="marcador-guia" />}
      <g transform={`translate(${ASA_X}, ${yAsa - ASA_H / 2})`} className="marcador-asa">
        <rect width={ASA_W} height={ASA_H} rx={ASA_H / 2} />
        <text x={ASA_W / 2} y={20} textAnchor="middle">{etiqueta}</text>
      </g>
    </g>
  )

  const totalA = lotes.reduce((s, l) => s + l.total, 0)
  const totalB = dos ? lotes.reduce((s, l) => s + (dos.totalesB[l.lote] ?? 0), 0) : 0

  return (
    <svg ref={svg} viewBox={`0 0 ${W} ${H}`} className={`marea ${arrastre ? 'arrastrando' : ''} ${enDos ? 'en-dos' : ''}`}
         onPointerMove={alMover} onPointerUp={alSoltar} onPointerLeave={alSoltar}
         role="group" aria-label={enDos ? `Comparación: A ${pct(tasa)} con ${entero(totalA)} clientes; B ${tasaB !== null ? pct(tasaB) : dos?.etiquetaB ?? ''} con ${entero(totalB)}`
           : `Tasa de ${pct(tasa)}: ${lotes.length} lotes`}>
      <defs>
        <linearGradient id="agua" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="var(--marea-clara)" />
          <stop offset="0.08" stopColor="var(--marea)" />
          <stop offset="1" stopColor="var(--marea-honda)" />
        </linearGradient>
        <pattern id="rayas-b" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="7" height="7" fill="#f2a541" fillOpacity=".38" />
          <line x1="0" y1="0" x2="0" y2="7" stroke="#c97f12" strokeWidth="3" />
        </pattern>
        <pattern id="rayas-recorte" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">
          <rect width="7" height="7" fill="#fbfcfc" fillOpacity=".72" />
          <line x1="0" y1="0" x2="0" y2="7" stroke="#c8553d" strokeWidth="1.6" />
        </pattern>
        <clipPath id="vidrio">{lotes.map((l, i) => (
          <rect key={l.lote} x={X0 + i * paso + (paso - ancho) / 2} y={Y0} width={ancho} height={Y1 - Y0} rx={ancho / 2.4} />
        ))}</clipPath>
      </defs>

      {/* eje de clientes (derecha) */}
      {ticksCli.map(c => (
        <g key={c} className="eje">
          <line x1={X0} x2={X1} y1={y(c)} y2={y(c)} className="reja" />
          {!chocaConDiferencia(y(c) + 4) && <text x={X1 + 8} y={y(c) + 4}>{entero(c)}</text>}
        </g>
      ))}
      <text x={X1 + 8} y={Y0 - 10} className="eje-titulo">clientes</text>

      {/* clic en el eje de tasa: coloca el marcador activo (o la línea) */}
      <rect x={0} y={Y0 - 4} width={X0 - 2} height={Y1 - Y0 + 8} className="eje-tasa-golpe" aria-hidden="true"
            onPointerDown={e => {
              const q: Exclude<Arrastre, null> = dos && dos.tasaB !== null ? dos.activo : 'nivel'
              mover(q, tasaDeY(aSvg(e)), false); empezar(q)(e)
            }} />

      {/* franja entre A y B, con la diferencia */}
      {yB !== null && (
        <g className="franja" aria-hidden="true">
          <rect x={X0} y={Math.min(yA, yB)} width={X1 - X0} height={Math.abs(yA - yB)} className="franja-fondo" />
          <rect x={X0 - 6} y={Math.min(yA, yB)} width={6} height={Math.abs(yA - yB)} className="franja-eje" />
          <rect x={X1} y={Math.min(yA, yB)} width={5} height={Math.abs(yA - yB)} className="franja-eje" />
          {Math.abs(deltaTasa) > 0.00001 && (
            <text x={X1 + 10} y={yDif - 3} className={`franja-texto ${deltaTasa > 0 ? 'mas' : 'menos'}`}>
              <tspan>{pts(deltaTasa).replace(' pts', '')}</tspan>
              <tspan x={X1 + 10} dy={14} className="franja-unidad">pts</tspan>
            </text>
          )}
        </g>
      )}

      {/* eje de tasa (izquierda): el texto que tapa un asa se oculta */}
      {ticksTasa.map(t => !tapado(yTasa(t)) && (
        <text key={t} x={X0 - 14} y={yTasa(t) + 4} textAnchor="end" className="eje">{Math.round(t * 100)} %</text>
      ))}
      <text x={X0 - 14} y={Y0 - 10} textAnchor="end" className="eje-titulo">tasa</text>

      {/* tubos: líquido hasta A; con B, la diferencia rayada (o recortada si B < A) */}
      <g clipPath="url(#vidrio)">
        {lotes.map((l, i) => {
          const x = X0 + i * paso + (paso - ancho) / 2
          const escala = lleno ? l.total / ymax : 0
          const b = dos?.totalesB[l.lote]
          return (
            <g key={l.lote}>
              {!enDos && <rect x={x} y={y(l.total + l.incertidumbre)} width={ancho} height={(2 * l.incertidumbre / ymax) * (Y1 - Y0)}
                               className="banda" style={{ opacity: lleno ? 1 : 0 }} />}
              <rect x={x} y={Y0} width={ancho} height={Y1 - Y0} fill="url(#agua)" className="liquido"
                    style={{ transform: `scaleY(${escala})` }} />
              {b !== undefined && b > l.total && <rect x={x} y={y(b)} width={ancho} height={y(l.total) - y(b)} fill="url(#rayas-b)" className="tramo-b" />}
              {b !== undefined && b < l.total && <rect x={x} y={y(l.total)} width={ancho} height={y(b) - y(l.total)} fill="url(#rayas-recorte)" className="tramo-b" />}
            </g>
          )
        })}
      </g>
      {lotes.map((l, i) => {
        const x = X0 + i * paso + (paso - ancho) / 2
        const sel = seleccionado === l.lote
        const b = dos?.totalesB[l.lote]
        const delta = b !== undefined ? b - l.total : null
        return (
          <g key={l.lote} className={`tubo ${sel ? 'sel' : ''}`} onClick={() => onSeleccion(sel ? null : l.lote)}
             role="button" tabIndex={0} aria-pressed={sel}
             aria-label={`Lote ${l.lote}: ${entero(l.total)} de ${entero(l.clientes)} clientes` +
               (delta !== null ? `; en B ${entero(b ?? 0)} (${signo(delta)})` : '') +
               (comparar && comparar.totales[l.lote] !== undefined ? `; ${comparar.etiqueta}: ${entero(comparar.totales[l.lote])}` : '')}
             onKeyDown={e => {
               if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSeleccion(sel ? null : l.lote) }
               if (e.key === 'Escape' && dos) dos.onSalir()
             }}>
            <rect x={x - 3} y={Y0 - 3} width={ancho + 6} height={Y1 - Y0 + 6} rx={ancho / 2.2} className="golpe" />
            <rect x={x} y={Y0} width={ancho} height={Y1 - Y0} rx={ancho / 2.4} className="vidrio" />
            {/* el total de A va bajo el tramo de diferencia (si B < A, el recorte no lo tapa) */}
            <text x={x + ancho / 2} y={Math.max(y(b !== undefined ? Math.min(l.total, b) : l.total) + 17, Y0 + 14)} textAnchor="middle" className="cuenta">{l.total}</text>
            {delta !== null && b !== undefined && (
              <text x={x + ancho / 2} y={Math.max(y(Math.max(l.total, b)) - 6, Y0 - 6)} textAnchor="middle"
                    className={`delta-lote ${delta > 0 ? 'mas' : delta < 0 ? 'menos' : ''}`}>{signo(delta)}</text>
            )}
            <text x={x + ancho / 2} y={Y1 + 22} textAnchor="middle" className="nombre-lote">{l.lote.replace('L', '')}</text>
          </g>
        )
      })}
      <text x={(X0 + X1) / 2} y={Y1 + 46} textAnchor="middle" className="eje-titulo">lote</text>

      {/* comparación: el total de otra corrida en cada tubo */}
      {comparar && !enDos && (
        <g className="comparar-marcas" aria-hidden="true">
          {lotes.map((l, i) => {
            const v = comparar.totales[l.lote]
            if (v === undefined) return null
            const x = X0 + i * paso + (paso - ancho) / 2
            return <line key={l.lote} x1={x - 5} x2={x + ancho + 5} y1={y(v)} y2={y(v)} />
          })}
          <line x1={X0} x2={X0 + 26} y1={Y1 + 40} y2={Y1 + 40} />
          <text x={X0 + 32} y={Y1 + 44}>{comparar.etiqueta}</text>
        </g>
      )}
      {enDos && (
        <g className="leyenda-dos" aria-hidden="true">
          <rect x={X0} y={Y1 + 34} width={14} height={12} fill="url(#rayas-b)" />
          <text x={X0 + 20} y={Y1 + 44}>B mayor que A</text>
          <rect x={X0 + 128} y={Y1 + 34} width={14} height={12} fill="url(#rayas-recorte)" stroke="#c8553d" strokeWidth=".8" />
          <text x={X0 + 148} y={Y1 + 44}>B menor que A</text>
        </g>
      )}

      {/* referencia: el pico histórico */}
      {pico && pico <= MAX && yPico !== null && (
        <g className="referencia pico">
          <line x1={X0} x2={X1} y1={yPico} y2={yPico} />
          <text x={X1 - 4} y={yPico - 7} textAnchor="end">{picoEtiqueta}: {pct(pico)}</text>
        </g>
      )}

      {/* marcadores: la línea de siempre, o A y B */}
      {!enDos && asa('nivel', yA, yA, tasa, `${dec(tasa * 100)} %`, null)}
      {enDos && tasaB !== null && yB !== null && asaB !== null && asa('B', yB, asaB, tasaB, `B ${dec(tasaB * 100)} %`, totalB)}
      {enDos && asa('A', yA, asaA, tasa, `A ${dec(tasa * 100)} %`, totalA)}
    </svg>
  )
}
