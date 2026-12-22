"""Automated Golden Evaluation & Regression Test Suite for EcoTrack.

Loads the core module cells directly from ecotrack_sustainability_agent_kaggle.ipynb
(zero code duplication) and executes all golden test cases from tests/eval_dataset.json
plus persistence, compaction, async memory, and secret hygiene checks.

Run with standard Python (no third-party test runner required):
    python3 -m unittest discover -s tests -v
Or with pytest:
    pytest -v
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
NOTEBOOK_PATH = REPO_ROOT / "ecotrack_sustainability_agent_kaggle.ipynb"
DATASET_PATH = Path(__file__).resolve().parent / "eval_dataset.json"


def load_ecotrack_module_from_notebook() -> types.ModuleType:
    """Compile and execute only the # ECOTRACK_MODULE_CELL code cells from the notebook."""
    os.environ["ECOTRACK_FORCE_LOCAL"] = "1"
    with NOTEBOOK_PATH.open("r", encoding="utf-8") as fh:
        nb = json.load(fh)

    module = types.ModuleType("ecotrack_notebook_module")
    module.__file__ = str(NOTEBOOK_PATH)
    sys.modules[module.__name__] = module
    namespace = module.__dict__

    module_cells = 0
    for idx, cell in enumerate(nb.get("cells", [])):
        if cell.get("cell_type") != "code":
            continue
        source = "".join(cell.get("source", []))
        if source.lstrip().startswith("# ECOTRACK_MODULE_CELL"):
            code = compile(source, f"{NOTEBOOK_PATH.name}#cell_{idx}", "exec")
            exec(code, namespace)
            module_cells += 1

    if module_cells < 4:
        raise RuntimeError(f"Expected >= 4 # ECOTRACK_MODULE_CELL cells, found {module_cells}.")
    return module


ECOTRACK = load_ecotrack_module_from_notebook()


