import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    css: false,
    env: {
      VITE_AUTH_MODE: 'mock',
      VITE_API_BASE_URL: 'http://localhost:8000/api/v1',
    },
  },
});
