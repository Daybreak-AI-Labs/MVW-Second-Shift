"""Saved receipts for atomic, revision-bound goal mutations."""
from __future__ import annotations

LIVE_FINISH_RECEIPT_KIND = "external_live_finish"
LIVE_FINISH_RECEIPT_OPERATION = "v1"
LIVE_FINISH_RECOVERY_OPERATION = "v2"

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS goal_mutation_receipts ("
    "goal_id INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE, kind TEXT NOT NULL, "
    "operation_id TEXT NOT NULL, actor TEXT NOT NULL, request_hash TEXT NOT NULL, "
    "receipt TEXT NOT NULL, created_at DOUBLE PRECISION NOT NULL, "
    "PRIMARY KEY(goal_id, kind, operation_id, actor))"
)
