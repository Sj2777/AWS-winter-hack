"""Frozen cluster service interface for Step 0."""

from dataclasses import dataclass

from app.domain.models import Cluster, Event
from app.repo.base import EventRepository


@dataclass(frozen=True)
class JoinResult:
    cluster: Cluster | None
    cluster_full: bool = False


def join_or_create_sponsor_cluster(
    repo: EventRepository, event: Event, sponsor_id: str, guest_id: str
) -> JoinResult:
    raise NotImplementedError
