"""Capturas del modo «Comparar dos tasas» y revisión automática de textos encimados (Playwright + Chrome instalado).

Uso (con reto3 servir y npm run dev corriendo; cambia URL a tu corrida):
    pip install playwright
    python docs/capturas/capturas.py docs/capturas
"""
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = os.environ.get('MAREA_URL', 'http://localhost:5173/#/corrida/20261205-122400-d6zia7')
SALIDA = Path(sys.argv[1] if len(sys.argv) > 1 else '.')
SALIDA.mkdir(parents=True, exist_ok=True)

# textos del SVG y asas que se pisan (área > 4 px²), y elementos del panel que desbordan su caja
REVISAR = r'''() => {
  const visible = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && s.opacity !== '0'; };
  const nombre = e => (e.textContent || e.getAttribute('class') || e.tagName).trim().slice(0, 30);
  const els = [...document.querySelectorAll('svg.marea text, svg.marea .marcador-asa rect')].filter(visible);
  const choques = [];
  for (let i = 0; i < els.length; i++) for (let j = i + 1; j < els.length; j++) {
    const a = els[i], b = els[j];
    const ga = a.closest('.marcador-asa'), gb = b.closest('.marcador-asa');
    if (ga && ga === gb) continue;                              // el texto dentro de su propia asa
    const r = a.getBoundingClientRect(), s = b.getBoundingClientRect();
    const w = Math.min(r.right, s.right) - Math.max(r.left, s.left), h = Math.min(r.bottom, s.bottom) - Math.max(r.top, s.top);
    if (w > 2 && h > 2 && w * h > 4) choques.push([nombre(a), nombre(b), Math.round(w * h)]);
  }
  const tubos = [...document.querySelectorAll('svg.marea .vidrio')];
  for (const t of [...document.querySelectorAll('svg.marea .franja-texto, svg.marea text.eje')].filter(visible))
    for (const v of tubos) {
      const r = t.getBoundingClientRect(), s = v.getBoundingClientRect();
      const w = Math.min(r.right, s.right) - Math.max(r.left, s.left), h = Math.min(r.bottom, s.bottom) - Math.max(r.top, s.top);
      if (w > 1 && h > 1) choques.push([nombre(t), 'tubo', Math.round(w * h)]);
    }
  // los totales de los tubos no deben quedar bajo un tramo de diferencia ni cruzados por una línea A / B
  const tapas = [...document.querySelectorAll('svg.marea .tramo-b, svg.marea .marcador-linea')];
  for (const t of [...document.querySelectorAll('svg.marea text.cuenta')].filter(visible))
    for (const v of tapas) {
      const r = t.getBoundingClientRect(), s = v.getBoundingClientRect();
      const w = Math.min(r.right, s.right) - Math.max(r.left, s.left), h = Math.min(r.bottom, s.bottom) - Math.max(r.top, s.top);
      if (w > 1 && h > 1) choques.push([nombre(t), v.getAttribute('class'), Math.round(w * h)]);
    }
  const desbordes = [...document.querySelectorAll('.comparacion *, .barra-tanque *, .selector-corrida *')]
    .filter(e => visible(e) && !e.closest('.desliza') && e.scrollWidth > e.clientWidth + 2 && getComputedStyle(e).overflow !== 'visible')
    .map(nombre);
  const fuera = [...document.querySelectorAll('.comparacion *')].filter(e => visible(e) && !e.closest('.desliza') &&
    e.getBoundingClientRect().right > document.documentElement.clientWidth + 1).map(nombre).slice(0, 8);
  const t = document.querySelector('.tabla-comp'), caja = t?.parentElement;
  return { tabla_cabe: !t || t.scrollWidth <= caja.clientWidth + 1, choques, desbordes, fuera, ancho: document.documentElement.scrollWidth, ventana: document.documentElement.clientWidth };
}'''


