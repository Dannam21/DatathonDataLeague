import { useMemo } from 'react'
import type { Capacidad, Cobertura, Lote, Prioridad, VistaTasa } from '../api'
import DescargasLote from './DescargasLote'
import { entero, pct } from '../formato'

interface Props {
  cobertura: Cobertura
  totalEsperado: number
  prioridad: Prioridad | null
  lote: Lote | null
  onTodos: () => void
  mes?: string
  /** para descargar el informe del lote: corrida abierta (null sin API), lotes y la tasa o escenario en pantalla */
  descarga: { corrida: string | null; lotes: string[]; vista: VistaTasa }
  /** asesores × llamadas × días: lo comparte con el panel A vs B */
  capacidad: Capacidad
  onCapacidad: (c: Capacidad) => void
}

function interpolar(c: Cobertura, contactos: number): number {
  const pts = [{ clientes: 0, pct_desembolsos: 0 }, ...c.curva]
  if (contactos >= c.clientes) return 1
  for (let i = 1; i < pts.length; i++) {
    if (contactos <= pts[i].clientes) {
      const a = pts[i - 1], b = pts[i]
      return a.pct_desembolsos + (b.pct_desembolsos - a.pct_desembolsos) * (contactos - a.clientes) / (b.clientes - a.clientes)
    }
  }
  return 1
}

export default function Llamadas({ cobertura, totalEsperado, prioridad, lote, onTodos, mes = 'el próximo mes', descarga, capacidad, onCapacidad }: Props) {
  const { asesores, llamadas, dias } = capacidad
  const setAsesores = (n: number) => onCapacidad({ ...capacidad, asesores: n })
  const setLlamadas = (n: number) => onCapacidad({ ...capacidad, llamadas: n })
  const setDias = (n: number) => onCapacidad({ ...capacidad, dias: n })
  const contactos = Math.min(asesores * llamadas * dias, cobertura.clientes)
  const cubre = interpolar(cobertura, contactos)
  const azar = contactos / cobertura.clientes

  const camino = useMemo(() => {
    const W = 420, H = 240
    const pts = [{ pct_clientes: 0, pct_desembolsos: 0 }, ...cobertura.curva]
    return { W, H, d: pts.map((p, i) => `${i ? 'L' : 'M'}${(p.pct_clientes * W).toFixed(1)},${(H - p.pct_desembolsos * H).toFixed(1)}`).join(' ') }
  }, [cobertura])

  const campo = (etq: string, v: number, set: (n: number) => void, max: number) => (
    <label className="campo">
      <span>{etq}</span>
      <input type="number" min={1} max={max} value={v} onChange={e => set(Math.max(1, Math.min(max, Number(e.target.value) || 1)))} />
    </label>
  )

  return (
    <section className="llamadas" aria-labelledby="t-llamadas">
      <div className="capacidad">
        <h2 id="t-llamadas">A quién llamar primero</h2>
        <p>Si el equipo llama en orden de probabilidad, ¿cuánto de {mes} alcanza a tocar?</p>
        <div className="campos">
          {campo('Asesores', asesores, setAsesores, 500)}
          {campo('Llamadas por día', llamadas, setLlamadas, 200)}
          {campo('Días hábiles', dias, setDias, 31)}
        </div>
        <p className="resultado">
          <b>{entero(contactos)}</b> contactos alcanzan a <b>{pct(cubre, 0)}</b> de los {entero(totalEsperado)} desembolsos esperados.
          <span> Llamando al azar serían {pct(azar, 0)}.</span>
        </p>
        <svg viewBox={`-50 -12 ${camino.W + 66} ${camino.H + 46}`} className="curva" role="img"
             aria-label={`Con ${pct(azar, 0)} de los clientes se cubre ${pct(cubre, 0)} de los desembolsos`}>
          <line x1={0} y1={camino.H} x2={camino.W} y2={0} className="diag" />
          <path d={camino.d} className="linea" />
          <line x1={azar * camino.W} x2={azar * camino.W} y1={camino.H} y2={camino.H - cubre * camino.H} className="guia" />
          <line x1={0} x2={azar * camino.W} y1={camino.H - cubre * camino.H} y2={camino.H - cubre * camino.H} className="guia" />
          <circle cx={azar * camino.W} cy={camino.H - cubre * camino.H} r={6} className="punto" />
          <text x={0} y={camino.H + 22} className="eje">0 %</text>
          <text x={camino.W} y={camino.H + 22} textAnchor="end" className="eje">100 % de clientes llamados</text>
          <text x={-8} y={4} textAnchor="end" className="eje">100 %</text>
          <text x={-8} y={camino.H} textAnchor="end" className="eje">0</text>
          <text x={camino.W - 6} y={camino.H * 0.28} textAnchor="end" className="eje">al azar</text>
        </svg>
      </div>

      <div className="cola">
        <div className="cola-cab">
          <h3>{lote ? `Lote ${lote.lote}` : 'Todos los lotes'}</h3>
          {lote
            ? <p>{entero(lote.total)} desembolsos esperados entre {entero(lote.clientes)} clientes · <button className="enlace" onClick={onTodos}>ver todos</button></p>
            : <p>Toca un tubo de arriba para ver la cola de ese lote.</p>}
          <p className="nota">Probabilidad con la tasa de nuestra estimación; al lado, lo que más la sube.</p>
        </div>
        <DescargasLote corrida={descarga.corrida} lote={lote?.lote ?? null} lotes={descarga.lotes} vista={descarga.vista} />
        <ol className="tarjetas">
          {(prioridad?.clientes ?? []).slice(0, lote ? 25 : 30).map(c => (
            <li key={c.id}>
              <span className="rk">#{entero(c.ranking)}</span>
              <span className="id">{c.id}{!lote && <small>{c.lote}</small>}</span>
              <span className="prob" style={{ ['--p' as string]: c.probabilidad }}>{pct(c.probabilidad, 0)}</span>
              <span className="motivos">{c.motivos.map(m => <span key={m.variable}>{m.etiqueta} <b>{m.valor}</b></span>)}</span>
            </li>
          ))}
        </ol>
      </div>
    </section>
  )
}
