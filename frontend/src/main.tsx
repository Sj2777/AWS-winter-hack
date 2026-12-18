import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { getAppConfig } from './config/env';
import './index.css';

async function enableMockingIfNeeded() {
  const { authMode, useLocalApi } = getAppConfig();
  if (authMode !== 'mock' || useLocalApi) return;

  const { worker } = await import('./mocks/browser');
  await worker.start({
    onUnhandledRequest: 'bypass',
  });
}

void enableMockingIfNeeded().then(() => {
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
});
