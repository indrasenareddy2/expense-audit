from pydantic import BaseModel, Field
from typing import Any, Dict, Optional, List
from openenv.core import Action, Observation

class ExpenseAction(Action):
    """
    Action representing an agent's operation on an expense report.
    Valid action_types: categorize, validate_receipt, approve, reject, flag_fraud, request_info, add_comment
    """
    action_type: str
    target_id: Optional[str] = None
    payload: Optional[Dict[str, Any]] = None

class ExpenseObservation(Observation):
    """
    Observation returned to the agent after taking an action.
    """
    observation_type: str
    content: Dict[str, Any]
    error: Optional[str] = None

class ExpenseState(BaseModel):
    """
    Tracks the full internal state of the expense auditing environment.
    """
    step_count: int = 0
    approved_total: float = 0.0
    fraud_flags: int = 0
    policy_violations: int = 0
    task_name: str = "easy"
    processed_reports: List[str] = Field(default_factory=list)
    remaining_reports: List[Dict[str, Any]] = Field(default_factory=list)
    current_report: Optional[Dict[str, Any]] = None
    decisions: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
