#!/usr/bin/env node
// gp_render — standalone Guitar Pro score renderer (no Guitar Pro installation required).
// Parses .gp (GP3-8) with alphaTab, lays the score out into A4 pages, and writes SVG / PNG / PDF.
//
//   node gp_render.mjs <input.gp> -o <outdir> [--format png|svg|pdf] [--name NAME]
//                      [--dpi 300] [--tracks all|0|1,2] [--pages all|1-3] [--transparent]
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import zlib from 'node:zlib';
import { fileURLToPath } from 'node:url';
import * as alphaTab from '@coderline/alphatab';
import { Resvg } from '@resvg/resvg-js';
import { EMBEDDED_FONTS } from './assets/embedded.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));

const PAGE_W_MM = 210;
const PAGE_H_MM = 297;
const MARGIN_MM = 10;

function fontOnDisk(name) {
  for (const c of [
    path.join(HERE, 'assets', name),
    path.join(HERE, 'node_modules', '@coderline', 'alphatab', 'dist', 'font', name),
  ]) {
    try { if (fs.existsSync(c)) return c; } catch { /* compiled exe: no real dir */ }
  }
  return null;
}

function fontBytes(name) {
  const p = fontOnDisk(name);
  if (p) return fs.readFileSync(p);
  return EMBEDDED_FONTS[name] ? Buffer.from(EMBEDDED_FONTS[name], 'base64') : null;
}

// resvg-js wants a file path: use the on-disk font, or unpack the embedded copy into the temp dir.
function fontFilePath(name) {
  const p = fontOnDisk(name);
  if (p) return p;
  const bytes = fontBytes(name);
  if (!bytes) return null;
  const dir = path.join(os.tmpdir(), 'gp_render_fonts');
  const tmp = path.join(dir, name);
  fs.mkdirSync(dir, { recursive: true });
  if (!fs.existsSync(tmp) || fs.statSync(tmp).size !== bytes.length) fs.writeFileSync(tmp, bytes);
  return tmp;
}

// ---------------------------------------------------------------- Guitar Pro container metadata

// Minimal zip reader (the .gp / .gpx container is a plain zip) for the layout entries alphaTab does not expose.
function readZipEntries(buf) {
  if (buf.length < 22) return null;
  let eocd = -1;
  for (let i = buf.length - 22; i >= Math.max(0, buf.length - 65557); i--) {
    if (buf.readUInt32LE(i) === 0x06054b50) { eocd = i; break; }
  }
  if (eocd < 0) return null;
  const count = buf.readUInt16LE(eocd + 10);
  let off = buf.readUInt32LE(eocd + 16);
  const entries = new Map();
  for (let i = 0; i < count; i++) {
    if (off + 46 > buf.length || buf.readUInt32LE(off) !== 0x02014b50) break;
    const method = buf.readUInt16LE(off + 10);
    const compSize = buf.readUInt32LE(off + 20);
    const nameLen = buf.readUInt16LE(off + 28);
    const extraLen = buf.readUInt16LE(off + 30);
    const cmtLen = buf.readUInt16LE(off + 32);
    const localOff = buf.readUInt32LE(off + 42);
    const name = buf.subarray(off + 46, off + 46 + nameLen).toString('utf8');
    entries.set(name, { method, compSize, localOff });
    off += 46 + nameLen + extraLen + cmtLen;
  }
  return entries;
}

function zipRead(buf, entries, name) {
  const e = entries.get(name);
  if (!e) return null;
  const lo = e.localOff;
  if (lo + 30 > buf.length) return null;
  const nameLen = buf.readUInt16LE(lo + 26);
  const extraLen = buf.readUInt16LE(lo + 28);
  const start = lo + 30 + nameLen + extraLen;
  const data = buf.subarray(start, start + e.compSize);
  if (e.method === 0) return data;
  if (e.method === 8) return zlib.inflateRawSync(data);
  return null;
}

// Content/LayoutConfiguration (GP7/8): int32 zoom, 1 byte layout mode, 1 byte multiVoice,
// one visibility byte per (view, track group), int32 active track index.
// Layout mode observed: 1 = page (A4 pages), 3 = vertical (one continuous tall page).
function readGpLayout(inputPath, trackCount) {
  let buf, entries;
  try {
    buf = fs.readFileSync(inputPath);
    entries = readZipEntries(buf);
    if (!entries) return null;
    const lc = zipRead(buf, entries, 'Content/LayoutConfiguration');
    if (!lc || lc.length < 10) return null;
    const viewByte = lc[4];
    const active = lc.readInt32BE(lc.length - 4);
    return {
      viewByte,
      layout: viewByte === 3 ? 'vertical' : 'page',
      activeTrack: active >= 0 && active < trackCount ? active : null,
    };
  } catch {
    return null;
  }
}

// Content/BinaryStylesheet (GP6-8): int32 count, then keyLen(1) key type(1) value.
// Types: 0 bool(1), 1 int32, 2 float32, 3 utf8 string (uint16 length), 4/5 2 floats, 6 4 floats, 7 4 color bytes.
function readGpStylesheet(inputPath) {
  const out = new Map();
  try {
    const buf = fs.readFileSync(inputPath);
    const entries = readZipEntries(buf);
    if (!entries) return out;
    const bs = zipRead(buf, entries, 'Content/BinaryStylesheet');
    if (!bs || bs.length < 4) return out;
    const count = bs.readUInt32BE(0);
    let i = 4;
    for (let n = 0; n < count && i < bs.length; n++) {
      const klen = bs[i++];
      const key = bs.subarray(i, i + klen).toString('utf8'); i += klen;
      const type = bs[i++];
      if (type === 0) { out.set(key, bs[i] !== 0); i += 1; }
      else if (type === 1) { out.set(key, bs.readInt32BE(i)); i += 4; }
      else if (type === 2) { out.set(key, bs.readFloatBE(i)); i += 4; }
      else if (type === 3) { const n2 = bs.readUInt16BE(i); i += 2; out.set(key, bs.subarray(i, i + n2).toString('utf8')); i += n2; }
      else if (type === 4 || type === 5) { i += 8; }
      else if (type === 6) { i += 16; }
      else if (type === 7) { out.set(key, bs.subarray(i, i + 4).toString('hex')); i += 4; }
      else break;
    }
  } catch { /* not a gp container we can read */ }
  return out;
}

