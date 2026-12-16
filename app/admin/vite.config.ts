import { defineConfig, loadEnv } from 'vite';
import vue from '@vitejs/plugin-vue';
export default defineConfig(({ mode }) => ({ plugins: [vue()], base: '/admin/', server: { port: 5174, proxy: { '/api': { target: loadEnv(mode, process.cwd(), 'ADMIN_').ADMIN_API_PROXY_TARGET || 'http://127.0.0.1:8080', changeOrigin: true } } }, build: { rollupOptions: { output: { manualChunks: { 'element-plus': ['element-plus'], 'vue': ['vue', 'vue-router', 'pinia'] } } } } }));
