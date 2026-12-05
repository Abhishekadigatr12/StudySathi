import json

from studynotes.ingestion import IngestionService


def test_parses_chatgpt_graph_order_and_preserves_active_branch_metadata(tmp_path):
    export = [
        {
            "id": "conversation-1",
            "title": "Synthetic conversation",
            "create_time": 100.0,
            "current_node": "answer-b",
            "mapping": {
                "root": {"id": "root", "parent": None, "children": ["question"]},
                "question": {
                    "id": "question",
                    "parent": "root",
                    "children": ["answer-a", "answer-b"],
                    "message": {
                        "id": "message-1",
                        "author": {"role": "user", "name": "student"},
                        "create_time": 101.0,
                        "content": {"content_type": "text", "parts": ["Question"]},
                        "metadata": {"source": "synthetic"},
                    },
                },
                "answer-a": {
                    "id": "answer-a",
                    "parent": "question",
                    "children": [],
                    "message": {
                        "id": "message-2a",
                        "author": {"role": "assistant"},
                        "content": {"content_type": "text", "parts": ["Old answer"]},
                    },
                },
                "answer-b": {
                    "id": "answer-b",
                    "parent": "question",
                    "children": [],
                    "message": {
                        "id": "message-2b",
                        "author": {"role": "assistant"},
                        "content": {"content_type": "text", "parts": ["Current answer"]},
                    },
                },
            },
        }
    ]
    source_path = tmp_path / "conversations.json"
    source_path.write_text(json.dumps(export), encoding="utf-8")

    report = IngestionService(tmp_path).ingest_paths([source_path])

    assert not report.issues
    document = report.documents[0]
    assert document.kind == "chatgpt_conversation"
    assert document.title == "Synthetic conversation"
    assert document.metadata["create_time"] == 100.0
    assert [message.message_id for message in document.messages] == [
        "message-1",
        "message-2a",
        "message-2b",
    ]
    assert [message.content for message in document.messages] == [
        "Question",
        "Old answer",
        "Current answer",
    ]
    assert [message.active_path for message in document.messages] == [True, False, True]
    assert document.messages[0].metadata["metadata"] == {"source": "synthetic"}


def test_reports_malformed_chatgpt_json_without_exposing_source_contents(tmp_path):
    path = tmp_path / "broken.json"
    path.write_text('{"private": "synthetic secret",', encoding="utf-8")

    report = IngestionService(tmp_path).ingest_paths([path])

    assert report.documents == ()
    assert len(report.issues) == 1
    assert report.issues[0].code == "malformed_json"
    assert "synthetic secret" not in report.issues[0].message


def test_reports_empty_export_instead_of_silently_accepting_it(tmp_path):
    path = tmp_path / "empty.json"
    path.write_text("[]", encoding="utf-8")

    report = IngestionService(tmp_path).ingest_paths([path])

    assert report.documents == ()
    assert [issue.code for issue in report.issues] == ["empty_chatgpt_export"]


def test_preserves_legacy_message_list_order_and_non_text_parts(tmp_path):
    export = {
        "id": "legacy-1",
        "messages": [
            {"id": "first", "author": {"role": "user"}, "content": {"text": "First"}},
            {
                "id": "second",
                "author": {"role": "assistant"},
                "content": {"parts": [{"image": {"asset_pointer": "file-service://synthetic"}}]},
            },
            "malformed but retained",
        ],
    }
    path = tmp_path / "legacy.json"
    path.write_text(json.dumps(export), encoding="utf-8")

    document = IngestionService(tmp_path).ingest_paths([path]).documents[0]

    assert [message.message_id for message in document.messages] == [
        "first",
        "second",
        "message-3",
    ]
    assert document.messages[1].content == ""
    assert document.messages[1].content_parts[0]["image"]["asset_pointer"].endswith("synthetic")
    assert document.messages[2].content_parts[0] == {
        "kind": "unknown",
        "value": "malformed but retained",
    }
