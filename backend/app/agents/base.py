from app.services.model_router import ModelRouter


class BaseAgent:
    def __init__(self, model_router: ModelRouter | None = None) -> None:
        self.model_router = model_router or ModelRouter()
