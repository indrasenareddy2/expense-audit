import os
from openenv.core.env_server import create_app
from server.expense_environment import ExpenseAuditEnvironment
from models import ExpenseAction, ExpenseObservation
from fastapi.responses import RedirectResponse

# Keep a shared singleton so /reset and /step stay stateful across HTTP requests.
_shared_env = ExpenseAuditEnvironment()

# OpenEnv expects an env factory and schema classes.
app = create_app(
    env=lambda: _shared_env,
    action_cls=ExpenseAction,
    observation_cls=ExpenseObservation,
)
app.title = "Expense Audit Environment API"


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    enable_web = os.getenv("ENABLE_WEB_INTERFACE", "false").lower() in ("true", "1", "yes")
    return RedirectResponse(url="/web" if enable_web else "/docs", status_code=307)


@app.get("/healthz", include_in_schema=False)
def healthz() -> dict:
    return {"status": "ok"}


def main() -> None:
    import uvicorn

    uvicorn.run("server.app:app", host="0.0.0.0", port=7860, reload=False)


if __name__ == "__main__":
    main()
