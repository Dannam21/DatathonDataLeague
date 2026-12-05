import { useState } from 'react'
import type { Instantanea } from '../api'
import { dec, entero, mesCorte, mesObjetivo, nombreEscenario, pct } from '../formato'

interface Props { d: Instantanea; tasa: number; incertidumbreLote: number }

const PASOS = ['Quién', 'Cuánto', 'Por lote', 'Comprobado'] as const

export default function Recorrido({ d, tasa, incertidumbreLote }: Props) {
  const [paso, setPaso] = useState(0)
  return (
    <section className="recorrido" aria-labelledby="t-recorrido">
      <header>
        <h2 id="t-recorrido">Cómo llegamos al número</h2>
        <p>Cuatro pasos, en el orden en que los calcula el modelo.</p>
      </header>
      <ol className="pasos" role="tablist">
        {PASOS.map((p, i) => (
          <li key={p}>
            <button role="tab" aria-selected={paso === i} className={paso === i ? 'activo' : ''} onClick={() => setPaso(i)}>
              <span className="n">{i + 1}</span>{p}
            </button>
          </li>
        ))}
      </ol>
      <div className="panel" role="tabpanel">
        {paso === 0 && <Quien d={d} />}
        {paso === 1 && <Cuanto d={d} tasa={tasa} />}
        {paso === 2 && <PorLote d={d} incertidumbreLote={incertidumbreLote} />}
        {paso === 3 && <Comprobado d={d} />}
      </div>
      <div className="navegar">
        <button disabled={paso === 0} onClick={() => setPaso(paso - 1)}>Anterior</button>
        <button disabled={paso === PASOS.length - 1} onClick={() => setPaso(paso + 1)}>Siguiente</button>
      </div>
    </section>
  )
}

