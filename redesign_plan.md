# Shaadi Seating Solver: Redesign Plan (source of truth)

**Status:** agreed design, pre-implementation.
**How to use this file:** it lives in the repo root. Every task file (`member1.md`, `member2.md`, `member3.md`) points back here. If code and this file disagree, fix one of them in a PR; do not let them drift. Any change to a section marked **FROZEN** needs a PR labelled `contract-change` and a heads-up to the other two members.

Member mapping:

| Member | Area | Task file | Task prefix |
|---|---|---|---|
| Member 1 | Backend and DB: identity, clusters, lifecycle | `member1.md` | `RB-` |
| Member 2 | Solver and plan engine (+ plan/queue/organiser-control endpoints) | `member2.md` | `RS-` |
| Member 3 | Frontend (guest app + organiser UI) | `member3.md` | `RF-` |

---

## 1. What changes and why

**Old flow:** the organiser uploads a large guest CSV (10 columns), the solver builds a plan, guests enter the event code and see their table. Guests not on the CSV append themselves.

**Problems:** organisers will not prepare such a CSV; a listed guest cannot change their seating; anyone can append themselves without being invited.

**New flow:**
1. Organiser creates the event, tables, blueprint, uploads a **name + age** CSV, sets buffer seats, sponsor limit, cluster size cap and a deadline, then opens the event for guests. No plan exists yet.
2. Guests enter the event code, find their name, and fill a short form. Submitting the form **locks the name** to them and gives a 4-digit PIN.
3. Guests form **clusters** (family, cousins, a grandmother needing wheelchair access). Everyone is in at most one cluster.
4. People not on the list (**walk-ins**) and **sponsored plus-ones** go to an organiser queue. Approved people are treated as normal guests. Everyone else fills buffer seats.
5. At the deadline, guest edits freeze. The organiser generates a plan (clusters are the unit of placement), reviews it, and publishes it.
6. After publishing, only the organiser changes things (late add, move a guest) using a constrained re-solve that keeps everyone else where they are.

---

## 2. Product rules

### 2.1 Phases (FROZEN)

`phase` is stored on the event: `draft` → `collecting` → `frozen` → `planned` → `published`.

| From | To | Trigger | Notes |
|---|---|---|---|
| draft | collecting | `POST /events/{id}/phase {action:"open"}` | needs at least 1 table and 1 guest |
| collecting | frozen | `{action:"freeze"}` **or** deadline passed | deadline is evaluated lazily, see below |
| frozen | collecting | `{action:"reopen", deadline?}` | new deadline must be in the future |
| frozen / planned | planned | `POST /events/{id}/plans` succeeds | re-generation allowed while frozen or planned |
| planned | published | `POST /events/{id}/publish` | copies latest plan to `PLAN#PUBLISHED` |
| published | published | `POST /plans/resolve`, `POST /plan/move`, then `POST /publish` again | full `POST /plans` is rejected (`phase_published`) |

**Lazy deadline:** there is no scheduler. Use one function everywhere: `effective_phase(event, now)`. If the stored phase is `collecting` and `now >= deadline`, the effective phase is `frozen`. Nothing needs to be persisted for that to take effect.

**What is allowed when:**

| Action | Allowed phases (effective) |
|---|---|
| Guest: claim, edit form, clusters, invites, disputes, walk-in, plus-one | `collecting` only |
| Guest: login with PIN, `GET /me`, `GET /seat` | any phase (seat only returns data once `published`) |
| Organiser: setup, guest CRUD, tags, constraints, queue decisions, cluster controls | any phase |
| Organiser: generate plan | `frozen`, `planned` |
| Organiser: resolve / move / publish | `planned`, `published` |

### 2.2 Claiming a name (FROZEN)

- There is **no separate claim step**. Submitting the guest form for a name is the claim.
- The claim is a **conditional write**: it succeeds only if `claimedAt` is empty. Two simultaneous submits: one wins, the other gets `409 already_claimed`.
- The winner receives a **4-digit PIN** (shown once) and a **guest token**. The PIN is how they come back on another device (`login`).
- The form includes the guest's **own phone number** (self-typed, unverified). It is only used by the organiser to resolve disputes. Never expose it on any public endpoint.
- **Dispute:** if someone opens an already-claimed name and says "this is my name", they submit their own phone number. The incumbent claim stays valid until the organiser resolves it. The organiser sees both phone numbers, contacts them, and picks the real person.
  - Winner = incumbent: dispute closed, nothing changes.
  - Winner = claimant: the guest is **reset** (claim, PIN, phone, preferences cleared, removed from cluster with ownership transfer, pending invites cancelled). The claimant is told to open the name and claim it again.
