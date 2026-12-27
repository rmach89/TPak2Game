// The real relay code, with a pretend ScreenScraper behind it.
import http from "node:http"; import fs from "node:fs";
const src = fs.readFileSync(process.argv[2], "utf8");
const worker = (await import("data:text/javascript," + encodeURIComponent(src))).default;
const store = new Map(); globalThis.caches = {default: {match: async r => store.get(r.url || r)?.clone(), put: async (r, v) => void store.set(r.url || r, v)}};
const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/iZk9HQAAAABJRU5ErkJggg==", "base64");
let calls = [];
globalThis.fetch = async (address) => {
  const u = new URL(address); calls.push(Object.fromEntries(u.searchParams)); const q = u.searchParams;
  if (q.get("devid") !== "DEVNAME" || q.get("devpassword") !== "SECRETPW") return new Response("bad login", {status: 403});
  if (u.pathname.endsWith("mediaJeu.php")) return new Response(q.get("media").includes("bad") ? "NOMEDIA" : png, {headers: {"Content-Type": "image/png"}});
  const n = q.get("romnom");
  if (n.includes("Tennis")) return new Response("Erreur : Rom/Iso/Dossier non trouvée !", {status: 404});
  if (globalThis.quota) { const c = globalThis.quota; if (c === 429.5) globalThis.quota = 0; return new Response("no", {status: Math.floor(c)}); }
  const m = (type, region) => ({type, region, format: "png", url: `https://neoclone.screenscraper.fr/api2/mediaJeu.php?devid=DEVNAME&devpassword=SECRETPW&softname=x&systemeid=${q.get("systemeid")}&jeuid=1&media=${type}(${region})${n.includes("Crystal") ? "bad" : ""}`});
  return new Response(JSON.stringify({response: {jeu: {medias: n.includes("Blue") ? [m("box-2D", "us")] : [m("box-2D", "us"), m("support-2D", "jp"), m("support-2D", "us"), m("support-texture", "us")]}}}));
};
const env = {SS_DEVID: "DEVNAME", SS_DEVPASSWORD: "SECRETPW"};
http.createServer(async (q, s) => {
  if (q.url === "/calls") { s.end(JSON.stringify(calls)); calls = []; return; }
  if (q.url.startsWith("/set?")) { const p = new URLSearchParams(q.url.slice(5)); globalThis.quota = Number(p.get("quota") || 0); if (p.get("login") === "0") delete env.SS_DEVID; s.end(); return; }
  const r = await worker.fetch(new Request(`http://127.0.0.1:${s.socket.localPort}${q.url}`, {headers: q.headers}), env, {waitUntil() {}});
  s.writeHead(r.status, Object.fromEntries(r.headers)); s.end(Buffer.from(await r.arrayBuffer()));
}).listen(0, "127.0.0.1", function () { console.log(this.address().port); });
