"""Durable LangGraph checkpoint store, graph state types, and message serialization."""

from __future__ import annotations

import base64
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol, TypedDict
from uuid import UUID

from langgraph.checkpoint.base import (
    WRITES_IDX_MAP,
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    get_checkpoint_id,
    get_checkpoint_metadata,
)

from app.features.department_ai.model_client import (
    ModelToolCall,
    ModelTurnMessage,
)


class ToolExecutionReceipt(TypedDict):
    call_id: str
    tool_name: str
    arguments_preview: dict[str, Any]
    allowed: bool
    policy_outcome: str
    summary: str
    output_preview: dict[str, Any]


class DepartmentAgentGraphState(TypedDict):
    thread_id: str
    run_id: str
    pinned_revision_id: str
    pinned_revision_number: int
    model_provider: str
    model_name: str
    temperature: float
    max_steps: int
    max_tool_calls: int
    max_tokens: int
    tokens_used: int
    timeout_seconds: float
    elapsed_active_ms: int
    steps_used: int
    tool_calls_used: int
    messages: list[dict[str, Any]]
    pending_tool_calls: list[dict[str, Any]]
    tool_receipts: list[ToolExecutionReceipt]
    final_answer: str
    run_status: Literal["running", "waiting_for_input", "completed", "failed"]
    error_code: str | None
    error_detail: str | None


CheckpointSink = Callable[[str, dict[str, Any], dict[str, Any], int, int], None]


class DurableCheckpointStore(Protocol):
    """Durable persistence backend for LangGraph checkpoints and tool-invocation guards."""

    def save_checkpoint(
        self,
        run_id: UUID,
        checkpoint_ns: str,
        checkpoint_id: str,
        parent_checkpoint_id: str | None,
        checkpoint_type: str,
        checkpoint_b64: str,
        metadata_type: str,
        metadata_b64: str,
        blobs: list[dict[str, Any]],
    ) -> None: ...

    def save_checkpoint_writes(
        self,
        run_id: UUID,
        checkpoint_ns: str,
        checkpoint_id: str,
        task_id: str,
        task_path: str,
        writes: list[dict[str, Any]],
    ) -> None: ...

    def load_checkpoint_bundle(
        self,
        run_id: UUID,
        checkpoint_ns: str = "",
    ) -> dict[str, Any]: ...

    def get_tool_invocation(self, run_id: UUID, call_id: str) -> dict[str, Any] | None: ...

    def record_tool_invocation(
        self,
        run_id: UUID,
        call_id: str,
        tool_name: str,
        is_read_only: bool,
        status: str,
        receipt_json: dict[str, Any] | None = None,
        result_json: dict[str, Any] | None = None,
    ) -> None: ...


