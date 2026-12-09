#!/usr/bin/env node
/**
 * 设计变量同步：design/tokens.json 是网页版和小程序共用的唯一来源，本脚本生成
 *   web/src/tokens.css             网页版的 :root { --sp-* }
 *   miniprogram/styles/tokens.wxss  小程序的 page { --sp-* }（尺寸用 rpx）
 *   miniprogram/utils/tokens.js     小程序 JS 里要用的颜色（progress 组件、确认框、富文本、课程配色）
 * 并把 miniprogram/app.json 的导航栏、底栏颜色改成对应的值（app.json 不支持 CSS 变量）。
 *
 *   node scripts/sync-tokens.mjs          生成 / 更新上面这些文件
 *   node scripts/sync-tokens.mjs --check  只检查生成的文件是不是最新的（测试用），不一致时退出码为 1
 *   node scripts/sync-tokens.mjs --audit  列出变量之外写死的颜色，以及用到了但没定义的 --sp-* 变量
 *
 * 只用 Node 自带模块，不需要 npm install。
 */
import {readFileSync, writeFileSync, mkdirSync, readdirSync, statSync, existsSync} from 'node:fs';
import {dirname, join, relative} from 'node:path';
import {fileURLToPath} from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const tokens = JSON.parse(readFileSync(join(ROOT, 'design/tokens.json'), 'utf8'));
const clean = o => Object.fromEntries(Object.entries(o).filter(([k]) => !k.startsWith('$')));
const palette = clean(tokens.palette), role = clean(tokens.role);
const raw = {...palette, ...role};

// ---------- 颜色计算 ----------
const hex6 = h => {const s = h.slice(1); return '#' + (s.length === 3 ? [...s].map(c => c + c).join('') : s).toLowerCase();};
const rgb = h => {const s = hex6(h).slice(1); return [0, 2, 4].map(i => parseInt(s.slice(i, i + 2), 16));};
const toHex = c => '#' + c.map(v => Math.round(Math.min(255, Math.max(0, v))).toString(16).padStart(2, '0')).join('');
const mix = (a, b, t) => {const x = rgb(a), y = rgb(b); return toHex(x.map((v, i) => v * t + y[i] * (1 - t)));};
const alpha = (a, t) => `rgba(${rgb(a).join(', ')}, ${Number(t)})`;