function Quien({ d }: { d: Instantanea }) {
  const vs = d.variables.slice(0, 8); const max = vs[0]?.importancia_pct ?? 1
  const aucs = d.validacion.backtest_modelo.map(b => b.auc)
  return (
    <div className="dos">
      <div className="texto">
        <h3>Primero, quién es más propenso</h3>
        <p>Un modelo LightGBM ordena a los {entero(d.salud.clientes)} clientes según su probabilidad de desembolsar.
          Cada mes entra con su propia tasa como punto de partida, así que aprende el perfil del cliente y no lo alto o bajo que fue el mes.</p>
        {aucs.length > 0 && <p className="dato">Prediciendo cada mes con un modelo que no lo vio: AUC entre {dec(Math.min(...aucs))} y {dec(Math.max(...aucs))}.</p>}
      </div>
      <ul className="barras" aria-label="Variables que más pesan">
        {vs.map(v => (
          <li key={v.variable}>
            <span className="etq">{v.etiqueta}</span>
            <span className="pista"><span style={{ width: `${(v.importancia_pct / max) * 100}%` }} /></span>
            <span className="val">{dec(v.importancia_pct, 1)} %</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

function Cuanto({ d, tasa }: { d: Instantanea; tasa: number }) {
  const n = d.nivel; const max = Math.max(...n.meses.map(m => m.tasa), tasa) * 1.12
  const objetivo = n.corte_prueba ? mesObjetivo(n.corte_prueba) : 'próximo'
  return (
    <div className="dos">
      <div className="texto">
        <h3>Después, cuántos en total</h3>
        <p>El nivel no sale del modelo: sale de una regla. Se toma el último mes normal ({mesCorte(n.mes_base)}, {pct(n.tasa_base)})
          y se ajusta por quiénes son los clientes de este corte (×{dec(n.factor_composicion, 4)}).
          {n.meses.some(m => !m.normal) && <>El corte de {n.meses.filter(m => !m.normal).map(m => mesCorte(m.mes)).join(' y ')} queda fuera porque supera {dec(n.umbral_atipico)} veces la mediana.</>}</p>
        <p className="formula">
          {pct(n.tasa_base)} × {dec(n.factor_composicion, 4)} = <b>{pct(n.tasa_estimada)}</b>
          {Math.abs(tasa - n.tasa_estimada) > 1e-6 && <> · con ajuste: <b>{pct(tasa)}</b></>}
        </p>
      </div>
      <div className="meses-caja">
      <p className="leyenda">Por mes de corte: cada barra es la tasa de desembolso del mes siguiente.</p>
      <div className="meses" aria-label="Tasa del mes siguiente por corte">
        {n.meses.map(m => (
          <div key={m.mes} className={`mes ${m.normal ? '' : 'atipico'} ${m.mes === n.mes_base ? 'base' : ''}`}>
            <span className="v">{pct(m.tasa, 1)}</span>
            <span className="col" style={{ height: `${(m.tasa / max) * 100}%` }} />
            <span className="m">{mesCorte(m.mes)}</span>
            <span className="nota">{m.normal ? (m.mes === n.mes_base ? 'base' : '') : 'atípico'}</span>
          </div>
        ))}
        <div className="mes objetivo">
          <span className="v">{pct(tasa, 1)}</span>
          <span className="col" style={{ height: `${(tasa / max) * 100}%` }} />
          <span className="m">{n.corte_prueba ? mesCorte(n.corte_prueba) : 'prueba'}</span>
          <span className="nota">→ {objetivo}, estimado</span>
        </div>
      </div>
      </div>
    </div>
  )
}

function PorLote({ d, incertidumbreLote }: { d: Instantanea; incertidumbreLote: number }) {
  const a = d.validacion.lotes_aleatorios
  const bt = d.validacion.backtest_modelo
  const maeMod = bt.length ? bt.reduce((s, b) => s + b.MAE_modelo, 0) / bt.length : null
  const maeUni = bt.length ? bt.reduce((s, b) => s + b.MAE_uniforme, 0) / bt.length : null
  const corte = bt.length ? bt.reduce((s, b) => s + b.MAE_corte_0_5, 0) / bt.length : null
  return (
    <div className="dos">
      <div className="texto">
        <h3>Luego, se reparte por lote</h3>
        <p>Cada lote suma las probabilidades de sus clientes. No se cuentan los que pasan de 50 %: eso subestima muchísimo.
          Los lotes están armados al azar (dispersión real / azar = {dec(a.cociente, 3)}), así que todos rondan el mismo valor.</p>
        <p className="dato">Aunque la tasa fuera exacta, cada lote se mueve unos ±{entero(incertidumbreLote)} clientes por puro azar.</p>
      </div>
      {maeMod !== null && maeUni !== null && corte !== null && (
        <dl className="comparar">
          <div><dt>Sumar probabilidades</dt><dd>{dec(maeMod, 1)}</dd></div>
          <div><dt>Misma probabilidad a todos</dt><dd>{dec(maeUni, 1)}</dd></div>
          <div className="malo"><dt>Contar los que pasan de 50 %</dt><dd>{entero(corte)}</dd></div>
          <p className="pie">Error medio por lote en los {bt.length} meses de prueba (menos es mejor).</p>
        </dl>
      )}
    </div>
  )
}

function Comprobado({ d }: { d: Instantanea }) {
  const k = d.validacion.kaggle
  const reglas = d.validacion.backtest_regla.filter(r => r.regla === 'regla_completa')
  if (!k.length) {
    return (
      <div className="dos">
        <div className="texto">
          <h3>Comprobado con el pasado</h3>
          {reglas.length ? <p>Se reentrenó con tus datos y se probó la regla de nivel usando solo los meses anteriores a cada corte.
            El error por lote del modelo, mes a mes, está en el informe (sección 8).</p>
            : <p>Esta corrida usó el modelo vigente: no se volvieron a correr los backtests. Para validarlo con tus datos,
              procesa una corrida en modo «Reentrenar con mis datos».</p>}
          <p className="dato">Los números se calculan con el mismo código que reproduce byte a byte el envío a Kaggle.</p>
        </div>
        {reglas.length > 0 && (
          <table className="kaggle">
            <thead><tr><th>Corte</th><th>Tasa usada</th><th>Tasa real</th><th>Error</th></tr></thead>
            <tbody>{reglas.map(r => (
              <tr key={r.mes_corte}><td>{mesCorte(r.mes_corte)}</td><td>{pct(r.tasa_usada)}</td><td>{pct(r.tasa_real)}</td>
                <td>{dec(r.error_pts)} pts</td></tr>))}
            </tbody>
          </table>
        )}
      </div>
    )
  }
  return (
    <div className="dos">
      <div className="texto">
        <h3>Y se comprobó dos veces</h3>
        <p>Con el pasado: la regla, usando solo meses anteriores, {reglas[0] && <>acertó {mesCorte(reglas[0].mes_corte)} por {dec(Math.abs(reglas[0].error_pts))} puntos
          y falló el pico, que ninguna regla anticipa. </>} Con Kaggle: los 4 envíos son el mismo modelo a distinta tasa.</p>
        <p className="dato">El código reproduce byte a byte el envío seleccionado: hay una prueba automática que lo exige.</p>
      </div>
      <table className="kaggle">
        <thead><tr><th>Envío</th><th>Público</th><th>Privado</th></tr></thead>
        <tbody>{k.map(r => (
          <tr key={r.escenario} className={r.seleccionado ? 'sel' : ''}>
            <td>{nombreEscenario(r.escenario)}{r.seleccionado && <small> seleccionado</small>}</td>
            <td>{dec(r.publico)}</td><td>{dec(r.privado)}</td>
          </tr>))}
        </tbody>
      </table>
    </div>
  )
}