// Guitar Pro keeps its text styles in the stylesheet as Global/Font/<Name>/{name,size(pt),bold,italic}.
// Map them onto the alphaTab resources that draw the same text. alphaTab shares one Font object
// between several elements and its Font class is not exported, so each resource gets a fresh copy
// cloned through withSize().
function applyGpFontTable(settings, gpStyle, ptToLogicalPx) {
  const table = {};
  for (const [k, v] of gpStyle) {
    const m = /^Global\/Font\/([^/]+)\/(name|size|bold|italic)$/.exec(k);
    if (m) (table[m[1]] ||= {})[m[2]] = v;
  }
  const res = settings.display.resources;
  const NE = alphaTab.NotationElement;
  const makeFont = (base, g) => {
    const f = base.withSize(g.size * ptToLogicalPx);
    // Guitar Pro's own musical text faces (@musicalFontText() etc.) render as a plain serif text face.
    if (typeof g.name === 'string') f.families = [g.name.startsWith('@') ? 'Times New Roman' : g.name];
    f.style = g.italic ? 1 : 0;
    f.weight = g.bold ? 1 : 0;
    return f;
  };
  const fonts = new Map(res.elementFonts);
  const setEl = (name, gpName) => {
    const g = table[gpName], base = fonts.get(NE[name]);
    if (g && typeof g.size === 'number' && base) fonts.set(NE[name], makeFont(base, g));
  };
  const setRes = (prop, gpName) => {
    const g = table[gpName], base = res[prop];
    if (g && typeof g.size === 'number' && base) res[prop] = makeFont(base, g);
  };
  setEl('ScoreTitle', 'Title');
  setEl('ScoreSubTitle', 'Subtitle');
  setEl('ScoreArtist', 'Artist');
  setEl('ScoreAlbum', 'Album');
  setEl('ScoreWords', 'Words');
  setEl('ScoreMusic', 'Music');
  setEl('ScoreWordsAndMusic', 'WordsAndMusic');
  setEl('ScoreCopyright', 'Copyright');
  setEl('GuitarTuning', 'Tuning');
  // Guitar Pro draws the track name at the left edge of each system, vertically unless the
  // stylesheet asks for horizontal names; the two orientations have separate fonts.
  const trackNameFont = gpStyle.get('System/horizontalTrackNameOnFirstSystem') === true ? 'HorizontalTrackName' : 'VerticalTrackName';
  setEl('TrackNames', table[trackNameFont] && typeof table[trackNameFont].size === 'number' ? trackNameFont : 'TrackShortName');
  setEl('BarNumber', 'BarIndex');
  setEl('RepeatCount', 'RepeatBarCount');
  setEl('EffectMarker', 'Tempo');
  setEl('EffectFingering', 'Fingerings');
  setEl('EffectAlternateEndings', 'AlternateEnding');
  setEl('EffectPalmMute', 'PalmMute');
  setEl('EffectLetRing', 'LetRing');
  setEl('EffectHammerOnPullOffText', 'HoPo');
  setEl('EffectSlideText', 'Slide');
  setEl('EffectHarmonics', 'HarmonicText');
  setEl('EffectWhammyBar', 'WhammyBarIndication');
  setEl('EffectRasgueado', 'Rasgueado');
  setEl('EffectPickSlide', 'PickScrape');
  setEl('EffectLyrics', 'Lyric');
  setEl('EffectFreeTime', 'FreeTime');
  res.elementFonts = fonts;
  setRes('tablatureFont', 'Fret');
  setRes('graceFont', 'SmallFret');
  setRes('fingeringFont', 'Fingerings');
  setRes('inlineFingeringFont', 'Fingerings');
}

function usage() {
  return [
    'Usage: node gp_render.mjs <input.gp> -o <outdir> [options]',
    '',
    '  -o, --out <dir>        output directory',
    '  --format <fmt>         png (default) | svg | pdf',
    '  --name <name>          output base name (default: input file stem)',
    '  --dpi <n>              raster resolution for png/pdf pages (default 300)',
    '  --tracks <sel>         auto (default: the track active in the file) | all | visible | 0 | 1,2 ...',
    '  --layout <mode>        auto (default: as saved in the file) | page | vertical',
    '  --pages <sel>          all (default) | 2 | 1-3 (1-based page range)',
    '  --transparent          transparent page background (png/svg)',
  ].join('\n');
}

function parseArgs(argv) {
  const opts = { format: 'png', dpi: 300, tracks: 'auto', layout: 'auto', pages: 'all', transparent: false, out: null, name: null, input: null };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    const next = () => { if (i + 1 >= argv.length) throw new Error(`missing value for ${a}`); return argv[++i]; };
    if (a === '-h' || a === '--help') { opts.help = true; }
    else if (a === '-o' || a === '--out') opts.out = next();
    else if (a === '--format') opts.format = next().toLowerCase();
    else if (a === '--name') opts.name = next();
    else if (a === '--dpi') opts.dpi = Number(next());
    else if (a === '--tracks') opts.tracks = next();
    else if (a === '--layout') opts.layout = next().toLowerCase();
    else if (a === '--pages') opts.pages = next();
    else if (a === '--transparent') opts.transparent = true;
    else if (a.startsWith('--')) throw new Error(`unknown option: ${a}`);
    else if (!opts.input) opts.input = a;
    else throw new Error(`unexpected argument: ${a}`);
  }
  return opts;
}

function parsePageRange(sel, total) {
  if (sel === 'all') return Array.from({ length: total }, (_, i) => i);
  const pages = new Set();
  for (const part of String(sel).split(',')) {
    const m = /^(\d+)(?:-(\d+))?$/.exec(part.trim());
    if (!m) throw new Error(`invalid --pages value: ${sel}`);
    const a = Number(m[1]), b = m[2] ? Number(m[2]) : a;
    if (a < 1 || b < a || b > total) throw new Error(`--pages ${sel} out of range (1-${total})`);
    for (let p = a; p <= b; p++) pages.add(p - 1);
  }
  return [...pages].sort((x, y) => x - y);
}

function moveTo(pathname, data) {
  fs.mkdirSync(path.dirname(pathname), { recursive: true });
  fs.writeFileSync(pathname, data);
}

// ---------------------------------------------------------------- CJK text fallback
// Guitar Pro falls back to SimSun (宋体) for CJK glyphs that Times New Roman / Arial lack, keeping
// the Latin part in the primary font. resvg only uses a single family per text run and mis-renders
// mixed-family <tspan>s, so mixed texts are split into one <text> per script run, positioned by
// measured advance widths.

