import {defineConfig, loadEnv} from 'vite';
import react from '@vitejs/plugin-react';
import {fileURLToPath} from 'node:url';

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url));
const papernestSrc = here('./papernest/frontend/src');

type CssRule = {selectors: string[]; parent?: {type: string; name?: string}; source?: {input?: {file?: string}}};
/**
 * PaperNest 的样式里有 button、input、p、:root 这类全局选择器；单页应用里进过一次论文页，它们就会作用到平台的其他页面
 * （例如截止提醒的按钮内容被居中、复选框被拉满一行）。构建时给论文模块的每条样式加上 .pn-root 前缀，只在论文区域里生效。
 * 独立运行的 PaperNest 用自己的构建配置，不受影响。
 */
const scopePaperNest = {
  postcssPlugin: 'scope-papernest',
  Rule(rule: CssRule) {
    if (!(rule.source?.input?.file ?? '').startsWith(papernestSrc)) return;
    if (rule.parent?.type === 'atrule' && /keyframes$/i.test(rule.parent.name ?? '')) return;
    if (rule.selectors.every(s => s.startsWith('.pn-root'))) return;  // 已经处理过（PostCSS 会重新访问改过的规则）
    rule.selectors = rule.selectors.map(s => s.startsWith('.pn-root') ? s
      : /^(:root|html|body)$/.test(s) ? '.pn-root'
      : /^(html|body)\b/.test(s) ? s.replace(/^(html|body)\s*/, '.pn-root ')
      : '.pn-root ' + s);
  },
};

// 平台前端在 web/；PaperNest 前端源码通过别名直接复用（不复制、不发包）
export default defineConfig(({mode}) => {
  const env = loadEnv(mode, here('.'), 'STUDYPOD_');
  const apiPort = env.STUDYPOD_PORT || '8780';
  return {
    root: here('./web'),
    plugins: [react()],
    resolve: {
      alias: {'@papernest': here('./papernest/frontend/src')},
      dedupe: ['react', 'react-dom'],
    },
    server: {port: 5173, proxy: {'/api': `http://127.0.0.1:${apiPort}`}},
    css: {postcss: {plugins: [scopePaperNest]}},
    build: {outDir: here('./web/dist'), emptyOutDir: true, chunkSizeWarningLimit: 1500},
  };
});
