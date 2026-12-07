import vue from '@vitejs/plugin-vue';
import { defineConfig } from 'vite';

const backend = `http://127.0.0.1:${process.env.ROADWATCH_API_PORT || 8000}`;
// FastAPI checks the browser's Origin against the forwarded Host.
const proxy = { target: backend, changeOrigin: false };

export default defineConfig({
  plugins: [vue()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api/': proxy,
      '/video.mjpg': proxy,
      '/ws': { ...proxy, ws: true },
    },
  },
});
