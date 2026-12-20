/**
 * Frozen redesign types from redesign_plan.md (Sections 2, 3, 5, 6, 7).
 * Once Step 0 OpenAPI is merged and `npm run gen:api` runs, these align 1:1 with schema.d.ts.
 */

export type EventPhase = 'draft' | 'collecting' | 'frozen' | 'planned' | 'published';

export type PhaseAction = 'open' | 'freeze' | 'reopen';

export type GuestSource = 'csv' | 'walkin' | 'plusone';

export type GuestStatus = 'invited' | 'pending' | 'approved' | 'rejected';

export type FamilySide = 'bride' | 'groom';

export type RedesignErrorCode =
  | 'phase_closed'
  | 'phase_published'
  | 'already_claimed'
  | 'not_claimed'
  | 'invalid_pin'
  | 'pin_locked'
  | 'guest_token_required'
  | 'already_in_cluster'
  | 'member_of_other_cluster'
  | 'cluster_full'
  | 'cluster_closed'
  | 'not_cluster_owner'
  | 'not_cluster_member'
  | 'not_invitee'
  | 'name_on_list'
  | 'sponsor_limit_reached'
  | 'not_published'
  | 'over_capacity'
  | 'validation_error'
  | 'conflict'
  | 'not_found'
  | 'unauthorized'
  | 'forbidden'
  | 'limit_exceeded';

export interface ExtendedEventSettings {
  expectedGuests: number | null;
  defaultSeatsPerTable: number;
  bufferSeats: number;
  sponsorLimit: number;
  maxClusterSize: number;
  deadline: string | null;
  phase: EventPhase;
}

export interface Guest {
  id: string;
  name: string;
  age: number;
  source: GuestSource;
  status: GuestStatus;
  familySide: FamilySide | null;
  vipTier: number;
  wheelchair: boolean;
  note: string;
  wantsToSitWith: string[];
  phone?: string | null;
  claimedAt: string | null;
  clusterId: string | null;
  clusterJoinedAt: string | null;
  sponsorId: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface ClusterNeeds {
  wheelchair: boolean;
  elders: boolean;
  kids: boolean;
}

export interface Cluster {
  id: string;
  name: string;
  ownerId: string;
  needs: ClusterNeeds;
  closed: boolean;
  pinnedTableId: string | null;
  version: number;
  createdAt: string;
}

export interface ClusterWithMembers extends Cluster {
  members: Array<{
    id: string;
    name: string;
    age: number;
    wheelchair: boolean;
    claimed: boolean;
  }>;
}

export type InviteStatus = 'pending' | 'accepted' | 'rejected' | 'cancelled';

export interface Invite {
  id: string;
  clusterId: string;
  clusterName?: string;
  inviterId: string;
  inviterName?: string;
  inviteeId: string;
  inviteeName?: string;
  status: InviteStatus;
  createdAt: string;
  respondedAt: string | null;
}

export interface Dispute {
  id: string;
  guestId: string;
  guestName?: string;
  incumbentPhone?: string | null;
  claimantPhone: string;
  note: string;
  status: 'open' | 'resolved';
  resolution: 'incumbent' | 'claimant' | null;
  createdAt: string;
  resolvedAt: string | null;
}

export interface RedesignConstraint {
  id: string;
  type: 'keep_apart' | 'feud';
  memberIds: [string, string];
}

export interface DirectoryEntry {
  guestId: string;
  name: string;
  age: number;
  claimed: boolean;
  inCluster?: boolean;
}

export interface RedesignPublicOverview {
  eventId: string;
  eventName: string;
  eventDate: string | null;
  phase: EventPhase;
  deadline: string | null;
  sponsorLimit: number;
  maxClusterSize: number;
  maxTableSeats?: number;
  blueprintUrl: string | null;
  directory: DirectoryEntry[];
}

export interface ClaimRequest {
  phone: string;
  familySide?: FamilySide;
  wheelchair?: boolean;
  note?: string;
  wantsToSitWith?: string[];
  children?: Array<{ guestId?: string; name?: string }>;
}

export interface ClaimResponse {
  guestToken: string;
  pin: string;
}

export interface GuestLoginResponse {
  guestToken: string;
}

export interface GuestMeResponse {
  guest: Guest;
  cluster: ClusterWithMembers | null;
  incomingInvites: Invite[];
  outgoingInvites: Invite[];
  plusOnes?: Guest[];
}

export interface WalkinRequest {
  name: string;
  age: number;
  phone: string;
  wheelchair?: boolean;
  note?: string;
  wantsToSitWith?: string[];
}

export interface WalkinResponse {
  guestId: string;
  guestToken: string;
  pin: string;
}

export interface PlusOneRequest {
  name: string;
  age: number;
  note?: string;
}

export interface GuestSeatResponse {
  status: 'seated' | 'unseated' | 'rejected';
  tableId?: string;
  tableLabel?: string;
  tablemates?: Array<{ name: string }>;
}

export interface ResponsesSummary {
  total: number;
  claimed: number;
  unclaimed: number;
  inCluster: number;
  unclustered: number;
  pendingQueue: number;
  openDisputes: number;
}

export interface QueueGroup {
  sponsorId: string | null;
  sponsorName: string;
  guests: Guest[];
  plusOneCount?: number;
  clusterFull?: boolean;
}

export interface QueueDecideResponse {
  updated: Guest[];
  clusterFull: string[];
}

export interface MovePlanResponse {
  plan: Record<string, unknown>;
  warnings: string[];
}
