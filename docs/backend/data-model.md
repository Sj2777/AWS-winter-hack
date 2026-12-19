# Backend Data Model & Concurrency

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

## Existing revision preconditions

Organizer setup updates use If-Match and return revision_conflict for stale revisions. Guest-side changes do not bump the event revision.
