import { createContext, useContext } from 'react';
import type { Event } from '../../api/client';

export interface SaveBarConfig {
  isDirty: boolean;
  isSaving: boolean;
  canSave: boolean;
  validationSummary?: string | null;
  onSave: () => Promise<void> | void;
  onDiscard: () => void;
}

export interface WorkspaceContextValue {
  event: Event;
  setSaveBar: (config: SaveBarConfig | null) => void;
  notifyRevisionConflict: (currentRevision?: number) => void;
  refreshEvent: () => Promise<void>;
}

export const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);

export function useWorkspace(): WorkspaceContextValue {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) {
    throw new Error('useWorkspace must be used inside EventWorkspaceLayout');
  }
  return ctx;
}
