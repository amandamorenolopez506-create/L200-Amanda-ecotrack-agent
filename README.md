# EcoTrack: Household Sustainability Coach (Agent for Good)

**EcoTrack** is an open, zero-key-ready multi-agent sustainability coach built with **Google Agent Development Kit (ADK)** patterns for the **AI in 5 Days — Agents for Good** track. It estimates a household's monthly and annual carbon footprint across electricity, transportation, diet, and landfill waste, generates a renter-friendly, budget-aware 30-day reduction roadmap, audits claims against an explicit sustainability constitution, enforces a Human-in-the-Loop confirmation gate before committing community pledges, redacts PII before logging or saving memory, and persists household progress in SQLite.

---

## Problem & Solution

- **Problem:** Household energy, commuting, food, and waste decisions represent a significant share of urban carbon emissions, yet individuals struggle to translate utility bills and daily routines into realistic, high-impact actions tailored to their housing and budget.
- **Solution:** EcoTrack breaks the workflow into three focused agents orchestrated by an ADK `SequentialAgent` pipeline (`Intake Estimator` -> `Action Planner` -> `Impact Auditor`) backed by strict JSON schemas, guided error recovery, strategic Flash/Pro model routing, OpenTelemetry distributed tracing, structured JSON intent/outcome logging, and persistent SQLite memory.
- **Zero-Key Kaggle Accessibility:** Every cell in `ecotrack_sustainability_agent_kaggle.ipynb` runs end-to-end on Kaggle CPU with **no API key**, **no GPU**, and **no Google Cloud SDK setup** using a deterministic ADK `BaseLlm` fallback (`DeterministicEcoTrackLlm`). When a `GEMINI_API_KEY` is securely injected (via Kaggle Secrets, Google Cloud Secret Manager, or environment variables), the same pipeline upgrades automatically to live Gemini models (`gemini-2.5-flash` + `gemini-2.5-pro`).

---

## Architecture

```text
User Input (Household Energy, Commute, Diet, Waste, Pledge Request)
   │
   ▼
[EcoTrackGuardrailPlugin — ADK BasePlugin]
   ├── before_model_callback: Prompt-Injection Block + PII Redaction (Regex / Cloud DLP)
   ├── before_tool_callback:  Intent Logging + Human-in-the-Loop Pledge Gate
   ├── after_tool_callback:   Outcome Logging + Output PII Scrub
   └── after_model_callback:  Constitutional Self-Evaluation (SelfEvaluator)
   │
   ▼
[ADK App (EventsCompactionConfig) -> SequentialAgent: ecotrack_sustainability_pipeline]
   ├── 1. intake_estimator_agent  (Flash Tier) ──▶ estimate_household_emissions
   ├── 2. action_planner_agent    (Pro Tier)   ──▶ recommend_local_reduction_plan
   └── 3. impact_auditor_agent    (Pro Tier)   ──▶ Self-Eval + record_sustainability_pledge (HITL)
   │
   ├──▶ [Context & Memory] SQLiteSessionStore + ConversationHistoryCompactor + AsyncMemoryConsolidator
   └──▶ [Observability]    JsonLogFormatter (Intent vs. Outcome) + OpenTelemetry Linked Spans
```

---

## Repository Structure

```text
.
├── ecotrack_sustainability_agent_kaggle.ipynb  # Self-contained interactive Kaggle notebook
├── README.md                                   # Architecture, rubric map, ADK CLI & deploy docs
├── requirements.txt                            # Python dependencies (ADK, Pydantic, OTel, GCP)
├── infra/
│   ├── main.tf                                 # Terraform IaC: Cloud Run, Secret Manager, IAM, Logging
│   └── variables.tf                            # Parameterized Terraform variables (no real secrets)
└── tests/
    ├── eval_dataset.json                       # 10 golden regression evaluation scenarios
    └── test_eval_suite.py                      # Automated CI regression suite (unittest / pytest)
```

---

## 95-Point Assessment Rubric Mapping