class _InProcessCheckpointStore:
    """Fallback store used only when no external durable store is supplied to the runner."""

    def __init__(self) -> None:
        self.checkpoints: dict[tuple[UUID, str], list[dict[str, Any]]] = {}
        self.blobs: dict[tuple[UUID, str, str, str], dict[str, Any]] = {}
        self.writes: dict[tuple[UUID, str, str, str, int], dict[str, Any]] = {}
        self.invocations: dict[tuple[UUID, str], dict[str, Any]] = {}

    def save_checkpoint(
        self,
        run_id: UUID,
        checkpoint_ns: str,
        checkpoint_id: str,
        parent_checkpoint_id: str | None,
        checkpoint_type: str,
        checkpoint_b64: str,
        metadata_type: str,
        metadata_b64: str,
        blobs: list[dict[str, Any]],
    ) -> None:
        for b in blobs:
            self.blobs[(run_id, checkpoint_ns, b["channel"], b["version"])] = {
                "checkpoint_ns": checkpoint_ns,
                **b,
            }
        items = self.checkpoints.setdefault((run_id, checkpoint_ns), [])
        items[:] = [c for c in items if c["checkpoint_id"] != checkpoint_id]
        items.append(
            {
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint_id,
                "parent_checkpoint_id": parent_checkpoint_id,
                "checkpoint_type": checkpoint_type,
                "checkpoint_b64": checkpoint_b64,
                "metadata_type": metadata_type,
                "metadata_b64": metadata_b64,
            }
        )
        items.sort(key=lambda c: c["checkpoint_id"], reverse=True)

    def save_checkpoint_writes(
        self,
        run_id: UUID,
        checkpoint_ns: str,
        checkpoint_id: str,
        task_id: str,
        task_path: str,
        writes: list[dict[str, Any]],
    ) -> None:
        for w in writes:
            key = (run_id, checkpoint_ns, checkpoint_id, task_id, int(w["idx"]))
            if key not in self.writes:
                self.writes[key] = {
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": checkpoint_id,
                    "task_id": task_id,
                    "task_path": task_path,
                    **w,
                }

    def load_checkpoint_bundle(self, run_id: UUID, checkpoint_ns: str = "") -> dict[str, Any]:
        return {
            "checkpoints": list(self.checkpoints.get((run_id, checkpoint_ns), [])),
            "blobs": [
                v
                for (rid, ns, _, _), v in self.blobs.items()
                if rid == run_id and ns == checkpoint_ns
            ],
            "writes": sorted(
                [
                    v
                    for (rid, ns, _, _, _), v in self.writes.items()
                    if rid == run_id and ns == checkpoint_ns
                ],
                key=lambda x: (x["checkpoint_id"], x["task_id"], int(x["idx"])),
            ),
        }

    def get_tool_invocation(self, run_id: UUID, call_id: str) -> dict[str, Any] | None:
        return self.invocations.get((run_id, call_id))

    def record_tool_invocation(
        self,
        run_id: UUID,
        call_id: str,
        tool_name: str,
        is_read_only: bool,
        status: str,
        receipt_json: dict[str, Any] | None = None,
        result_json: dict[str, Any] | None = None,
    ) -> None:
        prev = self.invocations.get((run_id, call_id)) or {}
        self.invocations[(run_id, call_id)] = {
            "call_id": call_id,
            "tool_name": tool_name,
            "is_read_only": is_read_only,
            "status": status,
            "receipt_json": receipt_json if receipt_json is not None else prev.get("receipt_json"),
            "result_json": result_json if result_json is not None else prev.get("result_json"),
        }


