"""One error type for business-rule refusals.

The same error reaches every caller in the same shape: REST gets an HTTP 4xx
with JSON, MCP gets a tool error whose text is that JSON. A clear `code` plus a
plain-English `message` lets any LLM, ours or the judges', know what to do
next (D4).
"""

from __future__ import annotations

import json
from typing import Any


class CommerceError(Exception):
    def __init__(self, code: str, message: str, status: int = 400, **details: Any):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details

    def to_dict(self) -> dict:
        return {"error": self.code, "message": self.message, **({"details": self.details} if self.details else {})}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)
