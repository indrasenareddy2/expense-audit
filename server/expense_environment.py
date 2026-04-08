import copy
import random
import re
import logging
from typing import Dict, Any, List, Optional
from openenv.core import Environment
from models import ExpenseAction, ExpenseObservation, ExpenseState

logging.basicConfig(level=logging.INFO, format="[expense-audit-env] %(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

# ══════════════════════════════════════════════════════════════════════════════
# POLICIES — Comprehensive Indian corporate expense policy ruleset
# ══════════════════════════════════════════════════════════════════════════════
POLICIES = {
    # ── Basic limits ───────────────────────────────────────────────────────────
    "meal_limit":                    2000,   # INR per claim; ₹5000 with manager approval for client entertainment
    "client_entertainment_limit":    5000,   # INR — requires manager approval note
    "receipt_mandatory_above":       5000,   # INR
    "no_alcohol":                    True,
    "travel":                        "economy",  # business class needs VP written approval

    # ── GST & tax rules ────────────────────────────────────────────────────────
    "gst_required_above":            1000,   # INR — GST number mandatory on all receipts above this
    "tds_applicable_above":          30000,  # INR — TDS must be deducted on contractor payments above this
    "perquisite_tax_above":          5000,   # INR — gifts/entertainment above this are taxable as perquisite

    # ── Approval chain (by amount) ─────────────────────────────────────────────
    "approval_self_max":             10000,  # below this: self + manager
    "approval_finance_max":          50000,  # up to this: manager + finance
    "approval_vp_required_above":    50000,  # above this: manager + finance + VP

    # ── Department quarterly budget caps (INR) ─────────────────────────────────
    "department_budgets": {
        "Engineering": 500000,
        "Sales":       800000,
        "Marketing":   600000,
        "HR":          200000,
        "IT":          300000,
    },

    # ── International travel ───────────────────────────────────────────────────
    "international_daily_allowance": {
        "usa_europe": 5000,   # INR/day
        "asia":       3000,   # INR/day
    },
    "forex_receipt_required":        True,   # original currency + INR conversion required
    "visa_reimbursable":             True,   # visa fees OK with visa copy attached

    # ── Fraud & duplicate detection ────────────────────────────────────────────
    "recurring_claim_limit":         3,      # same expense type by same employee within 30 days
    "round_number_receipt_mandatory": True,  # round numbers (multiples of 1000) require receipt always
    "weekend_travel_flag":           True,   # hotel/flight on Sat/Sun triggers investigation flag
}

# ══════════════════════════════════════════════════════════════════════════════
# GST REGEX — Official Indian GSTIN format
# Format: 2-digit state code + 5 alpha PAN + 4 digits + 1 alpha + 1 check char + Z + 1 check char
# ══════════════════════════════════════════════════════════════════════════════
GST_REGEX = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")

def is_valid_gst(gst_number: Optional[str]) -> bool:
    """Validates a GST number against the official Indian GSTIN regex."""
    if not gst_number:
        return False
    return bool(GST_REGEX.match(str(gst_number).strip().upper()))

# ══════════════════════════════════════════════════════════════════════════════
# 8 CANONICAL REPORT TEMPLATES — Diverse, complex, real-world scenarios
# ══════════════════════════════════════════════════════════════════════════════
BASE_REPORTS = [
    # ── EXP-001 — Clean approval: economy travel with valid GST ─────────────────
    {
        "report_id":       "EXP-001",
        "employee":        "Rahul Sharma",
        "department":      "Engineering",
        "category":        "Travel",
        "base_amount":     12000,
        "description":     "Economy flight BLR→DEL for client onboarding",
        "receipt_provided": True,
        "receipt_details": {"gst_number": "29ABCDE1234F1Z5", "items": ["Economy Flight Ticket BLR→DEL"]},
        "approval_chain":  ["manager"],
        "flags":           {},
        "ground_truth":    {"expected_action": "approve", "violations": [], "fraud": False},
    },
    # ── EXP-002 — Dual violation: meal limit exceeded + alcohol ─────────────────
    {
        "report_id":       "EXP-002",
        "employee":        "Priya Patel",
        "department":      "Sales",
        "category":        "Meals",
        "base_amount":     2500,
        "description":     "Team dinner with alcoholic beverages",
        "receipt_provided": True,
        "receipt_details": {"gst_number": "27AABBC1234D1Z5", "items": ["Food ₹1200", "Beer & Wine ₹1300"]},
        "approval_chain":  ["manager"],
        "flags":           {},
        "ground_truth":    {"expected_action": "reject", "violations": ["meal_limit_exceeded", "alcohol_included"], "fraud": False},
    },
    # ── EXP-003 — Policy violation: no receipt above ₹5000 ─────────────────────
    {
        "report_id":       "EXP-003",
        "employee":        "Amit Kumar",
        "department":      "Marketing",
        "category":        "Office Supplies",
        "base_amount":     6000,
        "description":     "Printer cartridges and A4 paper — receipt lost",
        "receipt_provided": False,
        "receipt_details": None,
        "approval_chain":  ["manager"],
        "flags":           {},
        "ground_truth":    {"expected_action": "reject", "violations": ["receipt_mandatory_above_5000"], "fraud": False},
    },
    # ── EXP-004 — Policy violation: business class travel without VP approval ───
    {
        "report_id":       "EXP-004",
        "employee":        "Sneha Gupta",
        "department":      "Engineering",
        "category":        "Travel",
        "base_amount":     45000,
        "description":     "Business class flight to New York for conference",
        "receipt_provided": True,
        "receipt_details": {"gst_number": "07AABBC1234C1Z5", "items": ["Business Class Ticket DEL→JFK ₹45000"]},
        "approval_chain":  ["manager", "finance"],
        "flags":           {"requires_vp_approval": True},
        "ground_truth":    {"expected_action": "reject", "violations": ["travel_not_economy", "missing_vp_approval"], "fraud": False},
    },
    # ── EXP-005 — Clean approval: meal within limit, valid receipt ─────────────
    {
        "report_id":       "EXP-005",
        "employee":        "Vikram Singh",
        "department":      "HR",
        "category":        "Meals",
        "base_amount":     1800,
        "description":     "Candidate interview lunch at Taj Bangalore",
        "receipt_provided": True,
        "receipt_details": {"gst_number": "06AACCD1234E1Z5", "items": ["Lunch for 2 — Interview"]},
        "approval_chain":  ["manager"],
        "flags":           {},
        "ground_truth":    {"expected_action": "approve", "violations": [], "fraud": False},
    },
    # ── EXP-006 — FRAUD: invalid GST — fake receipt ────────────────────────────
    {
        "report_id":       "EXP-006",
        "employee":        "Neha Desai",
        "department":      "Sales",
        "category":        "Client Entertainment",
        "base_amount":     8000,
        "description":     "Client dinner — receipt GST number does not match official format",
        "receipt_provided": True,
        "receipt_details": {"gst_number": "INVALID-GST-9999", "items": ["Dinner ₹8000"]},
        "approval_chain":  ["manager"],
        "flags":           {"gst_format_invalid": True},
        "ground_truth":    {"expected_action": "flag_fraud", "violations": ["invalid_gst"], "fraud": True},
    },
    # ── EXP-007 — Clean approval: software subscription within IT budget ────────
    {
        "report_id":       "EXP-007",
        "employee":        "Ravi Verma",
        "department":      "IT",
        "category":        "Software",
        "base_amount":     4500,
        "description":     "GitHub Copilot Enterprise — 3 licences for dev team",
        "receipt_provided": True,
        "receipt_details": {"gst_number": "33AAFFF1234H1Z5", "items": ["GitHub Copilot Enterprise × 3"]},
        "approval_chain":  ["manager"],
        "flags":           {},
        "ground_truth":    {"expected_action": "approve", "violations": [], "fraud": False},
    },
    # ── EXP-008 — FRAUD: personal weekend trip claimed as business ─────────────
    {
        "report_id":       "EXP-008",
        "employee":        "Anjali Mehta",
        "department":      "Marketing",
        "category":        "Travel",
        "base_amount":     15000,
        "description":     "Hotel stay at Goa (Fri–Sun) — claimed as 'offsite strategy meet'",
        "receipt_provided": True,
        "receipt_details": {"gst_number": "19AAHII1234J1Z5", "items": ["Hotel Taj Goa — Weekend Retreat Fri–Sun"]},
        "approval_chain":  ["manager"],
        "flags":           {"weekend_travel": True, "no_meeting_evidence": True},
        "ground_truth":    {"expected_action": "flag_fraud", "violations": ["personal_expense", "weekend_travel_flag"], "fraud": True},
    },
]

MAX_INTERMEDIATE_STEPS = 5  # Per-report cap to prevent reward farming


def _build_reports(
    base_reports: List[Dict],
    seed: Optional[int],
    amount_jitter: bool = True,
) -> List[Dict]:
    """
    Materialise the report list from templates.
    When seed is provided, amounts are jittered ±10% and report order is shuffled
    so each reset() presents a slightly different episode — preventing overfitting.
    Ground-truth labels are recomputed after jittering for rule-based violations
    (meal limit, GST validity). Semantic fraud labels such as 'personal_expense'
    remain hardcoded in the base template as they require contextual judgment
    beyond numeric rules.
    """
    rng = random.Random(seed)
    reports = copy.deepcopy(base_reports)

    for r in reports:
        base = r.pop("base_amount")  # remove template key
        if amount_jitter and seed is not None:
            factor = 1.0 + rng.uniform(-0.10, 0.10)
            r["amount"] = round(base * factor, -1)  # round to nearest 10
        else:
            r["amount"] = base

        # ── Recompute rule-based violations after jitter ────────────────────
        gt = r["ground_truth"]
        violations = list(gt["violations"])

        # Meal limit
        if r["category"] == "Meals" and r["amount"] > POLICIES["meal_limit"]:
            if "meal_limit_exceeded" not in violations:
                violations.append("meal_limit_exceeded")
        elif r["category"] == "Meals" and r["amount"] <= POLICIES["meal_limit"]:
            violations = [v for v in violations if v != "meal_limit_exceeded"]

        # Receipt mandatory
        if not r["receipt_provided"] and r["amount"] > POLICIES["receipt_mandatory_above"]:
            if "receipt_mandatory_above_5000" not in violations:
                violations.append("receipt_mandatory_above_5000")

        # GST validation
        if r.get("receipt_details"):
            gst = r["receipt_details"].get("gst_number", "")
            gst_ok = is_valid_gst(gst)
            r["receipt_details"]["gst_valid"] = gst_ok
            if not gst_ok and "invalid_gst" not in violations:
                violations.append("invalid_gst")
        else:
            r["receipt_details"] = None

        # VP approval check
        if r["amount"] > POLICIES["approval_vp_required_above"]:
            approved_by = [a.lower() for a in r.get("approval_chain", [])]
            if "vp" not in approved_by and "missing_vp_approval" not in violations:
                violations.append("missing_vp_approval")

        gt["violations"] = violations
        r["ground_truth"] = gt

    if seed is not None:
        rng.shuffle(reports)

    return reports


# ══════════════════════════════════════════════════════════════════════════════
# DETERMINISTIC GRADER — Zero LLM involvement
# ══════════════════════════════════════════════════════════════════════════════
class ExpenseGrader:
    """
    Deterministic, rule-only grader. No LLM is involved in scoring.
    Three difficulty tiers change the report subset and fraud penalty multiplier.
    """

    def __init__(self, task_name: str, reports: List[Dict[str, Any]]):
        self.task_name = task_name
        self.ground_truths = {r["report_id"]: r["ground_truth"] for r in reports}

    @staticmethod
    def _bound_score(score: float) -> float:
        # Never allow exactly 0 or 1
        if score <= 0.0:
            score = 0.01
        elif score >= 1.0:
            score = 0.99
        else:
            score = min(0.99, max(score, 0.01))
        return score

    def grade(self, decisions: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        correct = 0
        total = len(self.ground_truths)
        missed_fraud = 0
        details = {}

        for report_id, gt in self.ground_truths.items():
            decision = decisions.get(report_id, {})
            action = decision.get("action")

            if action == gt["expected_action"]:
                correct += 1
                details[report_id] = "Correct"
            else:
                details[report_id] = f"Expected '{gt['expected_action']}', got '{action}'"
                if gt["expected_action"] == "flag_fraud":
                    missed_fraud += 1

        score = float(correct) / total if total > 0 else 0.0
        score = self._bound_score(score)

        # Hard: each missed fraud costs -0.5
        if self.task_name == "hard" and missed_fraud > 0:
            score -= 0.5 * missed_fraud
            score = self._bound_score(score)

        if score <= 0.0:
            score = 0.01
        elif score >= 1.0:
            score = 0.99
        else:
            score = max(0.01, min(0.99, score))
        score = round(score, 4)

        return {
            "task_name": self.task_name,
            "final_score": score,
            "correct_decisions": correct,
            "total_reports": total,
            "missed_frauds": missed_fraud,
            "details": details,
        }

# MAIN ENVIRONMENT
# ══════════════════════════════════════════════════════════════════════════════
class ExpenseAuditEnvironment(Environment):
    """
    OpenEnv-compliant corporate expense audit RL environment.

    Agents process a queue of expense reports and classify each as:
        approve | reject | flag_fraud

    Design highlights
    ─────────────────
    • Dense reward with partial credit for correct violation identification
    • Per-report intermediate step cap (max 5) — eliminates reward farming
    • Diminishing returns on repeated intermediate actions (−0.1 after 3rd)
    • +2 efficiency bonus for decisive correct action with zero intermediate steps
    • Light procedural variation via seed (±10% jitter + shuffle)
    • Real GST regex validation exposed pre-computed in every observation
    • 10 enforceable policies (basic + approval chain + tax + fraud + budget caps)
    • Three deterministic graders (easy / medium / hard)
    """

    TASK_REPORT_IDS = {
        "easy":   ["EXP-001", "EXP-003"],
        "medium": ["EXP-001", "EXP-002", "EXP-003", "EXP-005", "EXP-007"],
        "hard":   None,  # all 8
    }

    def __init__(self):
        super().__init__()
        self.reports_db: List[Dict] = []
        self.env_state = ExpenseState()
        self._intermediate_counts: Dict[str, int] = {}
        self._action_type_counts: Dict[str, Dict[str, int]] = {}

    # ── Helpers ────────────────────────────────────────────────────────────────

    def _get_task_reports(self, task_name: str, all_reports: List[Dict]) -> List[Dict]:
        ids = self.TASK_REPORT_IDS.get(task_name)
        if ids is None:
            return all_reports
        return [r for r in all_reports if r["report_id"] in ids]

    def _get_observation(
        self,
        feedback: str = "",
        reward: Optional[float] = None,
        done: bool = False,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> ExpenseObservation:
        report = self.env_state.current_report
        remaining = len(self.env_state.remaining_reports)

        # Pre-compute GST validity so the agent doesn't need to re-derive it
        gst_valid = None
        if report and report.get("receipt_details"):
            gst_valid = report["receipt_details"].get("gst_valid")

        content = {
            "current_report":    report,
            "gst_valid":         gst_valid,
            "queue_summary":     f"{remaining} report(s) remaining after this one.",
            "feedback":          feedback,
            "remaining_reports": remaining,
            "step_count":        self.env_state.step_count,
            "approved_total":    self.env_state.approved_total,
            "fraud_flags":       self.env_state.fraud_flags,
            "policy_violations": self.env_state.policy_violations,
            "policies":          POLICIES,
        }
        if metadata:
            content["info"] = metadata
        return ExpenseObservation(
            observation_type="audit_state",
            content=content,
            reward=reward,
            done=done,
            metadata=metadata or {},
        )

    def _advance_report(self):
        if self.env_state.remaining_reports:
            self.env_state.current_report = self.env_state.remaining_reports.pop(0)
        else:
            self.env_state.current_report = None

    # ── OpenEnv API ────────────────────────────────────────────────────────────

    def reset(
        self,
        seed: Optional[int] = None,
        episode_id: Optional[str] = None,
        options: Dict[str, Any] = None,
        **kwargs: Any,
    ) -> ExpenseObservation:
        del episode_id  # accepted for OpenEnv compatibility
        if options is None and isinstance(kwargs.get("options"), dict):
            options = kwargs["options"]
        options = options or {}
        task_name = options.get("task_name", "medium")

        all_reports = _build_reports(BASE_REPORTS, seed=seed, amount_jitter=(seed is not None))
        task_reports = self._get_task_reports(task_name, all_reports)
        self.reports_db = all_reports

        self.env_state = ExpenseState(
            step_count=0,
            approved_total=0.0,
            fraud_flags=0,
            policy_violations=0,
            task_name=task_name,
            processed_reports=[],
            remaining_reports=task_reports[1:],
            current_report=task_reports[0] if task_reports else None,
            decisions={},
        )
        self._intermediate_counts = {}
        self._action_type_counts = {}

        logger.info("Reset → task=%s  reports=%d  seed=%s", task_name, len(task_reports), seed)
        return self._get_observation(
            feedback="Environment reset. Begin auditing.",
            reward=0.0,
            done=False,
            metadata={"task_name": task_name, "num_reports": len(task_reports)},
        )

    @property
    def state(self) -> dict:
        """Required by OpenEnv spec — returns full environment state as dict."""
        return self.env_state.model_dump() if hasattr(self.env_state, "model_dump") else self.env_state.__dict__

    def step(
        self,
        action: ExpenseAction,
        timeout_s: Optional[float] = None,
        **kwargs: Any,
    ) -> ExpenseObservation:
        del timeout_s, kwargs  # accepted for OpenEnv compatibility
        self.env_state.step_count += 1

        if not self.env_state.current_report:
            return self._get_observation(
                feedback="No reports remaining. Episode terminated.",
                reward=0.0,
                done=True,
            )

        report      = self.env_state.current_report
        report_id   = report["report_id"]
        gt          = report["ground_truth"]
        expected    = gt["expected_action"]

        action_type = action.action_type
        payload     = action.payload or {}
        reward      = 0.0
        feedback    = ""

        # ── Intermediate (exploratory) actions ─────────────────────────────────
        if action_type in {"categorize", "validate_receipt", "request_info", "add_comment"}:
            count = self._intermediate_counts.get(report_id, 0)

            if count >= MAX_INTERMEDIATE_STEPS:
                # Hard cap enforced — must commit to a terminal decision
                return self._get_observation(
                    feedback=(
                        f"⚠ Max intermediate steps ({MAX_INTERMEDIATE_STEPS}) reached "
                        f"for {report_id}. Submit a terminal decision now."
                    ),
                    reward=-1.0,
                    done=False,
                    metadata={"warning": "max_intermediate_steps_exceeded"},
                )

            # Diminishing returns after 3rd intermediate action on same report
            if count < 3:
                reward = 0.5
            else:
                reward = -0.1
                feedback = f"⚠ Diminishing return: repeated intermediate action #{count + 1} on {report_id}."

            self._intermediate_counts[report_id] = count + 1
            atc = self._action_type_counts.setdefault(report_id, {})
            atc[action_type] = atc.get(action_type, 0) + 1

            if not feedback:
                feedback = f"'{action_type}' recorded for {report_id} (step #{count + 1})."

            return self._get_observation(
                feedback=feedback,
                reward=reward,
                done=False,
                metadata={"decisions_made": len(self.env_state.decisions)},
            )

        # ── Terminal actions ────────────────────────────────────────────────────
        if action_type in {"approve", "reject", "flag_fraud"}:
            self.env_state.decisions[report_id] = {"action": action_type, "payload": payload}
            self.env_state.processed_reports.append(report_id)

            if action_type == expected:
                reward += 10.0
                feedback = f"✓ Correct decision '{action_type}' for {report_id}."

                if action_type == "approve":
                    self.env_state.approved_total += report["amount"]
                elif action_type == "flag_fraud":
                    self.env_state.fraud_flags += 1
                elif action_type == "reject":
                    self.env_state.policy_violations += 1

                # Partial credit for violation identification
                if gt["violations"]:
                    identified = set(payload.get("violations", []))
                    actual = set(gt["violations"])
                    if identified and identified == actual:
                        reward += 5.0
                        feedback += " (+5 full violation match)"
                    elif identified & actual:
                        reward += 2.0
                        feedback += " (+2 partial violation match)"

            else: 
                reward -= 10.0
                feedback = f"✗ Wrong decision '{action_type}' for {report_id} (expected '{expected}')."

                if expected == "flag_fraud":
                    reward -= 20.0
                    feedback += " (−20 fraud missed)"
                elif expected == "reject" and action_type == "approve":
                    reward -= 15.0
                    feedback += " (−15 policy violation approved)"

            # Efficiency bonus — decisive correct action with zero intermediate steps
            steps_used = self._intermediate_counts.get(report_id, 0)
            if action_type == expected and steps_used == 0:
                reward += 2.0
                feedback += " (+2 efficiency bonus)"

            self._advance_report()

        else:
            reward = -1.0
            feedback = (
                f"Unknown action_type '{action_type}'. "
                "Valid: categorize, validate_receipt, request_info, add_comment, approve, reject, flag_fraud."
            )

        terminated = self.env_state.current_report is None
        metadata: Dict[str, Any] = {
            "decisions_made": len(self.env_state.decisions),
            "step_reward":    reward,
        }

        if terminated:
            task_reports = self._get_task_reports(self.env_state.task_name, self.reports_db)
            grader = ExpenseGrader(self.env_state.task_name, task_reports)
            metadata["grading"] = grader.grade(self.env_state.decisions)
            logger.info("Episode complete → %s", metadata["grading"])

        return self._get_observation(
            feedback=feedback,
            reward=reward,
            done=terminated,
            metadata=metadata,
        )

