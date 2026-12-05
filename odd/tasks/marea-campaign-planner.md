# Marea campaign planner
Objective: integrate the specified planner behavior into Marea. Delivery: local only. Checks: pytest, npm build, Playwright.

## Specs
- S1: “Supuestos de campaña”: scenario and synchronized rate, 90%, 60 minutes, 6 hours, 22 days; localStorage.
- S2: Result header with “Bajo 12.955”, “Estimado 13.535”, “Alto 13.774”, “Pico julio 19.381”, range and dynamic explanation.
- S3: “Escenarios y personal”, scenario SVG and table, one-point impact, “GET /corridas/{id}/personal?pct_asesor=&minutos=&horas=&dias=”.
- S4: “A quién llamar”, coverage, 50–5.000 contacts, consumer filtering, three reasons, age and income, exact CSV and Excel exports.
- S5: “Lotes y segmentos” and “GET /corridas/{id}/segmentos”.
- S6: “Cómo lo validamos”, backtests A/B, Kaggle and random lot validation.
- S7: “Subir datos” help and “Volver al corte del reto”.
- S8: Existing colors and typography, 390 px, keyboard, API and static export, preserve “medio2 = 13.535”.

## Tasks
- [ ] T1 · S3–S5/S8 · inline: reuse backend calculations and extend the API and export.
- [ ] T2 · S1–S8 · inline: implement the result and upload UI and verify both modes.

## Log
- L1: User requested integration of the Streamlit planner into Marea in seven sections, preserving the model and forbidding push/publication.
- L2: “No, no lo tiene, no hay nada, simplemente no hay absolutamente nada. Tú continúa. Tú ve cómo lo hagas, pero tú arréglalo.” The written specification is the baseline; a Streamlit cross-check remains unavailable.
- L3: Added campaign API, exports and result tabs. Existing report assumptions stay unchanged. Tests: 28 passed, 3 skipped (challenge data/model missing); build passed. Playwright verified five tabs at 1440 px and 390 px, keyboard, A/B, persisted assumptions and the 50-row offline CSV; screenshots under /tmp/marea-capturas.
- L4: Outstanding: Streamlit comparison, a fresh real-data snapshot and its segment values, full offline client list and Excel, and end-to-end browser checks with a real API. No push or publication.
