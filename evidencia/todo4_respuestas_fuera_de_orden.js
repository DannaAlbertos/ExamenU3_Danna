// Evidencia del TODO EXAMEN 4: reproduce el escenario del examen (petición lenta
// 1–7 nov seguida de una rápida 4–7 nov) ejecutando dashboard/app.js REAL contra
// el servidor REAL, sobre un DOM simulado (jsdom).
//
//   npm install --no-save jsdom
//   uvicorn app.main:app --port 8000        (en otra terminal)
//   node evidencia/todo4_respuestas_fuera_de_orden.js
//
// Variables opcionales: BASE (por defecto http://127.0.0.1:8000) y un argumento
// con el archivo de /static a probar (por defecto app.js).
const { JSDOM } = require("jsdom");

const BASE = process.env.BASE || "http://127.0.0.1:8000";
const file = process.argv[2] || "app.js";
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

(async () => {
  const html = await (await fetch(`${BASE}/`)).text();
  const js = await (await fetch(`${BASE}/static/${file}`)).text();
  const dom = new JSDOM(html.replace(/<script[^>]*><\/script>/, ""), {
    url: `${BASE}/`,
    runScripts: "outside-only",
    pretendToBeVisual: true,
  });
  const w = dom.window;
  w.fetch = (url, options) => fetch(new URL(url, BASE), options);
  w.crypto.randomUUID ??= () => require("crypto").randomUUID();
  w.eval(js);

  const $ = (selector) => w.document.querySelector(selector);
  const snapshot = () => ({
    periodo: $("#period-label").textContent,
    filas: $("#points").children.length,
    estado: $("#status").textContent,
  });

  await sleep(600); // carga inicial
  console.log("inicial         ", JSON.stringify(snapshot()));

  // Pasos 1–3 del examen.
  $("#from-date").value = "2026-11-01";
  $("#to-date").value = "2026-11-07";
  $("#delay").value = "1200";
  $("#refresh").click(); // petición LENTA (1–7)
  await sleep(100);
  $("#from-date").value = "2026-11-04";
  $("#to-date").value = "2026-11-07";
  $("#delay").value = "0";
  $("#refresh").click(); // petición RÁPIDA (4–7)
  await sleep(400);
  console.log("tras la rápida  ", JSON.stringify(snapshot()));
  await sleep(1600); // aquí llegaría la respuesta lenta
  const final = snapshot();
  console.log("tras la lenta   ", JSON.stringify(final));

  const ok = final.periodo.startsWith("2026-11-04") && final.filas === 4;
  console.log(ok ? "RESULTADO: permanece en el período más reciente (OK)" : "RESULTADO: datos obsoletos (FALLA)");
  w.close();
  process.exit(ok ? 0 : 1);
})();
