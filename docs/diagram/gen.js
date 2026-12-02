// Excalidraw-style architecture diagram: rough.js shapes + the Virgil font, as a standalone SVG.
const fs = require("fs");
const rough = require("roughjs");
const g = rough.generator();

const OUT = process.argv[2];
const FONT = fs.readFileSync(__dirname + "/Virgil.woff2").toString("base64");
const W = 1165, H = 690, INK = "#1e1e1e";
let seed = 7;
const parts = [];

function emit(drawable, extra = "") {
  for (const p of g.toPaths(drawable)) {
    parts.push(`<path d="${p.d}" stroke="${p.stroke}" stroke-width="${p.strokeWidth}" fill="${p.fill || "none"}" ${extra}/>`);
  }
}
function roundRect(x, y, w, h, r = 14) {
  return `M ${x + r} ${y} L ${x + w - r} ${y} Q ${x + w} ${y} ${x + w} ${y + r} L ${x + w} ${y + h - r} ` +
         `Q ${x + w} ${y + h} ${x + w - r} ${y + h} L ${x + r} ${y + h} Q ${x} ${y + h} ${x} ${y + h - r} ` +
         `L ${x} ${y + r} Q ${x} ${y} ${x + r} ${y} Z`;
}
function box(x, y, w, h, fill, { dashed = false, sw = 1.6 } = {}) {
  const opts = { stroke: INK, strokeWidth: sw, roughness: 1.1, bowing: 1, seed: seed++ };
  if (fill) Object.assign(opts, { fill, fillStyle: "solid" });
  emit(g.path(roundRect(x, y, w, h), opts), dashed ? 'stroke-dasharray="9 7"' : "");
}
function text(x, y, s, { size = 17, anchor = "start", weight = "normal", color = INK, halo = false } = {}) {
  const esc = s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  parts.push(`<text x="${x}" y="${y}" font-size="${size}" text-anchor="${anchor}" font-weight="${weight}" fill="${color}"${halo ? ' stroke="#ffffff" stroke-width="5" paint-order="stroke" stroke-linejoin="round"' : ""}>${esc}</text>`);
}
function labeled(x, y, w, h, fill, title, lines = [], opts = {}) {
  box(x, y, w, h, fill, opts);
  const ts = opts.titleSize || 21, ls = opts.lineSize || 15;
  const block = ts + 5 + lines.length * (ls + 6);
  let ty = y + (h - block) / 2 + ts - 1;
  text(x + w / 2, ty, title, { size: ts, anchor: "middle" });
  for (const l of lines) { ty += ls + 6; text(x + w / 2, ty + 2, l, { size: ls, anchor: "middle", color: "#343a40" }); }
}
function head(x1, y1, x2, y2) {
  const a = Math.atan2(y2 - y1, x2 - x1), L = 13, s = 0.45;
  emit(g.linearPath([[x2 - L * Math.cos(a - s), y2 - L * Math.sin(a - s)], [x2, y2],
                     [x2 - L * Math.cos(a + s), y2 - L * Math.sin(a + s)]], { stroke: INK, strokeWidth: 1.6, roughness: 0.8, seed: seed++ }));
}
function arrow(x1, y1, x2, y2, { both = false, label = null, lx = null, ly = null } = {}) {
  emit(g.line(x1, y1, x2, y2, { stroke: INK, strokeWidth: 1.6, roughness: 1, seed: seed++ }));
  head(x1, y1, x2, y2);
  if (both) head(x2, y2, x1, y1);
  if (label) text(lx ?? (x1 + x2) / 2, ly ?? (y1 + y2) / 2 - 9, label, { size: 14, anchor: "middle", color: "#495057", halo: true });
}

// ---------- browser ----------
labeled(30, 80, 190, 110, "#a5d8ff", "Browser", ["sign-in · chat · map"]);
arrow(220, 132, 295, 132, { both: true, label: "HTTPS", ly: 122 });

// ---------- server ----------
box(270, 28, 560, 640, null, { dashed: true, sw: 1.3 });
text(290, 58, "FastAPI server", { size: 18, color: "#495057" });
labeled(295, 75, 510, 92, "#e9ecef", "Web API", ["sign-in · households · invite codes", "chat: streams progress, then reply + map"]);
arrow(550, 167, 550, 198);

// agent loop
box(295, 198, 510, 352, "#fff9db");
text(315, 228, "Agent loop · one turn", { size: 19 });
box(320, 242, 460, 52, "#b2f2bb");
text(338, 274, "1   Recall memory · household roster · location", { size: 16 });

box(320, 310, 460, 158, "#ffec99");
text(338, 338, "2   Model ↔ tools", { size: 17 });
labeled(338, 352, 205, 44, "#ffd8a8", "find_restaurants", [], { titleSize: 17 });
text(440, 418, "build spec → geocode → area →", { size: 13, anchor: "middle", color: "#495057" });
text(440, 436, "places → filter → nearby → score", { size: 13, anchor: "middle", color: "#495057" });
text(440, 456, "(variant A / B / C)", { size: 13, anchor: "middle", color: "#868e96" });
labeled(558, 352, 105, 44, "#ffd8a8", "render_map", [], { titleSize: 15 });
labeled(675, 352, 90, 44, "#ffd8a8", "remember", [], { titleSize: 15 });
box(558, 408, 207, 50, "#fff3bf");
text(661, 429, "geocode · search_places", { size: 13, anchor: "middle", color: "#495057" });
text(661, 447, "travel_time · place_details", { size: 13, anchor: "middle", color: "#495057" });

box(320, 482, 460, 52, "#b2f2bb");
text(338, 514, "3   Reply to the user · then write memories", { size: 16 });

arrow(410, 550, 410, 580);
arrow(680, 550, 680, 580);
labeled(295, 580, 230, 70, "#e9ecef", "SQLite", ["accounts · roster", "place cache"], { lineSize: 14 });
labeled(550, 580, 255, 70, "#e9ecef", "Traces", ["→ evals (A / B / C)"]);

// ---------- external services ----------
labeled(925, 178, 215, 120, "#ffc9c9", "Supermemory", ["constraints + notes:", "exact metadata list", "conversations: search"]);
arrow(780, 268, 925, 240, { both: true, label: "recall · remember", lx: 852, ly: 240 });

labeled(925, 335, 215, 80, "#d0bfff", "DeepSeek", ["the model"]);
arrow(780, 380, 925, 376, { both: true, label: "messages + tools", lx: 852, ly: 365 });

labeled(925, 452, 215, 110, "#c3fae8", "Geoapify", ["geocode · isochrones", "places · travel times", "OpenStreetMap data"]);
arrow(780, 440, 925, 495, { label: "search (cached)", lx: 852, ly: 450 });

const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">
<!-- Generated with rough.js (the library Excalidraw uses) and Excalidraw's Virgil font (OFL). -->
<defs><style>@font-face{font-family:"Virgil";src:url(data:font/woff2;base64,${FONT}) format("woff2");}
text{font-family:"Virgil","Segoe Print","Bradley Hand",cursive;}</style></defs>
<rect width="100%" height="100%" fill="#ffffff"/>
${parts.join("\n")}
</svg>
`;
fs.writeFileSync(OUT, svg);
console.log("wrote", OUT, (svg.length / 1024).toFixed(0) + " KB");