def estado(pg):
    return pg.evaluate('''() => ({
      A: document.querySelector('.marcador.m-A')?.getAttribute('aria-valuetext'),
      B: document.querySelector('.marcador.m-B')?.getAttribute('aria-valuetext'),
      lectura: document.querySelector('.lectura')?.textContent,
      deltas: [...document.querySelectorAll('.delta-lote')].slice(0, 4).map(t => t.textContent),
      franja: document.querySelector('.franja-texto')?.textContent,
      ejeVisible: [...document.querySelectorAll('svg.marea text.eje')].map(t => t.textContent).filter(t => t.includes('%')),
    })''')


def esperar_api(pg):
    pg.wait_for_function("() => !document.querySelector('.comparacion')?.getAttribute('aria-busy') || "
                         "document.querySelector('.comparacion').getAttribute('aria-busy') === 'false'", timeout=30000)
    pg.wait_for_timeout(1300)                      # la transición del líquido (0,9 s)


resultado = {}
with sync_playwright() as p:
    nav = p.chromium.launch(channel='chrome')
    for nombre, vp in [('escritorio', {'width': 1440, 'height': 900}), ('movil', {'width': 390, 'height': 844})]:
        pg = nav.new_page(viewport=vp, device_scale_factor=2)
        errores = []
        pg.on('pageerror', lambda e: errores.append(str(e)))
        pg.goto(URL)
        pg.wait_for_selector('svg.marea .tubo')
        pg.wait_for_timeout(1500)
        r = {}
        # 1) modo normal a 21,36 %: el asa no debe tapar «20 %»
        linea = pg.locator('.marcador.nivel')
        linea.focus()
        for _ in range(31):
            pg.keyboard.press('ArrowUp')
        pg.wait_for_timeout(1200)
        r['normal_21'] = {'tasa': linea.get_attribute('aria-valuetext'), **pg.evaluate(REVISAR), 'eje': estado(pg)['ejeVisible']}
        pg.locator('.tanque').screenshot(path=str(SALIDA / f'{nombre}_0_normal_21.png'))
        # volver a Nuestra estimación
        pg.get_by_role('radio', name='Nuestra estimación').click()
        pg.wait_for_timeout(1200)
        # 2) comparar: A = 19,83 %, B = 25,00 % (Shift+↑ ×7 desde 21,83 %)
        pg.get_by_role('button', name='Comparar dos tasas').click()
        b = pg.locator('.marcador.m-B')
        b.focus()
        for _ in range(7):
            pg.keyboard.press('Shift+ArrowUp')
        esperar_api(pg)
        r['comparar'] = {**estado(pg), **pg.evaluate(REVISAR)}
        pg.locator('.tanque').screenshot(path=str(SALIDA / f'{nombre}_1_comparar_tubos.png'))
        pg.locator('.comparacion').screenshot(path=str(SALIDA / f'{nombre}_2_panel.png'))
        # 3) A y B casi iguales: las asas se separan y no se enciman
        for _ in range(10):
            pg.keyboard.press('Shift+ArrowDown')     # baja hasta 20,00 % (cerca de A = 19,83 %)
        esperar_api(pg)
        r['juntas'] = {**estado(pg), **pg.evaluate(REVISAR)}
        pg.locator('.tanque').screenshot(path=str(SALIDA / f'{nombre}_3_juntas.png'))
        # 4) B < A: recorte
        for _ in range(2):
            pg.keyboard.press('Shift+ArrowDown')
        esperar_api(pg)
        r['b_menor'] = {**estado(pg), **pg.evaluate(REVISAR)}
        pg.locator('.tanque').screenshot(path=str(SALIDA / f'{nombre}_4_b_menor.png'))
        # 5) atajo y Escape
        pg.get_by_role('button', name='A = Nuestra estimación, B = Repite julio').click()
        esperar_api(pg)
        r['atajo'] = {k: v for k, v in estado(pg).items() if k in ('A', 'B', 'lectura')}
        pg.keyboard.press('Escape')
        pg.wait_for_timeout(400)
        r['escape'] = {'modo_normal': pg.locator('.marcador.nivel').count() == 1 and pg.locator('.comparacion').count() == 0}
        r['errores_js'] = errores
        resultado[nombre] = r
        pg.close()
    nav.close()
print(json.dumps(resultado, ensure_ascii=False, indent=1))
