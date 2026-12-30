// Draws the built-in podcast pictures: writes artwork/covers/<theme>.svg; `--png` also renders them with Microsoft Edge
// or Chrome (path in BROWSER) to core/src/podcastz/data/covers/<theme>.png. Themes and keywords: data/covers.json.
import { execFileSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const pawn = (x, y, s, c) => `<g transform="translate(${x} ${y}) scale(${s})" fill="${c}"><circle cy="-92" r="34"/><path d="M-22-66h44l26 92h-96z"/><rect x="-60" y="18" width="120" height="30" rx="15"/></g>`;
const pip = (x, y) => `<circle cx="${x}" cy="${y}" r="13" fill="#7a1f2b"/>`;
const stone = (x, y, dark) => `<circle cx="${x + 4}" cy="${y + 7}" r="35" fill="#000" opacity=".25"/><circle cx="${x}" cy="${y}" r="35" fill="${dark ? '#1e2430' : '#fbfaf5'}"/><circle cx="${x - 11}" cy="${y - 12}" r="9" fill="#fff" opacity="${dark ? 0.35 : 0.9}"/>`;
const star = (x, y, r) => `<circle cx="${x}" cy="${y}" r="${r}" fill="#fff"/>`;
const grid = (a, b, n, c, w) => Array.from({ length: n }, (_, i) => { const p = a + (i * (b - a)) / (n - 1); return `<path d="M${p} ${a}V${b}M${a} ${p}H${b}" stroke="${c}" stroke-width="${w}" stroke-linecap="round"/>`; }).join('');

/** theme: [two background colours, drawing on 512 × 512] */
const COVERS = {
  podcast: ['#4b5bd6', '#23307f', `<path d="M118 292v-44a138 138 0 0 1 276 0v44" fill="none" stroke="#fff" stroke-width="30" stroke-linecap="round"/>
    <rect x="84" y="268" width="76" height="128" rx="34" fill="#ffc857"/><rect x="352" y="268" width="76" height="128" rx="34" fill="#ffc857"/>
    <g stroke="#cdd5ff" stroke-width="16" stroke-linecap="round"><path d="M208 312v40M240 284v96M272 300v64M304 316v32"/></g>`],
  'board-game': ['#2f9e79', '#14574a', `<path d="M70 398 176 250h226l58 148z" fill="#f4e3bd"/><path d="M106 380 188 268h200l46 112z" fill="none" stroke="#c79a4b" stroke-width="10"/>
    <path d="M150 324h260M232 268l-28 112M320 268l22 112" stroke="#c79a4b" stroke-width="8"/>${pawn(196, 300, 1.25, '#e4572e')}${pawn(392, 344, 1.05, '#2d6cdf')}
    <g transform="rotate(-14 300 160)"><rect x="248" y="108" width="112" height="112" rx="22" fill="#fff"/>${pip(278, 138)}${pip(330, 138)}${pip(304, 164)}${pip(278, 190)}${pip(330, 190)}</g>`],
  'card-game': ['#a4324a', '#4b1530', `<g transform="rotate(-20 256 420)"><rect x="158" y="118" width="188" height="274" rx="22" fill="#2b3a67"/><rect x="176" y="136" width="152" height="238" rx="12" fill="none" stroke="#ffc857" stroke-width="8"/>
    <path d="m252 186 46 69-46 69-46-69z" fill="#ffc857"/></g><g transform="rotate(12 256 420)"><rect x="172" y="112" width="188" height="274" rx="22" fill="#fffaf0"/>
    <path d="M186 212c34-30 126-30 160 0 2 52-22 82-52 78-14-2-22-14-28-14s-14 12-28 14c-30 4-54-26-52-78z" fill="#33202c"/><ellipse cx="230" cy="240" rx="20" ry="12" fill="#fffaf0"/><ellipse cx="302" cy="240" rx="20" ry="12" fill="#fffaf0"/>
    <circle cx="202" cy="146" r="11" fill="#d1344b"/><circle cx="330" cy="352" r="11" fill="#d1344b"/></g>`],
  strategy: ['#5b7f95', '#22384a', `<rect x="84" y="96" width="344" height="344" rx="20" fill="#8a5a26"/><rect x="84" y="84" width="344" height="344" rx="20" fill="#e3b368"/>${grid(120, 392, 5, '#7a4f1e', 5)}
    ${stone(188, 188, true)}${stone(256, 188, false)}${stone(256, 256, true)}${stone(324, 256, false)}${stone(188, 324, false)}${stone(324, 324, true)}${stone(324, 188, false)}`],
  maps: ['#3b9dc4', '#17506f', `<path d="m76 156 120-44v288L76 444zM316 156l120-44v288l-120 44z" fill="#f7efd8"/><path d="m196 112 120 44v288l-120-44z" fill="#e3d6b0"/>
    <path d="m76 330 120-60 120 50 120-70v60l-120 70-120-50-120 60z" fill="#7cc4e8"/><path d="M106 220q60-40 90 10t120-10 90-40" fill="none" stroke="#d98b3a" stroke-width="12" stroke-dasharray="22 16" stroke-linecap="round"/>
    <path d="M300 60a74 74 0 0 1 74 74c0 54-74 134-74 134s-74-80-74-134a74 74 0 0 1 74-74z" fill="#e4483b"/><circle cx="300" cy="134" r="28" fill="#fff"/>`],
  aviation: ['#64b5f0', '#1d5fa8', `<g fill="#fff" opacity=".55"><ellipse cx="130" cy="402" rx="90" ry="28"/><ellipse cx="176" cy="380" rx="58" ry="32"/><ellipse cx="400" cy="120" rx="70" ry="20"/><ellipse cx="372" cy="104" rx="40" ry="22"/></g>
    <path d="M60 440C170 420 250 360 300 290" fill="none" stroke="#fff" stroke-width="10" stroke-dasharray="4 26" stroke-linecap="round"/>
    <g transform="translate(262 246) rotate(45)"><path d="M0-172c20 0 30 34 30 66v52l150 92v38L30 32v88l46 36v28L0 164l-76 20v-28l46-36V32l-150 44V38L-30-54v-52c0-32 10-66 30-66z" fill="#fff"/><path d="M0-172c20 0 30 34 30 66H-30c0-32 10-66 30-66z" fill="#ffb238"/></g>`],
  shooting: ['#6d8b4e', '#2c3d24', `<rect x="238" y="330" width="36" height="140" fill="#5b3f24"/><circle cx="256" cy="222" r="164" fill="#fbf7ec"/><circle cx="256" cy="222" r="126" fill="#22262b"/><circle cx="256" cy="222" r="90" fill="#fbf7ec"/><circle cx="256" cy="222" r="54" fill="#22262b"/><circle cx="256" cy="222" r="20" fill="#e4483b"/>
    <g transform="translate(372 366)"><path d="M0-84c26 18 50 22 72 22v52c0 46-32 74-72 92-40-18-72-46-72-92v-52c22 0 46-4 72-22z" fill="#ffc857" stroke="#2c3d24" stroke-width="10"/><path d="m-32-2 24 26 42-48" fill="none" stroke="#2c3d24" stroke-width="16" stroke-linecap="round" stroke-linejoin="round"/></g>`],
  law: ['#8a6fb8', '#3a2a63', `<g fill="none" stroke="#fff" stroke-width="16" stroke-linecap="round" stroke-linejoin="round"><path d="M256 106v280M124 158h264"/><path d="m124 158-58 136h116zM388 158l-58 136h116z" stroke-width="9"/></g>
    <path d="M56 294h136a68 56 0 0 1-136 0zM320 294h136a68 56 0 0 1-136 0z" fill="#ffc857"/><rect x="166" y="384" width="180" height="32" rx="16" fill="#fff"/><circle cx="256" cy="104" r="24" fill="#ffc857"/>`],
  computers: ['#3c4a6b', '#161c30', `<rect x="70" y="100" width="372" height="260" rx="24" fill="#0c1120" stroke="#8ea2d8" stroke-width="12"/><path d="M212 360h88l14 56H198z" fill="#8ea2d8"/><rect x="158" y="408" width="196" height="24" rx="12" fill="#8ea2d8"/>
    <path d="m122 180 48 46-48 46" fill="none" stroke="#5be3a0" stroke-width="20" stroke-linecap="round" stroke-linejoin="round"/><g stroke-width="16" stroke-linecap="round"><path d="M202 272h74" stroke="#5be3a0"/><path d="M236 168h142" stroke="#ffc857"/><path d="M236 206h92" stroke="#7fb4ff"/></g>`],
  internet: ['#1fa3a3', '#0c4a5c', `<g fill="none" stroke="#fff" stroke-width="12"><circle cx="256" cy="256" r="136"/><ellipse cx="256" cy="256" rx="58" ry="136"/><path d="M120 256h272M140 190h232M140 322h232"/></g>
    <g stroke="#ffc857" stroke-width="10"><path d="M160 160 84 98M352 160l78-54M352 352l74 66M160 352l-76 58"/></g><g fill="#ffc857"><circle cx="84" cy="98" r="28"/><circle cx="430" cy="106" r="28"/><circle cx="426" cy="418" r="28"/><circle cx="84" cy="410" r="28"/></g>`],
  data: ['#e08a3c', '#7d3a1c', `<rect x="82" y="92" width="348" height="328" rx="24" fill="#fff8ec"/><g fill="#d65a31"><rect x="126" y="282" width="50" height="96" rx="8"/></g><rect x="196" y="230" width="50" height="148" rx="8" fill="#2f9e79"/><rect x="266" y="254" width="50" height="124" rx="8" fill="#3b7dd8"/><rect x="336" y="170" width="50" height="208" rx="8" fill="#8a4fb8"/>
    <path d="m140 226 80-56 70 26 74-64" fill="none" stroke="#33202c" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/><circle cx="364" cy="132" r="15" fill="#33202c"/>`],
  science: ['#7457c9', '#2c1f68', `<g fill="none" stroke="#bfe6ff" stroke-width="11"><ellipse cx="256" cy="256" rx="190" ry="70"/><ellipse cx="256" cy="256" rx="190" ry="70" transform="rotate(60 256 256)"/><ellipse cx="256" cy="256" rx="190" ry="70" transform="rotate(120 256 256)"/></g>
    <circle cx="256" cy="256" r="42" fill="#ffc857"/><g fill="#ff7a59"><circle cx="446" cy="256" r="18"/><circle cx="161" cy="91" r="18"/><circle cx="161" cy="421" r="18"/></g>`],
  history: ['#c8963e', '#6b4116', `<path d="M92 190 256 92l164 98z" fill="#fff4d9"/><rect x="92" y="198" width="328" height="28" fill="#f0dcae"/><g fill="#fff4d9"><rect x="120" y="236" width="44" height="136"/><rect x="196" y="236" width="44" height="136"/><rect x="272" y="236" width="44" height="136"/><rect x="348" y="236" width="44" height="136"/></g>
    <rect x="100" y="380" width="312" height="26" fill="#f0dcae"/><rect x="76" y="408" width="360" height="28" fill="#fff4d9"/><circle cx="256" cy="152" r="18" fill="#c8963e"/>`],
  nature: ['#8ccf7e', '#2b7a4b', `<circle cx="380" cy="126" r="54" fill="#ffd75e"/><path d="M0 400 150 210l96 120 76-86 190 180v88H0z" fill="#1f5c3c"/><path d="M150 210l46 58-34 14-22-16-34 12z" fill="#fff"/>
    <g fill="#134029"><path d="m214 214 74 116h-40l60 92H120l60-92h-40z" transform="translate(42 10)"/><rect x="238" y="430" width="36" height="60" fill="#5b3f24"/></g>`],
  health: ['#ee7a86', '#a02a4c', `<path d="M256 420C130 330 82 262 82 196c0-54 42-92 90-92 36 0 66 20 84 52 18-32 48-52 84-52 48 0 90 38 90 92 0 66-48 134-174 224z" fill="#fff"/>
    <path d="M96 254h84l28-66 44 126 34-86 18 26h112" fill="none" stroke="#d1344b" stroke-width="18" stroke-linecap="round" stroke-linejoin="round"/>`],
  music: ['#e05299', '#5e1a63', `<path d="M196 350V146l196-46v204" fill="none" stroke="#fff" stroke-width="24" stroke-linejoin="round"/><path d="M196 146l196-46v54l-196 46z" fill="#fff"/><ellipse cx="156" cy="356" rx="54" ry="42" fill="#ffc857" transform="rotate(-18 156 356)"/><ellipse cx="352" cy="310" rx="54" ry="42" fill="#ffc857" transform="rotate(-18 352 310)"/>`],
  language: ['#2f8fd0', '#1a3f7a', `<path d="M96 96h210a34 34 0 0 1 34 34v108a34 34 0 0 1-34 34H176l-62 54v-54H96a34 34 0 0 1-34-34V130a34 34 0 0 1 34-34z" fill="#fff"/><path d="M206 208h210a34 34 0 0 1 34 34v104a34 34 0 0 1-34 34h-14v54l-62-54H206a34 34 0 0 1-34-34V242a34 34 0 0 1 34-34z" fill="#ffc857"/>
    <g stroke-width="14" stroke-linecap="round"><path d="M104 144h130M104 180h86" stroke="#1a3f7a"/><path d="M216 262h188M216 296h140M216 330h100" stroke="#7a4f1e"/></g>`],
  money: ['#3fae6a', '#155239', `<g fill="#ffc857" stroke="#a86f12" stroke-width="9"><ellipse cx="180" cy="392" rx="92" ry="30"/><ellipse cx="180" cy="356" rx="92" ry="30"/><ellipse cx="180" cy="320" rx="92" ry="30"/><ellipse cx="180" cy="284" rx="92" ry="30"/><ellipse cx="350" cy="392" rx="76" ry="26"/><ellipse cx="350" cy="360" rx="76" ry="26"/></g>
    <path d="m100 220 96-70 66 40 134-100" fill="none" stroke="#fff" stroke-width="20" stroke-linecap="round" stroke-linejoin="round"/><path d="m330 84 76-4-10 74z" fill="#fff"/>`],
  cooking: ['#f2a541', '#b2451f', `<path d="M112 244h288v104a72 72 0 0 1-72 72H184a72 72 0 0 1-72-72z" fill="#fff8ec"/><rect x="92" y="212" width="328" height="40" rx="20" fill="#7a2c14"/><path d="M58 268h54v36H76a18 18 0 0 1-18-18zM400 268h54v18a18 18 0 0 1-18 18h-36z" fill="#7a2c14"/>
    <g fill="none" stroke="#fff" stroke-width="16" stroke-linecap="round"><path d="M190 180c-24-30 24-48 0-84M256 180c-24-30 24-48 0-84M322 180c-24-30 24-48 0-84"/></g>`],
  travel: ['#ff9a62', '#c23d63', `<circle cx="256" cy="230" r="96" fill="#ffe08a"/><rect y="312" width="512" height="200" fill="#1f6f8f"/><g stroke="#8ad0e0" stroke-width="10" stroke-linecap="round"><path d="M80 420h90M330 446h110M210 474h70"/></g><path d="M136 330h240l-40 66H176z" fill="#fff"/><path d="M250 318V146l-98 172z" fill="#fff"/><path d="M268 318V176l84 142z" fill="#ffe9d2"/>`],
  space: ['#2b2f77', '#0b0d2b', `${[[80, 90, 5], [430, 80, 6], [380, 420, 5], [120, 410, 6], [250, 60, 4], [460, 260, 5], [60, 250, 4], [210, 450, 4]].map((s) => star(...s)).join('')}
    <circle cx="256" cy="256" r="104" fill="#f2a65a"/><path d="M160 216q96 30 190-6M154 270q104 34 204-6" stroke="#c9743a" stroke-width="16" fill="none"/><path d="M340 194c70-24 118-28 124-10 10 28-82 86-200 126S46 356 38 330c-6-18 36-50 114-88" fill="none" stroke="#ffe08a" stroke-width="18" stroke-linecap="round"/>`],
  learning: ['#5a8dee', '#27418f', `<path d="M256 176c-50-34-116-44-190-40v232c74-4 140 6 190 40 50-34 116-44 190-40V136c-74-4-140 6-190 40z" fill="#fff"/><path d="M256 176v232" stroke="#27418f" stroke-width="10"/>
    <g stroke="#9db7f0" stroke-width="12" stroke-linecap="round"><path d="M108 190q62 0 106 22M108 238q62 0 106 22M108 286q62 0 106 22M404 190q-62 0-106 22M404 238q-62 0-106 22M404 286q-62 0-106 22"/></g><path d="M352 70h54v104l-27-24-27 24z" fill="#ffc857"/>`],
};

const svg = ([a, b, body], id) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512"><defs><linearGradient id="${id}" x2="1" y2="1"><stop stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs><rect width="512" height="512" fill="url(#${id})"/><circle cx="256" cy="250" r="216" fill="#fff" opacity=".09"/>${body.replace(/\n\s*/g, '')}</svg>\n`;
for (const [id, c] of Object.entries(COVERS)) writeFileSync(join(root, 'artwork/covers', `${id}.svg`), svg(c, id));
if (process.argv.includes('--png')) {
  const browser = process.env.BROWSER ?? 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
  const profile = mkdtempSync(join(tmpdir(), 'covers-'));
  try {
    for (const id of Object.keys(COVERS)) {
      const page = join(profile, 'page.html');
      writeFileSync(page, `<style>*{margin:0}svg{display:block}</style>${svg(COVERS[id], id)}`);
      execFileSync(browser, ['--headless=new', '--disable-gpu', `--user-data-dir=${join(profile, 'p')}`, '--hide-scrollbars', '--window-size=512,512',
        `--screenshot=${join(root, 'core/src/podcastz/data/covers', `${id}.png`)}`, pathToFileURL(page).href], { stdio: 'ignore' });
    }
  } finally { rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 300 }); }
}
console.log(`${Object.keys(COVERS).length} covers`);
