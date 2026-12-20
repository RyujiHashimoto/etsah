"""Pattern-layer information flow: labels, data_policy, and security.json."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import support  # noqa: F401
import etsahc
from etsahc import (
    DEFAULT_REGISTRY,
    analyze_security,
    app_hash,
    load_registry,
    manifest_from_dict,
    parse_app,
    validate,
    validate_manifest,
)
from support import PATTERNS, snippet


def _quiet(func, *args):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return func(*args)


def _codes(diags):
    return [d.code for d in diags]


def _manifest(name: str, **overrides):
    data = {
        "name": name,
        "version": "0.1.0",
        "intent": "do a thing",
        "slots": overrides.pop("slots", {"entity": {"type": "entity", "required": True}}),
        "effects": overrides.pop("effects", ["read(entity)"]),
        "artifacts": [{"path": "a.ts", "kind": "TS", "lines": 1, "desc": "a"}],
        "examples": [],
        "provenance": {},
    }
    data.update(overrides)
    return manifest_from_dict(data)


def _ai_task_source(effects: str, write_sink: bool = False, net_per_hour: int = 0) -> str:
    write_rule = "    sink write(Timesheet) accepts pii, internal\n" if write_sink else ""
    return snippet(
        f"""
        app demo
          stack nextjs
          entity Timesheet
            id: Id
            period_key: String @pii
            status: String @internal
          policy
            labels pii, internal
            sink emit(ast_hash) accepts internal
        {write_rule}
          custom collect_open
            why "collect"
            lines 2
          pattern ai_task Collect
            entity: Timesheet
            trigger: schedule
            schedule: 0 9 * * 1
            steps: collect_open
            effects: {effects}
            audience: internal
            spend_per_run: 0
            spend_per_period: 0
            period: weekly
            net_per_hour: {net_per_hour}
            emit_per_hour: 0
            retries: 1
            escalate_to: coordinator
            idempotency_key: period_key
            audit: ast_hash
        """
    )


class TestPolicySyntax(unittest.TestCase):
    def test_entity_field_labels(self) -> None:
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii @internal
                    name: String
                """
            )
        )
        user = app.entities[0]
        self.assertEqual(user.field_labels, {"email": ["pii", "internal"]})
        self.assertEqual(user.fields["email"], "Email")

    def test_policy_block(self) -> None:
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  policy
                    labels pii, secret
                    sink net(email) accepts pii, internal rejects secret
                    sink net(*) rejects secret
                    declassify pii in masked_email require role support, admin
                """
            )
        )
        self.assertEqual(app.policy.labels, ["pii", "secret"])
        self.assertEqual(
            app.policy.sinks["net(email)"],
            {"accepts": ["pii", "internal"], "rejects": ["secret"]},
        )
        self.assertEqual(
            app.policy.declassify,
            [{"label": "pii", "in": "masked_email", "roles": ["support", "admin"]}],
        )

    def test_bad_sink_rule_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            parse_app(
                snippet(
                    """
                    app demo
                      stack nextjs
                      policy
                        sink email accepts pii
                    """
                )
            )
        with self.assertRaises(ValueError):
            parse_app(
                snippet(
                    """
                    app demo
                      stack nextjs
                      policy
                        sink net(foo*) rejects pii
                    """
                )
            )

    def test_sink_rule_needs_accepts_or_rejects(self) -> None:
        with self.assertRaises(ValueError):
            parse_app(
                snippet(
                    """
                    app demo
                      stack nextjs
                      policy
                        sink net(email)
                    """
                )
            )

    def test_bad_declassify_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            parse_app(
                snippet(
                    """
                    app demo
                      stack nextjs
                      policy
                        declassify pii masked
                    """
                )
            )


class TestManifestPolicy(unittest.TestCase):
    def test_data_policy_round_trip(self) -> None:
        policy = {
            "labels": ["pii", "secret"],
            "sources": {"entity": ["pii"]},
            "sinks": {"net(email)": {"accepts": ["pii"]}},
            "rejects": {"net(*)": ["secret"]},
            "declassify": [{"label": "pii", "in": "masked", "roles": ["support"]}],
        }
        manifest = _manifest("demo", data_policy=policy)
        self.assertEqual(manifest.data_policy, policy)
        self.assertEqual(validate_manifest(manifest), [])

    def test_undeclared_label_in_sink_is_rejected(self) -> None:
        manifest = _manifest(
            "demo",
            data_policy={
                "labels": ["pii"],
                "sinks": {"net(email)": {"accepts": ["secret"]}},
            },
        )
        self.assertTrue(any("undeclared label" in error for error in validate_manifest(manifest)))

    def test_non_string_policy_label_is_rejected(self) -> None:
        manifest = _manifest(
            "demo",
            data_policy={"labels": ["pii"], "sources": {"entity": [["pii"]]}},
        )
        errors = validate_manifest(manifest)
        self.assertTrue(any("must be strings" in error for error in errors))

    def test_bad_sink_effect_is_rejected(self) -> None:
        manifest = _manifest(
            "demo",
            data_policy={"labels": ["pii"], "sinks": {"email": {"accepts": ["pii"]}}},
        )
        self.assertTrue(any("not a sink" in error for error in validate_manifest(manifest)))
        wildcard = _manifest(
            "demo",
            effects=["read(entity)", "net(payment)"],
            data_policy={"labels": ["pii"], "sinks": {"net(*)": {"accepts": []}}},
        )
        self.assertTrue(any("concrete target" in error for error in validate_manifest(wildcard)))

    def test_read_is_not_a_policy_sink(self) -> None:
        with self.assertRaises(ValueError):
            parse_app(
                snippet(
                    """
                    app demo
                      stack nextjs
                      policy
                        sink read(User) accepts pii
                    """
                )
            )
        manifest = _manifest(
            "demo",
            data_policy={"labels": ["pii"], "sinks": {"read(entity)": {"accepts": ["pii"]}}},
        )
        self.assertTrue(any("not a sink" in error for error in validate_manifest(manifest)))

    def test_unknown_data_policy_key_is_rejected(self) -> None:
        manifest = _manifest(
            "demo",
            data_policy={"labels": ["pii"], "sinks": {}, "rejcts": {}},
        )
        errors = validate_manifest(manifest)
        self.assertTrue(any("unknown key" in error for error in errors))
        nested = _manifest(
            "demo",
            data_policy={"labels": ["pii"], "sinks": {"net(email)": {"acceps": ["pii"]}}},
        )
        nested_errors = validate_manifest(nested)
        self.assertTrue(any("unknown key 'acceps'" in error for error in nested_errors))

    def test_data_policy_must_cover_non_read_effects(self) -> None:
        manifest = _manifest(
            "demo",
            effects=["read(entity)", "net(payment)"],
            data_policy={"labels": ["pii"], "sources": {}, "sinks": {}, "rejects": {}},
        )
        errors = validate_manifest(manifest)
        self.assertTrue(any("does not cover effect 'net(payment)'" in error for error in errors))

    def test_data_policy_wildcard_reject_does_not_cover_effect(self) -> None:
        manifest = _manifest(
            "demo",
            effects=["read(entity)", "net(payment)"],
            data_policy={
                "labels": ["secret"],
                "sources": {},
                "sinks": {},
                "rejects": {"net(*)": ["secret"]},
            },
        )
        errors = validate_manifest(manifest)
        self.assertTrue(any("does not cover effect 'net(payment)'" in error for error in errors))

    def test_malformed_data_policy_is_reported(self) -> None:
        cases = [
            ([], "must be an object"),
            ({"labels": ["pii"], "rejects": []}, "rejects must be an object"),
            (
                {
                    "labels": ["pii"],
                    "declassify": [
                        {"label": "pii", "in": "masked", "roles": ["admin"], "extra": 1}
                    ],
                },
                "unknown key 'extra'",
            ),
            (
                {"labels": ["pii"], "sinks": {"net(email)": {}}},
                "needs an accepts list",
            ),
            (
                {"labels": ["pii"], "sinks": {"net(foo*)": {"accepts": []}}},
                "concrete target",
            ),
            (
                {"labels": ["pii"], "rejects": {"net(foo*)": ["pii"]}},
                "malformed wildcard",
            ),
        ]
        for policy, expected in cases:
            with self.subTest(policy=policy):
                errors = validate_manifest(_manifest("demo", data_policy=policy))
                self.assertTrue(any(expected in error for error in errors), errors)

    def test_index_summarizes_policy(self) -> None:
        manifest = _manifest(
            "demo",
            data_policy={"labels": ["pii"], "sinks": {"net(email)": {"accepts": ["pii"]}}},
        )
        index = manifest.to_index()
        self.assertEqual(index["data_policy"], {"labels": ["pii"], "sinks": ["net(email)"]})


    def test_required_entity_slot_must_be_a_source(self) -> None:
        manifest = _manifest(
            "demo",
            slots={
                "entity": {"type": "entity", "required": True},
                "record": {"type": "entity", "required": True},
            },
            effects=["read(entity)", "read(records)"],
            data_policy={
                "labels": ["pii", "internal"],
                "sources": {"entity": ["pii", "internal"]},
                "sinks": {},
            },
        )
        errors = validate_manifest(manifest)
        self.assertTrue(
            any("missing required entity slot 'record'" in error for error in errors),
            errors,
        )

class TestPolicyMerge(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = load_registry(DEFAULT_REGISTRY)

    def test_safe_example_has_flows_and_guarantees(self) -> None:
        app = parse_app((PATTERNS / "examples" / "data_policy.etsah").read_text(encoding="utf-8"))
        diags = validate(app, self.registry)
        self.assertEqual([d for d in diags if d.severity == "error"], [])
        security = analyze_security(app, self.registry)
        self.assertTrue(security.checked)
        self.assertEqual(security.labels, ["internal", "pii", "secret"])
        self.assertEqual(len(security.flows), 2)
        self.assertIn("no pii to emit(audit)", security.guarantees)
        self.assertIn("no secret to net(*)", security.guarantees)
        self.assertTrue(any("custom reimburse" in item for item in security.unresolved))

    def test_leak_example_fails_closed(self) -> None:
        app = parse_app(
            (PATTERNS / "examples" / "data_policy_leak.etsah").read_text(encoding="utf-8")
        )
        diags = validate(app, self.registry)
        errors = [d for d in diags if d.severity == "error"]
        self.assertEqual(_codes(errors), ["E-POLICY"])
        self.assertIn("notify(manager)", errors[0].message)

    def test_pattern_without_data_policy_fails_closed(self) -> None:
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  pattern csv_export Users
                    entity: User
                    columns: [email]
                """
            )
        )
        codes = _codes(validate(app, self.registry))
        self.assertIn("E-POLICY", codes)

    def test_unlabeled_app_skips_policy_checks(self) -> None:
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email
                  pattern notify
                    channel: email
                """
            )
        )
        security = analyze_security(app, self.registry)
        self.assertFalse(security.checked)
        self.assertEqual(security.labels, [])
        self.assertEqual(security.unresolved, [])
        self.assertEqual(security.guarantees, ["no labeled data is declared"])
        self.assertEqual(_codes(validate(app, self.registry)), [])

    def test_labels_follow_entity_references(self) -> None:
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity Employee
                    id: Id
                    email: Email @pii
                  entity Expense
                    id: Id
                    applicant: Employee
                    note: String @internal
                  pattern crud Expenses
                    entity: Expense
                """
            )
        )
        security = analyze_security(app, self.registry)
        self.assertEqual(security.flows[0]["labels"], ["internal", "pii"])

    def test_missing_app_sink_rule_is_an_error(self) -> None:
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  policy
                    labels pii, internal
                    sink net(*) rejects secret
                  pattern notify
                    channel: email
                """
            )
        )
        errors = [d for d in validate(app, self.registry) if d.severity == "error"]
        self.assertTrue(errors)
        self.assertTrue(any("does not accept" in error.message for error in errors))

    def test_wildcard_accepts_policy(self) -> None:
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  policy
                    labels pii, internal
                    sink net(*) accepts pii, internal
                  pattern notify
                    channel: email
                """
            )
        )
        self.assertEqual(
            [d for d in validate(app, self.registry) if d.severity == "error"], []
        )

    def test_exact_accepts_replaces_wildcard_accepts(self) -> None:
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  policy
                    labels pii, internal
                    sink net(*) accepts pii, internal
                    sink net(email) accepts internal
                  pattern notify
                    channel: email
                """
            )
        )
        errors = [d for d in validate(app, self.registry) if d.severity == "error"]
        self.assertTrue(any("does not accept" in error.message for error in errors))
        security = analyze_security(app, self.registry)
        self.assertEqual(security.sinks["net(email)"]["accepts"], ["internal"])

    def test_exact_rejects_only_keeps_wildcard_accepts(self) -> None:
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                    department: String @internal
                    token: String @secret
                  policy
                    labels pii, internal, secret
                    sink net(*) accepts pii, internal
                    sink net(email) rejects secret
                  pattern notify
                    channel: email
                """
            )
        )
        self.assertEqual(
            [d for d in validate(app, self.registry) if d.severity == "error"], []
        )
        security = analyze_security(app, self.registry)
        self.assertEqual(
            security.sinks["net(email)"],
            {"accepts": ["internal", "pii"], "rejects": ["secret"]},
        )

    def test_report_sinks_use_pattern_intersection(self) -> None:
        policy = {
            "labels": ["pii"],
            "sources": {"entity": ["pii"]},
            "sinks": {"net(email)": {"accepts": ["pii"]}},
            "rejects": {},
        }
        registry = dict(self.registry)
        registry["ping"] = _manifest(
            "ping",
            effects=["read(entity)", "net(email)"],
            data_policy=policy,
        )
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  policy
                    labels pii, internal
                    sink net(email) accepts pii, internal
                  pattern ping Users
                    entity: User
                """
            )
        )
        self.assertEqual([d for d in validate(app, registry) if d.severity == "error"], [])
        security = analyze_security(app, registry)
        self.assertEqual(security.sinks["net(email)"], {"accepts": ["pii"], "rejects": []})

    def test_app_accepts_prevent_false_guarantee(self) -> None:
        policy = {
            "labels": ["pii", "internal"],
            "sources": {"entity": ["pii"]},
            "sinks": {"net(email)": {"accepts": ["internal"]}},
        }
        registry = dict(self.registry)
        registry["ping"] = _manifest(
            "ping",
            effects=["read(entity)", "net(email)"],
            data_policy=policy,
        )
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  policy
                    labels pii, internal
                    sink net(email) accepts pii, internal
                  pattern ping Users
                    entity: User
                """
            )
        )
        self.assertEqual([d for d in validate(app, registry) if d.severity == "error"], [])
        security = analyze_security(app, registry)
        self.assertEqual(security.sinks["net(email)"]["accepts"], ["internal"])
        self.assertNotIn("no pii to net(email)", security.guarantees)

    def test_source_field_typo_is_an_error(self) -> None:
        policy = {
            "labels": ["pii"],
            "sources": {"entity.nope": ["pii"]},
            "sinks": {},
        }
        registry = dict(self.registry)
        registry["ping"] = _manifest("ping", data_policy=policy)
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  pattern ping Users
                    entity: User
                """
            )
        )
        errors = [d for d in validate(app, registry) if d.severity == "error"]
        self.assertTrue(any("unknown field 'nope'" in error.message for error in errors), errors)

    def test_ai_task_dynamic_write_is_in_flow(self) -> None:
        app = parse_app(_ai_task_source("read, write", write_sink=True))
        diags = validate(app, self.registry)
        self.assertEqual([d for d in diags if d.severity == "error"], [])
        security = analyze_security(app, self.registry)
        flow = security.flows[0]
        self.assertIn("write(Timesheet)", flow["sinks"])
        self.assertIn("emit(ast_hash)", flow["sinks"])
        self.assertEqual(
            security.sinks["write(Timesheet)"],
            {"accepts": ["internal", "pii"], "rejects": []},
        )
        self.assertNotIn("no pii to write(Timesheet)", security.guarantees)

    def test_ai_task_read_only_does_not_need_write_sink(self) -> None:
        app = parse_app(_ai_task_source("read"))
        diags = validate(app, self.registry)
        self.assertEqual([d for d in diags if d.severity == "error"], [])
        security = analyze_security(app, self.registry)
        self.assertNotIn("write(Timesheet)", security.flows[0]["sinks"])
        self.assertNotIn("write(Timesheet)", security.sinks)

    def test_ai_task_dynamic_net_without_sink_is_an_error(self) -> None:
        app = parse_app(_ai_task_source("read, net", net_per_hour=10))
        errors = [d for d in validate(app, self.registry) if d.severity == "error"]
        self.assertTrue(
            any("no net(...) sink rule" in error.message for error in errors), errors
        )

    def test_no_blanket_guarantee_when_flow_has_no_labels(self) -> None:
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                    department: String @internal
                  policy
                    labels pii, internal
                    sink net(email) accepts pii, internal
                  pattern notify
                    channel: email
                """
            )
        )
        diags = validate(app, self.registry)
        self.assertEqual([d for d in diags if d.severity == "error"], [])
        security = analyze_security(app, self.registry)
        self.assertEqual(security.guarantees, [])

    def test_reject_conflict_is_an_error(self) -> None:
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @secret
                  policy
                    labels secret
                    sink net(*) accepts secret rejects secret
                  pattern notify
                    channel: email
                """
            )
        )
        errors = [d for d in validate(app, self.registry) if d.severity == "error"]
        self.assertTrue(any("accepts and rejects" in error.message for error in errors))

    def test_wildcard_reject_cannot_be_overridden(self) -> None:
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    token: String @secret
                  policy
                    labels secret
                    sink net(email) accepts secret
                    sink net(*) rejects secret
                """
            )
        )
        errors = [d for d in validate(app, self.registry) if d.severity == "error"]
        self.assertTrue(any("accepts and rejects" in error.message for error in errors))
        self.assertIn("net(email)", " ".join(error.message for error in errors))

    def test_unknown_policy_label_is_an_error(self) -> None:
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  policy
                    labels pii
                    sink net(email) accepts secret
                """
            )
        )
        errors = [d for d in validate(app, self.registry) if d.severity == "error"]
        self.assertTrue(any("not declared" in error.message for error in errors))

    def test_declassify_requires_app_permission(self) -> None:
        policy = {
            "labels": ["pii"],
            "sources": {"entity": ["pii"]},
            "sinks": {"net(email)": {"accepts": ["pii"]}},
            "declassify": [{"label": "pii", "in": "masked", "roles": ["support"]}],
        }
        registry = dict(self.registry)
        registry["mask"] = _manifest("mask", data_policy=policy)
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  policy
                    labels pii
                    sink net(email) accepts pii
                  pattern mask Users
                    entity: User
                """
            )
        )
        codes = _codes(validate(app, registry))
        self.assertIn("E-POLICY", codes)

    def test_declassify_matches_label_scope_and_role(self) -> None:
        policy = {
            "labels": ["pii"],
            "sources": {"entity": ["pii"]},
            "sinks": {"net(email)": {"accepts": ["pii"]}},
            "declassify": [{"label": "pii", "in": "masked", "roles": ["support"]}],
        }
        registry = dict(self.registry)
        registry["mask"] = _manifest("mask", data_policy=policy)
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  policy
                    labels pii
                    sink net(email) accepts pii
                    declassify pii in masked require role support
                  pattern mask Users
                    entity: User
                """
            )
        )
        self.assertEqual([d for d in validate(app, registry) if d.severity == "error"], [])
        security = analyze_security(app, registry)
        self.assertEqual(
            security.declassify,
            [{"label": "pii", "in": "masked", "roles": ["support"]}],
        )

    def test_declassify_merges_only_roles_allowed_by_app(self) -> None:
        policy = {
            "labels": ["pii"],
            "sources": {"entity": ["pii"]},
            "sinks": {},
            "declassify": [{"label": "pii", "in": "masked", "roles": ["support", "admin"]}],
        }
        registry = dict(self.registry)
        registry["mask"] = _manifest("mask", data_policy=policy)
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  policy
                    labels pii
                    declassify pii in masked require role support
                  pattern mask Users
                    entity: User
                """
            )
        )
        self.assertEqual([d for d in validate(app, registry) if d.severity == "error"], [])
        security = analyze_security(app, registry)
        self.assertEqual(
            security.declassify,
            [{"label": "pii", "in": "masked", "roles": ["support"]}],
        )
    def test_declassify_rejects_disjoint_roles(self) -> None:
        policy = {
            "labels": ["pii"],
            "sources": {"entity": ["pii"]},
            "sinks": {},
            "declassify": [{"label": "pii", "in": "masked", "roles": ["finance"]}],
        }
        registry = dict(self.registry)
        registry["mask"] = _manifest("mask", data_policy=policy)
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  policy
                    labels pii
                    declassify pii in masked require role support
                  pattern mask Users
                    entity: User
                """
            )
        )
        errors = [d for d in validate(app, registry) if d.severity == "error"]
        self.assertTrue(any("does not allow" in error.message for error in errors))
    def test_app_declassify_role_must_be_in_auth_roles(self) -> None:
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  policy
                    labels pii
                    declassify pii in masked require role support
                  pattern auth
                    provider: clerk
                    roles: employee, manager
                """
            )
        )
        errors = [d for d in validate(app, self.registry) if d.severity == "error"]
        self.assertTrue(any("auth.roles" in error.message for error in errors))
        self.assertTrue(any("support" in error.message for error in errors))

    def test_app_declassify_role_passes_when_auth_declares_it(self) -> None:
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  policy
                    labels pii
                    declassify pii in masked require role support
                  pattern auth
                    provider: clerk
                    roles: employee, manager, support
                """
            )
        )
        self.assertEqual([d for d in validate(app, self.registry) if d.severity == "error"], [])

    def test_pattern_declassify_role_must_be_in_auth_roles(self) -> None:
        policy = {
            "labels": ["pii"],
            "sources": {"entity": ["pii"]},
            "sinks": {"net(email)": {"accepts": ["pii"]}},
            "declassify": [{"label": "pii", "in": "masked", "roles": ["support"]}],
        }
        registry = dict(self.registry)
        registry["mask"] = _manifest("mask", data_policy=policy)
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  policy
                    labels pii
                    sink net(email) accepts pii
                  pattern auth
                    provider: clerk
                    roles: employee, manager
                  pattern mask Users
                    entity: User
                """
            )
        )
        errors = [d for d in validate(app, registry) if d.severity == "error"]
        self.assertTrue(any("pattern mask" in error.message for error in errors))
        self.assertTrue(any("auth.roles" in error.message for error in errors))

    def test_pattern_declassify_role_passes_when_auth_declares_it(self) -> None:
        policy = {
            "labels": ["pii"],
            "sources": {"entity": ["pii"]},
            "sinks": {"net(email)": {"accepts": ["pii"]}},
            "declassify": [{"label": "pii", "in": "masked", "roles": ["support"]}],
        }
        registry = dict(self.registry)
        registry["mask"] = _manifest("mask", data_policy=policy)
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  policy
                    labels pii
                    sink net(email) accepts pii
                    declassify pii in masked require role support
                  pattern auth
                    provider: clerk
                    roles: employee, manager, support
                  pattern mask Users
                    entity: User
                """
            )
        )
        self.assertEqual([d for d in validate(app, registry) if d.severity == "error"], [])

    def test_role_check_is_skipped_without_auth_roles(self) -> None:
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  policy
                    labels pii
                    declassify pii in masked require role support
                  pattern auth
                    provider: clerk
                """
            )
        )
        self.assertEqual([d for d in validate(app, self.registry) if d.severity == "error"], [])

    def test_hash_is_stable_and_sensitive(self) -> None:
        one = parse_app("app demo\n  stack nextjs\n  entity User\n    id: Id\n")
        two = parse_app("app demo\n  stack nextjs\n  entity User\n    id: Id\n")
        three = parse_app("app demo\n  stack nextjs\n  entity User\n    id: Id\n    email: Email @pii\n")
        self.assertEqual(app_hash(one), app_hash(two))
        self.assertNotEqual(app_hash(one), app_hash(three))
        self.assertRegex(app_hash(one), r"^[0-9a-f]{12}$")


