#!/usr/bin/env node
/**
 * 小程序静态检查（没有微信开发者工具时也能跑）：
 *   - app.json 里每个页面的 .js/.wxml/.wxss/.json 都在，底部标签页不超过 5 个且都在 pages 里
 *   - WXML 里 bindtap / catchtap / bindinput 等事件对应的函数在页面 JS 里存在
 *   - WXML 的 wx:if 里不写 < >（旧版基础库会解析出错，比较放到 JS 里算好）
 *   - navigateTo 不能跳到标签页，switchTab 只能跳标签页
 *   - 所有 JS 语法正确、require 的文件存在
 *   - 样式和模板里用到的 --sp-* 变量都在 styles/tokens.wxss 里定义了
 *
 *   node scripts/check-miniprogram.mjs
 */
import {readFileSync, existsSync, readdirSync, statSync} from 'node:fs';
import {dirname, join, relative, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const MP = join(ROOT, 'miniprogram');
const bad = [];
const app = JSON.parse(readFileSync(join(MP, 'app.json'), 'utf8'));
const tabs = (app.tabBar?.list || []).map(t => t.pagePath);
const defined = new Set([...readFileSync(join(MP, 'styles/tokens.wxss'), 'utf8').matchAll(/(--sp-[a-z0-9-]+)\s*:/g)].map(m => m[1]));

for (const page of app.pages) {
  for (const ext of ['js', 'wxml', 'wxss', 'json']) if (!existsSync(join(MP, `${page}.${ext}`))) bad.push(`缺少 ${page}.${ext}`);
  if (!existsSync(join(MP, `${page}.js`)) || !existsSync(join(MP, `${page}.wxml`))) continue;
  const js = readFileSync(join(MP, `${page}.js`), 'utf8'), wxml = readFileSync(join(MP, `${page}.wxml`), 'utf8');
  for (const [, h] of wxml.matchAll(/(?:bind|catch)(?:tap|input|confirm|change|blur|longpress)="(\w+)"/g))
    if (!new RegExp(`\\b${h}\\s*\\(`).test(js)) bad.push(`${page}: 事件处理函数 ${h} 不存在`);
  for (const [, expr] of wxml.matchAll(/wx:if="([^"]*)"/g)) if (/[<>]/.test(expr)) bad.push(`${page}: wx:if 里有比较符号：${expr}`);
  for (const [, to] of js.matchAll(/navigateTo\(\{ url: '\/([^'?]+)/g)) if (tabs.includes(to)) bad.push(`${page}: navigateTo 不能跳标签页 ${to}`);
  for (const [, to] of js.matchAll(/switchTab\(\{ url: '\/([^'?]+)/g)) if (!tabs.includes(to)) bad.push(`${page}: switchTab 只能跳标签页，${to} 不是`);
}
for (const t of tabs) if (!app.pages.includes(t)) bad.push(`标签页 ${t} 不在 pages 里`);
if (tabs.length > 5) bad.push('底部标签页超过 5 个');

function walk(dir) {
  return readdirSync(dir).flatMap(n => {const p = join(dir, n); return statSync(p).isDirectory() ? walk(p) : [p];});
}
for (const file of walk(MP)) {
  const rel = relative(ROOT, file);
  if (file.endsWith('.json')) {try {JSON.parse(readFileSync(file, 'utf8'));} catch (e) {bad.push(`${rel}: JSON 格式错误`);} }
  if (file.endsWith('.js')) {
    const r = spawnSync(process.execPath, ['--check', file], {encoding: 'utf8'});
    if (r.status) bad.push(`${rel}: 语法错误 ${r.stderr.split('\n').slice(0, 3).join(' ')}`);
    for (const [, req] of readFileSync(file, 'utf8').matchAll(/require\('([^']+)'\)/g)) {
      if (/config\.local(\.js)?$/.test(req)) continue;  // 可选的本机配置（不进仓库），config.js 里用 try 引入
      const target = resolve(dirname(file), req.endsWith('.js') ? req : req + '.js');
      if (!existsSync(target)) bad.push(`${rel}: require 的 ${req} 不存在`);
    }
  }
  if (/\.(wxss|wxml)$/.test(file)) {
    for (const [, v] of readFileSync(file, 'utf8').matchAll(/var\((--sp-[a-z0-9-]+)/g)) if (!defined.has(v)) bad.push(`${rel}: 变量 ${v} 没有定义（看 design/tokens.json）`);
  }
}
console.log(bad.length ? bad.join('\n') : `小程序检查通过：${app.pages.length} 个页面，${tabs.length} 个标签页`);
process.exit(bad.length ? 1 : 0);
