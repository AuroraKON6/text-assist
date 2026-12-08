"""CompactionCheckpoint: immutable, resumable compression checkpoints.

A checkpoint never contains API keys and is never logged in full. It records
``source_checksum`` and ``document_revision`` so a modified source invalidates
stale checkpoints instead of silently reusing wrong results.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field

from app.services.longform.capsule import DocumentContextCapsule, checksum


@dataclass
class PromptSnapshot:
    profile: str
    version: str
    checksum: str


@dataclass
class ModelSnapshot:
    profile: str
    context_window_tokens: int
    thinking_mode: str


@dataclass
class CompactionCheckpoint:
    checkpoint_id: str
    document_id: str
    document_revision: int
    source_checksum: str
    created_at: float
    compaction_level: int
    covered_range: dict
    capsule: DocumentContextCapsule
    prompt_snapshot: PromptSnapshot
    model_snapshot: ModelSnapshot
    completed_chunks: dict = field(default_factory=dict)  # seq -> result
    open_issues: list = field(default_factory=list)

    @staticmethod
    def create(
        document_id: str,
        document_revision: int,
        text: str,
        capsule: DocumentContextCapsule,
        prompt_snapshot: PromptSnapshot,
        model_snapshot: ModelSnapshot,
        covered_range: dict,
        compaction_level: int = 1,
    ) -> CompactionCheckpoint:
        return CompactionCheckpoint(
            checkpoint_id=uuid.uuid4().hex,
            document_id=document_id,
            document_revision=document_revision,
            source_checksum=checksum(text),
            created_at=time.time(),
            compaction_level=compaction_level,
            covered_range=covered_range,
            capsule=capsule,
            prompt_snapshot=prompt_snapshot,
            model_snapshot=model_snapshot,
        )

    def is_compatible(self, text: str, document_revision: int) -> bool:
        """Old checkpoints must not be reused if the source changed."""
        return (
            checksum(text) == self.source_checksum
            and document_revision == self.document_revision
        )

    def mark_chunk(self, sequence: int, result: dict) -> None:
        self.completed_chunks[sequence] = result

    def pending_sequences(self, total: int) -> list:
        return [seq for seq in range(1, total + 1) if seq not in self.completed_chunks]