- Accepted risk: pranks are rare, and the reset flow lets the organiser fix them. A prankster could re-claim first after a reset; the organiser can repeat the reset. Stronger identity (per-guest links) is out of scope.
- PIN brute force: 5 wrong attempts lock login for that guest for 15 minutes.

### 2.3 Clusters (FROZEN)

- A guest is in **at most one cluster** (`guest.clusterId`).
- The **creator is the owner**. Owner can rename, remove members, and close the cluster (no new members). **Any member** can add people and edit cluster needs.
- Cluster size cap: `settings.maxClusterSize` (default 12).
- No merges. To change cluster, a guest leaves and joins another via an invite.
- Adding someone to a cluster:

| Target person | Result |
|---|---|
| Unclaimed, not in any cluster | **Added directly** (on their behalf, no accept step) |
| Claimed, not in a cluster or in another cluster | **Invite**; they accept or reject; accepting moves them (leaves old cluster) |
| Unclaimed but already in another cluster | `409 member_of_other_cluster`. That cluster's owner must remove them first |
| Pending / rejected walk-in | not addable (not in directory) |

- When an unclaimed person later claims their name, they see the cluster they were added to and can leave it.
- **Owner leaves:** ownership passes to the remaining member with the earliest `clusterJoinedAt`. If nobody remains, the cluster is deleted.
- Cluster **needs**: `wheelchair`, `elders`, `kids` (booleans). Effective wheelchair need = `cluster.needs.wheelchair` OR any member's own `wheelchair`.
- Cluster size is validated live in the UI (warn if larger than the biggest table's normal capacity; still allowed).

### 2.4 Walk-ins, plus-ones, buffer (FROZEN)

- **Guest source** is `csv`, `walkin` or `plusone`. **Status** is `invited` (csv), `pending`, `approved`, `rejected`.
- **Walk-in:** a person who is not on the list. Searching their name first: if the name matches a listed guest they get `409 name_on_list` and are told to claim that name. Otherwise they submit name, age, phone, needs, optional "want to sit with" picks. They are created as `source=walkin, status=pending`, and claimed immediately (they get a PIN and token).
- **Plus-one:** a claimed guest nominates a person (name, age, note). Created as `source=plusone, status=pending, sponsorId=<guest>`. Allowed while the sponsor has fewer than `settings.sponsorLimit` non-rejected plus-ones.
- Pending guests are **not in the public name directory** and **cannot be put in clusters**.
- **Organiser queue** groups pending people by sponsor ("Rahul is bringing 3 people"). Decisions can be applied to one person or a whole group.
  - **Approve:** `status=approved`, treated like an invited guest. A plus-one auto-joins the sponsor's cluster (if the sponsor has none, one is created with the sponsor as owner); if the cluster is full, the plus-one stays unclustered and the queue response flags `clusterFull`.
  - **Reject:** `status=rejected`, not seated.
  - **Left pending at freeze:** low priority; seated only in buffer seats.
- **Buffer seats:** `settings.bufferSeats` seats are held back from invited/approved guests, spread across tables as evenly as possible. Only low-priority (pending) guests may take buffer seats. If invited + approved guests exceed `totalSeats - bufferSeats`, readiness reports `over_capacity`.

### 2.4a Organiser extras

- Optional per-guest tags: `familySide` (`bride`/`groom`), `vipTier` (0 to 5), `wheelchair`.
- Cluster controls: `closed`, `pinnedTableId`.
- Constraints between guests: `keep_apart` (hard) and `feud` (soft). `feud` is the old `dispute` type, renamed to avoid confusion with identity disputes.

---

## 3. Data model: DynamoDB (FROZEN)

Same table (`PK`, `SK`), no GSIs. **Stay on DynamoDB** (see section 12). All new entities are separate items so the 400 KB single-item limit stops being a problem.

| Item | PK | SK | Notes |
|---|---|---|---|
| Event inputs (existing) | `EVENT#<eventId>` | `INPUTS` | settings, tables, blueprint, constraints. **`families[]` is legacy and no longer written** |
| Guest | `EVENT#<eventId>` | `GUEST#<guestId>` | see Guest below |
| Cluster | `EVENT#<eventId>` | `CLUSTER#<clusterId>` | metadata only; membership = guests whose `clusterId` matches |
| Invite | `EVENT#<eventId>` | `INVITE#<inviteId>` | |
| Dispute | `EVENT#<eventId>` | `DISPUTE#<disputeId>` | |
| Latest plan (existing) | `EVENT#<eventId>` | `PLAN#LATEST` | |
| Published plan (new) | `EVENT#<eventId>` | `PLAN#PUBLISHED` | what guests see |
| User event summary (existing) | `USER#<userId>` | `EVENT#<eventId>` | unchanged |

**Access patterns**
- Directory, queue, responses, builder: `Query PK=EVENT#id, SK begins_with GUEST#` (about 250 small items, one page). Group and filter in code.
- Cluster members: from the guest list, filter by `clusterId`.
- Invites / disputes / clusters: `Query SK begins_with INVITE#` etc., filter in code.

**Event settings (extended)**

```json
{
  "expectedGuests": 250,
  "defaultSeatsPerTable": 10,
  "bufferSeats": 10,
  "sponsorLimit": 2,
  "maxClusterSize": 12,
  "deadline": "2027-01-10T18:00:00+05:30",
  "phase": "draft"
}
```

**Guest**

| Field | Type | Notes |
|---|---|---|
| `id` | `g_<12 hex>` | |
| `name` | str | 1 to 80 chars |
| `age` | int | 0 to 120; default 35 with a warning if missing on import |
| `source` | `csv` \| `walkin` \| `plusone` | |
| `status` | `invited` \| `pending` \| `approved` \| `rejected` | |
| `familySide` | `bride` \| `groom` \| null | organiser tag |
| `vipTier` | int 0 to 5 | organiser tag, default 0 |
| `wheelchair` | bool | own need |
| `note` | str | max 200 |
| `wantsToSitWith` | list of guest ids | soft hints, max 10 |
| `phone` | str \| null | **never public** |
| `pinHash`, `pinSalt` | str \| null | PBKDF2 or scrypt, never returned |
| `failedPinAttempts`, `pinLockedUntil` | int, ISO time | |
| `claimedAt` | ISO time \| null | null means unclaimed |
| `clusterId`, `clusterJoinedAt` | str \| null | |
| `sponsorId` | guest id \| null | plus-ones only |
| `createdAt`, `updatedAt` | ISO time | |

**Cluster:** `id` (`c_<hex>`), `name`, `ownerId`, `needs {wheelchair, elders, kids}`, `closed`, `pinnedTableId`, `version` (int, bumped on every change), `createdAt`.

**Invite:** `id` (`i_<hex>`), `clusterId`, `inviterId`, `inviteeId`, `status` (`pending`/`accepted`/`rejected`/`cancelled`), `createdAt`, `respondedAt`. Invites are only created for **claimed** guests and are cancelled automatically when the phase leaves `collecting`.

**Dispute:** `id` (`d_<hex>`), `guestId`, `claimantPhone`, `note`, `status` (`open`/`resolved`), `resolution` (`incumbent`/`claimant`/null), `createdAt`, `resolvedAt`.

**Revision / staleness rule:** do **not** bump `event.revision` on guest-side actions (that would make the `INPUTS` item a hot spot). `revision` is bumped only by organiser-side changes (setup, tables, constraints, guest CRUD and tags, queue decisions, cluster controls, dispute resolution, phase changes). A plan is stale when `plan.basedOnRevision != event.revision`. Guest edits cannot happen after the freeze, so this is enough.

**Atomic operations (use `TransactWriteItems` with conditions):**
- Claim: `update_item` on the guest with condition `attribute_not_exists(claimedAt) OR claimedAt = :null`.
- Join cluster: guest `clusterId` condition (must equal expected old value), cluster `version` condition, `closed = false`, member count below cap.
- Leave cluster: clear guest `clusterId`; if owner, transfer or delete the cluster in the same transaction.

**Limits (keep existing and add):** max 1000 guests per event; max 200 clusters per event; guest `note` 200 chars.

---

## 4. Repo interface (FROZEN signatures)

In `backend/app/repo/base.py`; implemented by `dynamodb.py` and `memory.py`. Methods raise `ConditionFailed` when a conditional write fails and `NotFound` when an item is missing.

```python
# guests
put_guests(event_id, guests: list[Guest]) -> None                 # batch, chunks of 25
get_guest(event_id, guest_id) -> Guest | None
list_guests(event_id) -> list[Guest]
update_guest(event_id, guest_id, patch: dict, *, expect: dict | None = None) -> Guest
delete_guest(event_id, guest_id) -> None

# clusters
get_cluster(event_id, cluster_id) -> Cluster | None
list_clusters(event_id) -> list[Cluster]
create_cluster(event_id, cluster: Cluster, owner_id: str, add_guest_ids: list[str]) -> Cluster   # atomic
update_cluster(event_id, cluster_id, patch: dict, *, expected_version: int) -> Cluster
join_cluster(event_id, guest_id, cluster_id) -> Cluster            # atomic: leaves old cluster, checks closed + cap
leave_cluster(event_id, guest_id) -> None                          # atomic: ownership transfer / delete when empty
delete_cluster(event_id, cluster_id) -> None

# invites
put_invite(event_id, invite: Invite) -> None
get_invite(event_id, invite_id) -> Invite | None
list_invites(event_id, *, guest_id=None, cluster_id=None, status=None) -> list[Invite]
update_invite(event_id, invite_id, patch: dict) -> Invite

# disputes
put_dispute(event_id, d: Dispute) -> None
list_disputes(event_id, status: str | None = None) -> list[Dispute]
update_dispute(event_id, dispute_id, patch: dict) -> Dispute

# plans
save_plan(event_id, plan) -> None                 # existing, PLAN#LATEST
get_latest_plan(event_id)                         # existing
save_published_plan(event_id, plan) -> None
get_published_plan(event_id)

# events: existing save_inputs (optimistic lock on revision) carries settings + phase
```

Service-layer functions other members call (in `backend/app/domain/services/`, owned by Member 1, signatures frozen):

```python
claims.claim_guest(repo, event, guest_id, *, phone, wheelchair=False, note="", wants_to_sit_with=()) -> ClaimResult  # guest, pin, token
claims.create_and_claim_guest(repo, event, *, name, age, source, status, sponsor_id=None, **form) -> ClaimResult  # used for walk-ins
clusters.join_or_create_sponsor_cluster(repo, event, sponsor_id, guest_id) -> JoinResult  # used on plus-one approval
phase.effective_phase(event, now) -> Phase
phase.require_phase(event, *allowed: Phase) -> None   # raises 409 phase_closed
```

---

## 5. API contract (FROZEN once Step 0 is merged)

Paths below are relative to `/api/v1`. `P` = `/public/events/{eventId}` (guest side). `O` = `/events/{eventId}` (organiser, Cognito). The full request/response schemas live in `contracts/openapi.yaml`; example payloads in `contracts/examples/`.

### Guest side (auth = `X-Guest-Token` unless stated)

| Method | Path | Auth | Owner | Purpose |
|---|---|---|---|---|
| GET | `P` | none | M1 | Overview: event name/date, effective `phase`, `deadline`, `sponsorLimit`, `maxClusterSize`, blueprint URL, existing venue data, **directory** `[{guestId, name, age, claimed}]` of `invited` and `approved` guests |
| POST | `P/guests/{guestId}/claim` | none | M1 | Form submit = claim. Body `{phone, wheelchair?, note?, wantsToSitWith?}` → `201 {guestToken, pin}`. `409 already_claimed` |
| POST | `P/guests/{guestId}/login` | none | M1 | Body `{pin}` → `{guestToken}`. `401 invalid_pin`, `429 pin_locked` |
| POST | `P/guests/{guestId}/disputes` | none | M1 | Body `{phone, note?}` → `201`. Guest must be claimed (`409 not_claimed` otherwise) |
| GET | `P/me` | token | M1 | `{guest, cluster|null (with members), incomingInvites[], outgoingInvites[]}` |
| PUT | `P/me` | token | M1 | Edit `{phone?, wheelchair?, note?, wantsToSitWith?}` |
| POST | `P/clusters` | token | M1 | Body `{name?, addGuestIds?[]}`. `409 already_in_cluster` |
| PATCH | `P/clusters/{cid}` | token | M1 | `name`, `closed` (owner only); `needs` (any member) |
| POST | `P/clusters/{cid}/members` | token | M1 | Body `{guestId}` → `{result:"added"|"invited", inviteId?}` per the table in 2.3 |
| DELETE | `P/clusters/{cid}/members/{guestId}` | token | M1 | Owner removes a member |
| POST | `P/clusters/{cid}/leave` | token | M1 | Member leaves |
| POST | `P/invites/{iid}/accept` | token | M1 | Invitee only. `403 not_invitee` |
| POST | `P/invites/{iid}/reject` | token | M1 | Invitee only |
| DELETE | `P/invites/{iid}` | token | M1 | Inviter cancels |
| POST | `P/walkins` | none | M2 | `{name, age, phone, wheelchair?, note?, wantsToSitWith?}` → `201 {guestId, guestToken, pin}`. `409 name_on_list {guestId}` |
| POST | `P/plusones` | token | M2 | `{name, age, note?}` → `201`. `409 sponsor_limit_reached` |
| GET | `P/seat` | token | M2 | `{status:"seated"|"unseated"|"rejected", tableId?, tableLabel?, tablemates?[{name}]}`. `409 not_published` before publishing |

### Organiser side (Cognito)

| Method | Path | Owner | Purpose |
|---|---|---|---|
| PUT | `O/setup` | M1 | Extended settings (buffer, sponsor limit, max cluster size, deadline) + tables |
| POST | `O/phase` | M1 | `{action: "open"|"freeze"|"reopen", deadline?}` |
| POST | `O/guests/import-preview` | M1 | Parse name+age CSV, return rows + warnings (no write) |
| POST | `O/guests/import` | M1 | Commit import (creates `GUEST#` items) |
| GET | `O/guests` | M1 | Full list: status, claimed, phone, cluster, tags |
| POST | `O/guests` | M1 | Add one guest (any phase; used for late adds) |
| PATCH | `O/guests/{gid}` | M1 | Edit name, age, tags, wheelchair |
| DELETE | `O/guests/{gid}` | M1 | Delete (leaves cluster first) |
| GET | `O/responses` | M1 | Counts: total, claimed, unclaimed, inCluster, unclustered, pendingQueue, openDisputes |
| GET | `O/disputes` | M1 | Open and resolved disputes with both phones |
| POST | `O/disputes/{did}/resolve` | M1 | `{winner: "incumbent"|"claimant"}` |
| GET | `O/queue` | M2 | Pending guests grouped by sponsor (walk-ins as their own group) |
| POST | `O/queue/decide` | M2 | `{guestIds[], decision: "approve"|"reject"}` |
| GET | `O/clusters` | M2 | All clusters with members, needs, flags |
| PATCH | `O/clusters/{cid}` | M2 | Organiser: `closed`, `pinnedTableId` |
| PUT | `O/constraints` | M2 | Replace `[{id, type: "keep_apart"|"feud", memberIds[2]}]` |
| GET | `O/readiness` | M2 | Extended readiness (see member2.md RS-7) |
| POST | `O/plans` | M2 | Generate plan (phase `frozen`/`planned`) |
| GET | `O/plans/latest` | M2 | Latest plan + `stale` |
| POST | `O/plans/resolve` | M2 | Constrained re-solve (see 7.3) |
| POST | `O/plan/move` | M2 | `{guestId, tableId}` manual move with warnings |
| POST | `O/publish` | M2 | Copy latest to `PLAN#PUBLISHED`, set phase `published` |

### Removed when the frontend has switched (RB-9)
`PUT O/guests` (families editor), old `POST P/rsvp`, old `GET P/seat?memberId=`, the `families[]` write path.

---

## 6. Errors (FROZEN)

Same envelope as `contracts/errors.md`. New codes:

| Code | HTTP | When |
|---|---|---|
| `phase_closed` | 409 | Action not allowed in the current effective phase |
| `phase_published` | 409 | Full re-plan after publish |
| `already_claimed` | 409 | Name already locked |
| `not_claimed` | 409 | Dispute raised on an unclaimed name |
| `invalid_pin` | 401 | Wrong PIN |
| `pin_locked` | 429 | Too many wrong PINs |
| `guest_token_required` | 401 | Missing/invalid `X-Guest-Token` |
| `already_in_cluster` | 409 | Creating a cluster while in one |
| `member_of_other_cluster` | 409 | Direct-add of an unclaimed person who is clustered |
| `cluster_full` | 409 | Reached `maxClusterSize` |
| `cluster_closed` | 409 | Owner/organiser closed the cluster |
| `not_cluster_owner` | 403 | Owner-only action |
| `not_cluster_member` | 403 | Member-only action |
| `not_invitee` | 403 | Accept/reject by someone else |
| `name_on_list` | 409 | Walk-in name matches a listed guest (returns `guestId`) |
| `sponsor_limit_reached` | 409 | Plus-one limit |
| `not_published` | 409 | Seat lookup before publish |

---

## 7. Plan engine contracts

### 7.1 Guest token and PIN (FROZEN)

- `X-Guest-Token` header (not `Authorization`, which is for Cognito). Token = HMAC-SHA256 signed payload `{gid, eid, exp}`, `exp` = 90 days. Secret from env `GUEST_TOKEN_SECRET` (SAM parameter, `NoEcho`; local default for dev).
- **Add `X-Guest-Token` to the Function URL CORS `AllowHeaders`** in `infra/template.yaml` and to the local CORS config.
- PIN is 4 digits, stored as salted PBKDF2/scrypt hash. It is returned once, at claim.
- The frontend stores the token in `localStorage` under `shaadi.guestToken.<eventId>`.

### 7.2 `ProblemInput` (FROZEN)

Built by `problem_builder.py` (Member 2) from repo data. Fixtures live in `contracts/examples/problem-input-*.json`.

```json
{
  "eventId": "e_abc",
  "revision": 7,
  "version": 1,
  "settings": { "seniorAge": 60, "bufferSeats": 10 },
  "params": { "timeLimitSec": 15, "seed": 1 },
  "tables": [
    { "id": "t1", "label": "T1", "seats": 10, "tags": ["warm", "accessible"], "position": { "x": 0.2, "y": 0.3 } }
  ],
  "guests": [
    { "id": "g_1", "name": "Asha", "age": 72, "priority": "normal", "familySide": "bride", "vipTier": 0, "wheelchair": true }
  ],
  "clusters": [
    { "id": "c_1", "memberIds": ["g_1", "g_2"], "needs": { "wheelchair": true, "elders": true, "kids": false }, "pinnedTableId": null, "closed": false },
    { "id": "s_g_9", "memberIds": ["g_9"], "needs": { "wheelchair": false, "elders": false, "kids": false }, "pinnedTableId": null, "closed": false }
  ],
  "constraints": [ { "id": "k1", "type": "keep_apart", "memberIds": ["g_1", "g_9"] } ],
  "pinnedAssignments": [ { "guestId": "g_3", "tableId": "t2" } ]
}
```

Builder rules:
- Every seatable guest appears in exactly one cluster. Unclustered guests get a **singleton cluster** `s_<guestId>`.
- `priority`: `normal` for `invited`/`approved`; `low` for `pending`; `rejected` guests are **excluded**.
- Effective cluster `needs.wheelchair` = cluster flag OR any member's `wheelchair`.
- Table `tags` are free strings. Needs map to tags: `wheelchair` ↔ `accessible`, `elders` ↔ `warm`, `kids` ↔ `kids` (optional tag).
- `pinnedAssignments` are only present for constrained re-solves.

### 7.3 Plan output (existing shape, with notes)

`Plan` keeps its current schema: `assignments[]`, `unseated[]`, `unseatedReasons{}`, `stats`. **The assignment field stays named `memberId` (its value is the guest id)** to avoid churn in `SeatingMap`; all new endpoints use `guestId`. Add `stats.clusterSplits[]` (ids of clusters that had to be split across tables).

**Constrained re-solve** `POST O/plans/resolve`, body `{release?: [guestId], pinAll?: true}`: all guests in the currently published plan stay pinned to their tables, except guests listed in `release`. Newly added guests (not in the published plan) are free. Result is saved as `PLAN#LATEST`; the organiser publishes again.

**Manual move** `POST O/plan/move {guestId, tableId}`: validates capacity and tags, returns the updated plan plus `warnings[]` (no capacity → `409`; missing accessible tag etc. → warning only).

### 7.4 Solver requirements (acceptance level)

1. Cluster is the unit of placement (`x[cluster][table]`).
2. Hard: table capacity (normal guests respect per-table buffer share), `keep_apart`, pinned assignments, `pinnedTableId` on a cluster.
3. Buffer: `bufferSeats` spread across tables; only `low` priority guests may use buffer seats.
4. Priority: unseated penalty for `normal` much higher than for `low`; `low` guests are seated only if seats remain.
5. Needs: wheelchair cluster on `accessible` table (very high soft penalty), elders on `warm`, kids on `kids` tag (soft).
6. Oversized cluster (bigger than the largest table's normal capacity) is split into parts that must sit on the **same or neighbouring** tables; report in `stats.clusterSplits`.
7. Keep: `feud` (soft), senior-near-family rules inside a cluster, child-with-adult inside a cluster. Legacy language/community spread only when those fields exist (they will not for new events).
8. 250 guests, 25 tables: solves in under 15 s with a fixed seed; deterministic for the same seed; greedy fallback still works with clusters.
9. Optional (stretch): VIP tier prefers tables tagged `front`; `wantsToSitWith` as soft hints for low-priority guests.

---

## 8. Frontend rules per phase

| Effective phase | Guest screen | Organiser screen |
|---|---|---|
| `draft` | "Event is not open yet" | Setup, import, tags |
| `collecting` | Name search → claim form → cluster manager; walk-in form | Responses, queue, disputes; edit anything |
| `frozen` | "Choices are locked", login still works | Generate plan |
| `planned` | Same as frozen | Review plan, move, publish |
| `published` | Seat view (table, tablemates) | Move / re-solve / republish |

Guest app is **mobile first** (links arrive on WhatsApp). The silent fallback to `contracts/examples/event-full.json` in `attendeeApi.ts` is removed; backend errors must be visible.

---

## 9. Decisions and accepted trade-offs

1. **Stay on DynamoDB.** Data is small (about 250 guests per event) and keyed by event. The real problem was the item layout, not the database. A move to Postgres would mean a rewrite of the repo layer, Lambda in a VPC with pooling/NAT, an always-on cost, and migrations. The repo layer hides the database, so this can be revisited later.
2. **No claim step, no OTP.** The first form submit locks the name; disputes are resolved by the organiser via phone numbers. Prank risk accepted as low.
3. **Name directory is visible to anyone with the code** (names and ages of invited/approved guests). Accepted for the demo.
4. **No migration of old events.** Dev data on `shaadi-dev` may be wiped. New events use the new model only.
5. **Event code is still the `eventId`** (`e_<hex>`). A short human-friendly code is a later improvement.
6. **Hard-coded venue/halls/schedule** in `public_attendee.py` stay as they are for now.

---

## 10. Step 0: contracts first (all three, about half a day)

Member 1 drives; Members 2 and 3 review. Merge into the integration branch before anyone builds.

- [ ] `contracts/openapi.yaml` updated for every endpoint in section 5, with the error codes in section 6.
- [ ] `docs/backend/data-model.md` updated from section 3.
- [ ] Pydantic model **stubs** (Guest, Cluster, Invite, Dispute, extended Settings, Phase enum) and `repo/base.py` signatures from section 4. `repo/memory.py` stubs raise `NotImplementedError`.
- [ ] Rename constraint type `dispute` to `feud` in models, solver and tests.
- [ ] `contracts/examples/`: one example JSON per new endpoint, plus `problem-input-small.json`, `problem-input-250.json`, `plan-output.json`.
- [ ] `frontend`: run `npm run gen:api` and commit the regenerated `schema.d.ts`.
- [ ] Add `X-Guest-Token` to CORS in `infra/template.yaml`.

After this merges, contracts are frozen. To change one: open a PR labelled `contract-change`, tag the other two, and wait for an OK.

---

## 11. Git, branches, deploy

- Amplify auto-deploys `main`. **Do not merge half-built work into `main`.**
- Integration branch: `redesign/integration`. Member branches: `redesign/backend`, `redesign/solver`, `redesign/frontend`. Small PRs into the integration branch; rebase daily.
- File ownership (ask the owner before editing):
  - Member 1: `backend/app/repo/*`, `backend/app/domain/models.py`, `domain/services/{csv_import,claims,clusters,phase,disputes,events,setup}.py`, `backend/app/auth/*`, `backend/app/api/{public,setup,guests,events}.py`, `infra/template.yaml`.
  - Member 2: `backend/app/plans/*`, `domain/services/{problem_builder,readiness,queue,public_attendee}.py`, `backend/app/api/{plans,queue,organiser_clusters}.py`, `backend/tests/test_plans_*`.
  - Member 3: everything under `frontend/`.
  - Shared, change only through a contract PR: `contracts/*`, `docs/*`, `frontend/src/api/schema.d.ts` (generated, regenerate once per PR).
- Backend deploy is manual (`scripts/deploy_backend.sh`) to `shaadi-dev`; Member 1 deploys when a milestone lands and tells the others.
- Merge `redesign/integration` into `main` only after the demo script (section 13) passes end to end.

---

## 12. Dependencies and milestones

| Milestone | Owner | Unblocks |
|---|---|---|
| **Step 0** contracts merged | all | everything |
| **A**: models + memory repo + all guest/organiser routes working against the in-memory repo in local mode | M1 | M3 can run the real flow locally; M2 can build the builder against real data |
| **B**: DynamoDB repo implementation + deployed to `shaadi-dev` | M1 | integration testing |
| **C**: claim, clusters, disputes live on dev | M1 | M3 end-to-end for guest flow |
| **S1**: solver passes fixtures on cluster model | M2 | M2 builder + plan endpoints |
| **S2**: plan, publish, seat, queue endpoints working against memory repo | M2 | M3 organiser plan page and published seat view |

| Who | Needs | From | While waiting |
|---|---|---|---|
| M3 | API shapes | Step 0 OpenAPI + examples | builds against generated types and mock layer |
| M3 | working backend | Milestone A (local), then B/C | mock layer |
| M2 | repo signatures and `claim_guest` etc. | Step 0 | solver works only on fixture JSON, no backend needed |
| M2 | real guest/cluster data | Milestone A | in-memory data built in tests |
| M1 | nothing from others until integration | | |

Shared hotspots: `models.py` (M1 owns; M2 may only touch the `feud` rename in Step 0), `plans.py`/`readiness.py` (M2 owns; M1 only exposes `effective_phase`), `openapi.yaml` (contract PRs only).

---

## 13. End-to-end demo script (integration acceptance)

1. Organiser signs in, creates event, sets 10 tables, blueprint, buffer 8, sponsor limit 2, deadline.
2. Uploads `Full Name, Age` CSV with about 60 names; opens the event.
3. Guest A opens the code, finds their name, submits the form, gets a PIN.
4. Guest A creates a cluster and adds unclaimed grandma directly; adds claimed cousin B, who gets an invite and accepts.
5. A second device logs in with name + PIN and sees the same state.
6. A prankster claims name X first; the real X raises a dispute; the organiser resolves it.
7. A walk-in submits the form; guest A nominates a plus-one.
8. Organiser approves the plus-one (auto-joins A's cluster) and leaves the walk-in pending.
9. Deadline passes (or organiser freezes). Guest edits now return `phase_closed`.
10. Organiser generates a plan: wheelchair cluster on an accessible table, clusters together, pending walk-in in buffer seats.
11. Organiser publishes; guests see their table and tablemates.
12. Organiser adds a late guest and runs a constrained re-solve; only the new guest moves; republish.

---

## 14. Open questions

- Short event code instead of `e_<hex>`?
- Use of `vipTier` and `kids` in the solver (marked optional).
- Real venue/halls data instead of the hard-coded sample.
- Per-guest invite links for stronger identity (post-hackathon).
