// Rutas mínimas con el hash de la URL (sin librerías): #/subir, #/historial, #/corrida/<id>. Vacío = la corrida activa.
import { useEffect, useState } from 'react'

export type Ruta = { vista: 'resultado'; id: string | null } | { vista: 'subir' } | { vista: 'historial' }

export function leerRuta(hash = window.location.hash): Ruta {
  const partes = hash.replace(/^#\/?/, '').split('/').filter(Boolean)
  if (partes[0] === 'subir') return { vista: 'subir' }
  if (partes[0] === 'historial') return { vista: 'historial' }
  if (partes[0] === 'corrida' && partes[1]) return { vista: 'resultado', id: decodeURIComponent(partes[1]) }
  return { vista: 'resultado', id: null }
}

export const hrefRuta = (r: Ruta) =>
  r.vista === 'subir' ? '#/subir' : r.vista === 'historial' ? '#/historial' : r.id ? `#/corrida/${encodeURIComponent(r.id)}` : '#/'

export const ir = (r: Ruta) => { window.location.hash = hrefRuta(r) }

export function useRuta(): Ruta {
  const [ruta, setRuta] = useState<Ruta>(() => leerRuta())
  useEffect(() => {
    const f = () => setRuta(leerRuta())
    window.addEventListener('hashchange', f)
    return () => window.removeEventListener('hashchange', f)
  }, [])
  return ruta
}
