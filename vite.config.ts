import {defineConfig} from 'vite';
import react from '@vitejs/plugin-react';
import {fileURLToPath} from 'node:url';

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url));

// 平台前端在 web/；PaperNest 前端源码通过别名直接复用（不复制、不发包）
export default defineConfig({
  root: here('./web'),
  plugins: [react()],
  resolve: {
    alias: {'@papernest': here('./papernest/frontend/src')},
    dedupe: ['react', 'react-dom'],
  },
  server: {port: 5173, proxy: {'/api': 'http://127.0.0.1:8780'}},
  build: {outDir: here('./web/dist'), emptyOutDir: true, chunkSizeWarningLimit: 1500},
});
