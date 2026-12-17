# Backend Data Model & Concurrency

## DynamoDB Single-Table Layout

The Phase 1 backend stores all event data in a single DynamoDB table (`<stack-name>-events`, `PAY_PER_REQUEST`, string `PK` and `SK`):

| Item | `PK` | `SK` | Purpose |
|---|---|---|---|
| **User summary** | `USER#<userId>` | `EVENT#<eventId>` | Dashboard list item (`id`, `name`, `date`, `updatedAt`, `revision`, `memberCount`, `tableCount`). Queried via `PK = USER#<userId>` (`Query`, never `Scan`). |
| **Event inputs** | `EVENT#<eventId>` | `INPUTS` | Full event document (`id`, `userId`, `name`, `date`, `revision`, `createdAt`, `updatedAt`, `settings`, `tables`, `families`, `constraints`, `blueprint`). Read with `ConsistentRead=True`. |
| **Phase 2 plan (reserved)** | `EVENT#<eventId>` | `PLAN#<version>` | Reserved for Phase 2 generated seating plans (`basedOnRevision`, `status`, `assignments`, `stats`). |

### Atomicity & User Limit

- `create`, `save_inputs`, and `delete` update both the `EVENT#<eventId> / INPUTS` item and the `USER#<userId> / EVENT#<eventId>` summary item together via `TransactWriteItems`.
- Each user is limited to **25 events** (enforced on create; exceeding it returns `409 limit_exceeded`).

## Revision & `If-Match` Concurrency

- New events start at `revision = 0`.
- `PUT /api/v1/events/{id}/setup` and `PUT /api/v1/events/{id}/guests` require an `If-Match` header matching the stored `revision` (integer or quoted integer, e.g. `3` or `"3"`):
  - Missing `If-Match` → `428 precondition_required`
  - Malformed `If-Match` → `422 validation_error`
  - Stale `If-Match` → `409 revision_conflict` with `details.currentRevision`
- Every successful setup or guests save increments `revision` by 1 and updates `updatedAt` and the summary item's `tableCount` or `memberCount`.
- **Non-revision-bumping operations** (`PATCH /api/v1/events/{id}` for `name`/`date`, and `PUT`/`DELETE /api/v1/events/{id}/blueprint` for attaching/detaching the blueprint) use targeted DynamoDB `UpdateExpression`s on only their own attributes (`#name`, `#date`, `blueprint`, `updatedAt`), so they never overwrite concurrent setup/guests saves and never bump `revision`.

## Accepted 400 KB DynamoDB Item-Size Caveat

- DynamoDB enforces a hard **400 KB** item size limit on `EVENT#<eventId> / INPUTS`.
- Realistic 1,000-member events (~100–130 KB) fit comfortably within 400 KB.
- However, a contract-extreme payload (e.g., 1,000 members with 80-character multi-byte UTF-8 names + 300 tables with 80-character labels) can exceed 400 KB.
- Rather than splitting events across multiple items in Phase 1, `DynamoDBEventRepository` measures the encoded item size before writing (and catches DynamoDB item-size `ClientError`s) and returns **`409 limit_exceeded`** (`limit: "item_size_bytes"`) instead of a 500 error.
