import { defineConfig, loadEnv } from 'vite';
import uni from '@dcloudio/vite-plugin-uni';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  const target = env.MINIAPP_API_PROXY_TARGET || env.VITE_API_BASE_URL || 'http://127.0.0.1:8080';
  return {
    plugins: [uni()],
    server: {
      host: 'localhost',
      port: 5173,
      proxy: { '/api': { target, changeOrigin: true, secure: true } },
    },
  };
});
