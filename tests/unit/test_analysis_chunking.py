from studynotes.analysis.chunking import build_source_chunks
from studynotes.ingestion.models import (
    ConversationMessage,
    DocumentRecord,
    SourceMetadata,
    TextSegment,
)


def test_chunks_are_bounded_and_retain_segment_locators():
    document = DocumentRecord(
        "doc-1",
        "pdf",
        "Algebra",
        SourceMetadata("source-1", "algebra.pdf", "algebra.pdf", "application/pdf", 4, "", "h"),
        segments=(
            TextSegment(0, "first section", {"page": 1}),
            TextSegment(1, "second section", {"page": 2}),
            TextSegment(2, "third section", {"page": 3}),
        ),
    )

    chunks = build_source_chunks(document, max_chars=18)

    assert [chunk.text for chunk in chunks] == ["first section", "second section", "third section"]
    assert [chunk.references[0].locator for chunk in chunks] == [
        {"page": 1, "char_start": 0, "char_end": 13},
        {"page": 2, "char_start": 0, "char_end": 14},
        {"page": 3, "char_start": 0, "char_end": 13},
    ]
    assert all(len(chunk.text) <= 18 for chunk in chunks)


def test_long_segment_is_split_without_losing_its_reference():
    document = DocumentRecord(
        "doc-1",
        "text",
        "Notes",
        SourceMetadata("source-1", "notes.txt", "notes.txt", "text/plain", 20, "", "h"),
        segments=(TextSegment(4, "abcdefghij klmnopqrst", {"paragraph": 4}),),
    )

    chunks = build_source_chunks(document, max_chars=10)

    assert [chunk.text for chunk in chunks] == ["abcdefghij", "klmnopqrst"]
    assert all(chunk.references[0].segment_ordinal == 4 for chunk in chunks)
    assert [chunk.references[0].locator["char_start"] for chunk in chunks] == [0, 11]


def test_chatgpt_messages_are_used_instead_of_duplicate_derived_segments():
    source = SourceMetadata(
        "conversation", "chat.json", "chat.json", "application/json", 1, "", "h"
    )
    document = DocumentRecord(
        "conversation",
        "chatgpt_conversation",
        "Chat",
        source,
        segments=(TextSegment(0, "user: hi", {"message_id": "m1"}),),
        messages=(
            ConversationMessage("m1", "user", "hi", 0, active_path=True),
            ConversationMessage("m2", "assistant", "hello", 1, active_path=True),
        ),
    )

    chunks = build_source_chunks(document)

    assert [chunk.text for chunk in chunks] == ["user: hi", "assistant: hello"]
    assert [chunk.references[0].locator["message_id"] for chunk in chunks] == ["m1", "m2"]
