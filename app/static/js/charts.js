// Small dependency-free SVG charts (Chart.js could not be vendored in this environment; see docs/CONFLICTS.md).
import { num } from './i18n.js';

const NS = 'http://www.w3.org/2000/svg';
const COLORS = ['#2457c5', '#17a08c', '#c77d0a', '#5b4fd6', '#c4372f', '#5d6880', '#1d3263'];
function s(tag, attrs, text) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (text !== undefined) el.textContent = text;
  return el;
}

// Horizontal bars: [{label, value}]. Direction-aware (bars grow from the inline start).
export function barChart(target, rows, { color } = {}) {
  const rtl = document.documentElement.dir === 'rtl';
  const W = 520, rowH = 30, labelW = 170, H = Math.max(rowH * rows.length + 10, 40);
  const max = Math.max(1, ...rows.map((r) => r.value));
  const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img' });
  rows.forEach((r, i) => {
    const y = 6 + i * rowH;
    const w = ((W - labelW - 60) * r.value) / max;
    const fill = color || COLORS[i % COLORS.length];
    if (rtl) {
      svg.append(s('text', { x: W - 4, y: y + 15, 'text-anchor': 'end' }, r.label));
      svg.append(s('rect', { x: W - labelW - w, y, width: Math.max(w, 2), height: 20, rx: 5, fill }));
      svg.append(s('text', { x: W - labelW - w - 6, y: y + 15, 'text-anchor': 'end' }, num(r.value)));
    } else {
      svg.append(s('text', { x: 4, y: y + 15 }, r.label));
      svg.append(s('rect', { x: labelW, y, width: Math.max(w, 2), height: 20, rx: 5, fill }));
      svg.append(s('text', { x: labelW + w + 6, y: y + 15 }, num(r.value)));
    }
  });
  target.classList.add('chart');
  target.replaceChildren(svg);
}
