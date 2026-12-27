// SPDX-License-Identifier: GPL-2.0-or-later
// Draws the icon: npm i @resvg/resvg-js, then node icon.mjs
import {Resvg} from "@resvg/resvg-js"; import fs from "node:fs";
const INK = "#0b0c10";
// an extruded solid: outline, stacked side, front
const solid = (d, dx, dy, side, front, o = 13) => {
  const n = 22, at = i => `translate(${(dx * i / n).toFixed(2)} ${(dy * i / n).toFixed(2)})`;
  const stack = (f) => Array.from({length: n + 1}, (_, i) => `<path d="${d}" transform="${at(n - i)}" ${f(i / n)}/>`).join("");
  return stack(() => `fill="${INK}" stroke="${INK}" stroke-width="${o}" stroke-linejoin="round"`) + stack(() => `fill="${side}"`) + `<path d="${d}" fill="${front}"/>`;
};
const pixels = (rows, s, x, y, colors) => rows.flatMap((r, j) => [...r].map((c, i) => c === "." ? "" : `<rect x="${x + i * s}" y="${y + j * s}" width="${s - 1.6}" height="${s - 1.6}" rx="1.2" fill="${colors[c]}"/>`)).join("");
const shellN = "M-126 66 L-131 -30 Q-131 -45 -117 -51 Q0 -99 117 -51 Q131 -45 131 -30 L126 66 Q125 73 117 73 L-117 73 Q-125 73 -126 66 Z";
const footN = "M-102 62 H102 V94 Q102 101 95 101 H-95 Q-102 101 -102 94 Z";
const shellG = "M-62 -84 H62 Q73 -84 73 -73 V73 Q73 84 62 84 H-62 Q-73 84 -73 73 V-73 Q-73 -84 -62 -84 Z";
const n64 = `<g transform="translate(180 150) rotate(-11) scale(1.1)">
 ${solid(footN, 13, 9, "#22242b", "url(#foot)", 12)}
 ${Array.from({length: 11}, (_, i) => `<rect x="${-80 + i * 14.8}" y="80" width="9" height="17" rx="1.500" fill="url(#gold)"/>`).join("")}
 ${solid(shellN, 15, 10, "#4b4e5a", "url(#grey)", 12)}
 <path d="M-128 -31 Q-128 -43 -116 -48.500 Q0 -96 116 -48.500 Q128 -43 128 -31" fill="none" stroke="#fff" stroke-opacity=".75" stroke-width="3.500" stroke-linecap="round"/>
 ${[-80, 80].map(x => `<path d="M${x} -58 V73" stroke="#33353f" stroke-width="4"/><path d="M${x + 3} -56 V72" stroke="#fff" stroke-opacity=".35" stroke-width="1.800"/>`).join("")}
 ${[-118, 91].flatMap(x => [0, 1, 2].map(k => `<rect x="${x}" y="${-4 + k * 17}" width="27" height="6" rx="3" fill="#5a5d69"/><rect x="${x}" y="${1 + k * 17}" width="27" height="1.600" rx=".8" fill="#fff" opacity=".4"/>`)).join("")}
 <rect x="-58" y="-60" width="116" height="118" rx="13" fill="#5b5e6a"/><rect x="-54" y="-56" width="108" height="110" rx="10" fill="url(#screen)" stroke="${INK}" stroke-width="3"/>
 ${pixels(["rrrrr", "yygbb", "..g..", "..g..", "..g.."], 16.500, -41, -41, {r: "#ff4338", y: "#ffc42e", g: "#46d05a", b: "#2f9bff"})}
</g>`;
const gb = `<g transform="translate(368 366) rotate(13) scale(1.13)">
 ${solid(shellG, 14, 9, "#7a0c15", "url(#red)", 12)}
 <path d="M-70 -70 Q-70 -81 -60 -81 H60 Q70 -81 70 -70" fill="none" stroke="#ffd2cc" stroke-opacity=".9" stroke-width="3.500" stroke-linecap="round"/>
 <rect x="-52" y="-71" width="104" height="22" rx="11" fill="#8f121b"/><path d="M-42 -50.500 H42" stroke="#ff9d95" stroke-opacity=".7" stroke-width="2" stroke-linecap="round"/>
 <rect x="-56" y="-38" width="112" height="110" rx="11" fill="#8f121b"/><rect x="-52" y="-34" width="104" height="102" rx="8" fill="url(#screen)" stroke="${INK}" stroke-width="3"/>
 ${pixels(["aaaa.", "....a", ".aab.", "b....", "bbbbb"], 15.500, -38, -22, {a: "#a6f03c", b: "#35b83f"})}
</g>`;
const curve = "M196 96 C330 54 452 78 441 196", head = "M386 184 L496 192 L433 262 Z";
const arrow = (c, turn) => `<g ${turn ? 'transform="rotate(180 258 268)"' : ""}>
 <path d="${curve}" fill="none" stroke="${INK}" stroke-width="70"/><path d="${head}" fill="${INK}" stroke="${INK}" stroke-width="26" stroke-linejoin="round"/>
 <path d="${curve}" fill="none" stroke="${c[2]}" stroke-width="52"/><path d="${head}" fill="${c[2]}" stroke="${c[2]}" stroke-width="9" stroke-linejoin="round"/>
 <path d="${curve}" fill="none" stroke="url(#${c[0]})" stroke-width="42"/><path d="${head}" fill="url(#${c[0]})"/>
 <path d="M${turn ? "236 100 C352 78 428 104 425 188" : "300 56 C400 50 462 92 456 188"}" fill="none" stroke="#fff" stroke-opacity=".5" stroke-width="5" stroke-linecap="round"/></g>`;
const lin = (id, stops, v = 'x1="0" y1="0" x2="0" y2="1"') => `<linearGradient id="${id}" ${v}>${stops.map(([o, c]) => `<stop offset="${o}" stop-color="${c}"/>`).join("")}</linearGradient>`;
const user = 'gradientUnits="userSpaceOnUse" x1="300" y1="80" x2="440" y2="260"';
const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><defs>
${lin("grey", [[0, "#d3d5de"], [.45, "#a9acb9"], [1, "#7e818f"]])}${lin("foot", [[0, "#565a67"], [1, "#30333c"]])}${lin("gold", [[0, "#ffd873"], [1, "#b8741a"]])}
${lin("red", [[0, "#f4474b"], [.5, "#d4232c"], [1, "#a5121c"]])}${lin("screen", [[0, "#31353f"], [1, "#171920"]])}
${lin("blue", [[0, "#0b43c4"], [.55, "#1684ff"], [1, "#39c0ff"]], user)}${lin("green", [[0, "#0b7a26"], [.55, "#35c22f"], [1, "#a4f03a"]], user)}</defs>
<g transform="translate(256 256) scale(.98) translate(-258 -262)">${arrow(["blue", 0, "#8fd8ff"], false)}${arrow(["green", 0, "#d9ff9a"], true)}${n64}${gb}</g></svg>`;
fs.writeFileSync("icon.png", new Resvg(svg, {fitTo: {mode: "width", value: 1024}}).render().asPng());
fs.writeFileSync("../app/icon.png", new Resvg(svg, {fitTo: {mode: "width", value: 256}}).render().asPng());
