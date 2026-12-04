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
        for name in ("crud", "approval", "approval_gate", "notify", "ai_task", "auth"):
            self.assertIsNotNone(registry[name].data_policy, name)
            self.assertEqual(validate_manifest(registry[name]), [], name)


if __name__ == "__main__":
    unittest.main()