class TestSecurityJson(unittest.TestCase):
    def test_build_writes_security_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "data_policy.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertEqual(security["schema_version"], 2)
            self.assertRegex(security["ast_hash"], r"^[0-9a-f]{12}$")
            self.assertEqual(security["labels"], ["internal", "pii", "secret"])
            self.assertEqual([flow["name"] for flow in security["flows"]], ["crud:Expenses", "approval:Expense"])
            self.assertIn("no pii to emit(audit)", security["guarantees"])
            self.assertTrue(security["verified"])
            self.assertFalse(security["complete"])
            self.assertTrue(any("custom reimburse" in item for item in security["unresolved"]))
            report = (out / "report.html").read_text(encoding="utf-8")
            self.assertIn("情報フロー", report)
            self.assertIn("notify(manager)", report)
            self.assertIn("custom reimburse", report)

    def test_failed_build_marks_security_unverified(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "data_policy_leak.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 1)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertFalse(security["verified"])
            self.assertFalse(security["complete"])
            self.assertEqual(security["guarantees"], [])
            self.assertEqual(
                security["flows"][0]["sinks"],
                ["write(approvals)", "notify(manager)", "notify(applicant)", "emit(audit)"],
            )

    def test_build_with_no_unresolved_items_is_complete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "complete.etsah"
            spec.write_text(
                snippet(
                    """
                    app complete_demo
                      stack nextjs
                      entity Customer
                        id: Id
                        email: String @pii
                      policy
                        labels pii
                        sink net(email) accepts pii
                    """
                ),
                encoding="utf-8",
            )
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(file=str(spec), registry=str(DEFAULT_REGISTRY), out=str(out)),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertEqual(security["schema_version"], 2)
            self.assertTrue(security["verified"])
            self.assertTrue(security["complete"])
            self.assertEqual(security["unresolved"], [])
            manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
            self.assertTrue(manifest["security"]["complete"])

    def test_build_with_unresolved_items_is_verified_but_not_complete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "partial.etsah"
            spec.write_text(
                snippet(
                    """
                    app partial_demo
                      stack nextjs
                      entity Customer
                        id: Id
                        email: String @pii
                      policy
                        labels pii
                        sink net(email) accepts pii
                      custom refund
                        why "refund via stripe"
                        lines 3
                    """
                ),
                encoding="utf-8",
            )
            out = Path(tmp) / "out"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(io.StringIO()):
                code = etsahc.cmd_build(
                    argparse.Namespace(file=str(spec), registry=str(DEFAULT_REGISTRY), out=str(out))
                )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["verified"])
            self.assertFalse(security["complete"])
            self.assertEqual(len(security["unresolved"]), 1)
            manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
            self.assertFalse(manifest["security"]["complete"])
            self.assertIn("verified, 1 unresolved", stdout.getvalue())
            report = (out / "report.html").read_text(encoding="utf-8")
            self.assertIn("検証済み：1 件の未解決事項", report)

    def test_build_with_no_labels_is_not_complete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "plain.etsah"
            spec.write_text(
                snippet(
                    """
                    app plain_demo
                      stack nextjs
                      entity Note
                        id: Id
                        title: String
                    """
                ),
                encoding="utf-8",
            )
            out = Path(tmp) / "out"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(io.StringIO()):
                code = etsahc.cmd_build(
                    argparse.Namespace(file=str(spec), registry=str(DEFAULT_REGISTRY), out=str(out))
                )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["verified"])
            self.assertFalse(security["complete"])
            self.assertEqual(security["unresolved"], [])
            self.assertIn("information flow: skipped (no labels declared)", stdout.getvalue())

    def test_existing_manifest_policies_are_valid(self) -> None:
        registry = load_registry(DEFAULT_REGISTRY)
        for name in (
            "crud",
            "approval",
            "approval_gate",
            "notify",
            "ai_task",
            "auth",
            "refund",
            "checkout",
            "timesheet",
            "staffing_billing",
            "assignment",
            "upload",
            "dispatch_contract",
            "overtime_agreement",
            "expense_claim",
            "contract_review",
            "invoice_payment",
            "journal_entry",
            "nda",
            "legal_hold",
            "data_subject_request",
            "tax_filing",
            "consent_management",
        ):
            self.assertIsNotNone(registry[name].data_policy, name)
            self.assertEqual(validate_manifest(registry[name]), [], name)

    def test_refund_policy_keeps_pii_out_of_payment_and_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "refund_policy.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["complete"])
            self.assertEqual(
                security["flows"][0]["sinks"],
                ["write(payments)", "net(stripe)", "emit(audit)"],
            )
            self.assertEqual(security["sinks"]["net(stripe)"]["accepts"], ["internal"])
            self.assertIn("no pii to net(stripe)", security["guarantees"])
            self.assertIn("no pii to emit(audit)", security["guarantees"])

    def test_refund_policy_requires_internal_at_the_payment_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app refund_flow
                  stack nextjs, postgres, stripe
                  entity Customer
                    id: Id
                    email: Email @pii
                  entity Order
                    id: Id
                    customer: Customer
                    total: Money @internal
                    status: String
                  policy
                    labels pii, internal
                    sink write(payments) accepts pii, internal
                    sink net(stripe) accepts pii
                    sink emit(audit) accepts internal
                  pattern refund Orders
                    entity: Order
                    payment: stripe
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires ['internal'] at net(stripe)" in error.message for error in errors),
            errors,
        )

    def test_expense_claim_policy_keeps_pii_out_of_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "expense_claim_policy.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["complete"])
            self.assertEqual(
                security["flows"][0]["sinks"],
                [
                    "write(expenses)",
                    "notify(finance_manager)",
                    "notify(employee)",
                    "emit(audit)",
                ],
            )
            self.assertEqual(security["sinks"]["emit(audit)"]["accepts"], ["internal"])
            self.assertIn("no pii to emit(audit)", security["guarantees"])

    def test_expense_claim_policy_requires_internal_at_the_audit_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app expense_claim_leak
                  stack nextjs, postgres
                  entity Employee
                    id: Id
                    name: String @pii
                  entity ExpenseClaim
                    id: Id
                    applicant: Employee
                    amount: Money @internal
                    status: String
                    receipt_url: String @pii
                  policy
                    labels pii, internal
                    sink write(expenses) accepts pii, internal
                    sink notify(finance_manager) accepts pii, internal
                    sink notify(employee) accepts pii, internal
                    sink emit(audit) accepts pii
                  pattern expense_claim ExpenseClaim
                    entity: ExpenseClaim
                    applicant: employee
                    approver: finance_manager
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires ['internal'] at emit(audit)" in error.message for error in errors),
            errors,
        )

    def test_expense_claim_requires_a_concrete_approver(self) -> None:
        app = parse_app(
            snippet(
                """
                app expense_claim_bad_role
                  stack nextjs, postgres
                  entity ExpenseClaim
                    id: Id
                    amount: Money
                    status: String
                    receipt_url: String
                  pattern expense_claim ExpenseClaim
                    entity: ExpenseClaim
                    applicant: employee
                    approver: *
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("must name a concrete role" in error.message for error in errors),
            errors,
        )

    def test_contract_review_policy_keeps_privileged_out_of_owner_and_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "contract_review_policy.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["complete"])
            self.assertEqual(
                security["flows"][0]["sinks"],
                [
                    "write(reviews)",
                    "notify(legal)",
                    "notify(contract_owner)",
                    "emit(audit)",
                ],
            )
            self.assertEqual(
                security["sinks"]["notify(contract_owner)"]["accepts"],
                ["internal", "pii"],
            )
            self.assertEqual(security["sinks"]["emit(audit)"]["accepts"], ["internal"])
            self.assertIn("no privileged to notify(contract_owner)", security["guarantees"])
            self.assertIn("no privileged to emit(audit)", security["guarantees"])
            self.assertIn("no privileged to net(*)", security["guarantees"])

    def test_contract_review_policy_requires_internal_at_the_audit_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app contract_review_audit_leak
                  stack nextjs, postgres
                  entity Contract
                    id: Id
                    status: String
                    version: Int
                    contact_email: String @pii
                  entity ContractReview
                    id: Id
                    review_body: String @privileged
                  policy
                    labels pii, internal, privileged
                    sink write(reviews) accepts privileged, pii, internal
                    sink notify(legal) accepts privileged, pii, internal
                    sink notify(contract_owner) accepts pii, internal
                    sink emit(audit) accepts privileged
                  pattern contract_review Contract
                    entity: Contract
                    review: ContractReview
                    reviewer: legal_reviewer
                    owner: contract_owner
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any(
                "requires ['internal'] at emit(audit)" in error.message
                for error in errors
            ),
            errors,
        )

    def test_contract_review_requires_the_review_entity(self) -> None:
        app = parse_app(
            snippet(
                """
                app contract_review_missing_review
                  stack nextjs, postgres
                  entity Contract
                    id: Id
                    status: String
                    version: Int
                  pattern contract_review Contract
                    entity: Contract
                    reviewer: legal_reviewer
                    owner: contract_owner
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(any("review" in error.message for error in errors), errors)

    def test_contract_review_requires_a_concrete_reviewer(self) -> None:
        app = parse_app(
            snippet(
                """
                app contract_review_bad_role
                  stack nextjs, postgres
                  entity Contract
                    id: Id
                    status: String
                    version: Int
                  entity ContractReview
                    id: Id
                  pattern contract_review Contract
                    entity: Contract
                    review: ContractReview
                    reviewer: *
                    owner: contract_owner
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("must name a concrete role" in error.message for error in errors),
            errors,
        )

    def test_invoice_payment_policy_keeps_pii_out_of_network_and_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "invoice_payment_policy.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["complete"])
            self.assertEqual(
                set(security["flows"][0]["sinks"]),
                {
                    "write(invoices)",
                    "write(payments)",
                    "net(bank)",
                    "spend(bank)",
                    "notify(finance_manager)",
                    "notify(employee)",
                    "emit(audit)",
                },
            )
            self.assertEqual(security["sinks"]["write(payments)"]["accepts"], ["internal"])
            self.assertEqual(security["sinks"]["net(bank)"]["accepts"], ["internal"])
            self.assertEqual(security["sinks"]["spend(bank)"]["accepts"], ["internal"])
            self.assertEqual(security["sinks"]["emit(audit)"]["accepts"], ["internal"])
            self.assertIn("no pii to net(bank)", security["guarantees"])
            self.assertIn("no pii to spend(bank)", security["guarantees"])
            self.assertIn("no pii to write(payments)", security["guarantees"])
            self.assertIn("no pii to emit(audit)", security["guarantees"])
            self.assertIn("no pii to net(*)", security["guarantees"])

    def test_invoice_payment_policy_requires_internal_at_the_network_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app invoice_payment_net_leak
                  stack nextjs, postgres
                  entity Invoice
                    id: Id
                    amount: Money @internal
                    status: String
                    due_date: Date
                    description: String @pii
                  entity Payment
                    id: Id
                    amount: Money @internal
                    status: String
                  policy
                    labels pii, internal
                    sink write(invoices) accepts pii, internal
                    sink write(payments) accepts internal
                    sink net(bank) accepts pii
                    sink spend(bank) accepts internal
                    sink notify(finance_manager) accepts pii, internal
                    sink notify(employee) accepts pii, internal
                    sink emit(audit) accepts internal
                  pattern invoice_payment Invoice
                    entity: Invoice
                    payment: Payment
                    requester: employee
                    approver: finance_manager
                    payer: payment_operator
                    network: bank
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires ['internal'] at net(bank)" in error.message for error in errors),
            errors,
        )

    def test_invoice_payment_policy_requires_internal_at_the_audit_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app invoice_payment_audit_leak
                  stack nextjs, postgres
                  entity Invoice
                    id: Id
                    amount: Money @internal
                    status: String
                    due_date: Date
                    description: String @pii
                  entity Payment
                    id: Id
                    amount: Money @internal
                    status: String
                  policy
                    labels pii, internal
                    sink write(invoices) accepts pii, internal
                    sink write(payments) accepts internal
                    sink net(bank) accepts internal
                    sink spend(bank) accepts internal
                    sink notify(finance_manager) accepts pii, internal
                    sink notify(employee) accepts pii, internal
                    sink emit(audit) accepts pii
                  pattern invoice_payment Invoice
                    entity: Invoice
                    payment: Payment
                    requester: employee
                    approver: finance_manager
                    payer: payment_operator
                    network: bank
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires ['internal'] at emit(audit)" in error.message for error in errors),
            errors,
        )

    def test_invoice_payment_requires_the_payment_entity(self) -> None:
        app = parse_app(
            snippet(
                """
                app invoice_payment_missing_payment
                  stack nextjs, postgres
                  entity Invoice
                    id: Id
                    amount: Money
                    status: String
                    due_date: Date
                  pattern invoice_payment Invoice
                    entity: Invoice
                    requester: employee
                    approver: finance_manager
                    payer: payment_operator
                    network: bank
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires slot 'payment'" in error.message for error in errors),
            errors,
        )

    def test_invoice_payment_requires_a_concrete_approver(self) -> None:
        app = parse_app(
            snippet(
                """
                app invoice_payment_bad_role
                  stack nextjs, postgres
                  entity Invoice
                    id: Id
                    amount: Money
                    status: String
                    due_date: Date
                  entity Payment
                    id: Id
                  pattern invoice_payment Invoice
                    entity: Invoice
                    payment: Payment
                    requester: employee
                    approver: *
                    payer: payment_operator
                    network: bank
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("must name a concrete role" in error.message for error in errors),
            errors,
        )

    def test_invoice_payment_rejects_a_negative_max_amount(self) -> None:
        app = parse_app(
            snippet(
                """
                app invoice_payment_negative_limit
                  stack nextjs, postgres
                  entity Invoice
                    id: Id
                    amount: Money
                    status: String
                    due_date: Date
                  entity Payment
                    id: Id
                  pattern invoice_payment Invoice
                    entity: Invoice
                    payment: Payment
                    requester: employee
                    approver: finance_manager
                    payer: payment_operator
                    network: bank
                    max_amount: -1
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("slot max_amount must be a rate" in error.message for error in errors),
            errors,
        )

    def test_journal_entry_policy_keeps_pii_out_of_lines_and_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "journal_entry_policy.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["complete"])
            self.assertEqual(
                set(security["flows"][0]["sinks"]),
                {
                    "write(journals)",
                    "write(lines)",
                    "notify(controller)",
                    "notify(accountant)",
                    "emit(audit)",
                },
            )
            self.assertEqual(security["sinks"]["write(lines)"]["accepts"], ["internal"])
            self.assertEqual(security["sinks"]["emit(audit)"]["accepts"], ["internal"])
            self.assertIn("no pii to write(lines)", security["guarantees"])
            self.assertIn("no pii to emit(audit)", security["guarantees"])
            self.assertIn("no pii to net(*)", security["guarantees"])

    def test_journal_entry_policy_requires_internal_at_the_line_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app journal_entry_line_leak
                  stack nextjs, postgres
                  entity Account
                    id: Id
                    code: String @internal
                  entity JournalEntry
                    id: Id
                    entry_date: Date
                    period: String
                    status: String
                    description: String @pii
                  entity JournalLine
                    id: Id
                    debit: Money @internal
                    credit: Money @internal
                  policy
                    labels pii, internal
                    sink write(journals) accepts pii, internal
                    sink write(lines) accepts pii
                    sink notify(controller) accepts pii, internal
                    sink notify(accountant) accepts pii, internal
                    sink emit(audit) accepts internal
                  pattern journal_entry JournalEntry
                    entity: JournalEntry
                    line: JournalLine
                    account: Account
                    requester: accountant
                    approver: controller
                    period: 2026-12
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires ['internal'] at write(lines)" in error.message for error in errors),
            errors,
        )

    def test_journal_entry_policy_requires_internal_at_the_audit_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app journal_entry_audit_leak
                  stack nextjs, postgres
                  entity Account
                    id: Id
                    code: String @internal
                  entity JournalEntry
                    id: Id
                    entry_date: Date
                    period: String
                    status: String
                    description: String @pii
                  entity JournalLine
                    id: Id
                    debit: Money @internal
                    credit: Money @internal
                  policy
                    labels pii, internal
                    sink write(journals) accepts pii, internal
                    sink write(lines) accepts internal
                    sink notify(controller) accepts pii, internal
                    sink notify(accountant) accepts pii, internal
                    sink emit(audit) accepts pii
                  pattern journal_entry JournalEntry
                    entity: JournalEntry
                    line: JournalLine
                    account: Account
                    requester: accountant
                    approver: controller
                    period: 2026-12
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires ['internal'] at emit(audit)" in error.message for error in errors),
            errors,
        )

    def test_journal_entry_requires_the_line_entity(self) -> None:
        app = parse_app(
            snippet(
                """
                app journal_entry_missing_line
                  stack nextjs, postgres
                  entity Account
                    id: Id
                  entity JournalEntry
                    id: Id
                    entry_date: Date
                    period: String
                    status: String
                  pattern journal_entry JournalEntry
                    entity: JournalEntry
                    account: Account
                    requester: accountant
                    approver: controller
                    period: 2026-12
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires slot 'line'" in error.message for error in errors),
            errors,
        )

    def test_journal_entry_requires_a_concrete_approver(self) -> None:
        app = parse_app(
            snippet(
                """
                app journal_entry_bad_role
                  stack nextjs, postgres
                  entity Account
                    id: Id
                  entity JournalEntry
                    id: Id
                    entry_date: Date
                    period: String
                    status: String
                  entity JournalLine
                    id: Id
                  pattern journal_entry JournalEntry
                    entity: JournalEntry
                    line: JournalLine
                    account: Account
                    requester: accountant
                    approver: *
                    period: 2026-12
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("must name a concrete role" in error.message for error in errors),
            errors,
        )

    def test_journal_entry_requires_the_period_field(self) -> None:
        app = parse_app(
            snippet(
                """
                app journal_entry_missing_period
                  stack nextjs, postgres
                  entity Account
                    id: Id
                  entity JournalEntry
                    id: Id
                    entry_date: Date
                    status: String
                  entity JournalLine
                    id: Id
                  pattern journal_entry JournalEntry
                    entity: JournalEntry
                    line: JournalLine
                    account: Account
                    requester: accountant
                    approver: controller
                    period: 2026-12
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("needs a `period` field" in error.message for error in errors),
            errors,
        )

    def test_nda_policy_keeps_confidential_out_of_owner_and_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "nda_policy.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["complete"])
            self.assertEqual(
                set(security["flows"][0]["sinks"]),
                {
                    "write(ndas)",
                    "notify(legal_reviewer)",
                    "notify(counterparty_contact)",
                    "notify(business_owner)",
                    "emit(audit)",
                },
            )
            self.assertEqual(
                security["sinks"]["notify(business_owner)"]["accepts"],
                ["internal", "pii"],
            )
            self.assertEqual(security["sinks"]["emit(audit)"]["accepts"], ["internal"])
            self.assertIn("no confidential to notify(business_owner)", security["guarantees"])
            self.assertIn("no confidential to emit(audit)", security["guarantees"])
            self.assertIn("no confidential to net(*)", security["guarantees"])
            self.assertIn("no pii to emit(audit)", security["guarantees"])
            self.assertIn("no pii to net(*)", security["guarantees"])

    def test_nda_policy_requires_pii_at_the_owner_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app nda_owner_leak
                  stack nextjs, postgres
                  entity Counterparty
                    id: Id
                    contact_email: String @pii
                  entity NDA
                    id: Id
                    status: String
                    effective_date: Date
                    expiry_date: Date
                    scope: String
                    terms: String @confidential
                  policy
                    labels pii, internal, confidential
                    sink write(ndas) accepts confidential, pii, internal
                    sink notify(legal_reviewer) accepts confidential, pii, internal
                    sink notify(counterparty_contact) accepts confidential, pii, internal
                    sink notify(business_owner) accepts internal
                    sink emit(audit) accepts internal
                  pattern nda NDA
                    entity: NDA
                    counterparty: counterparty_contact
                    owner: business_owner
                    approver: legal_reviewer
                    term_months: 24
                    disclosure_scope: mutual
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("at notify(business_owner)" in error.message for error in errors),
            errors,
        )

    def test_nda_policy_requires_internal_at_the_audit_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app nda_audit_leak
                  stack nextjs, postgres
                  entity Counterparty
                    id: Id
                    contact_email: String @pii
                  entity NDA
                    id: Id
                    status: String
                    effective_date: Date
                    expiry_date: Date
                    scope: String
                    terms: String @confidential
                  policy
                    labels pii, internal, confidential
                    sink write(ndas) accepts confidential, pii, internal
                    sink notify(legal_reviewer) accepts confidential, pii, internal
                    sink notify(counterparty_contact) accepts confidential, pii, internal
                    sink notify(business_owner) accepts pii, internal
                    sink emit(audit) accepts confidential
                  pattern nda NDA
                    entity: NDA
                    counterparty: counterparty_contact
                    owner: business_owner
                    approver: legal_reviewer
                    term_months: 24
                    disclosure_scope: mutual
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires ['internal'] at emit(audit)" in error.message for error in errors),
            errors,
        )

    def test_nda_requires_the_counterparty_role(self) -> None:
        app = parse_app(
            snippet(
                """
                app nda_missing_counterparty
                  stack nextjs, postgres
                  entity NDA
                    id: Id
                    status: String
                    effective_date: Date
                    expiry_date: Date
                    scope: String
                  pattern nda NDA
                    entity: NDA
                    owner: business_owner
                    approver: legal_reviewer
                    term_months: 24
                    disclosure_scope: mutual
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires slot 'counterparty'" in error.message for error in errors),
            errors,
        )

    def test_nda_requires_a_concrete_approver(self) -> None:
        app = parse_app(
            snippet(
                """
                app nda_bad_role
                  stack nextjs, postgres
                  entity NDA
                    id: Id
                    status: String
                    effective_date: Date
                    expiry_date: Date
                    scope: String
                  pattern nda NDA
                    entity: NDA
                    counterparty: counterparty_contact
                    owner: business_owner
                    approver: *
                    term_months: 24
                    disclosure_scope: mutual
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("must name a concrete role" in error.message for error in errors),
            errors,
        )

    def test_nda_rejects_a_negative_term(self) -> None:
        app = parse_app(
            snippet(
                """
                app nda_negative_term
                  stack nextjs, postgres
                  entity NDA
                    id: Id
                    status: String
                    effective_date: Date
                    expiry_date: Date
                    scope: String
                  pattern nda NDA
                    entity: NDA
                    counterparty: counterparty_contact
                    owner: business_owner
                    approver: legal_reviewer
                    term_months: -1
                    disclosure_scope: mutual
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("slot term_months must be a non-negative integer" in error.message for error in errors),
            errors,
        )

    def test_legal_hold_policy_keeps_privileged_out_of_custodian_and_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "legal_hold_policy.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["complete"])
            self.assertEqual(
                set(security["flows"][0]["sinks"]),
                {
                    "write(records)",
                    "write(holds)",
                    "notify(records_custodian)",
                    "notify(legal_approver)",
                    "emit(audit)",
                },
            )
            self.assertEqual(
                security["sinks"]["notify(records_custodian)"]["accepts"],
                ["internal", "pii"],
            )
            self.assertEqual(security["sinks"]["emit(audit)"]["accepts"], ["internal"])
            self.assertIn("no privileged to write(records)", security["guarantees"])
            self.assertIn("no privileged to notify(records_custodian)", security["guarantees"])
            self.assertIn("no privileged to emit(audit)", security["guarantees"])
            self.assertIn("no privileged to net(*)", security["guarantees"])
            self.assertIn("no pii to emit(audit)", security["guarantees"])
            self.assertIn("no pii to net(*)", security["guarantees"])

    def test_legal_hold_policy_requires_internal_at_the_audit_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app legal_hold_audit_leak
                  stack nextjs, postgres
                  entity Record
                    id: Id
                    subject: String @pii
                  entity LegalHold
                    id: Id
                    matter: String
                    issued_date: Date
                    status: String
                    notes: String @privileged
                  policy
                    labels pii, internal, privileged
                    sink write(records) accepts pii, internal
                    sink write(holds) accepts privileged, pii, internal
                    sink notify(records_custodian) accepts pii, internal
                    sink notify(legal_approver) accepts privileged, pii, internal
                    sink emit(audit) accepts privileged
                  pattern legal_hold LegalHold
                    entity: LegalHold
                    record: Record
                    custodian: records_custodian
                    approver: legal_approver
                    matter: litigation_2026
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires ['internal'] at emit(audit)" in error.message for error in errors),
            errors,
        )

    def test_legal_hold_policy_requires_pii_at_the_custodian_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app legal_hold_custodian_leak
                  stack nextjs, postgres
                  entity Record
                    id: Id
                    subject: String @pii
                  entity LegalHold
                    id: Id
                    matter: String
                    issued_date: Date
                    status: String
                    notes: String @privileged
                  policy
                    labels pii, internal, privileged
                    sink write(records) accepts pii, internal
                    sink write(holds) accepts privileged, pii, internal
                    sink notify(records_custodian) accepts internal
                    sink notify(legal_approver) accepts privileged, pii, internal
                    sink emit(audit) accepts internal
                  pattern legal_hold LegalHold
                    entity: LegalHold
                    record: Record
                    custodian: records_custodian
                    approver: legal_approver
                    matter: litigation_2026
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("at notify(records_custodian)" in error.message for error in errors),
            errors,
        )

    def test_legal_hold_requires_the_record_entity(self) -> None:
        app = parse_app(
            snippet(
                """
                app legal_hold_missing_record
                  stack nextjs, postgres
                  entity LegalHold
                    id: Id
                    matter: String
                    issued_date: Date
                    status: String
                  pattern legal_hold LegalHold
                    entity: LegalHold
                    custodian: records_custodian
                    approver: legal_approver
                    matter: litigation_2026
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires slot 'record'" in error.message for error in errors),
            errors,
        )

    def test_legal_hold_requires_a_concrete_custodian(self) -> None:
        app = parse_app(
            snippet(
                """
                app legal_hold_bad_role
                  stack nextjs, postgres
                  entity Record
                    id: Id
                  entity LegalHold
                    id: Id
                    matter: String
                    issued_date: Date
                    status: String
                  pattern legal_hold LegalHold
                    entity: LegalHold
                    record: Record
                    custodian: *
                    approver: legal_approver
                    matter: litigation_2026
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("must name a concrete role" in error.message for error in errors),
            errors,
        )

    def test_legal_hold_requires_the_matter_field(self) -> None:
        app = parse_app(
            snippet(
                """
                app legal_hold_missing_matter
                  stack nextjs, postgres
                  entity Record
                    id: Id
                  entity LegalHold
                    id: Id
                    issued_date: Date
                    status: String
                  pattern legal_hold LegalHold
                    entity: LegalHold
                    record: Record
                    custodian: records_custodian
                    approver: legal_approver
                    matter: litigation_2026
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("needs a `matter` field" in error.message for error in errors),
            errors,
        )

    def test_data_subject_request_policy_keeps_pii_out_of_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "data_subject_request_policy.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["complete"])
            self.assertEqual(
                set(security["flows"][0]["sinks"]),
                {
                    "write(requests)",
                    "net(email)",
                    "notify(data_subject)",
                    "notify(privacy_officer)",
                    "notify(legal_approver)",
                    "emit(audit)",
                },
            )
            self.assertEqual(security["sinks"]["net(email)"]["accepts"], ["internal", "pii"])
            self.assertEqual(security["sinks"]["emit(audit)"]["accepts"], ["internal"])
            self.assertIn("no pii to emit(audit)", security["guarantees"])

    def test_data_subject_request_policy_requires_internal_at_the_audit_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app dsar_audit_leak
                  stack nextjs, postgres
                  entity DataSubject
                    id: Id
                    email: Email @pii
                  entity DataSubjectRequest
                    id: Id
                    request_type: String
                    received_date: Date
                    due_date: Date
                    status: String
                    details: String @pii
                  policy
                    labels pii, internal
                    sink write(requests) accepts pii, internal
                    sink net(email) accepts pii, internal
                    sink notify(data_subject) accepts pii, internal
                    sink notify(privacy_officer) accepts pii, internal
                    sink notify(legal_approver) accepts pii, internal
                    sink emit(audit) accepts pii
                  pattern data_subject_request DataSubjectRequest
                    entity: DataSubjectRequest
                    subject: DataSubject
                    subject_role: data_subject
                    handler: privacy_officer
                    approver: legal_approver
                    request_type: access
                    network: email
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires ['internal'] at emit(audit)" in error.message for error in errors),
            errors,
        )

    def test_data_subject_request_policy_requires_pii_at_the_response_channel(self) -> None:
        app = parse_app(
            snippet(
                """
                app dsar_channel_narrow
                  stack nextjs, postgres
                  entity DataSubject
                    id: Id
                    email: Email @pii
                  entity DataSubjectRequest
                    id: Id
                    request_type: String
                    received_date: Date
                    due_date: Date
                    status: String
                    details: String @pii
                  policy
                    labels pii, internal
                    sink write(requests) accepts pii, internal
                    sink net(email) accepts internal
                    sink notify(data_subject) accepts pii, internal
                    sink notify(privacy_officer) accepts pii, internal
                    sink notify(legal_approver) accepts pii, internal
                    sink emit(audit) accepts internal
                  pattern data_subject_request DataSubjectRequest
                    entity: DataSubjectRequest
                    subject: DataSubject
                    subject_role: data_subject
                    handler: privacy_officer
                    approver: legal_approver
                    request_type: access
                    network: email
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("at net(email)" in error.message for error in errors),
            errors,
        )

    def test_data_subject_request_requires_the_subject_entity(self) -> None:
        app = parse_app(
            snippet(
                """
                app dsar_missing_subject
                  stack nextjs, postgres
                  entity DataSubjectRequest
                    id: Id
                    request_type: String
                    received_date: Date
                    due_date: Date
                    status: String
                  pattern data_subject_request DataSubjectRequest
                    entity: DataSubjectRequest
                    subject_role: data_subject
                    handler: privacy_officer
                    approver: legal_approver
                    request_type: access
                    network: email
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires slot 'subject'" in error.message for error in errors),
            errors,
        )

    def test_data_subject_request_requires_a_concrete_handler(self) -> None:
        app = parse_app(
            snippet(
                """
                app dsar_bad_role
                  stack nextjs, postgres
                  entity DataSubject
                    id: Id
                  entity DataSubjectRequest
                    id: Id
                    request_type: String
                    received_date: Date
                    due_date: Date
                    status: String
                  pattern data_subject_request DataSubjectRequest
                    entity: DataSubjectRequest
                    subject: DataSubject
                    subject_role: data_subject
                    handler: *
                    approver: legal_approver
                    request_type: access
                    network: email
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("must name a concrete role" in error.message for error in errors),
            errors,
        )

    def test_data_subject_request_rejects_an_unknown_request_type(self) -> None:
        app = parse_app(
            snippet(
                """
                app dsar_bad_type
                  stack nextjs, postgres
                  entity DataSubject
                    id: Id
                  entity DataSubjectRequest
                    id: Id
                    request_type: String
                    received_date: Date
                    due_date: Date
                    status: String
                  pattern data_subject_request DataSubjectRequest
                    entity: DataSubjectRequest
                    subject: DataSubject
                    subject_role: data_subject
                    handler: privacy_officer
                    approver: legal_approver
                    request_type: transfer
                    network: email
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("must be one of access, delete, rectify" in error.message for error in errors),
            errors,
        )

    def test_tax_filing_policy_keeps_pii_out_of_schedules_and_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "tax_filing_policy.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["complete"])
            self.assertEqual(
                set(security["flows"][0]["sinks"]),
                {
                    "write(filings)",
                    "write(schedules)",
                    "net(tax_authority)",
                    "notify(tax_accountant)",
                    "notify(tax_manager)",
                    "emit(audit)",
                },
            )
            self.assertEqual(security["sinks"]["write(schedules)"]["accepts"], ["internal"])
            self.assertEqual(security["sinks"]["emit(audit)"]["accepts"], ["internal"])
            self.assertEqual(
                security["sinks"]["net(tax_authority)"]["accepts"],
                ["internal", "pii"],
            )
            self.assertIn("no pii to write(schedules)", security["guarantees"])
            self.assertIn("no pii to emit(audit)", security["guarantees"])
            self.assertNotIn("no pii to net(*)", security["guarantees"])

    def test_tax_filing_policy_requires_internal_at_the_schedule_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app tax_filing_schedule_leak
                  stack nextjs, postgres
                  entity TaxAuthority
                    id: Id
                    name: String @internal
                  entity TaxFiling
                    id: Id
                    period: String
                    tax_type: String
                    amount_due: Money
                    due_date: Date
                    taxpayer_name: String @pii
                    status: String
                  entity TaxSchedule
                    id: Id
                    line_no: Int @internal
                  policy
                    labels pii, internal
                    sink write(filings) accepts pii, internal
                    sink write(schedules) accepts pii
                    sink net(tax_authority) accepts pii, internal
                    sink notify(tax_accountant) accepts pii, internal
                    sink notify(tax_manager) accepts pii, internal
                    sink emit(audit) accepts internal
                  pattern tax_filing TaxFiling
                    entity: TaxFiling
                    schedule: TaxSchedule
                    authority: TaxAuthority
                    preparer: tax_accountant
                    approver: tax_manager
                    tax_type: corporate_income
                    period: 2026
                    network: tax_authority
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("at write(schedules)" in error.message for error in errors),
            errors,
        )

    def test_tax_filing_policy_requires_internal_at_the_audit_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app tax_filing_audit_leak
                  stack nextjs, postgres
                  entity TaxAuthority
                    id: Id
                    name: String @internal
                  entity TaxFiling
                    id: Id
                    period: String
                    tax_type: String
                    amount_due: Money
                    due_date: Date
                    taxpayer_name: String @pii
                    status: String
                  entity TaxSchedule
                    id: Id
                    line_no: Int @internal
                  policy
                    labels pii, internal
                    sink write(filings) accepts pii, internal
                    sink write(schedules) accepts internal
                    sink net(tax_authority) accepts pii, internal
                    sink notify(tax_accountant) accepts pii, internal
                    sink notify(tax_manager) accepts pii, internal
                    sink emit(audit) accepts pii
                  pattern tax_filing TaxFiling
                    entity: TaxFiling
                    schedule: TaxSchedule
                    authority: TaxAuthority
                    preparer: tax_accountant
                    approver: tax_manager
                    tax_type: corporate_income
                    period: 2026
                    network: tax_authority
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("at emit(audit)" in error.message for error in errors),
            errors,
        )

    def test_tax_filing_policy_requires_pii_at_the_authority_channel(self) -> None:
        app = parse_app(
            snippet(
                """
                app tax_filing_channel_narrow
                  stack nextjs, postgres
                  entity TaxAuthority
                    id: Id
                    name: String @internal
                  entity TaxFiling
                    id: Id
                    period: String
                    tax_type: String
                    amount_due: Money
                    due_date: Date
                    taxpayer_name: String @pii
                    status: String
                  entity TaxSchedule
                    id: Id
                    line_no: Int @internal
                  policy
                    labels pii, internal
                    sink write(filings) accepts pii, internal
                    sink write(schedules) accepts internal
                    sink net(tax_authority) accepts internal
                    sink notify(tax_accountant) accepts pii, internal
                    sink notify(tax_manager) accepts pii, internal
                    sink emit(audit) accepts internal
                  pattern tax_filing TaxFiling
                    entity: TaxFiling
                    schedule: TaxSchedule
                    authority: TaxAuthority
                    preparer: tax_accountant
                    approver: tax_manager
                    tax_type: corporate_income
                    period: 2026
                    network: tax_authority
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("at net(tax_authority)" in error.message for error in errors),
            errors,
        )

    def test_tax_filing_requires_the_authority_entity(self) -> None:
        app = parse_app(
            snippet(
                """
                app tax_filing_missing_authority
                  stack nextjs, postgres
                  entity TaxFiling
                    id: Id
                    period: String
                    tax_type: String
                    amount_due: Money
                    due_date: Date
                    status: String
                  entity TaxSchedule
                    id: Id
                  pattern tax_filing TaxFiling
                    entity: TaxFiling
                    schedule: TaxSchedule
                    preparer: tax_accountant
                    approver: tax_manager
                    tax_type: corporate_income
                    period: 2026
                    network: tax_authority
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires slot 'authority'" in error.message for error in errors),
            errors,
        )

    def test_tax_filing_requires_a_concrete_approver(self) -> None:
        app = parse_app(
            snippet(
                """
                app tax_filing_bad_role
                  stack nextjs, postgres
                  entity TaxAuthority
                    id: Id
                  entity TaxFiling
                    id: Id
                    period: String
                    tax_type: String
                    amount_due: Money
                    due_date: Date
                    status: String
                  entity TaxSchedule
                    id: Id
                  pattern tax_filing TaxFiling
                    entity: TaxFiling
                    schedule: TaxSchedule
                    authority: TaxAuthority
                    preparer: tax_accountant
                    approver: *
                    tax_type: corporate_income
                    period: 2026
                    network: tax_authority
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("must name a concrete role" in error.message for error in errors),
            errors,
        )

    def test_tax_filing_requires_the_period_field(self) -> None:
        app = parse_app(
            snippet(
                """
                app tax_filing_missing_period
                  stack nextjs, postgres
                  entity TaxAuthority
                    id: Id
                  entity TaxFiling
                    id: Id
                    tax_type: String
                    amount_due: Money
                    due_date: Date
                    status: String
                  entity TaxSchedule
                    id: Id
                  pattern tax_filing TaxFiling
                    entity: TaxFiling
                    schedule: TaxSchedule
                    authority: TaxAuthority
                    preparer: tax_accountant
                    approver: tax_manager
                    tax_type: corporate_income
                    period: 2026
                    network: tax_authority
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("needs a `period` field" in error.message for error in errors),
            errors,
        )

    def test_consent_management_policy_keeps_pii_out_of_events_and_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "consent_management_policy.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["complete"])
            self.assertEqual(
                set(security["flows"][0]["sinks"]),
                {
                    "write(consents)",
                    "write(events)",
                    "net(consent_portal)",
                    "notify(data_subject)",
                    "notify(privacy_owner)",
                    "emit(audit)",
                },
            )
            self.assertEqual(security["sinks"]["write(events)"]["accepts"], ["internal"])
            self.assertEqual(security["sinks"]["emit(audit)"]["accepts"], ["internal"])
            self.assertEqual(
                security["sinks"]["net(consent_portal)"]["accepts"],
                ["internal", "pii"],
            )
            self.assertIn("no pii to write(events)", security["guarantees"])
            self.assertIn("no pii to emit(audit)", security["guarantees"])
            self.assertNotIn("no pii to net(*)", security["guarantees"])

    def test_consent_management_policy_requires_internal_at_the_event_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app consent_event_leak
                  stack nextjs, postgres
                  entity DataSubject
                    id: Id
                    email: Email @pii
                  entity ConsentPurpose
                    id: Id
                    name: String @internal
                  entity Consent
                    id: Id
                    purpose_key: String
                    version: String
                    status: String
                    granted_at: Date
                    expires_at: Date
                    evidence: String @pii
                  entity ConsentEvent
                    id: Id
                    event_type: String @internal
                  policy
                    labels pii, internal
                    sink write(consents) accepts pii, internal
                    sink write(events) accepts pii
                    sink net(consent_portal) accepts pii, internal
                    sink notify(data_subject) accepts pii, internal
                    sink notify(privacy_owner) accepts pii, internal
                    sink emit(audit) accepts internal
                  pattern consent_management Consent
                    entity: Consent
                    subject: DataSubject
                    subject_role: data_subject
                    owner: privacy_owner
                    purpose: ConsentPurpose
                    event: ConsentEvent
                    network: consent_portal
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("at write(events)" in error.message for error in errors),
            errors,
        )

    def test_consent_management_policy_requires_internal_at_the_audit_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app consent_audit_leak
                  stack nextjs, postgres
                  entity DataSubject
                    id: Id
                    email: Email @pii
                  entity ConsentPurpose
                    id: Id
                    name: String @internal
                  entity Consent
                    id: Id
                    purpose_key: String
                    version: String
                    status: String
                    granted_at: Date
                    expires_at: Date
                    evidence: String @pii
                  entity ConsentEvent
                    id: Id
                    event_type: String @internal
                  policy
                    labels pii, internal
                    sink write(consents) accepts pii, internal
                    sink write(events) accepts internal
                    sink net(consent_portal) accepts pii, internal
                    sink notify(data_subject) accepts pii, internal
                    sink notify(privacy_owner) accepts pii, internal
                    sink emit(audit) accepts pii
                  pattern consent_management Consent
                    entity: Consent
                    subject: DataSubject
                    subject_role: data_subject
                    owner: privacy_owner
                    purpose: ConsentPurpose
                    event: ConsentEvent
                    network: consent_portal
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("at emit(audit)" in error.message for error in errors),
            errors,
        )

    def test_consent_management_policy_requires_pii_at_the_confirmation_channel(self) -> None:
        app = parse_app(
            snippet(
                """
                app consent_channel_narrow
                  stack nextjs, postgres
                  entity DataSubject
                    id: Id
                    email: Email @pii
                  entity ConsentPurpose
                    id: Id
                    name: String @internal
                  entity Consent
                    id: Id
                    purpose_key: String
                    version: String
                    status: String
                    granted_at: Date
                    expires_at: Date
                    evidence: String @pii
                  entity ConsentEvent
                    id: Id
                    event_type: String @internal
                  policy
                    labels pii, internal
                    sink write(consents) accepts pii, internal
                    sink write(events) accepts internal
                    sink net(consent_portal) accepts internal
                    sink notify(data_subject) accepts pii, internal
                    sink notify(privacy_owner) accepts pii, internal
                    sink emit(audit) accepts internal
                  pattern consent_management Consent
                    entity: Consent
                    subject: DataSubject
                    subject_role: data_subject
                    owner: privacy_owner
                    purpose: ConsentPurpose
                    event: ConsentEvent
                    network: consent_portal
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("at net(consent_portal)" in error.message for error in errors),
            errors,
        )

    def test_consent_management_requires_the_subject_entity(self) -> None:
        app = parse_app(
            snippet(
                """
                app consent_missing_subject
                  stack nextjs, postgres
                  entity ConsentPurpose
                    id: Id
                  entity Consent
                    id: Id
                    purpose_key: String
                    version: String
                    status: String
                    granted_at: Date
                    expires_at: Date
                  entity ConsentEvent
                    id: Id
                  pattern consent_management Consent
                    entity: Consent
                    subject_role: data_subject
                    owner: privacy_owner
                    purpose: ConsentPurpose
                    event: ConsentEvent
                    network: consent_portal
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires slot 'subject'" in error.message for error in errors),
            errors,
        )

    def test_consent_management_requires_a_concrete_owner(self) -> None:
        app = parse_app(
            snippet(
                """
                app consent_bad_owner
                  stack nextjs, postgres
                  entity DataSubject
                    id: Id
                  entity ConsentPurpose
                    id: Id
                  entity Consent
                    id: Id
                    purpose_key: String
                    version: String
                    status: String
                    granted_at: Date
                    expires_at: Date
                  entity ConsentEvent
                    id: Id
                  pattern consent_management Consent
                    entity: Consent
                    subject: DataSubject
                    subject_role: data_subject
                    owner: *
                    purpose: ConsentPurpose
                    event: ConsentEvent
                    network: consent_portal
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("must name a concrete role" in error.message for error in errors),
            errors,
        )

    def test_consent_management_requires_the_version_field(self) -> None:
        app = parse_app(
            snippet(
                """
                app consent_missing_version
                  stack nextjs, postgres
                  entity DataSubject
                    id: Id
                  entity ConsentPurpose
                    id: Id
                  entity Consent
                    id: Id
                    purpose_key: String
                    status: String
                    granted_at: Date
                    expires_at: Date
                  entity ConsentEvent
                    id: Id
                  pattern consent_management Consent
                    entity: Consent
                    subject: DataSubject
                    subject_role: data_subject
                    owner: privacy_owner
                    purpose: ConsentPurpose
                    event: ConsentEvent
                    network: consent_portal
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("needs a `version` field" in error.message for error in errors),
            errors,
        )

    def test_checkout_policy_keeps_pii_out_of_payment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "checkout_policy.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["complete"])
            self.assertEqual(
                security["flows"][0]["sinks"],
                ["write(orders)", "net(stripe)"],
            )
            self.assertEqual(security["sinks"]["net(stripe)"]["accepts"], ["internal"])
            self.assertIn("no pii to net(stripe)", security["guarantees"])

    def test_checkout_policy_requires_internal_at_the_payment_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app checkout_flow
                  stack nextjs, postgres, stripe
                  entity Customer
                    id: Id
                    email: Email @pii
                  entity Order
                    id: Id
                    customer: Customer
                    total: Money @internal
                    status: String
                  policy
                    labels pii, internal
                    sink write(orders) accepts pii, internal
                    sink net(stripe) accepts pii
                  pattern checkout Orders
                    entity: Order
                    payment: stripe
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires ['internal'] at net(stripe)" in error.message for error in errors),
            errors,
        )

    def test_timesheet_policy_keeps_pii_out_of_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "timesheet_policy.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["complete"])
            self.assertEqual(
                security["flows"][0]["sinks"],
                [
                    "write(timesheets)",
                    "notify(client_manager)",
                    "notify(staff)",
                    "emit(audit)",
                ],
            )
            self.assertEqual(security["sinks"]["emit(audit)"]["accepts"], ["internal"])
            self.assertIn("no pii to emit(audit)", security["guarantees"])

    def test_timesheet_policy_requires_internal_at_the_audit_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app timesheet_flow
                  stack nextjs, postgres
                  entity Staff
                    id: Id
                    name: String @pii
                  entity Timesheet
                    id: Id
                    staff: Staff
                    work_date: Date
                    hours: Duration @internal
                    note: String @pii
                    status: String
                  policy
                    labels pii, internal
                    sink write(timesheets) accepts pii, internal
                    sink notify(client_manager) accepts pii, internal
                    sink notify(staff) accepts pii, internal
                    sink emit(audit) accepts pii
                  pattern timesheet Timesheet
                    entity: Timesheet
                    approver: client_manager
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires ['internal'] at emit(audit)" in error.message for error in errors),
            errors,
        )

    def test_staffing_billing_policy_keeps_pii_out_of_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "staffing_billing_policy.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["complete"])
            self.assertEqual(len(security["flows"]), 2)
            self.assertEqual(
                security["flows"][1]["sources"],
                ["read(Invoice)", "read(Timesheet)"],
            )
            self.assertEqual(
                security["flows"][1]["sinks"],
                ["write(invoices)", "write(payroll)", "emit(audit)"],
            )
            self.assertEqual(security["sinks"]["emit(audit)"]["accepts"], ["internal"])
            self.assertIn("no pii to emit(audit)", security["guarantees"])

    def test_staffing_billing_policy_requires_internal_at_the_audit_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app staffing_billing_flow
                  stack nextjs, postgres
                  entity Staff
                    id: Id
                    name: String @pii
                  entity Timesheet
                    id: Id
                    staff: Staff
                    work_date: Date
                    hours: Duration @internal
                    status: String
                  entity Invoice
                    id: Id
                    staff: Staff
                    bill_rate: Rate @internal
                    pay_rate: Rate @internal
                    hours: Duration @internal
                    amount: Money @internal
                    note: String @pii
                    status: String
                  policy
                    labels pii, internal
                    sink write(timesheets) accepts pii, internal
                    sink notify(client_manager) accepts pii, internal
                    sink notify(staff) accepts pii, internal
                    sink write(invoices) accepts pii, internal
                    sink write(payroll) accepts pii, internal
                    sink emit(audit) accepts pii
                  pattern timesheet Timesheet
                    entity: Timesheet
                    approver: client_manager
                  pattern staffing_billing Invoice
                    entity: Invoice
                    timesheet: Timesheet
                    bill_rate: 2800
                    pay_rate: 1800
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any(
                "pattern staffing_billing requires ['internal'] at emit(audit)" in error.message
                for error in errors
            ),
            errors,
        )

    def test_assignment_policy_keeps_pii_out_of_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "assignment_policy.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["complete"])
            self.assertEqual(
                security["flows"][0]["sinks"],
                ["write(Ticket)", "emit(audit)"],
            )
            self.assertEqual(security["sinks"]["emit(audit)"]["accepts"], ["internal"])
            self.assertIn("no pii to emit(audit)", security["guarantees"])

    def test_assignment_policy_requires_internal_at_the_audit_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app assignment_flow
                  stack nextjs, postgres
                  entity Customer
                    id: Id
                    name: String @pii
                  entity Ticket
                    id: Id
                    requester: Customer
                    subject: String @pii
                    owner_id: Id @internal
                    status: String
                  policy
                    labels pii, internal
                    sink write(Ticket) accepts pii, internal
                    sink emit(audit) accepts pii
                  pattern assignment Ticket
                    entity: Ticket
                    assignee: owner_id
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires ['internal'] at emit(audit)" in error.message for error in errors),
            errors,
        )

    def test_upload_policy_keeps_secrets_out_of_storage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "upload_policy.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["complete"])
            self.assertEqual(
                security["flows"][0]["sinks"],
                ["write(storage)", "net(storage)"],
            )
            self.assertEqual(security["sinks"]["net(storage)"]["accepts"], ["internal", "pii"])
            self.assertEqual(security["sinks"]["net(storage)"]["rejects"], ["secret"])
            self.assertIn("no secret to net(storage)", security["guarantees"])

    def test_upload_policy_requires_pii_at_the_storage_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app upload_flow
                  stack nextjs, postgres, s3
                  entity Staff
                    id: Id
                    name: String @pii
                  entity Document
                    id: Id
                    owner: Staff
                    filename: String @internal
                    resume_url: String
                  policy
                    labels pii, internal
                    sink write(storage) accepts pii, internal
                    sink net(storage) accepts internal
                  pattern upload Document
                    entity: Document
                    field: resume_url
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any("requires ['pii'] at net(storage)" in error.message for error in errors),
            errors,
        )

    def test_dispatch_contract_policy_keeps_pii_out_of_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "dispatch_contract_policy.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["complete"])
            self.assertEqual(
                security["flows"][0]["sources"],
                ["read(DispatchContract)", "read(Staff)", "read(Client)"],
            )
            self.assertEqual(
                security["flows"][0]["sinks"],
                ["write(contracts)", "emit(audit)"],
            )
            self.assertEqual(security["sinks"]["emit(audit)"]["accepts"], ["internal"])
            self.assertEqual(security["sinks"]["write(contracts)"]["accepts"], ["internal", "pii"])
            self.assertIn("no pii to emit(audit)", security["guarantees"])

    def test_dispatch_contract_policy_requires_internal_at_the_audit_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app dispatch_contract_flow
                  stack nextjs, postgres
                  entity Staff
                    id: Id
                    name: String @pii
                  entity Client
                    id: Id
                    name: String @internal
                    contact_email: Email @pii
                  entity DispatchContract
                    id: Id
                    staff: Staff
                    client: Client
                    duties: String @internal
                    workplace: String @internal
                    start_date: Date
                    end_date: Date
                    conflict_date: Date
                    status: String
                  policy
                    labels pii, internal
                    sink write(contracts) accepts pii, internal
                    sink emit(audit) accepts pii
                  pattern dispatch_contract DispatchContract
                    entity: DispatchContract
                    staff: Staff
                    client: Client
                    start_date: 2026-04-01
                    end_date: 2027-03-31
                    conflict_date: 2029-04-01
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any(
                "pattern dispatch_contract requires ['internal'] at emit(audit)" in error.message
                for error in errors
            ),
            errors,
        )

    def test_overtime_agreement_policy_keeps_pii_out_of_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = _quiet(
                etsahc.cmd_build,
                argparse.Namespace(
                    file=str(PATTERNS / "examples" / "overtime_agreement_policy.etsah"),
                    registry=str(DEFAULT_REGISTRY),
                    out=str(out),
                ),
            )
            self.assertEqual(code, 0)
            security = json.loads((out / "security.json").read_text(encoding="utf-8"))
            self.assertTrue(security["complete"])
            self.assertEqual(
                security["flows"][0]["sources"],
                ["read(OvertimeAgreement)", "read(Timesheet)"],
            )
            self.assertEqual(
                security["flows"][0]["sinks"],
                ["notify(approver)", "emit(audit)"],
            )
            self.assertEqual(security["sinks"]["emit(audit)"]["accepts"], ["internal"])
            self.assertIn("no pii to emit(audit)", security["guarantees"])

    def test_overtime_agreement_policy_requires_internal_at_the_audit_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app overtime_agreement_flow
                  stack nextjs, postgres
                  entity Staff
                    id: Id
                    name: String @pii
                  entity Timesheet
                    id: Id
                    staff: Staff
                    work_date: Date
                    hours: Duration @internal
                    overtime_hours: Duration @internal
                    holiday_hours: Duration @internal
                    status: String
                  entity OvertimeAgreement
                    id: Id
                    status: String
                  policy
                    labels pii, internal
                    sink notify(approver) accepts pii, internal
                    sink emit(audit) accepts pii
                  pattern overtime_agreement OvertimeAgreement
                    entity: OvertimeAgreement
                    timesheet: Timesheet
                    special_clause: none
                    warn_at_hours: 30
                    on_warning: notify
                    on_limit: reject
                """
            )
        )
        errors = [d for d in validate(app, load_registry(DEFAULT_REGISTRY)) if d.severity == "error"]
        self.assertTrue(
            any(
                "pattern overtime_agreement requires ['internal'] at emit(audit)" in error.message
                for error in errors
            ),
            errors,
        )

    def test_wildcard_approver_is_not_complete(self) -> None:
        app = parse_app(
            snippet(
                """
                app timesheet_flow
                  stack nextjs
                  entity Timesheet
                    id: Id
                    work_date: Date
                    note: String @pii
                    hours: Duration @internal
                    status: String
                  policy
                    labels pii, internal
                    sink write(timesheets) accepts pii, internal
                    sink notify(*) accepts pii, internal
                    sink emit(audit) accepts internal
                  pattern timesheet Timesheet
                    entity: Timesheet
                    approver: *
                """
            )
        )
        registry = load_registry(DEFAULT_REGISTRY)
        errors = [d for d in validate(app, registry) if d.severity == "error"]
        self.assertTrue(any("concrete role" in error.message for error in errors), errors)
        self.assertTrue(
            any("does not name a concrete target" in error.message for error in errors),
            errors,
        )
        security = analyze_security(app, registry)
        verified = not any(item.severity == "error" for item in security.problems)
        complete = bool(security.checked and verified and not security.unresolved)
        self.assertFalse(complete)
        self.assertNotIn("no pii to emit(audit)", security.guarantees)

    def test_timesheet_manifest_lists_staff_notify_and_policy_example(self) -> None:
        manifest = json.loads((DEFAULT_REGISTRY / "timesheet.json").read_text(encoding="utf-8"))
        self.assertIn("notify(staff)", manifest["effects"])
        self.assertIn("examples/timesheet_policy.etsah", manifest["examples"])
        for name, example in (
            ("staffing_billing", "examples/staffing_billing_policy.etsah"),
            ("upload", "examples/upload_policy.etsah"),
            ("assignment", "examples/assignment_policy.etsah"),
            ("dispatch_contract", "examples/dispatch_contract_policy.etsah"),
            ("refund", "examples/refund_policy.etsah"),
            ("checkout", "examples/checkout_policy.etsah"),
            ("overtime_agreement", "examples/overtime_agreement_policy.etsah"),
        ):
            data = json.loads((DEFAULT_REGISTRY / f"{name}.json").read_text(encoding="utf-8"))
            self.assertIn(example, data["examples"], name)

    def test_upload_does_not_guarantee_secret_when_the_app_allows_it(self) -> None:
        app = parse_app(
            snippet(
                """
                app upload_flow
                  stack nextjs, s3
                  entity Document
                    id: Id
                    filename: String @internal
                    token: String @secret
                    resume_url: String
                  policy
                    labels pii, internal, secret
                    sink write(storage) accepts pii, internal, secret
                    sink net(storage) accepts pii, internal, secret
                  pattern upload Document
                    entity: Document
                    field: resume_url
                """
            )
        )
        security = analyze_security(app, load_registry(DEFAULT_REGISTRY))
        self.assertNotIn("no secret to net(storage)", security.guarantees)
        self.assertTrue(
            any("not enforced" in item and "secret" in item for item in security.unresolved),
            security.unresolved,
        )
        verified = not any(item.severity == "error" for item in security.problems)
        complete = bool(security.checked and verified and not security.unresolved)
        self.assertFalse(complete)

    def test_pii_assignee_is_not_a_completed_audit_guarantee(self) -> None:
        app = parse_app(
            snippet(
                """
                app assignment_flow
                  stack nextjs
                  entity Ticket
                    id: Id
                    subject: String @internal
                    owner_id: Id @pii
                    status: String
                  policy
                    labels pii, internal
                    sink write(Ticket) accepts pii, internal
                    sink emit(audit) accepts internal
                  pattern assignment Ticket
                    entity: Ticket
                    assignee: owner_id
                """
            )
        )
        registry = load_registry(DEFAULT_REGISTRY)
        errors = [d for d in validate(app, registry) if d.severity == "error"]
        self.assertTrue(
            any(
                "slot assignee" in error.message and "emit(audit)" in error.message
                for error in errors
            ),
            errors,
        )
        security = analyze_security(app, registry)
        self.assertNotIn("no pii to emit(audit)", security.guarantees)

    def test_overtime_agreement_includes_an_agreement_only_label(self) -> None:
        app = parse_app(
            snippet(
                """
                app overtime_agreement_flow
                  stack nextjs, postgres
                  entity Timesheet
                    id: Id
                    work_date: Date
                    hours: Duration @internal
                    overtime_hours: Duration @internal
                    holiday_hours: Duration @internal
                    status: String
                  entity OvertimeAgreement
                    id: Id
                    note: String @secret
                    status: String
                  policy
                    labels pii, internal, secret
                    sink notify(approver) accepts pii, internal
                    sink emit(audit) accepts internal
                  pattern overtime_agreement OvertimeAgreement
                    entity: OvertimeAgreement
                    timesheet: Timesheet
                    special_clause: none
                    warn_at_hours: 30
                    on_warning: notify
                    on_limit: reject
                """
            )
        )
        registry = load_registry(DEFAULT_REGISTRY)
        errors = [d for d in validate(app, registry) if d.severity == "error"]
        self.assertEqual(errors, [])
        security = analyze_security(app, registry)
        self.assertEqual(
            security.flows[0]["sources"],
            ["read(OvertimeAgreement)", "read(Timesheet)"],
        )
        # `secret` is not one of the manifest's declared source labels, and the
        # timesheet fields do not carry it. It can enter the flow only from the
        # agreement field.
        self.assertIn("secret", security.flows[0]["labels"])
        verified = not any(item.severity == "error" for item in security.problems)
        complete = bool(security.checked and verified and not security.unresolved)
        self.assertTrue(complete)

    def test_optional_entity_slot_outside_sources_is_an_error(self) -> None:
        manifest = _manifest(
            "ping",
            slots={
                "entity": {"type": "entity", "required": True},
                "other": {"type": "entity", "required": False},
            },
            effects=["read(entity)"],
            data_policy={
                "labels": ["pii", "internal"],
                "sources": {"entity": ["pii", "internal"]},
                "sinks": {"emit(audit)": {"accepts": ["internal"]}},
            },
        )
        self.assertEqual(validate_manifest(manifest), [])
        registry = dict(load_registry(DEFAULT_REGISTRY))
        registry["ping"] = manifest
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  entity Note
                    id: Id
                    body: String @pii
                  policy
                    labels pii, internal
                    sink emit(audit) accepts internal
                  pattern ping User
                    entity: User
                    other: Note
                """
            )
        )
        errors = [d for d in validate(app, registry) if d.severity == "error"]
        self.assertTrue(
            any("entity slot 'other'" in error.message and "Note" in error.message for error in errors),
            errors,
        )
        covered = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                  policy
                    labels pii, internal
                    sink emit(audit) accepts internal
                  pattern ping User
                    entity: User
                    other: User
                """
            )
        )
        covered_errors = [d for d in validate(covered, registry) if d.severity == "error"]
        self.assertEqual(covered_errors, [])

    def test_wildcard_reject_does_not_override_a_concrete_app_accept(self) -> None:
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity Timesheet
                    id: Id
                    period_key: String @internal
                    token: String @secret
                    status: String
                  policy
                    labels secret, internal
                    sink net(*) accepts internal
                    sink net(email) accepts internal, secret
                    sink emit(ast_hash) accepts internal
                  custom collect_open
                    why "collect"
                    lines 2
                  pattern ai_task Collect
                    entity: Timesheet
                    trigger: schedule
                    schedule: 0 9 * * 1
                    steps: collect_open
                    effects: read
                    audience: internal
                    spend_per_run: 0
                    spend_per_period: 0
                    period: weekly
                    net_per_hour: 0
                    emit_per_hour: 0
                    retries: 1
                    escalate_to: coordinator
                    idempotency_key: period_key
                    audit: ast_hash
                """
            )
        )
        registry = load_registry(DEFAULT_REGISTRY)
        errors = [d for d in validate(app, registry) if d.severity == "error"]
        self.assertEqual(errors, [], errors)
        security = analyze_security(app, registry)
        self.assertNotIn("secret", security.sinks["net(email)"]["rejects"])
        self.assertNotIn("no secret to net(email)", security.guarantees)
        self.assertNotIn("no secret to net(*)", security.guarantees)
        self.assertTrue(
            any("net(email)" in item and "secret" in item for item in security.unresolved),
            security.unresolved,
        )
        self.assertFalse(security.unresolved == [] and not security.problems)

    def test_narrowed_sink_does_not_keep_a_wildcard_reject_the_app_accepts(self) -> None:
        manifest = _manifest(
            "ping",
            slots={
                "entity": {"type": "entity", "required": True},
                "channel": {"type": "string", "required": True},
            },
            effects=["net(channel)"],
            data_policy={
                "labels": ["secret", "internal"],
                "sources": {"entity": ["internal"]},
                "sinks": {"net(channel)": {"accepts": ["internal"]}},
                "rejects": {"net(*)": ["secret"]},
            },
        )
        registry = dict(load_registry(DEFAULT_REGISTRY))
        registry["ping"] = manifest
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    token: String @secret
                    note: String @internal
                  policy
                    labels secret, internal
                    sink net(*) accepts internal
                    sink net(email) accepts internal, secret
                    sink net(slack) accepts internal
                  pattern ping User
                    entity: User
                    channel: email
                """
            )
        )
        errors = [d for d in validate(app, registry) if d.severity == "error"]
        self.assertEqual(errors, [])
        security = analyze_security(app, registry)
        self.assertEqual(security.sinks["net(email)"]["accepts"], ["internal"])
        self.assertNotIn("secret", security.sinks["net(email)"]["rejects"])
        self.assertNotIn("no secret to net(email)", security.guarantees)
        self.assertNotIn("no secret to net(*)", security.guarantees)
        self.assertIn("no secret to net(slack)", security.guarantees)
        self.assertIn("secret", security.sinks["net(slack)"]["rejects"])
        self.assertTrue(
            any("not enforced" in item and "net(email)" in item for item in security.unresolved),
            security.unresolved,
        )

    def test_app_wildcard_reject_still_reaches_a_concrete_sink(self) -> None:
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                    token: String @secret
                    note: String @internal
                  policy
                    labels pii, secret, internal
                    sink write(User) accepts pii, internal
                    sink net(*) rejects secret
                    sink net(slack) accepts internal
                  pattern crud Users
                    entity: User
                    access: employee
                    search: [id]
                    paginate: 20
                """
            )
        )
        security = analyze_security(app, load_registry(DEFAULT_REGISTRY))
        self.assertIn("secret", security.sinks["net(slack)"]["rejects"])
        self.assertIn("no secret to net(*)", security.guarantees)
        self.assertIn("no secret to net(slack)", security.guarantees)

    def test_accepted_payload_label_is_in_the_sink_report(self) -> None:
        app = parse_app(
            snippet(
                """
                app assignment_flow
                  stack nextjs
                  entity Ticket
                    id: Id
                    subject: String @internal
                    owner_id: Id @pii
                  policy
                    labels pii, internal
                    sink write(Ticket) accepts pii, internal
                    sink emit(audit) accepts pii, internal
                  pattern assignment Ticket
                    entity: Ticket
                    assignee: owner_id
                """
            )
        )
        registry = load_registry(DEFAULT_REGISTRY)
        errors = [d for d in validate(app, registry) if d.severity == "error"]
        self.assertEqual(errors, [])
        security = analyze_security(app, registry)
        self.assertIn("pii", security.sinks["emit(audit)"]["accepts"])
        self.assertNotIn("no pii to emit(audit)", security.guarantees)

    def test_resolved_sink_rejects_embedded_wildcard_and_bad_target(self) -> None:
        manifest = _manifest(
            "ping",
            slots={
                "entity": {"type": "entity", "required": True},
                "channel": {"type": "string", "required": True},
            },
            effects=["net(channel)"],
            data_policy={
                "labels": ["internal"],
                "sources": {"entity": ["internal"]},
                "sinks": {"net(channel)": {"accepts": ["internal"]}},
                "rejects": {},
            },
        )
        registry = dict(load_registry(DEFAULT_REGISTRY))
        registry["ping"] = manifest
        for value in ("em*", "not a host"):
            with self.subTest(value=value):
                app = parse_app(
                    snippet(
                        f"""
                        app demo
                          stack nextjs
                          entity User
                            id: Id
                            note: String @internal
                          policy
                            labels internal
                            sink net(*) accepts internal
                          pattern ping User
                            entity: User
                            channel: {value}
                        """
                    )
                )
                errors = [d for d in validate(app, registry) if d.severity == "error"]
                self.assertTrue(
                    any("does not name a concrete target" in error.message for error in errors),
                    errors,
                )
                security = analyze_security(app, registry)
                self.assertNotIn(f"net({value})", security.sinks)
                verified = not any(item.severity == "error" for item in security.problems)
                complete = bool(security.checked and verified and not security.unresolved)
                self.assertFalse(complete)
        concrete = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    note: String @internal
                  policy
                    labels internal
                    sink net(*) accepts internal
                  pattern ping User
                    entity: User
                    channel: email
                """
            )
        )
        security = analyze_security(concrete, registry)
        self.assertEqual(security.sinks["net(email)"]["accepts"], ["internal"])
        self.assertEqual(
            [d for d in validate(concrete, registry) if d.severity == "error"],
            [],
        )

    def test_field_source_does_not_cover_the_whole_entity(self) -> None:
        manifest = _manifest(
            "ping",
            slots={
                "entity": {"type": "entity", "required": True},
                "other": {"type": "entity", "required": False},
            },
            effects=["read(entity)"],
            data_policy={
                "labels": ["pii", "internal"],
                "sources": {"entity.email": ["pii"]},
                "sinks": {"emit(audit)": {"accepts": ["internal"]}},
            },
        )
        registry = dict(load_registry(DEFAULT_REGISTRY))
        registry["ping"] = manifest
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    email: Email @pii
                    note: String @internal
                  policy
                    labels pii, internal
                    sink emit(audit) accepts internal
                  pattern ping User
                    entity: User
                    other: User
                """
            )
        )
        errors = [d for d in validate(app, registry) if d.severity == "error"]
        self.assertTrue(
            any("entity slot 'other'" in error.message and "User" in error.message for error in errors),
            errors,
        )

    def test_configuration_slot_is_not_a_carried_field(self) -> None:
        app = parse_app(
            snippet(
                """
                app refund_flow
                  stack nextjs
                  entity Order
                    id: Id
                    total: Money @pii
                    status: String @internal
                  policy
                    labels pii, internal
                    sink write(payments) accepts pii, internal
                    sink net(total) accepts internal
                    sink emit(audit) accepts internal
                  pattern refund Orders
                    entity: Order
                    payment: total
                    max: total
                """
            )
        )
        registry = load_registry(DEFAULT_REGISTRY)
        errors = [d for d in validate(app, registry) if d.severity == "error"]
        self.assertFalse(any("carries" in error.message for error in errors), errors)
        self.assertEqual(errors, [])

    def test_digit_leading_sink_is_concrete(self) -> None:
        manifest = _manifest(
            "ping",
            slots={
                "entity": {"type": "entity", "required": True},
                "channel": {"type": "string", "required": True},
            },
            effects=["net(channel)"],
            data_policy={
                "labels": ["secret", "internal"],
                "sources": {"entity": ["internal"]},
                "sinks": {"net(channel)": {"accepts": ["internal"]}},
                "rejects": {"net(*)": ["secret"]},
            },
        )
        registry = dict(load_registry(DEFAULT_REGISTRY))
        registry["ping"] = manifest
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    token: String @secret
                    note: String @internal
                  policy
                    labels secret, internal
                    sink net(*) accepts internal
                    sink net(123.example) accepts internal, secret
                  pattern ping User
                    entity: User
                    channel: 123.example
                """
            )
        )
        errors = [d for d in validate(app, registry) if d.severity == "error"]
        self.assertEqual(errors, [])
        security = analyze_security(app, registry)
        self.assertNotIn("secret", security.sinks["net(123.example)"]["rejects"])
        self.assertFalse(
            any("accepts and rejects" in item.message for item in security.problems),
            security.problems,
        )
        self.assertTrue(
            any("net(123.example)" in item and "secret" in item for item in security.unresolved),
            security.unresolved,
        )

    def test_wildcard_accept_does_not_hide_a_concrete_block(self) -> None:
        manifest = _manifest(
            "ping",
            slots={
                "entity": {"type": "entity", "required": True},
                "channel": {"type": "string", "required": True},
            },
            effects=["net(channel)"],
            data_policy={
                "labels": ["secret", "internal"],
                "sources": {"entity": ["internal"]},
                "sinks": {"net(channel)": {"accepts": ["internal"]}},
                "rejects": {"net(*)": ["secret"]},
            },
        )
        registry = dict(load_registry(DEFAULT_REGISTRY))
        registry["ping"] = manifest
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity User
                    id: Id
                    token: String @secret
                    note: String @internal
                  policy
                    labels secret, internal
                    sink net(*) accepts internal, secret
                    sink net(slack) accepts internal
                  pattern ping User
                    entity: User
                    channel: slack
                """
            )
        )
        errors = [d for d in validate(app, registry) if d.severity == "error"]
        self.assertEqual(errors, [])
        security = analyze_security(app, registry)
        self.assertIn("secret", security.sinks["net(slack)"]["rejects"])
        self.assertNotIn("secret", security.sinks["net(*)"]["rejects"])
        self.assertIn("no secret to net(slack)", security.guarantees)
        self.assertNotIn("no secret to net(*)", security.guarantees)
        self.assertTrue(
            any("net(*)" in item and "secret" in item for item in security.unresolved),
            security.unresolved,
        )

    def test_carried_slot_must_name_a_field(self) -> None:
        app = parse_app(
            snippet(
                """
                app assignment_flow
                  stack nextjs
                  entity Ticket
                    id: Id
                    owner_id: Id @pii
                    subject: String @internal
                  policy
                    labels pii, internal
                    sink write(Ticket) accepts pii, internal
                    sink emit(audit) accepts internal
                  pattern assignment Ticket
                    entity: Ticket
                    assignee: owner_typo
                """
            )
        )
        registry = load_registry(DEFAULT_REGISTRY)
        errors = [d for d in validate(app, registry) if d.severity == "error"]
        self.assertTrue(
            any("owner_typo" in error.message and "assignee" in error.message for error in errors),
            errors,
        )
        security = analyze_security(app, registry)
        verified = not any(item.severity == "error" for item in security.problems)
        complete = bool(security.checked and verified and not security.unresolved)
        self.assertFalse(complete)

    def test_carried_field_label_enters_the_flow(self) -> None:
        manifest = _manifest(
            "ping",
            slots={"note": {"type": "string", "required": True, "carries": True}},
            effects=["emit(audit)"],
            data_policy={
                "labels": ["pii", "secret"],
                "sources": {"entity.email": ["pii"]},
                "sinks": {"emit(audit)": {"accepts": ["pii", "secret"]}},
            },
        )
        registry = dict(load_registry(DEFAULT_REGISTRY))
        registry["ping"] = manifest
        app = parse_app(
            snippet(
                """
                app demo
                  stack nextjs
                  entity Ticket
                    id: Id
                    email: Email @pii
                    note: String @secret
                  policy
                    labels pii, secret
                    sink emit(audit) accepts pii, secret
                  pattern ping Ticket
                    note: note
                """
            )
        )
        registry_errors = [d for d in validate(app, registry) if d.severity == "error"]
        self.assertEqual(registry_errors, [])
        security = analyze_security(app, registry)
        flow = security.flows[0]
        self.assertIn("read(Ticket.email)", flow["sources"])
        self.assertIn("read(Ticket.note)", flow["sources"])
        self.assertIn("secret", flow["labels"])
        self.assertIn("secret", security.sinks["emit(audit)"]["accepts"])

    def test_carries_must_be_true_on_a_string_slot(self) -> None:
        manifest = _manifest(
            "demo",
            slots={"entity": {"type": "entity", "required": True, "carries": False}},
            data_policy={
                "labels": ["pii"],
                "sources": {"entity": ["pii"]},
                "sinks": {},
            },
        )
        errors = validate_manifest(manifest)
        self.assertTrue(any("carries must be true" in error for error in errors), errors)


if __name__ == "__main__":
    unittest.main()
