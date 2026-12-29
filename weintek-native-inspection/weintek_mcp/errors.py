class EngineeringError(Exception):
    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.details = details or {}

    def result(self) -> dict:
        return {"ok": False, "error": self.code, "message": str(self), **self.details}
