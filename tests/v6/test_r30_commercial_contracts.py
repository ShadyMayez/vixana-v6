"""Inert G2 commercial wire-contract regression; no authority or broker imported."""
from __future__ import annotations

from dataclasses import FrozenInstanceError, asdict, replace
import unittest

from vixana_commercial.contracts import (
    CommercialCompletionReceiptV1,
    CommercialExecutionPlanV1,
    Refused,
    ResourcePolicyV1,
    RuntimeObservationV1,
    canonical,
    digest,
    strict_json,
)


def inert_plan() -> CommercialExecutionPlanV1:
    return CommercialExecutionPlanV1(
        namespace="commercial-qualification/1", deployment_id="synthetic-deployment",
        tenant_id="synthetic-tenant", run_id="synthetic-run", attempt_id="synthetic-attempt",
        operation="inert", input_handle="synthetic-handle", input_digest="a" * 64,
        recipe_id="inert-hash-v1", policy_digest="b" * 64, source_digest="c" * 64,
        image_digest="d" * 64, profile_digest="e" * 64, resources=ResourcePolicyV1())


class CommercialWireContractsTests(unittest.TestCase):
    def test_strict_json_rejects_duplicates_nonfinite_and_invalid_bytes(self):
        for raw in (b'{"a":1,"a":2}', b'{"x":NaN}', b'{"x":Infinity}',
                    b'{"x":-Infinity}', b"\xff", b"{"):
            with self.subTest(raw=raw), self.assertRaises(Refused):
                strict_json(raw)
        with self.assertRaises(Refused):
            strict_json(b"x" * 65537)

    def test_resource_bounds_and_boolean_rejection(self):
        for name, value in (("memory_bytes", True), ("pids", 0), ("threads", 5),
                            ("cpu_micros", 400001), ("deadline_seconds", 3601),
                            ("file_bytes", -1), ("memory_bytes", 1.2)):
            with self.subTest(name=name, value=value), self.assertRaises(Refused):
                ResourcePolicyV1(**{name: value})
        with self.assertRaises(Refused):
            ResourcePolicyV1(memory_bytes=100, scratch_bytes=101)
        with self.assertRaises(Refused):
            ResourcePolicyV1(output_bytes=100, file_bytes=101)

    def test_inert_plan_roundtrip_identity_and_immutability(self):
        plan = inert_plan()
        self.assertEqual(CommercialExecutionPlanV1.parse(strict_json(canonical(plan))), plan)
        self.assertEqual(plan.digest, digest(plan))
        self.assertEqual(plan.digest, inert_plan().digest)
        with self.assertRaises(FrozenInstanceError):
            plan.resources.threads = 1

    def test_plan_identity_and_unknown_field_refusal(self):
        plan = inert_plan()
        for field, value in (("input_handle", "../../root"), ("image_digest", "latest"),
                             ("namespace", "historical"), ("operation", "shell"),
                             ("recipe_id", "$(id)"), ("schema", "v0")):
            with self.subTest(field=field), self.assertRaises(Refused):
                replace(plan, **{field: value})
        for field in ("shell", "environment", "host_path", "devices", "volumes", "runtime_flags"):
            body = asdict(plan)
            body[field] = "injection"
            with self.subTest(field=field), self.assertRaises(Refused):
                CommercialExecutionPlanV1.parse(body)

    def test_receipt_cannot_claim_scientific_evidence(self):
        base = dict(namespace="commercial-qualification/1", tenant_id="synthetic-tenant",
                    run_id="synthetic-run", attempt_id="synthetic-attempt",
                    plan_digest="a" * 64, grant_digest="b" * 64,
                    observation_digest="c" * 64, artifacts_digest="d" * 64,
                    completion_state="COMPLETED")
        receipt = CommercialCompletionReceiptV1(**base)
        self.assertFalse(receipt.scientific_evidence)
        with self.assertRaises(Refused):
            CommercialCompletionReceiptV1(**base, scientific_evidence=True)
        with self.assertRaises(Refused):
            CommercialCompletionReceiptV1(**base, evidence_scope="scientific")

    def test_runtime_observation_is_typed_data_only(self):
        base = dict(attempt_id="synthetic-attempt", container_id="a" * 64,
                    plan_digest="b" * 64, config_digest="c" * 64,
                    cgroup_path="/synthetic/cgroup", observed_at=1, state="gated",
                    controls_verified=False, descendants=0, exit_code=None,
                    evidence_digest="d" * 64)
        observation = RuntimeObservationV1(**base)
        self.assertFalse(observation.controls_verified)
        with self.assertRaises(Refused):
            RuntimeObservationV1(**dict(base, cgroup_path="/synthetic/../escape"))
        with self.assertRaises(Refused):
            RuntimeObservationV1(**dict(base, controls_verified=1))


if __name__ == "__main__":
    unittest.main()