const CJK_RE = /[\u2E80-\u9FFF\uF900-\uFAFF\uFF00-\uFFEF]/;
const CJK_FONT = 'SimSun';
const advanceCache = new Map();

function textStyleValue(style, prop) {
  const m = new RegExp(`(?:^|;)\\s*${prop}\\s*:\\s*([^;]+)`).exec(style);
  return m ? m[1].trim() : '';
}

function measureTextExtent(style) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="4000" height="400"><text x="0" y="200" style='${style}' xml:space="preserve">|</text></svg>`;
  const r = new Resvg(svg, { font: { loadSystemFonts: true, defaultFontFamily: 'Arial' } });
  r.render();
  const b = r.getBBox();
  return b ? b.x + b.width : 0;
}

// Advance width of `text` (trailing spaces included) in the given CSS font style.
function measureAdvance(style, text) {
  const key = `${style}\u0000${text}`;
  if (advanceCache.has(key)) return advanceCache.get(key);
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="8000" height="400"><text x="0" y="200" style='${style}' xml:space="preserve">${text}|</text></svg>`;
  const r = new Resvg(svg, { font: { loadSystemFonts: true, defaultFontFamily: 'Arial' } });
  r.render();
  const b = r.getBBox();
  const adv = (b ? b.x + b.width : 0) - measureTextExtent(style);
  advanceCache.set(key, adv);
  return adv;
}

function withFamily(style, family) {
  return /font-family\s*:/.test(style)
    ? style.replace(/font-family\s*:\s*[^;]+/, `font-family:${family}`)
    : `${style};font-family:${family}`;
}

function splitCjkText(svg) {
  return svg.replace(/<text\b([^>]*)>([^<]+)<\/text>/g, (all, attrs, content) => {
    if (!CJK_RE.test(content)) return all;
    const style = /\bstyle='([^']*)'/.exec(attrs);
    if (!style || !/font-size\s*:/.test(style[1])) return all;
    const fam = textStyleValue(style[1], 'font-family');
    if (!fam || /^"?SimSun"?$/.test(fam)) return all;
    // Split into maximal runs of CJK / non-CJK characters.
    const runs = [];
    let cur = '', curCjk = null;
    for (const ch of content) {
      const isCjk = CJK_RE.test(ch);
      if (cur && isCjk !== curCjk) { runs.push({ text: cur, cjk: curCjk }); cur = ''; }
      cur += ch; curCjk = isCjk;
    }
    if (cur) runs.push({ text: cur, cjk: curCjk });
    const styleOf = r => withFamily(style[1], r.cjk ? `"${CJK_FONT}"` : fam);
    const widths = runs.map(r => measureAdvance(styleOf(r), r.text));
    const total = widths.reduce((a, b) => a + b, 0);
    const x = parseFloat(/\bx="([^"]+)"/.exec(attrs)?.[1] ?? '0');
    const y = /\by="([^"]+)"/.exec(attrs)?.[1];
    const anchor = /\btext-anchor="([^"]+)"/.exec(attrs)?.[1] || 'start';
    let pos = anchor === 'middle' ? x - total / 2 : anchor === 'end' ? x - total : x;
    const extra = attrs
      .replace(/\s*\bx="[^"]*"/, '').replace(/\s*\by="[^"]*"/, '')
      .replace(/\s*\btext-anchor="[^"]*"/, '').replace(/\s*\bstyle='[^']*'/, '');
    // Runs are placed by their left edge: the original anchor is already applied to `pos`.
    return runs.map((r, i) => {
      const out = `<text x="${pos.toFixed(3)}"${y !== undefined ? ` y="${y}"` : ''}${extra} style='${styleOf(r)}' xml:space="preserve">${r.text}</text>`;
      pos += widths[i];
      return out;
    }).join('');
  });
}

// ---------------------------------------------------------------- page composition

function buildPageSvg({ parts, pageIndex, pageCount, pageW, pageH, margins, dpi, transparent, standalone, bravuraWoff2, musicFontSize, pageNumber }) {
  const style = [
    `g.at{font-family:Bravura;font-size:${musicFontSize}px;font-style:normal;font-weight:normal}`,
    'g.at text{dominant-baseline:alphabetic}',
  ];
  if (standalone && bravuraWoff2) {
    style.push(`@font-face{font-family:Bravura;src:url(data:font/woff2;base64,${bravuraWoff2.toString('base64')}) format('woff2')}`);
  }
  const attrs = standalone
    ? `width="${(pageW / dpi * 25.4).toFixed(2)}mm" height="${(pageH / dpi * 25.4).toFixed(2)}mm"`
    : `width="${pageW}" height="${pageH}"`;
  const start = parts[0].y;
  const body = parts.map(p => `<g transform="translate(0,${margins.top + (p.y - start)})">${partialInner(p.renderResult)}</g>`).join('');
  const bg = transparent ? '' : '<rect width="100%" height="100%" fill="#ffffff"/>';
  const numSize = Math.round(dpi * 0.1);
  const numY = pageH - margins.bottom - Math.round(dpi * 0.03);
  const pageNum = pageNumber
    ? `<text x="${pageW - margins.right}" y="${numY}" text-anchor="end" style="font-family:Arial,Helvetica,sans-serif;font-size:${numSize}px" fill="#000000">${pageIndex + 1}/${pageCount}</text>`
    : '';
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" version="1.1" ${attrs} viewBox="0 0 ${pageW} ${pageH}">`
    + `<style>${style.join('')}</style>${bg}${body}${pageNum}</svg>`;
  return splitCjkText(expandFontShorthand(svg));
}

function partialInner(svg) {
  const a = svg.indexOf('>') + 1;
  const b = svg.lastIndexOf('</svg>');
  return svg.slice(a, b);
}

