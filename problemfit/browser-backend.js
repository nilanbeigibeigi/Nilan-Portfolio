// Runs the real ProblemFit Python engine inside the browser with Pyodide (Python compiled to WebAssembly).
// No server, no API key, and no resume ever leaves the visitor's device.
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.27.2/full/";

function bootStatus(text, done) {
  const el = document.getElementById("boot");
  if (!el) return;
  el.textContent = text;
  el.classList.toggle("done", !!done);
}

const engine = (async () => {
  bootStatus("Loading the Python engine into your browser (first visit takes ~10 s)…");
  const py = await loadPyodide({ indexURL: PYODIDE });
  await py.loadPackage(["pydantic"]);
  const files = await (await fetch("engine/manifest.json")).json();
  for (const f of files) {
    const text = await (await fetch(`engine/${f}`)).text();
    const path = `/app/${f}`;
    py.FS.mkdirTree(path.slice(0, path.lastIndexOf("/")));
    py.FS.writeFile(path, text);
  }
  py.runPython("import sys; sys.path.insert(0, '/app'); import problemfit.web as W");
  bootStatus("Engine ready: Python running locally in your browser. Nothing is uploaded.", true);
  return py;
})().catch((e) => {
  bootStatus("Could not load the engine: " + e.message);
  throw e;
});

async function callPy(fn, ...args) {
  const py = await engine;
  try {
    return JSON.parse(py.globals.get("W")[fn](...args));
  } catch (e) {
    const lines = String(e.message || e).trim().split("\n");
    throw new Error(lines[lines.length - 1].replace(/^\w+Error: /, ""));
  }
}

const toB64 = (buf) => {
  let s = "";
  const bytes = new Uint8Array(buf);
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(s);
};

window.PF_BACKEND = {
  demo: () => callPy("demo_json"),
  run: (body) => callPy("run_json", JSON.stringify(body)),
  structure: (body) => callPy("structure_json", JSON.stringify(body)),
  extract: async (files) => {
    const py = await engine;
    if ([...files].some((f) => f.name.toLowerCase().endsWith(".pdf"))) {
      await py.loadPackage("micropip");
      await py.pyimport("micropip").install("pypdf");
    }
    const out = [];
    for (const f of files) out.push(await callPy("extract_json", f.name, toB64(await f.arrayBuffer())));
    return out;
  },
};