/** 解析 {引用}、mix()、alpha()；结果是 #rrggbb、rgba(...) 或原样的文本（阴影等） */
function resolve(value, seen = []) {
  let s = String(value).replace(/\{([a-z0-9-]+)\}/g, (_, name) => {
    if (!(name in raw)) throw new Error(`design/tokens.json：找不到变量 {${name}}`);
    if (seen.includes(name)) throw new Error(`design/tokens.json：变量循环引用 ${[...seen, name].join(' → ')}`);
    return resolve(raw[name], [...seen, name]);
  });
  const HEX = '#[0-9a-fA-F]{3,8}';
  for (let guard = 0; guard < 20; guard++) {
    const next = s
      .replace(new RegExp(`mix\\(\\s*(${HEX})\\s*,\\s*(${HEX})\\s*,\\s*([0-9.]+)\\s*\\)`, 'g'), (_, a, b, t) => mix(a, b, Number(t)))
      .replace(new RegExp(`alpha\\(\\s*(${HEX})\\s*,\\s*([0-9.]+)\\s*\\)`, 'g'), (_, a, t) => alpha(a, t));
    if (next === s) break;
    s = next;
  }
  if (/\b(mix|alpha)\(/.test(s)) throw new Error(`design/tokens.json：无法计算 ${value}`);
  return /^#[0-9a-fA-F]{3,8}$/.test(s) ? hex6(s) : s;
}
const colors = Object.fromEntries(Object.keys(raw).map(k => [k, resolve(raw[k])]));
const course = clean(tokens.course);

// ---------- 生成文件 ----------
const HEAD = '由 design/tokens.json 生成，请勿手改。改设计变量：编辑 design/tokens.json，然后运行 node scripts/sync-tokens.mjs';
function block(target) {
  const lines = [];
  lines.push('  /* 调色板 */');
  for (const k of Object.keys(palette)) lines.push(`  --sp-${k}: ${colors[k]};`);
  lines.push('  /* 按用途：组件只用这些和调色板 */');
  for (const k of Object.keys(role)) lines.push(`  --sp-${k}: ${colors[k]};`);
  lines.push('  /* 课程配色（第 i 门课色相 = 起始色相 + i × 137.508°） */');
  lines.push(`  --sp-course-hue-start: ${course['hue-start']}deg; --sp-course-s: ${course.saturation}%; --sp-course-bg-l: ${course['bg-lightness']}%; --sp-course-fg-l: ${course['fg-lightness']}%; --sp-course-bar-l: ${course['bar-lightness']}%;`);
  lines.push('  /* 尺寸、阴影、字体 */');
  for (const [k, v] of Object.entries(clean(tokens.size))) if (v[target]) lines.push(`  --sp-${k}: ${v[target]};`);
  for (const [k, v] of Object.entries(clean(tokens.shadow))) if (v[target]) lines.push(`  --sp-${k}: ${resolve(v[target])};`);
  lines.push(`  --sp-font: ${tokens.font};`);
  return lines.join('\n');
}
const outputs = {
  'web/src/tokens.css': `/* ${HEAD} */\n:root {\n${block('web')}\n}\n`,
  'miniprogram/styles/tokens.wxss': `/* ${HEAD} */\npage {\n${block('mini')}\n}\n`,
  'miniprogram/utils/tokens.js': `/** ${HEAD} */\nmodule.exports = ${JSON.stringify({
    color: Object.fromEntries(Object.entries(colors).map(([k, v]) => [k.replace(/-([a-z0-9])/g, (_, c) => c.toUpperCase()), v])),
    course: {hueStart: course['hue-start'], saturation: course.saturation, bgLightness: course['bg-lightness'], fgLightness: course['fg-lightness'], barLightness: course['bar-lightness']},
  }, null, 2)}\n`,
};

// app.json：只改这几个颜色字段，保留原来的排版
function appJson(text) {
  const luminance = c => {const [r, g, b] = rgb(c).map(v => v / 255); return 0.2126 * r + 0.7152 * g + 0.0722 * b;};
  const set = (part, key, value) => part.replace(new RegExp(`("${key}"\\s*:\\s*)"[^"]*"`), `$1"${value}"`);
  const cut = text.indexOf('"tabBar"');
  let win = cut < 0 ? text : text.slice(0, cut), tab = cut < 0 ? '' : text.slice(cut);
  win = set(win, 'navigationBarBackgroundColor', colors.bg);
  win = set(win, 'navigationBarTextStyle', luminance(colors.bg) > 0.5 ? 'black' : 'white');
  win = set(win, 'backgroundColor', colors.bg);
  tab = set(tab, 'color', colors.faint);
  tab = set(tab, 'selectedColor', colors.ink);
  tab = set(tab, 'backgroundColor', colors.surface);
  return win + tab;
}
const appPath = 'miniprogram/app.json';
outputs[appPath] = appJson(readFileSync(join(ROOT, appPath), 'utf8'));

// ---------- 写死颜色审计 ----------
function walk(dir, exts) {
  if (!existsSync(dir)) return [];
  return readdirSync(dir).flatMap(name => {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) return name === 'node_modules' || name === 'dist' ? [] : walk(p, exts);
    return exts.some(e => name.endsWith(e)) ? [p] : [];
  });
}
export function audit() {
  const skip = new Set(Object.keys(outputs).map(p => join(ROOT, p)));
  const files = [join(ROOT, 'web/src/styles.css'), ...walk(join(ROOT, 'miniprogram'), ['.wxss', '.wxml', '.js'])]
    .filter(p => !skip.has(p) && !p.endsWith('package.json'));
  const found = [];
  for (const file of files) {
    readFileSync(file, 'utf8').split('\n').forEach((line, i) => {
      const hits = line.match(/#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?(?:[0-9a-fA-F]{2})?\b|rgba?\(\s*\d/g);
      if (hits && !/^\s*(\/\/|\/?\*)/.test(line)) found.push({file: relative(ROOT, file), line: i + 1, text: line.trim().slice(0, 140)});
    });
  }
  // 用到了但没定义的 --sp-* 变量（多半是拼错了）
  const webDefined = new Set([...outputs['web/src/tokens.css'].matchAll(/(--sp-[a-z0-9-]+)\s*:/g)].map(m => m[1]));
  const webFiles = [join(ROOT, 'web/src/styles.css'), ...walk(join(ROOT, 'web/src'), ['.tsx'])];
  for (const file of [...webFiles, ...files.filter(p => /\.(wxss|wxml)$/.test(p))]) {
    const known = file.includes(`${join(ROOT, 'miniprogram')}`) ? new Set([...outputs['miniprogram/styles/tokens.wxss'].matchAll(/(--sp-[a-z0-9-]+)\s*:/g)].map(m => m[1])) : webDefined;
    readFileSync(file, 'utf8').split('\n').forEach((line, i) => {
      for (const [, v] of line.matchAll(/var\((--sp-[a-z0-9-]+)/g)) {
        if (!known.has(v)) found.push({file: relative(ROOT, file), line: i + 1, text: `未定义的变量 ${v}`});
      }
    });
  }
  return found;
}

const mode = process.argv[2] || '';
if (mode === '--audit') {
  const found = audit();
  const byFile = {};
  for (const f of found) (byFile[f.file] ||= []).push(f);
  for (const [file, list] of Object.entries(byFile)) {
    console.log(`${file}：${list.length} 处`);
    for (const f of list) console.log(`  ${f.line}: ${f.text}`);
  }
  console.log(found.length ? `共 ${found.length} 处问题：写死的颜色请改用 --sp-* 变量，未定义的变量请检查拼写或加到 design/tokens.json` : '没有写死的颜色，也没有未定义的变量');
} else {
  const stale = [];
  for (const [path, text] of Object.entries(outputs)) {
    const full = join(ROOT, path);
    const current = existsSync(full) ? readFileSync(full, 'utf8') : '';
    if (current === text) continue;
    stale.push(path);
    if (mode !== '--check') {mkdirSync(dirname(full), {recursive: true}); writeFileSync(full, text);}
  }
  if (mode === '--check') {
    if (stale.length) {console.error('这些文件和 design/tokens.json 不一致，请运行 node scripts/sync-tokens.mjs：\n  ' + stale.join('\n  ')); process.exit(1);}
    console.log('设计变量已同步');
  } else console.log(stale.length ? '已更新：\n  ' + stale.join('\n  ') : '已经是最新的，没有改动');
}
