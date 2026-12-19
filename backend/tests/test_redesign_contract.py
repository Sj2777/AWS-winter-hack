"""Check the frozen Step 0 examples against the published API schemas."""

import inspect
import json
from pathlib import Path

import jsonschema
import pytest
import yaml
from app.domain.models import Cluster, Dispute, Guest, Invite, ProblemInput, Settings
from app.repo.base import EventRepository
from app.repo.memory import InMemoryEventRepository

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "contracts/examples"
SPEC = yaml.safe_load((ROOT / "contracts/openapi.yaml").read_text(encoding="utf-8"))


def validate(value, schema):
    jsonschema.Draft202012Validator(
        {**schema, "components": SPEC["components"]},
        format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER,
    ).validate(value)


def test_endpoint_examples_match_contract():
    checked = 0
    for path, methods in SPEC["paths"].items():
        for method, operation in methods.items():
            if method == "parameters":
                continue
            example_path = EXAMPLES / f"{operation['operationId']}.json"
            if not example_path.exists():
                continue
            example = json.loads(example_path.read_text(encoding="utf-8"))
            assert example["path"] == path
            assert example["method"] == method.upper()
            for key, content in (
                ("request", operation.get("requestBody", {}).get("content", {})),
                ("response", operation["responses"][str(example["status"])].get("content", {})),
            ):
                if content:
                    validate(example[key], content["application/json"]["schema"])
            checked += 1
    assert checked == 34


@pytest.mark.parametrize("name", ["problem-input-small", "problem-input-250"])
def test_cluster_problem_examples(name):
    data = json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))
    validate(data, {"$ref": "#/components/schemas/ProblemInput"})
    ProblemInput.model_validate(data)
    guest_ids = {guest["id"] for guest in data["guests"]}
    members = [member for cluster in data["clusters"] for member in cluster["memberIds"]]
    assert len(members) == len(set(members)) == len(guest_ids)
    assert set(members) == guest_ids
    if name.endswith("250"):
        assert len(guest_ids) == 250


def test_plan_example():
    data = json.loads((EXAMPLES / "plan-output.json").read_text(encoding="utf-8"))
    validate(data, {"$ref": "#/components/schemas/Plan"})


def test_repository_stubs_match_protocol():
    for name in (
        "put_guests",
        "get_guest",
        "list_guests",
        "update_guest",
        "delete_guest",
        "get_cluster",
        "list_clusters",
        "create_cluster",
        "update_cluster",
        "join_cluster",
        "leave_cluster",
        "delete_cluster",
        "put_invite",
        "get_invite",
        "list_invites",
        "update_invite",
        "put_dispute",
        "list_disputes",
        "update_dispute",
        "save_published_plan",
        "get_published_plan",
    ):
        assert inspect.signature(getattr(EventRepository, name)) == inspect.signature(
            getattr(InMemoryEventRepository, name)
        )
        args = [None] * len(inspect.signature(getattr(InMemoryEventRepository, name)).parameters)
        if name in {"update_guest", "update_cluster", "list_invites"}:
            continue
        with pytest.raises(NotImplementedError):
            getattr(InMemoryEventRepository, name)(*args)


def test_public_guest_schema_omits_secrets():
    assert (
        not {"phone", "pinHash", "pinSalt"}
        & SPEC["components"]["schemas"]["Guest"]["properties"].keys()
    )
    assert {"phone", "pin_hash", "pin_salt"} <= Guest.model_fields.keys()
    assert Cluster and Invite and Dispute and Settings
