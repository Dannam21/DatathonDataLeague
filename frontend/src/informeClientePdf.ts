import type { Cliente } from './api'
import { entero, pct } from './formato'

export function descargarInformeCliente(cliente: Cliente, nivel: string) {
  const lineas = [
    'Informe de prioridad comercial',
    `Cliente: ${cliente.id} | Lote: ${cliente.lote} | Puesto: ${entero(cliente.ranking)}`,
    `Prioridad ${nivel} | Probabilidad estimada de desembolso: ${pct(cliente.probabilidad)}`,
    `Decil ${cliente.decil} de 10 | El decil 1 agrupa a los clientes mejor posicionados.`,
    'Acción sugerida: ' + (nivel === 'alta' ? 'contactar primero.' : nivel === 'media' ? 'programar seguimiento.' : 'contactar después de las prioridades alta y media.'),
    '',
    'Señales que elevan la estimación:',
    ...cliente.motivos.map(m => `- ${m.etiqueta}: ${m.valor}`),
    ...(cliente.motivos.length ? [] : ['No hay señales disponibles para este cliente.']),
    '',
    'Cómo interpretar el resultado:',
    'El semáforo organiza el orden de contacto comercial.',
    'Alta: deciles 1 a 3 | Media: 4 a 7 | Baja: 8 a 10.',
    'La probabilidad se refiere al desembolso, no a la solvencia del cliente.',
    'No indica aprobación ni rechazo de crédito.',
  ]
  const hex = (linea: string) => Array.from(linea, c => {
    const n = c.charCodeAt(0)
    return (n >= 32 && n <= 255 ? n : 63).toString(16).padStart(2, '0')
  }).join('')
  const cuerpo = lineas.slice(1).flatMap(l => l.match(/.{1,78}(?:\s|$)|.{1,78}/gu) ?? [''])
  const color = nivel === 'alta' ? '0.08 0.32 0.18' : nivel === 'media' ? '0.40 0.26 0' : '0.52 0.15 0.10'
  const stream = [
    '0.93 0.95 0.95 rg 0 732 612 60 re f',
    '0.93 0.96 0.95 rg 32 626 548 100 re f',
    `${color} rg 32 626 4 100 re f`,
    '0.06 0.32 0.34 RG 2 w 42 730 m 570 730 l S',
    `BT /F2 24 Tf 0.08 0.13 0.24 rg 42 748 Td <${hex(lineas[0])}> Tj ET`,
    '0.82 0.87 0.87 RG 0.7 w 42 62 m 570 62 l S',
    `BT /F1 10 Tf 0.06 0.32 0.34 rg 42 45 Td <${hex('Marea | Planificación comercial')}> Tj ET`,
    ...cuerpo.map((l, i) => `BT /${i === 1 || l.endsWith(':') ? 'F2' : 'F1'} 12 Tf ${i === 1 ? color : '0.08 0.13 0.24'} rg 42 ${710 - i * 22} Td <${hex(l)}> Tj ET`),
  ].join('\n') + '\n'
  const objetos = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R /F2 6 0 R >> >> /Contents 5 0 R >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
    `<< /Length ${stream.length} >>\nstream\n${stream}endstream`,
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>',
  ]
  let pdf = '%PDF-1.4\n'
  const offsets = objetos.map((objeto, i) => {
    const offset = pdf.length
    pdf += `${i + 1} 0 obj\n${objeto}\nendobj\n`
    return offset
  })
  const xref = pdf.length
  pdf += `xref\n0 7\n0000000000 65535 f \n${offsets.map(o => String(o).padStart(10, '0') + ' 00000 n \n').join('')}trailer\n<< /Size 7 /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`
  const nombre = `prioridad-${cliente.id.replace(/[^a-z0-9_-]/gi, '_')}.pdf`
  const href = URL.createObjectURL(new Blob([pdf], { type: 'application/pdf' }))
  const enlace = document.createElement('a')
  enlace.href = href
  enlace.download = nombre
  enlace.click()
  setTimeout(() => URL.revokeObjectURL(href), 1000)
  return nombre
}
