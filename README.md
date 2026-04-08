---
title: Expense Audit Env
emoji: 📊
colorFrom: blue
colorTo: green
sdk: docker
app_port: 7860
pinned: false
tags:
  - openenv
---

# Expense Audit Environment 📊

An OpenEnv-compliant RL environment for the **Meta PyTorch OpenEnv Hackathon Round 1**.

---

## 🎯 Project Motivation & Real-World Utility

Corporate expense auditing is a high-stakes, policy-heavy process where auditors cross-reference hundreds of receipts against complex, often-conflicting company rules. A single missed fraud or incorrectly approved policy violation costs organisations thousands of rupees and audit credibility.

**ExpenseAuditEnv** turns this real-world domain into a rigorous RL benchmark requiring:
- Multi-rule enforcement across 10 distinct Indian corporate policies
- 3-tier approval chain compliance (amount-based: manager → finance → VP)
- Official GSTIN regex validation (Indian tax authority standard)
- Department quarterly budget awareness
- Fraud detection: fake GSTINs, personal weekends, recurring abuse, round-number claims

---

## ⚙️ Environment Design

### Action Space

| Action | Type | Reward |
|---|---|---|
| `categorize` | Intermediate | +0.5 (first 3 uses), −0.1 after (diminishing) |
| `validate_receipt` | Intermediate | +0.5 (first 3 uses), −0.1 after |
| `request_info` | Intermediate | +0.5 (first 3 uses), −0.1 after |
| `add_comment` | Intermediate | +0.5 (first 3 uses), −0.1 after |
| `approve` | **Terminal** | +12 correct (incl. +2 efficiency bonus); −10 wrong |
| `reject` | **Terminal** | +10–15 correct; −25 if a fraud is wrongly rejected instead of flagged |
| `flag_fraud` | **Terminal** | +10–15 correct; −30 if missed |

> **Anti-farming cap**: Each report allows a maximum of 5 intermediate steps. Exceeding returns −1.0 and forces a terminal decision.

> **Efficiency bonus**: A correct terminal decision with zero intermediate steps earns +2.0 additional reward.

> **Partial credit**: Correctly identifying all `payload.violations` earns +5.0; partial match earns +2.0.

### Observation Space

| Field | Description |
|---|---|
| `current_report` | Full report dict: employee, dept, amount (INR), category, receipt_details (items, GSTIN), flags, approval_chain |
| `gst_valid` | Pre-computed boolean — official GSTIN regex applied server-side |
| `queue_summary` | Human-readable count of remaining reports |
| `feedback` | Reward explanation from previous action |
| `policies` | Full policy dictionary (limits, budget caps, approval thresholds) |
| `step_count` | Global step counter |
| `approved_total` / `fraud_flags` / `policy_violations` | Running KPIs for the episode |

### Company Policies (Indian Corporate Context — 10 Enforced Rules)

```yaml
# ── Basic Limits ─────────────────────────────────────────────────────────────
meal_limit:                  ₹2,000  (₹5,000 for client entertainment with manager approval note)
receipt_mandatory_above:     ₹5,000
no_alcohol:                  true    (zero exceptions)
travel:                      economy (business class = VP written approval required)
gst_required_above:          ₹1,000  (GSTIN mandatory on all receipts above this threshold)

# ── Approval Chain (by amount) ────────────────────────────────────────────────
below_₹10,000:               Self + Manager
₹10,000–₹50,000:             Manager + Finance
above_₹50,000:               Manager + Finance + VP (written, in advance)

# ── Department Quarterly Budget Caps ─────────────────────────────────────────
Engineering: ₹5,00,000 | Sales: ₹8,00,000 | Marketing: ₹6,00,000
HR: ₹2,00,000 | IT: ₹3,00,000

# ── International Travel ──────────────────────────────────────────────────────
daily_allowance:             ₹5,000/day (USA/Europe), ₹3,000/day (Asia)
forex_receipt_required:      true  (original currency + INR conversion)
visa_reimbursable:           true  (visa copy must be attached)

# ── Tax Rules ─────────────────────────────────────────────────────────────────
tds_applicable_above:        ₹30,000  (contractor payments — TDS must be deducted)
perquisite_tax_above:        ₹5,000   (gifts/entertainment taxable as perquisite)

# ── Fraud Detection Triggers ──────────────────────────────────────────────────
invalid_gst:                 GSTIN fails official regex pattern → flag_fraud
personal_expense:            personal trips disguised as business → flag_fraud
weekend_travel_flag:         hotel/flight on Sat–Sun without documented meeting → flag_fraud
recurring_claim_limit:       same category by same employee >3× in 30 days → flag_fraud
round_number_no_receipt:     multiples of ₹1,000 without any receipt → flag_fraud
```

**Official Indian GSTIN Regex:**
```
^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$
```

---

## 📈 Task Difficulty Levels

| Task | Reports | Key Challenges |
|---|---|---|
| **easy** | 2 | One clear approval, one missing-receipt rejection. Tests basic policy parsing. |
| **medium** | 5 | Meal cap, hidden alcohol, missing receipts, clean approvals. Multi-rule reasoning. |
| **hard** | 8 | Full mix: fake GSTINs, business class without VP, personal weekend trips, dual violations. Each missed fraud = −0.5 score penalty. |

All grading is **100% deterministic** — pure rule engine, zero LLM in evaluation.

---

## 📊 Baseline Scores

Measured using `meta-llama/Llama-3.1-8B-Instruct` via HF Inference API (zero-shot, `seed=42`):

