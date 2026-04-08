import httpx
from typing import Optional, Dict, Any, Tuple
from models import ExpenseAction, ExpenseObservation

class ExpenseAuditClient:
    """
    Standardized OpenEnv HTTP Client for ExpenseAuditEnv.
    """
    def __init__(self, base_url: str = "http://localhost:7860"):
        self.base_url = base_url
        self.client = httpx.Client(base_url=self.base_url, timeout=60.0)

    def _parse_observation(self, data: Any) -> ExpenseObservation:
        if isinstance(data, dict) and "observation" in data and isinstance(data["observation"], dict):
            data = data["observation"]
        return ExpenseObservation(**data)

    def reset(self, seed: Optional[int] = None, options: Optional[Dict[str, Any]] = None) -> Tuple[ExpenseObservation, Dict[str, Any]]:
        payload = {}
        if seed is not None:
            payload["seed"] = seed
        if options is not None:
            payload["options"] = options
            
        response = self.client.post("/reset", json=payload)
        response.raise_for_status()
        data = response.json()
        
        # Legacy tuple/list-style payload
        if isinstance(data, list) and len(data) >= 2:
            return ExpenseObservation(**data[0]), data[1]

        # Current OpenEnv returns a single observation object
        observation = self._parse_observation(data)
        info = {}
        if isinstance(data, dict):
            for key in ("metadata", "info"):
                if isinstance(data.get(key), dict):
                    info.update(data[key])
        if observation.metadata:
            info.update(observation.metadata)
        if isinstance(getattr(observation, "content", None), dict) and isinstance(observation.content.get("info"), dict):
            info.update(observation.content["info"])
        return observation, info

    def step(self, action: ExpenseAction) -> Tuple[ExpenseObservation, float, bool, bool, Dict[str, Any]]:
        # Post Pydantic dict formatting
        action_payload = action.dict() if hasattr(action, "dict") else action.__dict__
        response = self.client.post("/step", json={"action": action_payload})
        response.raise_for_status()
        data = response.json()
        
        # Legacy tuple/list-style payload
        if isinstance(data, list) and len(data) >= 5:
            return (
                ExpenseObservation(**data[0]),
                float(data[1]),
                bool(data[2]),
                bool(data[3]),
                data[4]
            )
            
        # Current OpenEnv returns a single observation object
        observation = self._parse_observation(data)
        metadata = {}
        if isinstance(data, dict):
            for key in ("metadata", "info"):
                if isinstance(data.get(key), dict):
                    metadata.update(data[key])
        if observation.metadata:
            metadata.update(observation.metadata)
        if isinstance(getattr(observation, "content", None), dict) and isinstance(observation.content.get("info"), dict):
            metadata.update(observation.content["info"])
        reward = data.get("reward", observation.reward) if isinstance(data, dict) else observation.reward
        done = data.get("done", observation.done) if isinstance(data, dict) else observation.done
        return (
            observation,
            float(reward or 0.0),
            bool(done),
            bool(metadata.get("truncated", False)),
            metadata,
        )
