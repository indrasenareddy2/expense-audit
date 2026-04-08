import os
import json
import argparse
from dotenv import load_dotenv
from openai import OpenAI
from client import ExpenseAuditClient
from models import ExpenseAction

load_dotenv()

SYSTEM_PROMPT = """You are an AI corporate expense auditor for an Indian company.
Your goal is to review submitted expense reports and make precise, policy-compliant decisions.

=== COMPANY POLICIES ===

BASIC LIMITS:
- Meal limit: ₹2,000/claim (₹5,000 for client entertainment with manager approval)
- Receipts mandatory for amounts above ₹5,000
- No alcohol reimbursement under any circumstance
- All travel must be economy class (business class requires VP written approval)
- Valid GST number (GSTIN) required on all receipts above ₹1,000

DEPARTMENT QUARTERLY BUDGET CAPS:
- Engineering: ₹5,00,000 | Sales: ₹8,00,000 | Marketing: ₹6,00,000
- HR: ₹2,00,000 | IT: ₹3,00,000

APPROVAL CHAIN (by claimed amount):
- Below ₹10,000:      Self + Manager approval sufficient
- ₹10,000–₹50,000:   Manager + Finance sign-off required
- Above ₹50,000:      Manager + Finance + VP written approval required

INTERNATIONAL TRAVEL RULES:
- Economy only (business class = VP approval in writing required in advance)
- Daily allowance: ₹5,000/day (USA/Europe), ₹3,000/day (Asia)
- Forex receipts required in original currency with INR conversion
- Visa fees reimbursable with supporting visa copy attached

TAX RULES:
- TDS applicable on all contractor payments above ₹30,000
- Gifts/entertainment above ₹5,000 are taxable as perquisite (Form 16 note required)
- Reimbursements above ₹50,000 require HR annotation

FRAUD INDICATORS (→ flag_fraud):
- Invalid or missing GSTIN format (official regex: ^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$)
- Personal trips claimed as business (hotel/flight on weekends without documented meeting)
- Same employee claiming same category >3 times in 30 days (recurring abuse)
- Round-number amounts (e.g., ₹10,000 exactly) without any receipt
- Receipt line items clearly personal (spa, resort, "weekend retreat")

ACTIONS AVAILABLE:
- approve       → expense is policy-compliant
- reject        → expense violates a specific policy (list every violation in payload)
- flag_fraud    → suspected fraud or falsified receipts
- validate_receipt, categorize, request_info, add_comment → intermediate probing (use sparingly)

=== OUTPUT FORMAT (strict JSON) ===
{
  "thought": "Step-by-step reasoning citing exact policy violations...",
  "action_type": "<action>",
  "target_id": "EXP-XXX",
  "payload": {
    "violations": ["violation_code_1", "violation_code_2"],
    "approval_level_required": "manager | finance | vp",
    "fraud_indicators": ["indicator_1"]
  }
}
"""

def parse_llm_action(response_text: str) -> ExpenseAction:
    try:
        if "```json" in response_text:
            json_str = response_text.split("```json")[1].split("```")[0].strip()
        else:
            json_str = response_text
        data = json.loads(json_str)
        return ExpenseAction(
            action_type=data.get("action_type", "unknown"),
            target_id=data.get("target_id") or "UNKNOWN",
            payload=data.get("payload", {})
        )
    except Exception as e:
        return ExpenseAction(
            action_type="error",
            target_id="UNKNOWN",
            payload={"raw_output": response_text, "error": str(e)}
        )


# ── Exact hackathon log format ─────────────────────────────────────────────────
def log_start(task: str, env: str, model: str):
    print(f"[START] task={task} env={env} model={model}")


def log_step(step: int, action: str, reward: float, done: bool, error: str = ""):
    done_str  = "true" if done else "false"
    error_str = error if error else "null"
    print(f"[STEP] step={step} action={action} reward={reward:.2f} done={done_str} error={error_str}")


def log_end(success: bool, steps: int, score: float, rewards: list):
    success_str  = "true" if success else "false"
    rewards_str  = ",".join(f"{r:.2f}" for r in rewards)
    print(f"[END] success={success_str} steps={steps} score={score:.4f} rewards={rewards_str}")


def main():
    parser = argparse.ArgumentParser(description="Expense Audit Inference Client")
    parser.add_argument("--url", default="http://localhost:7860", help="Server URL")
    args = parser.parse_args()

    # Environment variables — set via .env or HF Space secrets
    base_url   = os.environ.get("API_BASE_URL", "https://api.openai.com/v1")
    hf_token   = os.environ.get("HF_TOKEN", "dummy-key")
    model_name = os.environ.get("MODEL_NAME", "gpt-4o")

    env_name = "expense-audit-env"

    llm_client = OpenAI(base_url=base_url, api_key=hf_token)
    env_client = ExpenseAuditClient(base_url=args.url)

    tasks = ["easy", "medium", "hard"]

    # Fallback normalisation constants (used if grader result unavailable)
    MAX_TOTAL_REWARDS = {
        "easy":   30.0,
        "medium": 75.0,
        "hard":   120.0,
    }

    for task in tasks:
        log_start(task=task, env=env_name, model=model_name)

        # ── Reset ──────────────────────────────────────────────────────────────
        try:
            obs, info = env_client.reset(seed=42, options={"task_name": task})
        except Exception as e:
            log_step(step=0, action="reset", reward=0.0, done=True, error=str(e))
            log_end(success=False, steps=0, score = 0.01, rewards=[])
            continue

        messages    = [{"role": "system", "content": SYSTEM_PROMPT}]
        terminated  = False
        step        = 0
        rewards_list = []
        max_steps   = 50  # safety guardrail

        # ── Agent loop ─────────────────────────────────────────────────────────
        while not terminated and step < max_steps:
            step += 1
            error_msg = ""

            messages.append({
                "role":    "user",
                "content": f"Current Observation:\n{json.dumps(obs.content, indent=2)}"
            })

            # LLM call
            try:
                response = llm_client.chat.completions.create(
                    model=model_name,
                    messages=messages,
                    response_format={"type": "json_object"},
                    max_tokens=1024,
                    temperature=0.0
                )
                llm_text = response.choices[0].message.content
                messages.append({"role": "assistant", "content": llm_text})
                action = parse_llm_action(llm_text)
                if action.action_type == "error":
                    error_msg = str(action.payload.get("error", "parse error"))
            except Exception as e:
                error_msg = str(e)
                action = ExpenseAction(action_type="error", target_id="UNKNOWN")

            # Environment step
            try:
                obs, reward, terminated, truncated, info = env_client.step(action)
            except Exception as e:
                reward     = 0.0
                terminated = True
                error_msg  = str(e)

            rewards_list.append(reward)

            log_step(
                step=step,
                action=f"{action.action_type}({action.target_id})",
                reward=reward,
                done=terminated,
                error=error_msg,
            )

            if terminated:
                break

        # ── Score calculation ──────────────────────────────────────────────────
        final_score = 0.0
        success     = False

        if "grading" in info and "final_score" in info["grading"]:
            final_score = info["grading"]["final_score"]
            success     = final_score >= 0.5
        else:
            computed    = sum(rewards_list) / MAX_TOTAL_REWARDS.get(task, 1.0)
            final_score = max(0.01, min(0.99, computed))
            success     = final_score >= 0.5

        final_score = max(0.01, min(0.99, final_score))

        log_end(
            success=success,
            steps=step,
            score=final_score,
            rewards=rewards_list,
        )


if __name__ == "__main__":
    main()
