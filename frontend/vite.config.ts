import { defineConfig } from 'vite';
import { resolve } from 'node:path';
const proxy = {
  '/api': 'http://127.0.0.1:8000',
  '/media': 'http://127.0.0.1:8000'
};
export default defineConfig({
  base: "./",
  server: { port: 5173, strictPort: true, proxy },
  preview: { port: 4173, strictPort: true, proxy },
  build: {
    rollupOptions: {
      input: { member: resolve(process.cwd(), 'index.html'), admin: resolve(process.cwd(), 'admin.html') }
    }
  }
});
