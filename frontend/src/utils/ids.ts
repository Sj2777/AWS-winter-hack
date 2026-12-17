const ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789';

export type IdPrefix = 'e' | 't' | 'f' | 'm' | 'c' | 'p';

/**
 * Generates an opaque client-side ID matching ^[a-z]{1,3}_[A-Za-z0-9]{6,32}$.
 */
export function generateId(prefix: IdPrefix, length = 10): string {
  const bytes = new Uint8Array(length);
  if (typeof globalThis.crypto?.getRandomValues === 'function') {
    globalThis.crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < length; i++) {
      bytes[i] = Math.floor(Math.random() * 256);
    }
  }
  let suffix = '';
  for (let i = 0; i < length; i++) {
    suffix += ALPHABET[(bytes[i] ?? 0) % ALPHABET.length];
  }
  return `${prefix}_${suffix}`;
}