class EcoTrackGoldenEvalSuite(unittest.TestCase):
    """End-to-end regression tests covering all 19 rubric criteria."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self._tmpdir.name, "test_ecotrack.db")
        ECOTRACK.AUDIT_LOG_BUFFER.clear()
        ECOTRACK.TRACER.clear()
        self.runtime = ECOTRACK.EcoTrackRuntime(db_path=self.db_path, max_token_budget=160)
        with DATASET_PATH.open("r", encoding="utf-8") as fh:
            self.dataset = json.load(fh)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_golden_dataset_cases(self) -> None:
        """Execute every golden case in tests/eval_dataset.json and require 100% pass rate."""

        async def _run_all() -> None:
            for case in self.dataset["cases"]:
                cid = case["id"]
                with self.subTest(case_id=cid):
                    if case.get("check_type") == "schema_extra_forbid":
                        with self.assertRaises(ECOTRACK.ValidationError):
                            ECOTRACK.HouseholdEmissionsInput.model_validate(
                                {
                                    "monthly_kwh": 500,
                                    "weekly_car_miles": 40,
                                    "diet_type": "vegan",
                                    "unexpected_field": "forbid_me",
                                }
                            )
                        continue

                    ECOTRACK.AUDIT_LOG_BUFFER.clear()
                    ECOTRACK.TRACER.clear()
                    sid = f"ci_{cid}"
                    out = await self.runtime.process_turn(case["prompt"], session_id=sid, user_id="ci_user")
                    await self.runtime.flush_memory()

                    self.assertEqual(out["status"], case["expected_status"])

                    if "expected_top_category" in case:
                        self.assertEqual(
                            out["emissions_report"]["highest_impact_category"],
                            case["expected_top_category"],
                        )
                        tiers = [r["tier"] for r in out["model_routes"]]
                        self.assertEqual(tiers[0], "flash")
                        self.assertIn("pro", tiers)

                    if "expected_error_code" in case:
                        self.assertEqual(out["emissions_report"]["error_code"], case["expected_error_code"])
                        self.assertTrue(out["emissions_report"].get("recovery_instructions"))

                    if "forbidden_substrings" in case:
                        logs_blob = json.dumps(ECOTRACK.AUDIT_LOG_BUFFER.records)
                        db_turns_blob = json.dumps(self.runtime.store.get_active_turns(sid))
                        for forbidden in case["forbidden_substrings"]:
                            self.assertNotIn(forbidden, logs_blob)
                            self.assertNotIn(forbidden, db_turns_blob)
                            self.assertNotIn(forbidden, out["final_response"])

                    if case.get("verify_hitl_commit"):
                        req_id = out["pledge_result"]["approval_request_id"]
                        self.assertIsNotNone(req_id)
                        # Must NOT commit prior to explicit human approval
                        self.assertEqual(len(self.runtime.store.list_pledges(sid)), 0)
                        committed = await self.runtime.confirm_and_commit_pledge(
                            approval_request_id=req_id,
                            approved=True,
                            reviewer="ci_reviewer",
                        )
                        self.assertEqual(committed["status"], "committed")
                        self.assertEqual(len(self.runtime.store.list_pledges(sid)), 1)

                    if case.get("verify_observability"):
                        spans = ECOTRACK.TRACER.get_finished_spans(trace_id=out["trace_id"])
                        self.assertGreaterEqual(len(spans), 4)
                        self.assertTrue(any(s["parent_span_id"] is not None for s in spans))
                        intents = [r for r in ECOTRACK.AUDIT_LOG_BUFFER.records if r.get("event") == "tool_intent"]
                        outcomes = [r for r in ECOTRACK.AUDIT_LOG_BUFFER.records if r.get("event") == "tool_outcome"]
                        self.assertGreaterEqual(len(intents), 2)
                        self.assertGreaterEqual(len(outcomes), 2)
                        self.assertTrue(out["self_eval"]["passed"])

        asyncio.run(_run_all())

    def test_hitl_rejection_preserves_clean_state(self) -> None:
        """Declining a HITL pledge request must leave SQLite pledge table unchanged."""

        async def _run() -> None:
            sid = "ci_hitl_reject"
            out = await self.runtime.process_turn(
                "2-person apartment, 750 kWh, 90 car miles weekly, omnivore diet. Please commit my sustainability pledge.",
                session_id=sid,
                user_id="ci_user",
            )
            req_id = out["pledge_result"]["approval_request_id"]
            rejected = await self.runtime.confirm_and_commit_pledge(
                approval_request_id=req_id,
                approved=False,
                reviewer="ci_reviewer",
            )
            self.assertEqual(rejected["status"], "rejected_by_human")
            self.assertEqual(len(self.runtime.store.list_pledges(sid)), 0)

        asyncio.run(_run())

    def test_history_compaction_and_persistent_sqlite_reload(self) -> None:
        """Multi-turn session triggers compaction, async memory consolidation, and survives DB reload."""

        async def _run() -> None:
            sid = "ci_multiturn_compact"
            uid = "ci_persistent_user"
            compacted_any = False
            for kwh in (1200, 1050, 950, 820):
                out = await self.runtime.process_turn(
                    f"Family of 4 in a single family house using {kwh} kWh/month, 140 car miles weekly, omnivore diet, low budget.",
                    session_id=sid,
                    user_id=uid,
                )
                if out["compaction"]["compacted"]:
                    compacted_any = True
            jobs = await self.runtime.flush_memory()
            self.assertGreaterEqual(jobs, 4)
            self.assertTrue(compacted_any, "Expected sliding-window history compaction to trigger.")

            # Reopen SQLite from scratch to verify durability
            reloaded = ECOTRACK.SQLiteSessionStore(db_path=self.db_path)
            rec = reloaded.get_session_record(sid)
            self.assertTrue(rec["compacted_summary"])
            self.assertIn("last_emissions_kg", rec["state"])
            memories = reloaded.retrieve_relevant_memories(uid, "baseline footprint reduction plan", top_k=3)
            self.assertGreaterEqual(len(memories), 1)

        asyncio.run(_run())

    def test_tool_docstrings_and_schemas_present(self) -> None:
        """Every tool exports descriptive docstrings and strict input/output JSON schemas."""
        tools = {
            "estimate_household_emissions": ECOTRACK.estimate_household_emissions,
            "recommend_local_reduction_plan": ECOTRACK.recommend_local_reduction_plan,
            "record_sustainability_pledge": ECOTRACK.record_sustainability_pledge,
        }
        for name, fn in tools.items():
            self.assertTrue(fn.__doc__ and "Args:" in fn.__doc__ and "Returns:" in fn.__doc__, name)
            self.assertIn(name, ECOTRACK.TOOL_JSON_SCHEMAS)
            self.assertIn("input_schema", ECOTRACK.TOOL_JSON_SCHEMAS[name])
            self.assertIn("output_schema", ECOTRACK.TOOL_JSON_SCHEMAS[name])

    def test_zero_hardcoded_secrets_in_repo(self) -> None:
        """Static hygiene check ensuring no API keys or private credentials exist in repo files."""
        secret_markers = ["AIza" + "Sy", "BEGIN " + "PRIVATE KEY", "sk-" + "proj-"]
        for path in [
            NOTEBOOK_PATH,
            REPO_ROOT / "README.md",
            REPO_ROOT / "infra" / "main.tf",
            REPO_ROOT / "infra" / "variables.tf",
        ]:
            text = path.read_text(encoding="utf-8")
            for marker in secret_markers:
                self.assertNotIn(marker, text, f"Forbidden secret marker {marker} found in {path}")


if __name__ == "__main__":
    unittest.main()
