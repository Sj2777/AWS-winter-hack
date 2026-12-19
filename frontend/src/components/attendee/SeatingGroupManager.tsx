import { useMemo, useState, type FormEvent } from 'react';
import {
  Accessibility,
  AlertTriangle,
  Check,
  Crown,
  Loader2,
  Lock,
  LogOut,
  Search,
  Send,
  Trash2,
  Unlock,
  UserPlus,
  Users,
  X,
} from 'lucide-react';
import { redesignGuestApi } from '../../api/attendeeApi';
import { getFriendlyErrorMessage } from '../../api/errorMapping';
import type {
  ClusterNeeds,
  ClusterWithMembers,
  DirectoryEntry,
  Guest,
  Invite,
} from '../../types/redesign';

interface SeatingGroupManagerProps {
  eventId: string;
  token: string;
  guest: Guest;
  cluster: ClusterWithMembers | null;
  directory: DirectoryEntry[];
  incomingInvites: Invite[];
  outgoingInvites: Invite[];
  maxClusterSize: number;
  maxTableSeats?: number;
  isLocked: boolean;
  onRefresh: () => Promise<void> | void;
  onAuthError: (err: unknown) => boolean;
}

export function SeatingGroupManager({
  eventId,
  token,
  guest,
  cluster,
  directory,
  incomingInvites,
  outgoingInvites,
  maxClusterSize,
  maxTableSeats,
  isLocked,
  onRefresh,
  onAuthError,
}: SeatingGroupManagerProps) {
  const [groupNameInput, setGroupNameInput] = useState('');
  const [renameInput, setRenameInput] = useState(cluster?.name ?? '');
  const [editingName, setEditingName] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const isOwner = Boolean(cluster && cluster.ownerId === guest.id);
  const memberIds = useMemo(
    () => new Set(cluster?.members.map((m) => m.id) ?? []),
    [cluster],
  );

  const searchResults = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return [];
    return directory
      .filter((d) => d.guestId !== guest.id && !memberIds.has(d.guestId) && d.name.toLowerCase().includes(q))
      .slice(0, 8);
  }, [directory, guest.id, memberIds, searchQuery]);

  async function runAction(key: string, fn: () => Promise<void>) {
    setBusyKey(key);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      await fn();
      await onRefresh();
    } catch (err) {
      if (!onAuthError(err)) {
        setErrorMsg(getFriendlyErrorMessage(err));
      }
    } finally {
      setBusyKey(null);
    }
  }

  const handleCreateGroup = (e: FormEvent) => {
    e.preventDefault();
    void runAction('create', async () => {
      await redesignGuestApi.createCluster(eventId, token, {
        name: groupNameInput.trim() || undefined,
      });
      setGroupNameInput('');
      setStatusMsg('Seating group created.');
    });
  };

  const handleRename = (e: FormEvent) => {
    e.preventDefault();
    if (!cluster) return;
    void runAction('rename', async () => {
      await redesignGuestApi.patchCluster(eventId, token, cluster.id, {
        name: renameInput.trim(),
      });
      setEditingName(false);
      setStatusMsg('Group name updated.');
    });
  };

  const handleToggleNeed = (field: keyof ClusterNeeds) => {
    if (!cluster || isLocked) return;
    void runAction(`need-${field}`, async () => {
      await redesignGuestApi.patchCluster(eventId, token, cluster.id, {
        needs: { [field]: !cluster.needs[field] },
      });
    });
  };

  const handleToggleClosed = () => {
    if (!cluster || !isOwner || isLocked) return;
    void runAction('closed', async () => {
      await redesignGuestApi.patchCluster(eventId, token, cluster.id, {
        closed: !cluster.closed,
      });
      setStatusMsg(cluster.closed ? 'Group reopened for new members.' : 'Group closed.');
    });
  };

  const handleAddPerson = (target: DirectoryEntry) => {
    if (!cluster) return;
    void runAction(`add-${target.guestId}`, async () => {
      const res = await redesignGuestApi.addClusterMember(
        eventId,
        token,
        cluster.id,
        target.guestId,
      );
      setSearchQuery('');
      setStatusMsg(
        res.result === 'added' ? `Added ${target.name}` : `Invite sent to ${target.name}`,
      );
    });
  };

  const handleRemoveMember = (memberId: string, memberName: string) => {
    if (!cluster) return;
    void runAction(`remove-${memberId}`, async () => {
      await redesignGuestApi.removeClusterMember(eventId, token, cluster.id, memberId);
      setStatusMsg(`Removed ${memberName} from group.`);
    });
  };

  const handleLeave = () => {
    if (!cluster) return;
    void runAction('leave', async () => {
      await redesignGuestApi.leaveCluster(eventId, token, cluster.id);
      setStatusMsg('You left the group.');
    });
  };

  const handleAcceptInvite = (inv: Invite) => {
    void runAction(`accept-${inv.id}`, async () => {
      await redesignGuestApi.acceptInvite(eventId, token, inv.id);
      setStatusMsg(`Joined ${inv.clusterName ?? 'the group'}.`);
    });
  };

  const handleRejectInvite = (inv: Invite) => {
    void runAction(`reject-${inv.id}`, async () => {
      await redesignGuestApi.rejectInvite(eventId, token, inv.id);
      setStatusMsg('Invite declined.');
    });
  };

  const handleCancelInvite = (inv: Invite) => {
    void runAction(`cancel-${inv.id}`, async () => {
      await redesignGuestApi.cancelInvite(eventId, token, inv.id);
      setStatusMsg(`Cancelled invite to ${inv.inviteeName ?? 'guest'}.`);
    });
  };

  const memberCount = cluster?.members.length ?? 0;
  const atMaxSize = memberCount >= maxClusterSize;
  const exceedsMaxTable = Boolean(maxTableSeats && memberCount > maxTableSeats);

  return (
    <div className="space-y-4">
      <div className="rounded-3xl border border-stone-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Users className="h-5 w-5 text-burgundy-700" aria-hidden="true" />
            <h2 className="text-base font-bold text-stone-900">My seating group</h2>
          </div>
          {cluster && !isLocked && (
            <button
              type="button"
              disabled={busyKey !== null}
              onClick={handleLeave}
              className="inline-flex items-center gap-1.5 rounded-xl border border-red-200 bg-red-50 px-3 py-1.5 text-xs font-semibold text-red-800 hover:bg-red-100 disabled:opacity-50"
            >
              <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Leave group</span>
            </button>
          )}
        </div>

        {statusMsg && (
          <p role="status" className="mt-3 rounded-xl bg-emerald-50 p-3 text-xs font-medium text-emerald-900">
            {statusMsg}
          </p>
        )}
        {errorMsg && (
          <p role="alert" className="mt-3 rounded-xl bg-red-50 p-3 text-xs font-medium text-red-700">
            {errorMsg}
          </p>
        )}

        {!cluster ? (
          <div className="mt-4 space-y-4">
            <p className="text-sm text-stone-600">
              You are not in a seating group yet. Create a group to sit together with family or
              friends.
            </p>
            {!isLocked && (
              <form onSubmit={handleCreateGroup} className="space-y-3">
                <div>
                  <label htmlFor="new-group-name" className="block text-xs font-medium text-stone-700">
                    Group name <span className="font-normal text-stone-400">(optional)</span>
                  </label>
                  <input
                    id="new-group-name"
                    type="text"
                    maxLength={80}
                    value={groupNameInput}
                    onChange={(e) => setGroupNameInput(e.target.value)}
                    placeholder="e.g., Sharma Family or College Friends"
                    className="mt-1 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm text-stone-900 focus:border-burgundy-700"
                  />
                </div>
                <button
                  type="submit"
                  disabled={busyKey !== null}
                  className="flex w-full items-center justify-center gap-2 rounded-2xl bg-burgundy-700 px-4 py-3 text-sm font-semibold text-white shadow-xs hover:bg-burgundy-800 disabled:opacity-50"
                >
                  {busyKey === 'create' ? (
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  ) : (
                    <UserPlus className="h-4 w-4" aria-hidden="true" />
                  )}
                  <span>Create a group</span>
                </button>
              </form>
            )}
          </div>
        ) : (
          <div className="mt-4 space-y-5">
            {/* Group Header + Owner rename/close controls */}
            <div className="rounded-2xl bg-ivory p-4">
              {editingName && isOwner && !isLocked ? (
                <form onSubmit={handleRename} className="flex items-center gap-2">
                  <input
                    type="text"
                    aria-label="Group name"
                    value={renameInput}
                    onChange={(e) => setRenameInput(e.target.value)}
                    className="flex-1 rounded-xl border border-stone-300 bg-white px-3 py-1.5 text-sm font-semibold text-stone-900"
                    required
                  />
                  <button
                    type="submit"
                    disabled={busyKey !== null}
                    className="rounded-xl bg-burgundy-700 px-3 py-1.5 text-xs font-semibold text-white"
                  >
                    Save
                  </button>
                  <button
                    type="button"
                    onClick={() => setEditingName(false)}
                    className="rounded-xl border border-stone-300 bg-white px-2.5 py-1.5 text-xs text-stone-700"
                  >
                    Cancel
                  </button>
                </form>
              ) : (
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="text-base font-bold text-stone-900">{cluster.name}</p>
                    <p className="text-xs text-stone-500">
                      {memberCount} / {maxClusterSize} people
                      {cluster.closed ? ' · Closed' : ''}
                    </p>
                  </div>
                  {isOwner && !isLocked && (
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => {
                          setRenameInput(cluster.name);
                          setEditingName(true);
                        }}
                        className="rounded-xl border border-stone-300 bg-white px-2.5 py-1 text-xs font-medium text-stone-700 hover:bg-stone-50"
                      >
                        Rename
                      </button>
                      <button
                        type="button"
                        disabled={busyKey !== null}
                        onClick={handleToggleClosed}
                        className="inline-flex items-center gap-1 rounded-xl border border-stone-300 bg-white px-2.5 py-1 text-xs font-medium text-stone-700 hover:bg-stone-50"
                      >
                        {cluster.closed ? (
                          <>
                            <Unlock className="h-3 w-3" aria-hidden="true" />
                            Reopen
                          </>
                        ) : (
                          <>
                            <Lock className="h-3 w-3" aria-hidden="true" />
                            Close group
                          </>
                        )}
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Live capacity warnings */}
            {atMaxSize && (
              <div className="flex items-start gap-2 rounded-2xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span>Group has reached the maximum size of {maxClusterSize} people.</span>
              </div>
            )}
            {exceedsMaxTable && (
              <div className="flex items-start gap-2 rounded-2xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span>
                  This group ({memberCount} people) is larger than the biggest table (
                  {maxTableSeats} seats) and may be seated across adjacent tables.
                </span>
              </div>
            )}

            {/* Needs toggles (editable by any member while collecting) */}
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-stone-500">
                Group seating needs
              </p>
              <div className="mt-2 grid grid-cols-3 gap-2">
                {(
                  [
                    ['wheelchair', 'Wheelchair'],
                    ['elders', 'Elders'],
                    ['kids', 'Kids'],
                  ] as const
                ).map(([key, label]) => {
                  const active = cluster.needs[key];
                  return (
                    <button
                      key={key}
                      type="button"
                      disabled={isLocked || busyKey !== null}
                      aria-pressed={active}
                      onClick={() => handleToggleNeed(key)}
                      className={`flex items-center justify-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold transition ${
                        active
                          ? 'border-burgundy-300 bg-burgundy-50 text-burgundy-900'
                          : 'border-stone-200 bg-white text-stone-600 hover:bg-stone-50'
                      } disabled:opacity-60`}
                    >
                      {active && <Check className="h-3.5 w-3.5" aria-hidden="true" />}
                      <span>{label}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Member list */}
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-stone-500">
                Members ({memberCount})
              </p>
              <ul className="mt-2 space-y-2">
                {cluster.members.map((m) => (
                  <li
                    key={m.id}
                    className="flex items-center justify-between gap-2 rounded-2xl border border-stone-200 bg-white px-3.5 py-2.5"
                  >
                    <div className="flex items-center gap-2">
                      <div>
                        <p className="text-sm font-semibold text-stone-900">
                          {m.name}
                          {m.id === guest.id && (
                            <span className="ml-1.5 text-xs font-normal text-stone-500">(You)</span>
                          )}
                        </p>
                        <p className="text-xs text-stone-500">
                          Age {m.age}
                          {m.claimed ? '' : ' · Added by group'}
                        </p>
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      {m.wheelchair && (
                        <Accessibility
                          className="h-4 w-4 text-sky-700"
                          aria-label="Needs wheelchair access"
                        />
                      )}
                      {m.id === cluster.ownerId && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-900">
                          <Crown className="h-3 w-3" aria-hidden="true" />
                          Owner
                        </span>
                      )}
                      {isOwner && !isLocked && m.id !== guest.id && (
                        <button
                          type="button"
                          aria-label={`Remove ${m.name}`}
                          disabled={busyKey !== null}
                          onClick={() => handleRemoveMember(m.id, m.name)}
                          className="rounded-lg p-1.5 text-stone-400 hover:bg-red-50 hover:text-red-700"
                        >
                          <Trash2 className="h-4 w-4" aria-hidden="true" />
                        </button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </div>

            {/* Add people search */}
            {!isLocked && !cluster.closed && (
              <div>
                <label htmlFor="group-add-search" className="block text-xs font-semibold uppercase tracking-wide text-stone-500">
                  Add people to your group
                </label>
                <div className="relative mt-2">
                  <Search
                    className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-stone-400"
                    aria-hidden="true"
                  />
                  <input
                    id="group-add-search"
                    type="search"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Search guest name to add or invite…"
                    className="w-full rounded-xl border border-stone-300 bg-white py-2.5 pl-9 pr-3 text-sm text-stone-900 focus:border-burgundy-700"
                  />
                </div>
                {searchResults.length > 0 && (
                  <ul className="mt-2 divide-y divide-stone-100 rounded-2xl border border-stone-200 bg-white shadow-sm">
                    {searchResults.map((entry) => {
                      const stateLabel = entry.inCluster
                        ? 'Already in a group'
                        : entry.claimed
                          ? 'Filled'
                          : 'Free';
                      return (
                        <li
                          key={entry.guestId}
                          className="flex items-center justify-between gap-2 px-3.5 py-2.5"
                        >
                          <div>
                            <p className="text-sm font-medium text-stone-900">{entry.name}</p>
                            <p className="text-xs text-stone-500">
                              Age {entry.age} · {stateLabel}
                            </p>
                          </div>
                          <button
                            type="button"
                            disabled={busyKey !== null}
                            onClick={() => handleAddPerson(entry)}
                            className="inline-flex items-center gap-1 rounded-xl bg-burgundy-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-burgundy-800 disabled:opacity-50"
                          >
                            {entry.claimed ? (
                              <>
                                <Send className="h-3 w-3" aria-hidden="true" />
                                Invite
                              </>
                            ) : (
                              <>
                                <UserPlus className="h-3 w-3" aria-hidden="true" />
                                Add
                              </>
                            )}
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            )}

            {/* Outgoing invites */}
            {outgoingInvites.length > 0 && (
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-stone-500">
                  Sent invites ({outgoingInvites.length})
                </p>
                <ul className="mt-2 space-y-2">
                  {outgoingInvites.map((inv) => (
                    <li
                      key={inv.id}
                      className="flex items-center justify-between gap-2 rounded-xl border border-stone-200 bg-ivory px-3.5 py-2 text-xs"
                    >
                      <span className="font-medium text-stone-800">
                        {inv.inviteeName ?? inv.inviteeId} (pending)
                      </span>
                      {!isLocked && (
                        <button
                          type="button"
                          disabled={busyKey !== null}
                          onClick={() => handleCancelInvite(inv)}
                          className="inline-flex items-center gap-1 rounded-lg border border-stone-300 bg-white px-2 py-1 text-xs font-medium text-stone-700 hover:bg-stone-50"
                        >
                          <X className="h-3 w-3" aria-hidden="true" />
                          Cancel
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Incoming invites */}
      {incomingInvites.length > 0 && (
        <div className="rounded-3xl border border-burgundy-200 bg-burgundy-50/50 p-5 shadow-sm">
          <h3 className="text-sm font-bold text-burgundy-900">
            Group invites ({incomingInvites.length})
          </h3>
          <ul className="mt-3 space-y-2.5">
            {incomingInvites.map((inv) => (
              <li
                key={inv.id}
                className="rounded-2xl border border-burgundy-200 bg-white p-3.5 shadow-xs"
              >
                <p className="text-sm font-semibold text-stone-900">
                  {inv.inviterName ?? 'A guest'} invited you to{' '}
                  <span className="text-burgundy-800">{inv.clusterName ?? 'their group'}</span>
                </p>
                {cluster && (
                  <p className="mt-1 text-xs text-amber-800">
                    Accepting: You will leave {cluster.name}.
                  </p>
                )}
                {!isLocked && (
                  <div className="mt-3 flex gap-2">
                    <button
                      type="button"
                      disabled={busyKey !== null}
                      onClick={() => handleAcceptInvite(inv)}
                      className="flex-1 rounded-xl bg-burgundy-700 px-3 py-2 text-xs font-semibold text-white hover:bg-burgundy-800"
                    >
                      Accept
                    </button>
                    <button
                      type="button"
                      disabled={busyKey !== null}
                      onClick={() => handleRejectInvite(inv)}
                      className="flex-1 rounded-xl border border-stone-300 bg-white px-3 py-2 text-xs font-semibold text-stone-700 hover:bg-stone-50"
                    >
                      Reject
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
