import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterAll, afterEach, beforeAll } from 'vitest';
import { mockDb } from '../mocks/db';
import { server } from '../mocks/server';

// jsdom provides its own AbortSignal which Node 24 undici's Request rejects in React Router's
// createClientSideRequest. Fall back cleanly when a non-undici signal is passed.
const OriginalRequest = globalThis.Request;
globalThis.Request = class PatchedRequest extends OriginalRequest {
  constructor(input: RequestInfo | URL, init?: RequestInit) {
    try {
      super(input, init);
    } catch (err) {
      if (
        err instanceof TypeError &&
        err.message.includes('AbortSignal') &&
        init &&
        'signal' in init
      ) {
        const { signal: _ignored, ...rest } = init;
        super(input, rest);
      } else {
        throw err;
      }
    }
  }
} as typeof Request;

beforeAll(() => {
  server.listen({ onUnhandledRequest: 'error' });
});

afterEach(() => {
  cleanup();
  server.resetHandlers();
  mockDb.reset();
});

afterAll(() => {
  server.close();
});
