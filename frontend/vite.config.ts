import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ mode }) => ({
  build: mode === 'tenant' ? {
    outDir: 'dist-tenant',
    rollupOptions: { input: 'tenant.html' },
  } : {},
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        // Keep the browser's loopback host and port for the local API's origin check.
        changeOrigin: false,
      },
    },
  },
}));