| Category | Criterion | Evidence in Repository |
| :--- | :--- | :--- |
| **1. Tool & Interface Design** | Comprehensive Tool Docstrings | `ecotrack_sustainability_agent_kaggle.ipynb` (Section 3): Google-style docstrings for all 3 tools detailing purpose, units, bounds, and return contracts |
| | Descriptive Naming | `estimate_household_emissions`, `recommend_local_reduction_plan`, `record_sustainability_pledge` |
| | Explicit JSON Schemas | Strict Pydantic v2 input/output models (`extra="forbid"`) + exported `TOOL_JSON_SCHEMAS` |
| | Guided Error Handling | `build_guided_error()` returns `error_code`, `message`, `recovery_instructions`, and `allowed_values` instead of crashing |
| **2. Context & Memory** | Robust System Instructions | `ECOTRACK_CONSTITUTION` + stage-specific specialist instructions (`Section 4`) |
| | History Compaction | ADK `EventsCompactionConfig` + token-threshold sliding-window `ConversationHistoryCompactor` |
| | Persistent Session State | `SQLiteSessionStore` (+ ADK `DatabaseSessionService` support) with TF-IDF semantic memory retrieval across restarts |
| | Async Memory Operations | Non-blocking `AsyncMemoryConsolidator` running extraction/persistence via `asyncio.create_task` |
| **3. Orchestration & Logic** | Multi-Agent Patterns | ADK `SequentialAgent` orchestrating `intake_estimator_agent`, `action_planner_agent`, and `impact_auditor_agent` |
| | Strategic Model Routing | `ModelRouter` routes fast intake/summarization to Flash tier and multi-constraint planning/auditing to Pro tier |
| | Guardrails & Policy Plugins | `EcoTrackGuardrailPlugin` (`BasePlugin` callbacks) + `SelfEvaluator` constitutional self-audit |
| | Human-in-the-Loop Hooks | `HumanApprovalGate` explicitly pauses `record_sustainability_pledge` until human confirmation token is granted |
| **4. Observability & Tracing** | Structured JSON Logging | Python `logging` + `JsonLogFormatter` emitting single-line structured JSON with trace/span metadata |
| | Intent vs. Outcome Capture | `IntentOutcomeLogger` emits correlated `tool_intent` (pre-call) and `tool_outcome` (post-call) events |
| | Distributed Tracing | `DistributedTracer` using `opentelemetry.trace` parent/child spans across request, agents, tools, and async memory |
| | PII Redaction | `PIIRedactor` (regex + optional Google Cloud DLP v2) scrubs emails, phones, SSNs, addresses, and cards before logging and SQLite writes |
| **5. Infrastructure & CI/CD** | Automated Evaluation Suites | `tests/eval_dataset.json` + `tests/test_eval_suite.py` + Notebook Section 9 regression scorecard |
| | Infrastructure as Code | `infra/main.tf` + `infra/variables.tf` (Terraform) + ADK Agent CLI lifecycle commands below |
| | Secure Secret Management | `SecretManagerLoader` (Kaggle Secrets -> GCP Secret Manager -> Env -> Zero-Key Local Mode); zero hardcoded keys |

---

## Quickstart: Run on Kaggle (Zero API Keys Required)

1. Open [Kaggle Notebooks](https://www.kaggle.com/code) and click **New Notebook**.
2. Choose **File -> Import Notebook** and upload `ecotrack_sustainability_agent_kaggle.ipynb`.
3. Leave accelerator on **None (CPU)** — no GPU, no API key, and no Google Cloud SDK setup is required.
4. Click **Run All**. Every cell runs top-to-bottom, exercising:
   - Multi-agent household footprint estimation and 30-day planning
   - Live PII redaction, structured JSON Intent-vs-Outcome logs, and linked OpenTelemetry spans
   - Guided error recovery, prompt-injection defense, and Human-in-the-Loop pledge approval
   - Multi-turn SQLite persistence, sliding-window history compaction, and async memory consolidation
   - The 10-case automated Golden Evaluation Scorecard (`10/10 PASSED`)

*(Optional)* If you later add a Gemini API key in Kaggle via **Add-ons -> Secrets -> Add a new secret** named `GEMINI_API_KEY`, `SecretManagerLoader` detects it automatically without modifying any code.

---

## Local Testing & Automated Evaluation Suite

Run the full automated regression suite with zero external dependencies using Python 3's built-in `unittest` runner:

```bash
python3 -m unittest discover -s tests -v
```

Or with `pytest` after installing dependencies:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -v
```

---

## Google ADK / Agent CLI Workflow

EcoTrack follows standard Google ADK (`google-adk`) project and CLI conventions for local development, trajectory evaluation, and managed deployment:

```bash
# 1. Scaffold or inspect an ADK agent workspace
adk create ecotrack_app

# 2. Run the agent interactively in the terminal
adk run ecotrack_app

# 3. Launch the local ADK Web Inspector UI (inspect events, state deltas, and traces)
adk web .

# 4. Run ADK trajectory evaluations against golden evaluation datasets
adk eval ecotrack_app tests/eval_dataset.json

# 5. Deploy to Google Cloud Run or Vertex AI Agent Engine
adk deploy cloud_run \
  --project="your-gcp-project-id" \
  --region="us-central1" \
  --service_name="ecotrack-sustainability-agent" \
  ecotrack_app

adk deploy agent_engine \
  --project="your-gcp-project-id" \
  --region="us-central1" \
  ecotrack_app
```

---

## Infrastructure as Code (Terraform) & Secret Injection

The `infra/` directory defines reproducible Google Cloud infrastructure for production deployment (required APIs, least-privilege service account, Secret Manager container, Cloud Run v2 service with secret reference mounting, and Cloud Logging guardrail metric):

```bash
cd infra
terraform init
terraform plan -var="project_id=your-gcp-project-id"
terraform apply -var="project_id=your-gcp-project-id"

# Inject the Gemini API key version out-of-band (never stored in Git or Terraform state)
printf '%s' "$GEMINI_API_KEY" | gcloud secrets versions add ecotrack-gemini-api-key --data-file=-
```

---

## License

Apache 2.0 — created as an open educational **Agent for Good** project.