// alphaTab emits the CSS `font` shorthand; resvg-js (bundled resvg) only understands the longhand properties.
function expandFontShorthand(svg) {
  // The style attribute is single-quoted and font families may be quoted ("Times New Roman"): run to ; or '.
  return svg.replace(/font:\s*([^;']+)/g, (m, val) => {
    const parts = val.trim().split(/\s+/);
    const sizeIdx = parts.findIndex(t => /^\d+(\.\d+)?px$/.test(t));
    if (sizeIdx < 0) return m;
    let style = '', weight = '';
    for (const t of parts.slice(0, sizeIdx)) {
      const l = t.toLowerCase();
      if (l === 'italic' || l === 'oblique') style = l;
      else if (l === 'bold' || l === 'bolder' || /^\d{3}$/.test(l)) weight = l;
    }
    const family = parts.slice(sizeIdx + 1).join(' ');
    let out = `font-size:${parts[sizeIdx]}`;
    if (style) out += `;font-style:${style}`;
    if (weight) out += `;font-weight:${weight}`;
    if (family) out += `;font-family:${family}`;
    return out;
  });
}

// Guitar Pro anchors the header texts at fixed distances from the left page edge: the tuning label
// at 15mm and the (first) tempo marking at 25mm. alphaTab puts the tuning label at the left padding
// and the tempo after the header glyphs of the first bar. `parts` are the header and system
// partials; only the first tempo marking of the page run is the header tempo. `tempoY` is the
// final baseline of that tempo line in system-part local coordinates.
function placeHeaderMarks(parts, xTuning, xTempo, tempoY, k = 1) {
  let tempoPlaced = false;
  const tempoRe = /<g transform="translate\(([-\d.]+) ([-\d.]+)\)" class="at" ><text style="font-size: ([\d.]+)%; stroke:none">&#60581;<\/text><\/g><text x="([-\d.]+)" y="([-\d.]+)"/g;
  for (const p of parts) {
    if (typeof p.renderResult !== 'string') continue;
    let svg = p.renderResult.replace(/(<text x=")[^"]+(" y="[^"]+" [^>]*>)(Custom|[^<]* [Tt]uning)(<\/text>)/g,
      (m, a, b, label, c) => `${a}${(xTuning - 1).toFixed(3)}${b}${label}${c}`);
    if (!tempoPlaced) {
      svg = svg.replace(tempoRe, (m, gx, gy, pct, tx, ty) => {
        tempoPlaced = true;
        // Place the metronome glyph's origin (its ink left edge) at the target and the "= N" text at
        // Guitar Pro's distance from it; the glyph is wider in Bravura than in Guitar Pro's font.
        const dx = xTempo - parseFloat(gx);
        const y = tempoY != null ? tempoY : parseFloat(ty);
        const textX = xTempo + 16 * k;
        return `<g transform="translate(${(parseFloat(gx) + dx).toFixed(3)} ${y.toFixed(3)})" class="at" ><text style="font-size: ${pct}%; stroke:none">&#60581;</text></g><text x="${textX.toFixed(3)}" y="${y.toFixed(3)}"`;
      });
    }
    p.renderResult = svg;
  }
}

// alphaTab draws its own wording for the line effects ("LetRing"); Guitar Pro takes the labels
// from the stylesheet (Global/Font/<Name>/text, e.g. "let ring", "P.M.", "w/bar").
const EFFECT_LABELS = [
  ['LetRing', 'Global/Font/LetRing/text'],
  ['P.M.', 'Global/Font/PalmMute/text'],
  ['P.S.', 'Global/Font/PickScrape/text'],
  ['rasg.', 'Global/Font/Rasgueado/text'],
  ['w/bar', 'Global/Font/WhammyBarIndication/text'],
];
function applyGpEffectLabels(parts, gpStyle) {
  const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  for (const [label, key] of EFFECT_LABELS) {
    const text = gpStyle.get(key);
    if (typeof text !== 'string' || !text || text === label) continue;
    const re = new RegExp(`(<text\\b[^>]*>)${label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(</text>)`, 'g');
    for (const p of parts) {
      if (typeof p.renderResult === 'string') p.renderResult = p.renderResult.replace(re, `$1${esc(text)}$2`);
    }
  }
}

// ---------------------------------------------------------------- Guitar Pro header layout
// Guitar Pro 8 print-outs (measured at 150 dpi) place the header lines by font ascent from the top
// margin and start the first system well below the tempo line, clear of any annotation that
// reaches above its staff. alphaTab instead anchors title/artist/tuning by their "hanging" line
// boxes right at the top margin and lets the first system's above-staff annotations overlap the
// tempo line. The constants below reproduce the Guitar Pro positions; pixel values are for 150
// dpi and scale with --dpi.

const HANG_ASCENT = 0.69;      // resvg hanging baseline -> baseline, in em, for Times New Roman / Arial
const GP_TEMPO_LINE = 32.5;    // tuning/artist baseline -> tempo baseline (Guitar Pro)

function headerTextEntries(svg) {
  const out = [];
  const re = /<text\b([^>]*)>([^<]*)<\/text>/g;
  let m;
  while ((m = re.exec(svg))) {
    const y = /\by="([-\d.]+)"/.exec(m[1]);
    const font = /font:\s*(?:[a-z]+\s+)*([\d.]+)px/.exec(m[1]);
    if (!y || !font) continue;
    out.push({ start: m.index, end: m.index + m[0].length, text: m[0], y: parseFloat(y[1]), px: parseFloat(font[1]) });
  }
  return out;
}

// Add dys[i] to the y attribute of every entry i of `entries` (offsets into `svg`).
function shiftTextY(svg, entries, dys) {
  let out = '', pos = 0;
  entries.forEach((e, i) => {
    out += svg.slice(pos, e.start);
    out += dys[i] ? e.text.replace(/\by="[-\d.]+"/, `y="${(e.y + dys[i]).toFixed(4)}"`) : e.text;
    pos = e.end;
  });
  return out + svg.slice(pos);
}

function isCjkOnly(s) {
  const t = (s || '').trim();
  return t.length > 0 && [...t].every(ch => CJK_RE.test(ch) || /[\u3000-\u303F]/.test(ch));
}

// Topmost ink (in px) of the annotations that reach above the first system's staff, ignoring the
// bar-number band and light-grey artwork (the alphaTab attribution path). Returns 0 if none.
function aboveStaffInk(part, staffLocal, pageW, k, musicFontSize) {
  // Bar numbers sit at the top of alphaTab's system box until relocateBarNumbers moves them;
  // drop them here so only real annotations count.
  const inner = splitCjkText(expandFontShorthand(partialInner(part.renderResult)))
    .replace(/<text\b[^>]*dominant-baseline: hanging[^>]*>\d+<\/text>/g, '');
  const style = `g.at{font-family:Bravura;font-size:${musicFontSize}px;font-style:normal;font-weight:normal}g.at text{dominant-baseline:alphabetic}`;
  const h = Math.max(1, Math.ceil(part.height));
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" version="1.1" width="${pageW}" height="${h}" viewBox="0 0 ${pageW} ${h}">`
    + `<style>${style}</style><rect width="100%" height="100%" fill="#ffffff"/>${inner}</svg>`;
  const bravuraOtf = fontFilePath('Bravura.otf');
  const img = new Resvg(svg, { fitTo: { mode: 'original' }, font: { fontFiles: bravuraOtf ? [bravuraOtf] : [], loadSystemFonts: true, defaultFontFamily: 'Arial' }, background: '#ffffff', logLevel: 'error' }).render();
  const w = img.width, px = img.pixels;
  const limit = Math.min(img.height, Math.max(0, Math.floor(staffLocal - 16 * k)));
  const x0 = Math.min(w, Math.floor(280 * k));
  for (let y = 0; y < limit; y++) {
    for (let x = x0; x < w; x++) {
      if (px[(y * w + x) * 4] < 140) return Math.max(0, staffLocal - y);
    }
  }
  return 0;
}

// Move the header texts and the first system to Guitar Pro's positions. Returns the baseline of
// the first tempo marking in system-0 local coordinates (for placeHeaderMarks).
function alignPageHeader({ parts, systemLayout, score, settings, pageW, dpi, musicFontSize }) {
  const k = dpi / 150;
  const headerParts = parts.filter(p => typeof p.renderResult === 'string' && p.firstMasterBarIndex < 0);
  const titlePart = headerParts.find(p => (p.renderResult.match(/<text\b/g) || []).length >= 2) || headerParts[0];
  const tuningPart = headerParts.find(p => p !== titlePart && /<text\b/.test(p.renderResult));
  const p0 = parts.find(p => typeof p.renderResult === 'string' && p.firstMasterBarIndex === 0);
  const sl0 = systemLayout.get(0);
  if (!titlePart || !p0 || !sl0) return null;

  const te = headerTextEntries(titlePart.renderResult);
  if (!te.length) return null;
  // Title, optional subtitle line, artist: each line's baseline sits one ascent below its top.
  const titlePx = te[0].px;
  const pureCjkTitle = isCjkOnly(score.title);
  const hasSubtitleLine = te.length >= 3;
  const dyTitle = (pureCjkTitle ? 0.154 : 0.187) * titlePx;
  const dyArtist = dyTitle + (hasSubtitleLine ? 0.028 : (pureCjkTitle ? -0.085 : 0.038)) * titlePx;
  const dys = te.map((_, i) => (i === 0 ? dyTitle : i === te.length - 1 ? dyArtist : dyTitle));
  titlePart.renderResult = shiftTextY(titlePart.renderResult, te, dys);
  const artist = te[te.length - 1];
  const artistBaselineGP = titlePart.y + artist.y + dyArtist + HANG_ASCENT * artist.px;

  let tuningBaselineGP = null;
  if (tuningPart) {
    const tt = headerTextEntries(tuningPart.renderResult);
    if (tt.length) {
      // A CJK-only title without a subtitle line leaves the tuning line closer to the artist line.
      const cjkOnlyTitle = pureCjkTitle && !hasSubtitleLine;
      const tuningBase = hasSubtitleLine ? dyArtist : dyTitle + (pureCjkTitle ? -0.085 : 0) * titlePx;
      const dyTuning = tuningBase - (cjkOnlyTitle ? 4.5 : 6.5) * k;
      tuningBaselineGP = tuningPart.y + tt[0].y + dyTuning + HANG_ASCENT * tt[0].px;
      tuningPart.renderResult = shiftTextY(tuningPart.renderResult, tt, tt.map(() => dyTuning));
    }
  }
  const tempoBaselineGP = tuningBaselineGP != null ? tuningBaselineGP + GP_TEMPO_LINE * k : artistBaselineGP + 31.5 * k;

  const staffLocal = sl0.top - p0.y;
  const annotExtent = aboveStaffInk(p0, staffLocal, pageW, k, musicFontSize);
  // Guitar Pro keeps section markers ("Intro", "[A] Chorus") about 58px (at 150dpi) above the staff.
  let hasSection = false;
  for (let i = 0; i <= p0.lastMasterBarIndex && i < score.masterBars.length; i++) {
    const sec = score.masterBars[i].section;
    if (sec && (sec.marker || sec.text)) { hasSection = true; break; }
  }
  const above = Math.max(annotExtent, hasSection ? 58.5 * k : 0);
  const staffTopGP = tempoBaselineGP + Math.max(34.5 * k, 17.5 * k + above);
  const delta = staffTopGP - sl0.top;
  for (const p of parts) if (typeof p.renderResult === 'string' && p.firstMasterBarIndex >= 0) p.y += delta;
  for (const v of systemLayout.values()) v.top += delta;
  return tempoBaselineGP - p0.y;
}

// alphaTab lifts each bar number above the tallest element of its bar (ties, slurs, beams), so the
// numbers end up at scattered heights. Guitar Pro draws them at a fixed height just above the top
// staff line of the system. `staffTop` and `firstBeatX` are local partial SVG coordinates from
// alphaTab's layout bounds: the top staff line, and the left edge of the first beat of the system.
function relocateBarNumbers(svg, staffTop, firstBeatX) {
  // Native check (ex04, 150dpi): the digit ink spans staffTop-13 .. staffTop-5 measured from the
  // visible top staff line; bounds sit 1.3px below it and resvg's hanging baseline starts the ink
  // ~0.7px below the text y, so the text y comes out 15px above the bounds top.
  const top = (staffTop - 15).toFixed(3);
  // Guitar Pro centres the other numbers on their barlines, which is where alphaTab puts them too
  // (within a px or two). The first bar of a system is different: alphaTab draws its number at the
  // system's left edge (over the clef/bracket), Guitar Pro right-aligns it just before the first
  // beat's ink.
  let first = true;
  return svg.replace(/<text x="([^"]+)" y="[^"]+" (style='[^']*dominant-baseline: hanging[^']*')>(\d+)<\/text>/g,
    (all, x, style, num) => {
      if (first) {
        first = false;
        if (firstBeatX !== undefined) {
          return `<text x="${(firstBeatX - 5).toFixed(3)}" y="${top}" text-anchor="end" ${style}>${num}</text>`;
        }
      }
      return `<text x="${x}" y="${top}" ${style}>${num}</text>`;
    });
}

// ---------------------------------------------------------------- PDF (image pages, minimal writer)

function flattenRgb(pixels) {
  const n = pixels.length / 4;
  const out = Buffer.allocUnsafe(n * 3);
  for (let i = 0, o = 0; i < n; i++) {
    const a = pixels[i * 4 + 3];
    if (a === 255) {
      out[o++] = pixels[i * 4]; out[o++] = pixels[i * 4 + 1]; out[o++] = pixels[i * 4 + 2];
    } else {
      out[o++] = Math.round((pixels[i * 4] * a + 255 * (255 - a)) / 255);
      out[o++] = Math.round((pixels[i * 4 + 1] * a + 255 * (255 - a)) / 255);
      out[o++] = Math.round((pixels[i * 4 + 2] * a + 255 * (255 - a)) / 255);
    }
  }
  return out;
}

// PNG "Up" row filter (filter type 2, one type byte per row): mostly-white pages compress far better this way.
function upFilter(rgb, width, height) {
  const stride = width * 3;
  const out = Buffer.allocUnsafe(height * (stride + 1));
  for (let y = 0; y < height; y++) {
    const src = y * stride;
    const dst = y * (stride + 1);
    out[dst] = 2;
    if (y === 0) { rgb.copy(out, dst + 1, 0, stride); continue; }
    const prev = src - stride;
    for (let x = 0; x < stride; x++) out[dst + 1 + x] = (rgb[src + x] - rgb[prev + x]) & 0xff;
  }
  return out;
}

function pdfTextString(s) {
  const str = String(s ?? '');
  if (/^[\x20-\x7e]*$/.test(str)) return `(${str.replace(/([()\\])/g, '\\$1')})`;
  let hex = 'FEFF';
  for (let i = 0; i < str.length; i++) hex += str.charCodeAt(i).toString(16).padStart(4, '0').toUpperCase();
  return `<${hex}>`;
}

function buildPdf(images, { pageWpt, pageHpt, title }) {
  const chunks = [];
  let size = 0;
  const push = (s) => { const b = Buffer.isBuffer(s) ? s : Buffer.from(s, 'latin1'); chunks.push(b); size += b.length; return size; };
  const offsets = [];
  const obj = (id, body, stream) => {
    offsets[id] = size;
    push(`${id} 0 obj\n${body}\n`);
    if (stream) { push('stream\n'); push(stream); push('\nendstream\n'); }
    push('endobj\n');
  };
  push('%PDF-1.4\n%\xE2\xE3\xCF\xD3\n');
  // obj ids: 1 Catalog, 2 Pages, 3.. n Info then per page: page, contents, image
  const n = images.length;
  const pageIds = [], contentIds = [], imageIds = [];
  let id = 4;
  for (let i = 0; i < n; i++) { pageIds.push(id++); contentIds.push(id++); imageIds.push(id++); }
  const infoId = id++;
  obj(1, '<< /Type /Catalog /Pages 2 0 R >>');
  obj(2, `<< /Type /Pages /Count ${n} /Kids [${pageIds.map(x => `${x} 0 R`).join(' ')}] >>`);
  for (let i = 0; i < n; i++) {
    const img = images[i];
    const w = img.width, h = img.height;
    const content = Buffer.from(`q ${pageWpt} 0 0 ${pageHpt} 0 0 cm /Im0 Do Q\n`, 'latin1');
    obj(contentIds[i], `<< /Length ${content.length} >>`, content);
    obj(imageIds[i], `<< /Type /XObject /Subtype /Image /Width ${w} /Height ${h} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode /DecodeParms << /Predictor 15 /Colors 3 /BitsPerComponent 8 /Columns ${w} >> /Length ${img.data.length} >>`, img.data);
    obj(pageIds[i], `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${pageWpt.toFixed(2)} ${pageHpt.toFixed(2)}] /Resources << /XObject << /Im0 ${imageIds[i]} 0 R >> >> /Contents ${contentIds[i]} 0 R >>`);
  }
  obj(infoId, `<< /Title ${pdfTextString(title || baseName)} /Producer (gp_render) >>`);
  const xrefPos = size;
  let xref = `xref\n0 ${id}\n0000000000 65535 f \n`;
  for (let i = 1; i < id; i++) xref += `${String(offsets[i] ?? 0).padStart(10, '0')} 00000 n \n`;
  push(xref);
  push(`trailer\n<< /Size ${id} /Root 1 0 R /Info ${infoId} 0 R >>\nstartxref\n${xrefPos}\n%%EOF\n`);
  return Buffer.concat(chunks);
}

// ---------------------------------------------------------------- main

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  if (opts.help) { console.log(usage()); return; }
  if (!opts.input) { console.error(usage()); process.exitCode = 1; return; }
  if (!opts.out) throw new Error('missing -o <outdir>');
  if (!['png', 'svg', 'pdf'].includes(opts.format)) throw new Error(`unsupported --format: ${opts.format}`);
  if (!(opts.dpi > 0)) throw new Error('--dpi must be a positive number');

  const inputPath = path.resolve(opts.input);
  if (!fs.existsSync(inputPath)) throw new Error(`input not found: ${inputPath}`);

  const gpStyle = readGpStylesheet(inputPath);
  const spaceSizeMM = (() => { const v = gpStyle.get('Global/spaceSizeMM'); return typeof v === 'number' && v > 0 ? v : 1.5; })();

  const pageW = Math.round(PAGE_W_MM / 25.4 * opts.dpi);
  const pageH = Math.round(PAGE_H_MM / 25.4 * opts.dpi);
  // Page margins from the file's page setup (millimetres), with Guitar Pro's defaults.
  const marginMM = (key, def) => { const v = gpStyle.get(key); return typeof v === 'number' && v >= 0 ? v : def; };
  const mmToPx = (mm) => Math.round(mm / 25.4 * opts.dpi);
  const margins = {
    left: mmToPx(marginMM('PageSetup/pageLeftMargin', 10)),
    right: mmToPx(marginMM('PageSetup/pageRightMargin', 10)),
    top: mmToPx(marginMM('PageSetup/pageTopMargin', 15)),
    bottom: mmToPx(marginMM('PageSetup/pageBottomMargin', 10)),
  };

  const settings = new alphaTab.Settings();
  settings.core.enableLazyLoading = false;
  settings.display.layoutMode = alphaTab.LayoutMode.Page;
  // Guitar Pro prints one staff space at Global/spaceSizeMM (mm); alphaTab's oneStaffSpace is the same unit at scale 1.
  const engr = settings.display.resources.engravingSettings;
  const baseStaffSpace = engr.oneStaffSpace;
  settings.display.scale = spaceSizeMM / 25.4 * opts.dpi / baseStaffSpace;
  // Guitar Pro spaces TAB lines 1.5 staff spaces apart; alphaTab's default ratio is 13/9 ≈ 1.44.
  engr.tabLineSpacing = baseStaffSpace * 1.5;
  // Guitar Pro leaves ~35px at 150dpi (≈3.9 staff spaces) between the notation staff and the TAB staff.
  engr.staffContentPadding = 21;
  // ...and only ~66-80px between one system's TAB staff and the next system. The base distance is
  // the stylesheet's System/SpacingBetweenSystems (mm; 4mm = 24px at 150dpi). alphaTab multiplies
  // these paddings by display.scale, but in Guitar Pro the spacing stays at its physical size when
  // spaceSizeMM shrinks (ex08), so hand alphaTab the value divided by the scale.
  const spacingBetweenSystems = gpStyle.get('System/SpacingBetweenSystems');
  settings.display.systemPaddingTop = 2 / settings.display.scale;
  settings.display.systemPaddingBottom = (typeof spacingBetweenSystems === 'number' && spacingBetweenSystems > 0
    ? mmToPx(spacingBetweenSystems) : 24) / settings.display.scale;
  // Guitar Pro lets the vertical track name and bracket hang in the left page margin; alphaTab
  // reserves a strip for the name inside the padding. Take that strip out of the left padding so
  // the staff lines start at the margin like in Guitar Pro.
  // Guitar Pro font sizes are points against the default 1.5mm staff space and shrink with a smaller
  // Global/spaceSizeMM (ex08: 1.32mm -> title/artist/tuning ink are 0.88x of ex04's); alphaTab font
  // sizes are logical pixels at baseStaffSpace px per 1.5mm.
  const ptToLogicalPx = 25.4 * baseStaffSpace / (72 * 1.5);
  const horizontalNames = gpStyle.get('System/horizontalTrackNameOnFirstSystem') === true;
  const verticalNameSize = gpStyle.get('Global/Font/VerticalTrackName/size');
  const nameStrip = horizontalNames ? 0
    : (typeof verticalNameSize === 'number' ? Math.round(verticalNameSize * ptToLogicalPx * settings.display.scale) + 6 : 23);
  settings.display.padding = [margins.left - nameStrip, margins.top, margins.right, margins.bottom];
  // Guitar Pro font sizes are points at the output resolution; alphaTab font sizes are logical pixels.
  applyGpFontTable(settings, gpStyle, ptToLogicalPx);
  // Guitar Pro draws bar numbers in black; alphaTab's own default is red.
  const barNumColor = settings.display.resources.barNumberColor;
  barNumColor.raw = 0xFF000000;
  barNumColor.updateRgba();

  const score = alphaTab.importer.ScoreLoader.loadScoreFromBytes(new Uint8Array(fs.readFileSync(inputPath)), settings);
  // Guitar Pro prints the tuning name only for plucked string instruments; alphaTab would label
  // every staff (e.g. "Custom" above a piano staff).
  const showsTuning = (t) => {
    const program = t.playbackInfo ? t.playbackInfo.program : 0;
    return (program >= 24 && program <= 39) || (program >= 105 && program <= 107);
  };
  score.stylesheet.perTrackDisplayTuning = new Map(score.tracks.map((t, i) => [i, showsTuning(t)]));

  // The .gp remembers its active view: which track is shown and page vs vertical layout.
  const gpLayout = readGpLayout(inputPath, score.tracks.length);
  if (!['auto', 'page', 'vertical'].includes(opts.layout)) throw new Error(`unsupported --layout: ${opts.layout}`);
  const layoutMode = opts.layout === 'auto' ? (gpLayout ? gpLayout.layout : 'page') : opts.layout;
  if (layoutMode === 'vertical') {
    // Guitar Pro's vertical (continuous) view prints the systems only: no title block, no tuning
    // label, no page footer; 8mm side margins and a 15mm bottom margin.
    margins.left = mmToPx(8); margins.right = mmToPx(8); margins.top = mmToPx(8); margins.bottom = mmToPx(15);
    settings.display.padding = [margins.left - nameStrip, margins.top, margins.right, margins.bottom];
  }

  const visibleTracks = () => {
    const v = score.tracks.map((_, i) => i).filter(i => score.tracks[i].isVisibleOnMultiTrack !== false);
    return v.length ? v : score.tracks.map((_, i) => i);
  };
  let tracks;
  if (opts.tracks === 'auto') {
    tracks = gpLayout && gpLayout.activeTrack != null ? [gpLayout.activeTrack] : visibleTracks();
  } else if (opts.tracks === 'all' || opts.tracks === 'visible') {
    tracks = visibleTracks();
  } else {
    tracks = String(opts.tracks).split(',').map(s => Number(s.trim()));
    for (const t of tracks) if (!Number.isInteger(t) || t < 0 || t >= score.tracks.length) throw new Error(`--tracks index ${t} out of range (0-${score.tracks.length - 1})`);
  }

  // Guitar Pro still leaves its usual ~66px gap below TAB-only systems (after the rhythm stems);
  // alphaTab keeps only a few px there when no notation staff is shown.
  const hasNotation = tracks.some(i => score.tracks[i].staves.some(st => st.showStandardNotation));
  if (!hasNotation) settings.display.systemPaddingBottom = 48 / settings.display.scale;

  // Page layout follows the system breaks saved in the file (GPIF track SystemsLayout, bars per system).
  if (layoutMode === 'page') {
    const lt = score.tracks[tracks[0]];
    if (lt && Array.isArray(lt.systemsLayout) && lt.systemsLayout.length > 1) {
      const sl = lt.systemsLayout;
      if (sl.every(v => v === sl[0]) && sl[0] >= 1 && sl[0] <= 16) {
        // Uniform breaks: let alphaTab squeeze each row to barsPerRow bars. Forced lineBreaks would
        // still wrap a row early when alphaTab's natural bar widths overflow the line (e.g. ex05).
        settings.display.barsPerRow = sl[0];
      } else {
        let acc = 0;
        const breaks = new Set();
        for (let k = 0; k < sl.length - 1; k++) { acc += sl[k]; breaks.add(acc); }
        lt.lineBreaks = breaks;
      }
    } else if (lt && lt.defaultSystemsLayout >= 1 && lt.defaultSystemsLayout <= 16) {
      settings.display.barsPerRow = lt.defaultSystemsLayout;
    }
  }

  const renderer = new alphaTab.rendering.ScoreRenderer(settings);
  renderer.width = pageW;
  const parts = [];
  renderer.partialRenderFinished.on(e => parts.push(e));
  await renderer.renderScore(score, tracks);
  if (!parts.length) throw new Error('alphaTab produced no render output');
  // Per system, in absolute page coordinates from alphaTab's layout bounds: the top of the top
  // staff (topmost staff line) and the left edge of the first beat of the first bar.
  const systemLayout = new Map();
  for (const sy of renderer.boundsLookup.staffSystems) {
    const mb = sy.bars[0];
    let top = Infinity;
    for (const b of mb.bars) top = Math.min(top, b.realBounds.y);
    const firstBeat = mb.bars[0] && mb.bars[0].beats.length ? mb.bars[0].beats[0].realBounds.x : undefined;
    systemLayout.set(mb.index, { top, firstBeat });
  }
  let tempoLocalY = null;
  applyGpEffectLabels(parts, gpStyle);
  if (layoutMode === 'page') {
    tempoLocalY = alignPageHeader({ parts, systemLayout, score, settings, pageW, dpi: opts.dpi, musicFontSize: settings.display.resources.engravingSettings.musicFontSize });
  }
  for (const p of parts) {
    if (typeof p.renderResult !== 'string') continue;
    // Guitar Pro calls alphaTab's "Guitar Standard Tuning" preset simply "Standard tuning".
    p.renderResult = p.renderResult.replace(/>Guitar Standard Tuning</g, '>Standard tuning<');
    const sl = systemLayout.get(p.firstMasterBarIndex);
    if (!sl) continue;
    p.renderResult = relocateBarNumbers(p.renderResult, sl.top - p.y, sl.firstBeat);
  }
  if (layoutMode === 'page') {
    placeHeaderMarks(parts, mmToPx(15), mmToPx(25), tempoLocalY, opts.dpi / 150);
  }

  // Group systems into pages: page layout packs systems greedily into the printable height,
  // vertical layout puts every system on one continuous tall page.
  const contentH = pageH - margins.top - margins.bottom;
  const pages = [];
  if (layoutMode === 'vertical') {
    const all = parts.filter(p => typeof p.renderResult === 'string' && p.firstMasterBarIndex >= 0);
    const used = all.length ? all[all.length - 1].y + all[all.length - 1].height - all[0].y : 0;
    pages.push({ parts: all, height: Math.ceil(margins.top + used + margins.bottom) });
  } else {
    let cur = null, startAbs = 0;
    for (const p of parts) {
      if (typeof p.renderResult !== 'string') continue;
      if (!cur || (cur.length && p.y + p.height - startAbs > contentH + 0.5)) {
        cur = []; pages.push({ parts: cur, height: pageH }); startAbs = p.y;
      }
      cur.push(p);
    }
  }

  const selected = parsePageRange(opts.pages, pages.length);
  const baseName = opts.name || path.basename(inputPath).replace(/\.[^.]+$/, '');
  const outDir = path.resolve(opts.out);
  fs.mkdirSync(outDir, { recursive: true });

  const outFiles = [];
  let rasterImages = [];
  if (opts.format === 'svg' || opts.format === 'png') {
    const bravuraWoff2 = fontBytes('Bravura.woff2');
    const bravuraOtf = fontFilePath('Bravura.otf');
    const musicFontSize = settings.display.resources.engravingSettings.musicFontSize;
    const resvgOpts = {
      fitTo: { mode: 'original' },
      font: { fontFiles: bravuraOtf ? [bravuraOtf] : [], loadSystemFonts: true, defaultFontFamily: 'Arial' },
      logLevel: 'error',
    };
    if (!opts.transparent) resvgOpts.background = '#ffffff';
    for (const idx of selected) {
      const pn = String(idx + 1).padStart(2, '0');
      const pg = pages[idx];
      const pageNum = layoutMode === 'page';
      if (opts.format === 'svg') {
        const svg = buildPageSvg({ parts: pg.parts, pageIndex: idx, pageCount: pages.length, pageW, pageH: pg.height, margins, dpi: opts.dpi, transparent: opts.transparent, standalone: true, bravuraWoff2, musicFontSize, pageNumber: pageNum });
        const file = path.join(outDir, `${baseName}_${pn}.svg`);
        moveTo(file, svg);
        outFiles.push(file);
      } else {
        const svg = buildPageSvg({ parts: pg.parts, pageIndex: idx, pageCount: pages.length, pageW, pageH: pg.height, margins, dpi: opts.dpi, transparent: opts.transparent, standalone: false, musicFontSize, pageNumber: pageNum });
        const img = new Resvg(svg, resvgOpts).render();
        const file = path.join(outDir, `${baseName}_${pn}.png`);
        moveTo(file, img.asPng());
        outFiles.push(file);
      }
    }
  } else {
    // pdf: rasterize each page at --dpi and wrap the images into a PDF
    const bravuraOtf = fontFilePath('Bravura.otf');
    const musicFontSize = settings.display.resources.engravingSettings.musicFontSize;
    const resvgOpts = {
      fitTo: { mode: 'original' },
      font: { fontFiles: bravuraOtf ? [bravuraOtf] : [], loadSystemFonts: true, defaultFontFamily: 'Arial' },
      background: '#ffffff',
      logLevel: 'error',
    };
    for (const idx of selected) {
      const pg = pages[idx];
      const svg = buildPageSvg({ parts: pg.parts, pageIndex: idx, pageCount: pages.length, pageW, pageH: pg.height, margins, dpi: opts.dpi, transparent: false, standalone: false, musicFontSize, pageNumber: layoutMode === 'page' });
      const img = new Resvg(svg, resvgOpts).render();
      rasterImages.push({ width: img.width, height: img.height, data: zlib.deflateSync(upFilter(flattenRgb(img.pixels), img.width, img.height), { level: 9 }) });
    }
    const pdfH = pages[selected[0]].height;
    const pdf = buildPdf(rasterImages, { pageWpt: pageW / opts.dpi * 72, pageHpt: pdfH / opts.dpi * 72, title: score.title || baseName });
    const file = path.join(outDir, `${baseName}.pdf`);
    moveTo(file, pdf);
    outFiles.push(file);
  }

  const result = {
    ok: true,
    pages: pages.length,
    written: outFiles.length,
    files: outFiles,
    format: opts.format,
    dpi: opts.dpi,
    layout: layoutMode,
    tracks,
    engine: 'alphaTab 1.9.0 (independent renderer, not Guitar Pro)',
  };
  console.log(JSON.stringify(result));
}

main().catch((e) => {
  console.error(`gp_render: ${e && e.message ? e.message : e}`);
  process.exitCode = 1;
});