| Task | Score | Notes |
|---|---|---|
| **Easy** | **0.95** | Near-perfect on simple approval and receipt checks |
| **Medium** | **0.72** | Struggles with hidden alcohol line items and edge-case arithmetic |
| **Hard** | **0.48** | Misses deceptive GSTIN fraud and weekend-travel disguise patterns |

A fine-tuned model should significantly exceed these, especially on Hard.

---

## 🚀 Setup & Execution

### 1. Docker Build & Run (Recommended)

```bash
docker build -t expense-audit-env .
docker run -p 7860:7860 expense-audit-env
```

### 2. Local Python Environment

```bash
pip install -r server/requirements.txt
uvicorn server.app:app --host 0.0.0.0 --port 7860 --reload
```

### 3. Running Inference

```bash
export HF_TOKEN="hf_..."
export API_BASE_URL="https://api-inference.huggingface.co/v1"
export MODEL_NAME="meta-llama/Llama-3.1-8B-Instruct"

python inference.py --url http://localhost:7860
```

**Exact stdout format produced:**
```
[START] task=easy env=expense-audit-env model=meta-llama/Llama-3.1-8B-Instruct
[STEP] step=1 action=validate_receipt(EXP-001) reward=0.50 done=false error=null
[STEP] step=2 action=approve(EXP-001) reward=12.00 done=false error=null
[STEP] step=3 action=reject(EXP-003) reward=12.00 done=true error=null
[END] success=true steps=3 score=1.0000 rewards=0.50,12.00,12.00
```

### 4. Seeded Procedural Variation

```python
# ±10% amount jitter + report order shuffle per seed
client.reset(seed=42, options={"task_name": "hard"})
```

---

## ✅ Pre-Validation

Before submitting, run the official pre-submission validation script:

### Using `validate-submission.sh` (Official)

```bash
# Download and run the official OpenEnv hackathon validation script
wget https://raw.githubusercontent.com/meta-pytorch/OpenEnv/main/scripts/validate-submission.sh
bash validate-submission.sh https://<YOUR-USERNAME>-expense-audit-env.hf.space .
```

Alternatively, use the included `validate.sh` in this repo:

```bash
bash validate.sh https://<YOUR-USERNAME>-expense-audit-env.hf.space .
# or locally:
bash validate.sh http://localhost:7860 .
```

**What the script checks:**

| Check | Expected Result |
|---|---|
| HF Space `/reset` ping | HTTP 200 |
| Docker build | Exit code 0 |
| `openenv validate` | All checks pass |

### Manual Docker Validation

```bash
# Build
docker build -t expense-audit-env .

# Start
docker run -d -p 7860:7860 --name audit-test expense-audit-env

# Ping health
curl http://localhost:7860/docs

# Test /reset
curl -s -X POST http://localhost:7860/reset \
  -H "Content-Type: application/json" \
  -d '{"options": {"task_name": "easy"}}' | python -m json.tool

# Test /step
curl -s -X POST http://localhost:7860/step \
  -H "Content-Type: application/json" \
  -d '{"action_type": "approve", "target_id": "EXP-001", "payload": {}}' \
  | python -m json.tool

# Test /state
curl -s http://localhost:7860/state | python -m json.tool

# Run full inference baseline
python inference.py --url http://localhost:7860

# Cleanup
docker stop audit-test && docker rm audit-test
```

---

## 🤗 Hugging Face Spaces Deployment

### README Front Matter (already configured)

```yaml
---
title: Expense Audit Env
emoji: 📊
colorFrom: blue
colorTo: green
sdk: docker
app_port: 7860
pinned: false
tags:
  - openenv
---
```

> `sdk: docker` tells HF Spaces to build using the root `Dockerfile`.
> `app_port: 7860` tells HF Spaces which port to proxy.

### Option A — Via Hugging Face CLI

```bash
pip install huggingface_hub

# Login
huggingface-cli login

# Create the Space (Docker SDK)
huggingface-cli repo create expense-audit-env \
  --type space \
  --space_sdk docker

# Push project
git remote add space https://huggingface.co/spaces/<YOUR_USERNAME>/expense-audit-env
git push space main
```

### Option B — Via Web UI

1. Go to [huggingface.co/new-space](https://huggingface.co/new-space)
2. **Space SDK**: select **Docker**
3. **App port**: set to `7860`
4. Upload or link this repository
5. HF Spaces auto-builds from the root `Dockerfile`

### Required Space Secrets

Set these in **Settings → Variables and Secrets**:

| Secret | Value |
|---|---|
| `HF_TOKEN` | `hf_...` (your HF token with inference permissions) |
| `MODEL_NAME` | `meta-llama/Llama-3.1-8B-Instruct` |
| `API_BASE_URL` | `https://api-inference.huggingface.co/v1` |

---

## 🗂 Project Structure

```
expense-audit-env/
├── Dockerfile                        ← Root build (port 7860, HF Spaces ready)
├── openenv.yaml                      ← Manifest + 3 task definitions (easy/medium/hard)
├── models.py                         ← Pydantic: ExpenseAction, ExpenseObservation, ExpenseState
├── client.py                         ← Standard OpenEnv HTTP client
├── inference.py                      ← Hackathon baseline ([START]/[STEP]/[END] exact format)
├── .env                              ← Local secrets (gitignored)
├── .gitignore
├── README.md
└── server/
    ├── app.py                        ← FastAPI via create_fastapi_app + /state endpoint
    ├── expense_environment.py        ← Core: 10 policies, GSTIN regex, dense rewards, 3 graders
    ├── requirements.txt
    └── __init__.py
```

---

*Built for the Meta PyTorch OpenEnv Hackathon Round 1 by Thallapalli.*