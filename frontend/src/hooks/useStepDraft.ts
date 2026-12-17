import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

export interface StepDraftResult<T> {
  draft: T;
  setDraft: React.Dispatch<React.SetStateAction<T>>;
  isDirty: boolean;
  discard: () => void;
  resetTo: (nextValue: T, nextRevision?: number) => void;
}

function defaultSerialize<T>(value: T): string {
  return JSON.stringify(value);
}

/**
 * Reusable local-draft hook for event workspace steps.
 * Tracks dirty state relative to the latest server snapshot and resets when
 * the server revision advances (unless the user still has unmerged edits on the same revision).
 */
export function useStepDraft<T>(
  serverValue: T,
  serverRevision: number,
  serialize: (value: T) => string = defaultSerialize,
): StepDraftResult<T> {
  const [draft, setDraft] = useState<T>(serverValue);
  const lastSyncedRef = useRef<{ revision: number; serialized: string }>({
    revision: serverRevision,
    serialized: serialize(serverValue),
  });

  const serverSerialized = useMemo(() => serialize(serverValue), [serverValue, serialize]);
  const draftSerialized = useMemo(() => serialize(draft), [draft, serialize]);

  useEffect(() => {
    if (
      lastSyncedRef.current.revision !== serverRevision ||
      (draftSerialized === lastSyncedRef.current.serialized &&
        serverSerialized !== lastSyncedRef.current.serialized)
    ) {
      setDraft(serverValue);
      lastSyncedRef.current = {
        revision: serverRevision,
        serialized: serverSerialized,
      };
    }
  }, [serverRevision, serverValue, serverSerialized, draftSerialized]);

  const isDirty = draftSerialized !== serverSerialized;

  const discard = useCallback(() => {
    setDraft(serverValue);
    lastSyncedRef.current = {
      revision: serverRevision,
      serialized: serverSerialized,
    };
  }, [serverValue, serverRevision, serverSerialized]);

  const resetTo = useCallback(
    (nextValue: T, nextRevision = serverRevision) => {
      setDraft(nextValue);
      lastSyncedRef.current = {
        revision: nextRevision,
        serialized: serialize(nextValue),
      };
    },
    [serverRevision, serialize],
  );

  return {
    draft,
    setDraft,
    isDirty,
    discard,
    resetTo,
  };
}
