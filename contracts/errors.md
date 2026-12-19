# Error contract

All API errors use this envelope:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed.",
    "details": {
      "fields": [
        {
          "path": "tables[2].seats",
          "message": "Seats must be between 1 and 30."
        }
      ]
    }
  }
}
```

| Code | HTTP status | When it occurs | Details shape |
|---|---:|---|---|
| `unauthorized` | 401 | The bearer token is missing, invalid, expired or has the wrong audience/issuer. | `{}` |
| `not_found` | 404 | An event does not exist or the authenticated user does not own it. | `{}` |
| `validation_error` | 422 | A request body or path/header value fails schema or domain validation. | `{ "fields": [{ "path": <string>, "message": <string> }] }` |
| `revision_conflict` | 409 | A setup or guests save used a stale `If-Match` revision. | `{ "currentRevision": <integer> }` |
| `limit_exceeded` | 409 | A configured resource limit is exceeded, such as 25 events per user or 1,000 members per event. | `{ "limit": <string>, "max": <integer>, "actual": <integer> }` |
| `payload_too_large` | 413 | CSV or blueprint upload payload exceeds the configured maximum. | `{}` or `{ "maxBytes": <integer> }` |
| `precondition_required` | 428 | `If-Match` is missing from a setup or guests save. | `{}` |
| `plan_generation_unavailable` | 501 | Phase 1 receives a plan-generation request. | `{}` |

## Redesign errors

| Code | HTTP status | Meaning |
|---|---:|---|
| `phase_closed` | 409 | Action is unavailable in the effective phase. |
| `phase_published` | 409 | A full re-plan was requested after publication. |
| `already_claimed` | 409 | The guest name is already claimed. |
| `not_claimed` | 409 | A dispute was raised for an unclaimed name. |
| `invalid_pin` | 401 | The supplied PIN is incorrect. |
| `pin_locked` | 429 | Too many incorrect PIN attempts. |
| `guest_token_required` | 401 | The guest token is missing or invalid. |
| `already_in_cluster` | 409 | The guest already belongs to a cluster. |
| `member_of_other_cluster` | 409 | An unclaimed guest belongs to another cluster. |
| `cluster_full` | 409 | The cluster has reached its size limit. |
| `cluster_closed` | 409 | The cluster is closed to new members. |
| `not_cluster_owner` | 403 | The action requires the cluster owner. |
| `not_cluster_member` | 403 | The action requires cluster membership. |
| `not_invitee` | 403 | The caller is not the invitee. |
| `name_on_list` | 409 | A walk-in matches a listed guest. Details include `guestId`. |
| `sponsor_limit_reached` | 409 | The sponsor has reached the plus-one limit. |
| `not_published` | 409 | No published plan is available for seat lookup. |

## Examples

### Unauthorized

```json
{
  "error": {
    "code": "unauthorized",
    "message": "A valid bearer token is required.",
    "details": {}
  }
}
```

### Not found

```json
{
  "error": {
    "code": "not_found",
    "message": "Event not found.",
    "details": {}
  }
}
```

### Validation error

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed.",
    "details": {
      "fields": [
        {
          "path": "tables[2].seats",
          "message": "Seats must be between 1 and 30."
        }
      ]
    }
  }
}
```

### Revision conflict

```json
{
  "error": {
    "code": "revision_conflict",
    "message": "The event changed elsewhere.",
    "details": {
      "currentRevision": 5
    }
  }
}
```

### Limit exceeded

```json
{
  "error": {
    "code": "limit_exceeded",
    "message": "This user already has 25 events.",
    "details": {
      "limit": "events_per_user",
      "max": 25,
      "actual": 26
    }
  }
}
```

### Payload too large

```json
{
  "error": {
    "code": "payload_too_large",
    "message": "The CSV exceeds 1 MB.",
    "details": {
      "maxBytes": 1048576
    }
  }
}
```

### Precondition required

```json
{
  "error": {
    "code": "precondition_required",
    "message": "If-Match is required.",
    "details": {}
  }
}
```

### Plan generation unavailable

```json
{
  "error": {
    "code": "plan_generation_unavailable",
    "message": "Plan generation arrives in the next phase.",
    "details": {}
  }
}
```
