export type AuthMode = 'mock' | 'dev' | 'cognito';

export interface AppConfig {
  apiBaseUrl: string;
  authMode: AuthMode;
  devUser: string;
  cognitoAuthority: string;
  cognitoClientId: string;
  cognitoDomain: string;
}

export function getAppConfig(): AppConfig {
  const rawMode = import.meta.env.VITE_AUTH_MODE;
  const authMode: AuthMode =
    rawMode === 'cognito' ? 'cognito' : rawMode === 'dev' ? 'dev' : 'mock';

  return {
    apiBaseUrl: (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1').replace(
      /\/+$/,
      '',
    ),
    authMode,
    devUser: import.meta.env.VITE_DEV_USER || 'planner@shaadiseating.test',
    cognitoAuthority: import.meta.env.VITE_COGNITO_AUTHORITY || '',
    cognitoClientId: import.meta.env.VITE_COGNITO_CLIENT_ID || '',
    cognitoDomain: import.meta.env.VITE_COGNITO_DOMAIN || '',
  };
}

export const LIMITS = {
  EVENTS_PER_USER: 25,
  TABLES_PER_EVENT: 300,
  MIN_SEATS_PER_TABLE: 1,
  MAX_SEATS_PER_TABLE: 30,
  MAX_EXPECTED_GUESTS: 5000,
  MEMBERS_PER_EVENT: 1000,
  MEMBERS_PER_FAMILY: 30,
  MAX_NAME_LENGTH: 80,
  MAX_TABLE_LABEL_LENGTH: 40,
  MIN_AGE: 0,
  MAX_AGE: 120,
  MAX_BLUEPRINT_BYTES: 5 * 1024 * 1024, // 5 MB
  MAX_CSV_BYTES: 1024 * 1024, // 1 MB
  SENIOR_AGE: 60,
  LOW_BUFFER_PCT: 5,
  ALLOWED_BLUEPRINT_TYPES: ['image/png', 'image/jpeg', 'image/webp'] as const,
} as const;

export const TAG_LABELS = {
  warm: 'Warm table (away from draught)',
  accessible: 'Wheelchair accessible',
} as const;
