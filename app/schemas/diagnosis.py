from pydantic import BaseModel
from typing import List, Optional


class ChecklistSubmit(BaseModel):
    id_log: int
    selected_symptom_ids: List[str]
    # TH3.1: Người dùng nhấn "Kiểm tra dựa trên checklist"


class DiagnosisUpdate(BaseModel):
    id_log: int
    action: str  # "ignore", "apply_auto", "confirm_checklist"