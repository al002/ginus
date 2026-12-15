from datetime import UTC, datetime, timedelta

import pytest

from ginus.policy import (
    ApprovalGrant,
    CapabilitySpec,
    CapabilityUse,
    PolicyEngine,
    PolicyRequest,
    PolicyRule,
    capability_spec,
)


def make_request(*uses, **overrides):
    values = {
        "session_id": "session-1",
        "run_id": "run-1",
        "tool_call_id": "call-1",
        "agent_type": "agent",
        "tool_name": "test_tool",
        "capabilities": tuple(uses),
    }
    values.update(overrides)
    return PolicyRequest(**values)


def use(capability_id, *, target=None, facts=None):
    return CapabilityUse(
        spec=capability_spec(capability_id),
        target=target or {"id": "target-1"},
        facts=facts or {},
    )


def test_default_policy_allows_read_with_authorized_facts():
    engine = PolicyEngine.default()

    decision = engine.evaluate(
        make_request(
            use(
                "filesystem.read",
                facts={"root_authorized": True},
            )
        )
    )

    assert decision.effect == "allow"
    assert decision.reason_code == "filesystem_read_allowed"


def test_default_policy_asks_for_write():
    engine = PolicyEngine.default()

    decision = engine.evaluate(
        make_request(
            use(
                "filesystem.write",
                facts={"root_authorized": True},
            )
        )
    )

    assert decision.effect == "ask"
    assert decision.approval is not None
    assert decision.approval.request_digest == decision.request_digest


def test_default_policy_denies_missing_authorization_fact():
    engine = PolicyEngine.default()

    decision = engine.evaluate(make_request(use("filesystem.read")))

    assert decision.effect == "deny"
    assert decision.reason_code == "root_not_allowed"


@pytest.mark.parametrize(
    ("capability_id", "facts", "expected"),
    [
        ("filesystem.list_files", {"root_authorized": True}, "allow"),
        ("network.fetch", {"network_allowed": True}, "allow"),
        ("network.search", {"network_allowed": True}, "allow"),
        ("filesystem.delete", {"root_authorized": True}, "ask"),
        ("shell.execute", {"shell_allowed": True}, "ask"),
    ],
)
def test_default_policy_covers_each_capability(capability_id, facts, expected):
    decision = PolicyEngine.default().evaluate(
        make_request(use(capability_id, facts=facts))
    )

    assert decision.effect == expected


def test_unknown_or_malformed_capability_is_denied():
    engine = PolicyEngine.default()

    unknown = CapabilityUse(
        spec=CapabilitySpec(
            id="filesystem.read_anything",
            version=1,
            resource="filesystem",
            side_effect="none",
        )
    )
    mismatched = CapabilityUse(
        spec=CapabilitySpec(
            id="filesystem.read",
            version=1,
            resource="network",
            side_effect="none",
        )
    )

    assert engine.evaluate(make_request(unknown)).reason_code == "capability_unknown"
    assert engine.evaluate(make_request(mismatched)).reason_code == "capability_invalid"


def test_deny_has_precedence_over_allow():
    engine = PolicyEngine(
        rules=(
            PolicyRule(
                id="allow-all",
                decision="allow",
                reason_code="allowed",
                predicate=lambda _request, _use: True,
                specificity=1000,
            ),
            PolicyRule(
                id="deny-shell",
                decision="deny",
                reason_code="shell_disabled",
                predicate=lambda _request, use: use.spec.id == "shell.execute",
                specificity=1,
            ),
        ),
        defaults={"shell.execute": "deny"},
    )

    decision = engine.evaluate(make_request(use("shell.execute")))

    assert decision.effect == "deny"
    assert decision.rule_id == "deny-shell"


def test_multiple_capabilities_use_strongest_decision():
    engine = PolicyEngine(
        rules=(
            PolicyRule(
                id="allow-read",
                decision="allow",
                reason_code="read_allowed",
                predicate=lambda _request, use: use.spec.id == "filesystem.read",
            ),
            PolicyRule(
                id="ask-write",
                decision="ask",
                reason_code="write_confirmation",
                predicate=lambda _request, use: use.spec.id == "filesystem.write",
            ),
        ),
        defaults={
            "filesystem.read": "deny",
            "filesystem.write": "deny",
        },
    )

    decision = engine.evaluate(
        make_request(
            use("filesystem.read"),
            use("filesystem.write"),
        )
    )

    assert decision.effect == "ask"
    assert decision.reason_code == "write_confirmation"


def test_rule_ids_and_defaults_are_validated():
    rule = PolicyRule(
        id="duplicate",
        decision="allow",
        reason_code="allowed",
        predicate=lambda _request, _use: True,
    )
    with pytest.raises(ValueError, match="unique"):
        PolicyEngine(rules=(rule, rule))
    with pytest.raises(ValueError, match="unknown default"):
        PolicyEngine(defaults={"unknown": "allow"})


def test_rule_failures_fail_closed():
    engine = PolicyEngine(
        rules=(
            PolicyRule(
                id="broken",
                decision="allow",
                reason_code="broken",
                predicate=lambda _request, _use: 1 / 0,
            ),
        )
    )

    decision = engine.evaluate(make_request(use("filesystem.read")))

    assert decision.effect == "deny"
    assert decision.reason_code == "policy_evaluation_failed"


def test_approval_requires_same_call_and_current_policy():
    now = datetime(2026, 1, 1, tzinfo=UTC)
    engine = PolicyEngine.default(clock=lambda: now)
    request = make_request(
        use("filesystem.write", facts={"root_authorized": True})
    )
    initial = engine.evaluate(request)
    assert initial.approval is not None

    grant = ApprovalGrant(
        approval_id="approval-1",
        session_id=request.session_id,
        run_id=request.run_id,
        tool_call_id=request.tool_call_id,
        request_digest=initial.request_digest,
        expires_at=initial.approval.expires_at,
    )
    approved = engine.verify_approval(request, grant)
    assert approved.effect == "allow"
    assert approved.reason_code == "approval_granted"

    changed = make_request(
        use(
            "filesystem.write",
            target={"id": "different-target"},
            facts={"root_authorized": True},
        )
    )
    stale = engine.verify_approval(changed, grant)
    assert stale.effect == "deny"
    assert stale.reason_code == "approval_stale"


def test_expired_approval_is_rejected():
    now = datetime(2026, 1, 1, tzinfo=UTC)
    current = [now]
    engine = PolicyEngine.default(clock=lambda: current[0])
    request = make_request(
        use("filesystem.write", facts={"root_authorized": True})
    )
    initial = engine.evaluate(request)
    assert initial.approval is not None
    grant = ApprovalGrant(
        approval_id="approval-1",
        session_id=request.session_id,
        run_id=request.run_id,
        tool_call_id=request.tool_call_id,
        request_digest=initial.request_digest,
        expires_at=initial.approval.expires_at,
    )

    current[0] = now + timedelta(minutes=11)
    decision = engine.verify_approval(request, grant)

    assert decision.effect == "deny"
    assert decision.reason_code == "approval_expired"


def test_empty_capabilities_are_denied():
    decision = PolicyEngine.default().evaluate(make_request())

    assert decision.effect == "deny"
    assert decision.reason_code == "capability_missing"
