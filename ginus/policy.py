"""Capability based policy evaluation for tool calls.

The policy layer is deliberately independent from the tool dispatcher.  It
only evaluates a validated call and returns an allow, ask, or deny decision.
Rules live in Python so their predicates remain typed, reviewable, and free of
an arbitrary expression evaluator.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

DecisionEffect = Literal["allow", "ask", "deny"]
Resource = Literal["filesystem", "network", "shell"]
SideEffect = Literal["none", "local", "external"]
DecisionPredicate = Callable[["PolicyRequest", "CapabilityUse"], bool]

CAPABILITY_DEFINITIONS: Mapping[str, tuple[Resource, SideEffect]] = {
    "filesystem.list_files": ("filesystem", "none"),
    "filesystem.read": ("filesystem", "none"),
    "filesystem.write": ("filesystem", "local"),
    "filesystem.delete": ("filesystem", "local"),
    "network.fetch": ("network", "none"),
    "network.search": ("network", "none"),
    "shell.execute": ("shell", "external"),
}

_NETWORK = frozenset({"network.fetch", "network.search"})
_READ_ONLY = _NETWORK | {"filesystem.read", "filesystem.list_files"}
MODE_CAPABILITIES = {
    "ask": _NETWORK,
    "plan": _READ_ONLY,
    "agent": frozenset(CAPABILITY_DEFINITIONS),
}


def mode_allows(mode: str, capability: str) -> bool:
    return capability in MODE_CAPABILITIES.get(mode, ())


_DECISION_PRIORITY: dict[DecisionEffect, int] = {
    "allow": 0,
    "ask": 1,
    "deny": 2,
}


def capability_spec(
    capability_id: str,
    *,
    version: int = 1,
) -> CapabilitySpec:
    """Build one of the capabilities supported by the first policy version."""

    try:
        resource, side_effect = CAPABILITY_DEFINITIONS[capability_id]
    except KeyError as error:
        raise ValueError(f"unknown capability: {capability_id}") from error
    return CapabilitySpec(
        id=capability_id,
        version=version,
        resource=resource,
        side_effect=side_effect,
    )


@dataclass(frozen=True)
class CapabilitySpec:
    """Static declaration attached to a registered tool."""

    id: str
    version: int
    resource: str
    side_effect: str


@dataclass(frozen=True)
class CapabilityUse:
    """A capability bound to validated arguments and a concrete target."""

    spec: CapabilitySpec
    target: Mapping[str, Any] = field(default_factory=dict)
    normalized_arguments: Mapping[str, Any] = field(default_factory=dict)
    facts: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ApprovalRequirement:
    request_digest: str
    expires_at: datetime
    reason_code: str


@dataclass(frozen=True)
class ApprovalGrant:
    """A user decision bound to one exact tool call."""

    approval_id: str
    session_id: str
    run_id: str
    tool_call_id: str
    request_digest: str
    expires_at: datetime


@dataclass(frozen=True)
class PolicyRequest:
    session_id: str
    run_id: str
    tool_call_id: str
    agent_type: str
    tool_name: str
    capabilities: tuple[CapabilityUse, ...]
    roots: Mapping[str, Any] = field(default_factory=dict)
    approval: ApprovalGrant | None = None
    policy_context: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PolicyDecision:
    effect: DecisionEffect
    reason_code: str
    rule_id: str
    policy_version: str
    request_digest: str
    normalized_target: Mapping[str, Any]
    approval: ApprovalRequirement | None = None


@dataclass(frozen=True)
class PolicyRule:
    """A code-defined policy rule.

    Rules are evaluated per capability.  A higher ``specificity`` wins among
    rules with the same decision.  Decision severity is applied first, so a
    matching deny always outranks an ask or allow rule.
    """

    id: str
    decision: DecisionEffect
    reason_code: str
    predicate: DecisionPredicate
    specificity: int = 0

    def matches(self, request: PolicyRequest, use: CapabilityUse) -> bool:
        return bool(self.predicate(request, use))


class PolicyEngine:
    """Evaluate tool capabilities against an in-process rule set."""

    def __init__(
        self,
        *,
        rules: Sequence[PolicyRule] = (),
        defaults: Mapping[str, DecisionEffect] | None = None,
        version: str = "1",
        clock: Callable[[], datetime] | None = None,
        approval_ttl: timedelta = timedelta(minutes=10),
    ) -> None:
        if not version:
            raise ValueError("policy version must not be empty")
        if approval_ttl <= timedelta(0):
            raise ValueError("approval_ttl must be positive")
        self.rules = tuple(rules)
        self.defaults = dict(defaults or {})
        self.version = version
        self.clock = clock or (lambda: datetime.now(UTC))
        self.approval_ttl = approval_ttl
        self._validate_rules()

    @classmethod
    def default(
        cls,
        *,
        version: str = "1",
        clock: Callable[[], datetime] | None = None,
    ) -> PolicyEngine:
        """Return the built-in policy for the seven supported capabilities."""

        filesystem_authorized = _fact_is_true("root_authorized")
        network_authorized = _fact_is_true("network_allowed")
        shell_authorized = _fact_is_true("shell_allowed")
        rules = (
            PolicyRule(
                id="mode-required",
                decision="deny",
                reason_code="mode_not_allowed",
                predicate=lambda request, use: not mode_allows(request.agent_type, use.spec.id),
                specificity=110,
            ),
            PolicyRule(
                id="filesystem-root-required",
                decision="deny",
                reason_code="root_not_allowed",
                predicate=lambda request, use: (
                    use.spec.resource == "filesystem"
                    and not filesystem_authorized(request, use)
                ),
                specificity=100,
            ),
            PolicyRule(
                id="network-access-required",
                decision="deny",
                reason_code="network_not_allowed",
                predicate=lambda request, use: (
                    use.spec.resource == "network"
                    and not network_authorized(request, use)
                ),
                specificity=100,
            ),
            PolicyRule(
                id="shell-access-required",
                decision="deny",
                reason_code="shell_not_allowed",
                predicate=lambda request, use: (
                    use.spec.resource == "shell"
                    and not shell_authorized(request, use)
                ),
                specificity=100,
            ),
            PolicyRule(
                id="allow-filesystem-read",
                decision="allow",
                reason_code="filesystem_read_allowed",
                predicate=_capability_is(
                    "filesystem.list_files", "filesystem.read"
                ),
                specificity=10,
            ),
            PolicyRule(
                id="allow-network-read",
                decision="allow",
                reason_code="network_read_allowed",
                predicate=_capability_is("network.fetch", "network.search"),
                specificity=10,
            ),
            PolicyRule(
                id="confirm-filesystem-write",
                decision="ask",
                reason_code="filesystem_write_requires_confirmation",
                predicate=_capability_is("filesystem.write", "filesystem.delete"),
                specificity=10,
            ),
            PolicyRule(
                id="confirm-shell-execution",
                decision="ask",
                reason_code="shell_execution_requires_confirmation",
                predicate=_capability_is("shell.execute"),
                specificity=10,
            ),
        )
        return cls(
            rules=rules,
            defaults={capability_id: "deny" for capability_id in CAPABILITY_DEFINITIONS},
            version=version,
            clock=clock,
        )

    def evaluate(self, request: PolicyRequest) -> PolicyDecision:
        """Evaluate a validated request without causing side effects."""

        request_digest = self.request_digest(request)
        if not request.capabilities:
            return self._decision(
                request,
                effect="deny",
                reason_code="capability_missing",
                rule_id="capability-validation",
                request_digest=request_digest,
            )

        invalid = self._invalid_capability(request.capabilities)
        if invalid is not None:
            reason_code = "capability_unknown" if invalid.id not in CAPABILITY_DEFINITIONS else "capability_invalid"
            return self._decision(
                request,
                effect="deny",
                reason_code=reason_code,
                rule_id="capability-validation",
                request_digest=request_digest,
            )

        matches: list[tuple[CapabilityUse, PolicyRule]] = []
        for use in request.capabilities:
            try:
                candidates = [
                    rule for rule in self.rules if rule.matches(request, use)
                ]
            except Exception:  # noqa: BLE001 - policy errors fail closed
                return self._decision(
                    request,
                    effect="deny",
                    reason_code="policy_evaluation_failed",
                    rule_id="policy-evaluation",
                    request_digest=request_digest,
                )
            rule = max(
                candidates,
                key=lambda candidate: (
                    _DECISION_PRIORITY[candidate.decision],
                    candidate.specificity,
                    -self.rules.index(candidate),
                ),
                default=None,
            )
            if rule is None:
                default_effect = self.defaults.get(use.spec.id, "deny")
                rule = PolicyRule(
                    id="default-" + default_effect,
                    decision=default_effect,
                    reason_code="policy_default_" + default_effect,
                    predicate=lambda _request, _use: True,
                )
            matches.append((use, rule))

        _winning_use, winning_rule = max(
            matches,
            key=lambda item: (
                _DECISION_PRIORITY[item[1].decision],
                item[1].specificity,
                -request.capabilities.index(item[0]),
            ),
        )
        decision = self._decision(
            request,
            effect=winning_rule.decision,
            reason_code=winning_rule.reason_code,
            rule_id=winning_rule.id,
            request_digest=request_digest,
        )
        if decision.effect == "ask":
            expires_at = self._now() + self.approval_ttl
            return PolicyDecision(
                effect=decision.effect,
                reason_code=decision.reason_code,
                rule_id=decision.rule_id,
                policy_version=decision.policy_version,
                request_digest=decision.request_digest,
                normalized_target=decision.normalized_target,
                approval=ApprovalRequirement(
                    request_digest=request_digest,
                    expires_at=expires_at,
                    reason_code=winning_rule.reason_code,
                ),
            )
        return decision

    def verify_approval(
        self,
        request: PolicyRequest,
        grant: ApprovalGrant,
    ) -> PolicyDecision:
        """Re-evaluate a request and consume a matching approval decision.

        Consumption is persisted by the caller.  This method only verifies the
        immutable binding and current policy state.
        """

        decision = self.evaluate(request)
        if decision.effect == "deny":
            return decision
        expired = self._now() >= _as_utc(grant.expires_at)
        if (
            grant.session_id != request.session_id
            or grant.run_id != request.run_id
            or grant.tool_call_id != request.tool_call_id
            or grant.request_digest != decision.request_digest
            or expired
            or (
                decision.approval is not None
                and _as_utc(grant.expires_at)
                > _as_utc(decision.approval.expires_at)
            )
        ):
            return self._decision(
                request,
                effect="deny",
                reason_code="approval_expired" if expired else "approval_stale",
                rule_id="approval-validation",
                request_digest=decision.request_digest,
            )
        return PolicyDecision(
            effect="allow",
            reason_code="approval_granted",
            rule_id="approval:" + decision.rule_id,
            policy_version=self.version,
            request_digest=decision.request_digest,
            normalized_target=decision.normalized_target,
        )

    def request_digest(self, request: PolicyRequest) -> str:
        payload = {
            "agent_type": request.agent_type,
            "capabilities": [
                {
                    "facts": _canonical(use.facts),
                    "id": use.spec.id,
                    "normalized_arguments": _canonical(use.normalized_arguments),
                    "resource": use.spec.resource,
                    "side_effect": use.spec.side_effect,
                    "target": _canonical(use.target),
                    "version": use.spec.version,
                }
                for use in request.capabilities
            ],
            "policy_context": _canonical(request.policy_context),
            "policy_version": self.version,
            "run_id": request.run_id,
            "session_id": request.session_id,
            "tool_call_id": request.tool_call_id,
            "tool_name": request.tool_name,
        }
        encoded = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def _decision(
        self,
        request: PolicyRequest,
        *,
        effect: DecisionEffect,
        reason_code: str,
        rule_id: str,
        request_digest: str,
    ) -> PolicyDecision:
        return PolicyDecision(
            effect=effect,
            reason_code=reason_code,
            rule_id=rule_id,
            policy_version=self.version,
            request_digest=request_digest,
            normalized_target=_normalized_target(request.capabilities),
        )

    def _invalid_capability(
        self,
        capabilities: Sequence[CapabilityUse],
    ) -> CapabilitySpec | None:
        for use in capabilities:
            expected = CAPABILITY_DEFINITIONS.get(use.spec.id)
            if expected is None:
                return use.spec
            if (
                use.spec.version < 1
                or use.spec.resource != expected[0]
                or use.spec.side_effect != expected[1]
            ):
                return use.spec
        return None

    def _validate_rules(self) -> None:
        seen: set[str] = set()
        for rule in self.rules:
            if not rule.id or rule.id in seen:
                raise ValueError("policy rule IDs must be non-empty and unique")
            if not callable(rule.predicate):
                raise TypeError("policy rule predicates must be callable")
            if rule.specificity < 0:
                raise ValueError("policy rule specificity must be non-negative")
            seen.add(rule.id)
        for capability_id, effect in self.defaults.items():
            if capability_id not in CAPABILITY_DEFINITIONS:
                raise ValueError(f"unknown default capability: {capability_id}")
            if effect not in _DECISION_PRIORITY:
                raise ValueError(f"invalid default decision: {effect}")

    def _now(self) -> datetime:
        return _as_utc(self.clock())


def _capability_is(*capability_ids: str) -> DecisionPredicate:
    accepted = frozenset(capability_ids)
    return lambda _request, use: use.spec.id in accepted


def _fact_is_true(name: str) -> DecisionPredicate:
    return lambda _request, use: use.facts.get(name) is True


def _normalized_target(capabilities: Sequence[CapabilityUse]) -> dict[str, Any]:
    if len(capabilities) == 1:
        return dict(capabilities[0].target)
    return {
        "capabilities": [
            {"id": use.spec.id, "target": dict(use.target)}
            for use in capabilities
        ]
    }


def _canonical(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _canonical(item) for key, item in sorted(value.items(), key=lambda item: str(item[0]))}
    if isinstance(value, (list, tuple)):
        return [_canonical(item) for item in value]
    if isinstance(value, set):
        return sorted((_canonical(item) for item in value), key=repr)
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


__all__ = [
    "CAPABILITY_DEFINITIONS",
    "ApprovalGrant",
    "ApprovalRequirement",
    "CapabilitySpec",
    "CapabilityUse",
    "PolicyDecision",
    "PolicyEngine",
    "PolicyRequest",
    "PolicyRule",
    "capability_spec",
]