class DurableDepartmentCheckpointSaver(BaseCheckpointSaver[str]):
    """LangGraph 1.2.25 BaseCheckpointSaver backed by a durable repository store."""

    def __init__(
        self,
        *,
        run_id: UUID,
        store: DurableCheckpointStore,
        on_checkpoint: CheckpointSink | None = None,
    ) -> None:
        super().__init__()
        self._run_id = run_id
        self._store = store
        self._on_checkpoint = on_checkpoint

    def _encode_typed(self, value: Any) -> tuple[str, str]:
        typ, raw = self.serde.dumps_typed(value)
        return typ, base64.b64encode(raw).decode("ascii")

    def _decode_typed(self, typ: str, b64: str) -> Any:
        raw = base64.b64decode(b64.encode("ascii")) if b64 else b""
        return self.serde.loads_typed((typ, raw))

    def put(
        self,
        config: Any,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> Any:
        c = checkpoint.copy()
        thread_id = config["configurable"]["thread_id"]
        checkpoint_ns = config["configurable"].get("checkpoint_ns", "")
        values: dict[str, Any] = c.pop("channel_values")  # type: ignore[misc]

        blobs: list[dict[str, Any]] = []
        for k, v in new_versions.items():
            if k in values:
                vt, vb64 = self._encode_typed(values[k])
            else:
                vt, vb64 = "empty", ""
            blobs.append(
                {
                    "channel": str(k),
                    "version": str(v),
                    "value_type": vt,
                    "value_b64": vb64,
                }
            )

        ckpt_type, ckpt_b64 = self._encode_typed(c)
        meta_type, meta_b64 = self._encode_typed(get_checkpoint_metadata(config, metadata))
        parent_id = config["configurable"].get("checkpoint_id")

        self._store.save_checkpoint(
            self._run_id,
            checkpoint_ns,
            checkpoint["id"],
            parent_id,
            ckpt_type,
            ckpt_b64,
            meta_type,
            meta_b64,
            blobs,
        )

        if self._on_checkpoint is not None and isinstance(values, dict) and values.get("run_id"):
            snapshot_payload = {
                "checkpoint_id": checkpoint["id"],
                "steps_used": int(values.get("steps_used", 0)),
                "tool_calls_used": int(values.get("tool_calls_used", 0)),
                "elapsed_active_ms": int(values.get("elapsed_active_ms", 0)),
                "run_status": values.get("run_status", "running"),
                "pinned_revision_id": values.get("pinned_revision_id"),
                "pinned_revision_number": values.get("pinned_revision_number"),
            }
            self._on_checkpoint(
                "department_ai.checkpoint_saved",
                {
                    "checkpoint_id": checkpoint["id"],
                    "steps_used": int(values.get("steps_used", 0)),
                    "tool_calls_used": int(values.get("tool_calls_used", 0)),
                    "elapsed_active_ms": int(values.get("elapsed_active_ms", 0)),
                    "run_status": values.get("run_status", "running"),
                },
                snapshot_payload,
                int(values.get("steps_used", 0)),
                int(values.get("tool_calls_used", 0)),
            )

        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint["id"],
            }
        }

    def put_writes(
        self,
        config: Any,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        checkpoint_ns = config["configurable"].get("checkpoint_ns", "")
        checkpoint_id = config["configurable"]["checkpoint_id"]
        encoded_writes: list[dict[str, Any]] = []
        for idx, (channel, value) in enumerate(writes):
            mapped_idx = WRITES_IDX_MAP.get(channel, idx)
            vt, vb64 = self._encode_typed(value)
            encoded_writes.append(
                {
                    "idx": mapped_idx,
                    "channel": str(channel),
                    "value_type": vt,
                    "value_b64": vb64,
                }
            )
        self._store.save_checkpoint_writes(
            self._run_id,
            checkpoint_ns,
            checkpoint_id,
            task_id,
            task_path,
            encoded_writes,
        )

    def _hydrate_tuple(
        self,
        thread_id: str,
        checkpoint_ns: str,
        row: dict[str, Any],
        blobs_map: dict[tuple[str, str], tuple[str, str]],
        writes_by_ckpt: dict[str, list[dict[str, Any]]],
    ) -> CheckpointTuple:
        checkpoint_id = row["checkpoint_id"]
        checkpoint_: Checkpoint = self._decode_typed(row["checkpoint_type"], row["checkpoint_b64"])
        channel_values: dict[str, Any] = {}
        for k, v in checkpoint_["channel_versions"].items():
            blob = blobs_map.get((str(k), str(v)))
            if blob and blob[0] != "empty":
                channel_values[str(k)] = self._decode_typed(blob[0], blob[1])

        pending_writes = [
            (
                w["task_id"],
                w["channel"],
                self._decode_typed(w["value_type"], w["value_b64"]),
            )
            for w in writes_by_ckpt.get(checkpoint_id, [])
        ]
        parent_id = row.get("parent_checkpoint_id")
        return CheckpointTuple(
            config={
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": checkpoint_id,
                }
            },
            checkpoint={
                **checkpoint_,
                "channel_values": channel_values,
            },
            metadata=self._decode_typed(row["metadata_type"], row["metadata_b64"]),
            parent_config=(
                {
                    "configurable": {
                        "thread_id": thread_id,
                        "checkpoint_ns": checkpoint_ns,
                        "checkpoint_id": parent_id,
                    }
                }
                if parent_id
                else None
            ),
            pending_writes=pending_writes,
        )

    def get_tuple(self, config: Any) -> CheckpointTuple | None:
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", ""))
        bundle = self._store.load_checkpoint_bundle(self._run_id, checkpoint_ns)
        ckpts: list[dict[str, Any]] = bundle.get("checkpoints") or []
        if not ckpts:
            return None

        blobs_map = {
            (str(b["channel"]), str(b["version"])): (str(b["value_type"]), str(b["value_b64"]))
            for b in bundle.get("blobs") or []
        }
        writes_by_ckpt: dict[str, list[dict[str, Any]]] = {}
        for w in bundle.get("writes") or []:
            writes_by_ckpt.setdefault(str(w["checkpoint_id"]), []).append(w)

        requested_id = get_checkpoint_id(config)
        target: dict[str, Any] | None = None
        if requested_id:
            target = next((c for c in ckpts if c["checkpoint_id"] == requested_id), None)
        else:
            target = max(ckpts, key=lambda c: str(c["checkpoint_id"]))
        if target is None:
            return None
        return self._hydrate_tuple(thread_id, checkpoint_ns, target, blobs_map, writes_by_ckpt)

    def list(
        self,
        config: Any | None,
        *,
        filter: dict[str, Any] | None = None,
        before: Any | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        if config is None:
            return
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", ""))
        requested_id = get_checkpoint_id(config)
        before_id = get_checkpoint_id(before) if before else None

        bundle = self._store.load_checkpoint_bundle(self._run_id, checkpoint_ns)
        blobs_map = {
            (str(b["channel"]), str(b["version"])): (str(b["value_type"]), str(b["value_b64"]))
            for b in bundle.get("blobs") or []
        }
        writes_by_ckpt: dict[str, list[dict[str, Any]]] = {}
        for w in bundle.get("writes") or []:
            writes_by_ckpt.setdefault(str(w["checkpoint_id"]), []).append(w)

        ckpts = sorted(
            bundle.get("checkpoints") or [],
            key=lambda c: str(c["checkpoint_id"]),
            reverse=True,
        )
        emitted = 0
        for row in ckpts:
            cid = str(row["checkpoint_id"])
            if requested_id and cid != requested_id:
                continue
            if before_id and cid >= before_id:
                continue
            tup = self._hydrate_tuple(thread_id, checkpoint_ns, row, blobs_map, writes_by_ckpt)
            if filter and not all(tup.metadata.get(k) == v for k, v in filter.items()):
                continue
            yield tup
            emitted += 1
            if limit is not None and emitted >= limit:
                return


@dataclass(frozen=True)
class RunExecutionResult:
    status: Literal["completed", "waiting_for_input", "failed"]
    assistant_text: str | None
    steps_used: int
    tool_calls_used: int
    duration_ms: int
    elapsed_active_ms: int
    error_code: str | None
    error_detail: str | None
    tool_receipts: list[ToolExecutionReceipt]
    checkpoint_state: dict[str, Any]


def _serialize_message(msg: ModelTurnMessage) -> dict[str, Any]:
    return {
        "role": msg.role,
        "content": msg.content,
        "tool_calls": [
            {
                "call_id": tc.call_id,
                "tool_name": tc.tool_name,
                "arguments": dict(tc.arguments),
                "thought_signature": tc.thought_signature,
                "has_provider_call_id": tc.has_provider_call_id,
            }
            for tc in msg.tool_calls
        ],
        "tool_call_id": msg.tool_call_id,
        "tool_name": msg.tool_name,
    }


def _deserialize_messages(raw_list: list[dict[str, Any]]) -> list[ModelTurnMessage]:
    return [
        ModelTurnMessage(
            role=item["role"],
            content=str(item.get("content", "")),
            tool_calls=[
                ModelToolCall(
                    call_id=tc["call_id"],
                    tool_name=tc["tool_name"],
                    arguments=dict(tc.get("arguments") or {}),
                    thought_signature=tc.get("thought_signature"),
                    has_provider_call_id=bool(tc.get("has_provider_call_id", False)),
                )
                for tc in item.get("tool_calls") or []
            ],
            tool_call_id=item.get("tool_call_id"),
            tool_name=item.get("tool_name"),
        )
        for item in raw_list
    ]
