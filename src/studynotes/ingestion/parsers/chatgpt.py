"""Parser for ChatGPT conversation JSON exports."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from studynotes.ingestion.models import (
    ConversationMessage,
    DocumentRecord,
    SourceMetadata,
    TextSegment,
)


class ChatGPTExportError(ValueError):
    """Raised when JSON is valid but is not a recognized conversation export."""

    def __init__(self, message: str, code: str = "invalid_chatgpt_export") -> None:
        super().__init__(message)
        self.code = code


def parse_chatgpt_export(path: Path, source: SourceMetadata) -> tuple[DocumentRecord, ...]:
    with path.open("r", encoding="utf-8-sig") as stream:
        payload = json.load(stream)

    if isinstance(payload, dict) and isinstance(payload.get("conversations"), list):
        conversations = payload["conversations"]
    elif isinstance(payload, list):
        conversations = payload
    elif isinstance(payload, dict) and ("mapping" in payload or "messages" in payload):
        conversations = [payload]
    else:
        raise ChatGPTExportError("The JSON does not contain recognized conversation data.")
    if not conversations:
        raise ChatGPTExportError(
            "The conversation export contains no conversations.", code="empty_chatgpt_export"
        )

    records: list[DocumentRecord] = []
    for index, conversation in enumerate(conversations):
        if not isinstance(conversation, dict):
            raise ChatGPTExportError("A conversation entry is not a JSON object.")
        records.append(_parse_conversation(conversation, source, index))
    return tuple(records)


def _parse_conversation(
    conversation: dict[str, Any], source: SourceMetadata, index: int
) -> DocumentRecord:
    mapping = conversation.get("mapping")
    if isinstance(mapping, dict):
        messages, segments = _parse_mapping(mapping, conversation.get("current_node"))
    elif isinstance(conversation.get("messages"), list):
        messages, segments = _parse_message_list(conversation["messages"])
    else:
        raise ChatGPTExportError("A conversation has no supported mapping or messages list.")

    conversation_id = str(conversation.get("id") or f"conversation-{index + 1}")
    title = str(conversation.get("title") or f"{source.name} ({index + 1})")
    metadata = {
        key: value for key, value in conversation.items() if key not in {"mapping", "messages"}
    }
    return DocumentRecord(
        document_id=f"{source.source_id}:{conversation_id}",
        kind="chatgpt_conversation",
        title=title,
        source=source,
        metadata=metadata,
        segments=tuple(segments),
        messages=tuple(messages),
    )


def _parse_mapping(
    mapping: dict[str, Any], current_node: Any
) -> tuple[list[ConversationMessage], list[TextSegment]]:
    nodes = {str(key): value for key, value in mapping.items() if isinstance(value, dict)}
    children: dict[str, list[str]] = {node_id: [] for node_id in nodes}
    parents: dict[str, str | None] = {}
    for node_id, node in nodes.items():
        parent = node.get("parent")
        parents[node_id] = str(parent) if parent is not None else None
        for child in node.get("children", []):
            child_id = str(child)
            if child_id in nodes and child_id not in children[node_id]:
                children[node_id].append(child_id)
    for node_id, parent_id in parents.items():
        if parent_id in nodes and node_id not in children[parent_id]:
            children[parent_id].append(node_id)

    ordered_ids: list[str] = []
    visited: set[str] = set()

    def visit(node_id: str) -> None:
        if node_id in visited:
            return
        visited.add(node_id)
        ordered_ids.append(node_id)
        for child_id in children[node_id]:
            visit(child_id)

    roots = [node_id for node_id in nodes if parents[node_id] not in nodes]
    for node_id in roots + list(nodes):
        visit(node_id)

    active_ids: set[str] = set()
    cursor = str(current_node) if current_node is not None else None
    while cursor in nodes and cursor not in active_ids:
        active_ids.add(cursor)
        parent_id = parents[cursor]
        cursor = parent_id

    messages: list[ConversationMessage] = []
    segments: list[TextSegment] = []
    for node_id in ordered_ids:
        node = nodes[node_id]
        raw_message = node.get("message")
        if not isinstance(raw_message, dict):
            continue
        message, text = _make_message(
            raw_message,
            message_id=str(raw_message.get("id") or node_id),
            parent_id=parents[node_id],
            child_ids=tuple(children[node_id]),
            active_path=node_id in active_ids,
            order=len(messages),
        )
        messages.append(message)
        if text:
            segments.append(
                TextSegment(
                    ordinal=len(segments),
                    text=text,
                    locator={"message_id": message.message_id, "order": message.order},
                )
            )
    return messages, segments


def _parse_message_list(
    raw_messages: list[Any],
) -> tuple[list[ConversationMessage], list[TextSegment]]:
    messages: list[ConversationMessage] = []
    segments: list[TextSegment] = []
    for index, raw in enumerate(raw_messages):
        if not isinstance(raw, dict):
            messages.append(
                ConversationMessage(
                    message_id=f"message-{index + 1}",
                    role="unknown",
                    content="",
                    order=index,
                    parent_id=None,
                    child_ids=(),
                    active_path=True,
                    metadata={"malformed_entry": True},
                    content_parts=({"kind": "unknown", "value": raw},),
                )
            )
            continue
        message, text = _make_message(
            raw,
            message_id=str(raw.get("id") or f"message-{index + 1}"),
            parent_id=None,
            child_ids=(),
            active_path=True,
            order=index,
        )
        messages.append(message)
        if text:
            segments.append(
                TextSegment(
                    ordinal=len(segments),
                    text=text,
                    locator={"message_id": message.message_id, "order": message.order},
                )
            )
    return messages, segments


def _make_message(
    raw: dict[str, Any],
    *,
    message_id: str,
    parent_id: str | None,
    child_ids: tuple[str, ...],
    active_path: bool,
    order: int,
) -> tuple[ConversationMessage, str]:
    author = raw.get("author") if isinstance(raw.get("author"), dict) else {}
    role = str(author.get("role") or "unknown")
    content_data = raw.get("content")
    content_data = content_data if isinstance(content_data, dict) else {}
    raw_parts = content_data.get("parts")
    if not isinstance(raw_parts, list):
        raw_parts = [content_data.get("text", "")]

    text_chunks: list[str] = []
    content_parts: list[dict[str, Any]] = []
    for part in raw_parts:
        if isinstance(part, str):
            text_chunks.append(part)
            content_parts.append({"kind": "text", "text": part})
        elif isinstance(part, dict):
            part_copy = dict(part)
            part_text = part.get("text") or part.get("transcript")
            if isinstance(part_text, str):
                text_chunks.append(part_text)
                part_copy.setdefault("kind", "text")
            else:
                part_copy.setdefault("kind", "unknown")
            content_parts.append(part_copy)
        elif part is not None:
            content_parts.append({"kind": "unknown", "value": part})

    text = "\n".join(chunk for chunk in text_chunks if chunk)
    message_metadata = {
        key: value
        for key, value in raw.items()
        if key not in {"id", "author", "content", "create_time"}
    }
    message = ConversationMessage(
        message_id=message_id,
        role=role,
        content=text,
        order=order,
        parent_id=parent_id,
        child_ids=child_ids,
        active_path=active_path,
        created_at=raw.get("create_time"),
        author=dict(author),
        metadata=message_metadata,
        content_parts=tuple(content_parts),
    )
    return message, text
