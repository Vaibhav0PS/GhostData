"""Step representation, validation, sorting, and serialization for audit outputs."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional, Sequence


class StepValidationError(ValueError):
    """Raised when an audit step violates contract rules."""


ALLOWED_PHASES = ("FINDING", "REMEDIATION", "VERIFICATION")

ALLOWED_OPERATIONS: Dict[str, Dict[str, str]] = {
    "FINDING": {
        "REPORT_REMAINING_RECORD": "PRESENT",
        "REPORT_EXPOSED_PII": "PRESENT",
        "REPORT_ACTIVE_DATA_FLOW": "ACTIVE",
        "REPORT_RESTORE_RISK": "ACTIVE",
    },
    "REMEDIATION": {
        "DISABLE_DATA_FLOW": "DISABLED",
        "BLOCK_RESTORE": "BLOCKED",
        "DELETE_RECORD": "ABSENT",
        "REDACT_RECORD": "REDACTED",
        "ANONYMIZE_RECORD": "ANONYMIZED",
    },
    "VERIFICATION": {
        "VERIFY_RECORD_ABSENT": "ABSENT",
        "VERIFY_RECORD_PRESENT": "PRESENT",
        "VERIFY_RECORD_REDACTED": "REDACTED",
        "VERIFY_RECORD_ANONYMIZED": "ANONYMIZED",
        "VERIFY_DATA_FLOW_DISABLED": "DISABLED",
        "VERIFY_RESTORE_BLOCKED": "BLOCKED",
    },
}

PHASE_ORDER = {phase: idx for idx, phase in enumerate(ALLOWED_PHASES)}

OPERATION_ORDER: Dict[str, Dict[str, int]] = {
    phase: {op: idx for idx, op in enumerate(ops.keys())}
    for phase, ops in ALLOWED_OPERATIONS.items()
}


@dataclass(frozen=True)
class Step:
    """Represents a single atomic audit step."""

    step_no: int
    phase: str
    system_id: str
    resource_id: str
    operation: str
    state: str
    evidence_id: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "step_no": self.step_no,
            "phase": self.phase,
            "system_id": self.system_id,
            "resource_id": self.resource_id,
            "operation": self.operation,
            "state": self.state,
            "evidence_id": self.evidence_id,
        }

    def validate(self, is_complete_case: Optional[bool] = None) -> None:
        """Validates this step against the official contract."""
        if self.phase not in ALLOWED_PHASES:
            raise StepValidationError(f"Invalid phase: '{self.phase}'. Must be one of {ALLOWED_PHASES}")

        allowed_ops = ALLOWED_OPERATIONS[self.phase]
        if self.operation not in allowed_ops:
            raise StepValidationError(
                f"Invalid operation '{self.operation}' for phase '{self.phase}'. Allowed: {list(allowed_ops.keys())}"
            )

        expected_state = allowed_ops[self.operation]
        if self.state != expected_state:
            raise StepValidationError(
                f"Invalid state '{self.state}' for operation '{self.operation}'. Expected: '{expected_state}'"
            )

        if not self.system_id or not self.resource_id:
            raise StepValidationError("system_id and resource_id must be non-empty strings.")

        if self.step_no < 1:
            raise StepValidationError(f"step_no must be >= 1, got {self.step_no}")

        # Evidence ID rules
        if self.phase == "FINDING":
            if not self.evidence_id:
                raise StepValidationError("FINDING steps must cite a non-empty evidence_id.")
        elif self.phase == "REMEDIATION":
            if self.evidence_id != "":
                raise StepValidationError(
                    f"REMEDIATION steps must have empty evidence_id (''), got '{self.evidence_id}'"
                )
        elif self.phase == "VERIFICATION":
            if is_complete_case is True:
                if not self.evidence_id:
                    raise StepValidationError("VERIFICATION steps for COMPLETE cases must cite a non-empty evidence_id.")
            elif is_complete_case is False:
                if self.evidence_id != "":
                    raise StepValidationError(
                        f"VERIFICATION steps for INCOMPLETE cases must have empty evidence_id (''), got '{self.evidence_id}'"
                    )


class StepBuilder:
    """Collects and organizes findings, remediation actions, and verification checks."""

    def __init__(self, is_complete_case: bool = False) -> None:
        self.is_complete_case = is_complete_case
        self._findings: List[Dict[str, str]] = []
        self._remediations: List[Dict[str, str]] = []
        self._verifications: List[Dict[str, str]] = []

    def add_finding(
        self,
        system_id: str,
        resource_id: str,
        operation: str,
        evidence_id: str,
    ) -> StepBuilder:
        """Adds a finding step."""
        allowed_ops = ALLOWED_OPERATIONS["FINDING"]
        if operation not in allowed_ops:
            raise StepValidationError(f"Invalid finding operation: '{operation}'")
        if not evidence_id:
            raise StepValidationError("Finding must cite an evidence_id.")

        self._findings.append({
            "phase": "FINDING",
            "system_id": system_id.strip(),
            "resource_id": resource_id.strip(),
            "operation": operation,
            "state": allowed_ops[operation],
            "evidence_id": evidence_id.strip(),
        })
        return self

    def add_remediation(
        self,
        system_id: str,
        resource_id: str,
        operation: str,
    ) -> StepBuilder:
        """Adds a remediation action with empty evidence_id."""
        allowed_ops = ALLOWED_OPERATIONS["REMEDIATION"]
        if operation not in allowed_ops:
            raise StepValidationError(f"Invalid remediation operation: '{operation}'")

        self._remediations.append({
            "phase": "REMEDIATION",
            "system_id": system_id.strip(),
            "resource_id": resource_id.strip(),
            "operation": operation,
            "state": allowed_ops[operation],
            "evidence_id": "",
        })
        return self

    def add_verification(
        self,
        system_id: str,
        resource_id: str,
        operation: str,
        evidence_id: str = "",
    ) -> StepBuilder:
        """Adds a verification check."""
        allowed_ops = ALLOWED_OPERATIONS["VERIFICATION"]
        if operation not in allowed_ops:
            raise StepValidationError(f"Invalid verification operation: '{operation}'")

        ev_id = evidence_id.strip() if self.is_complete_case else ""
        self._verifications.append({
            "phase": "VERIFICATION",
            "system_id": system_id.strip(),
            "resource_id": resource_id.strip(),
            "operation": operation,
            "state": allowed_ops[operation],
            "evidence_id": ev_id,
        })
        return self

    def build(self) -> List[Step]:
        """Sorts steps according to official contract and numbers them consecutively."""
        raw_steps: List[Dict[str, str]] = []

        if self.is_complete_case:
            # COMPLETE cases contain only verification checks
            raw_steps.extend(self._verifications)
        else:
            raw_steps.extend(self._findings)
            raw_steps.extend(self._remediations)
            raw_steps.extend(self._verifications)

        def sort_key(s: Dict[str, str]) -> Any:
            phase = s["phase"]
            p_rank = PHASE_ORDER[phase]
            op_rank = OPERATION_ORDER[phase][s["operation"]]
            return (p_rank, op_rank, s["system_id"], s["resource_id"])

        sorted_raw = sorted(raw_steps, key=sort_key)

        steps: List[Step] = []
        for idx, item in enumerate(sorted_raw, start=1):
            step = Step(
                step_no=idx,
                phase=item["phase"],
                system_id=item["system_id"],
                resource_id=item["resource_id"],
                operation=item["operation"],
                state=item["state"],
                evidence_id=item["evidence_id"],
            )
            step.validate(is_complete_case=self.is_complete_case)
            steps.append(step)

        return steps

    def to_json(self) -> str:
        """Builds steps and serializes as compact deterministic JSON array."""
        steps = self.build()
        dict_steps = [s.to_dict() for s in steps]
        return json.dumps(dict_steps, separators=(",", ":"), sort_keys=True)
