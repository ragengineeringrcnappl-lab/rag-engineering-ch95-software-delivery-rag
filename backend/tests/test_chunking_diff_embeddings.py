"""Chunking keeps exact line ranges; the incremental plan is correct at its boundaries; hashing embeddings are stable."""

from app.ingestion.chunking import split_with_lines, window_lines
from app.ingestion.diff import plan_incremental
from app.llm.embeddings import HashingEmbeddings, vector_literal


def test_split_reports_line_ranges_that_match_the_text():
    text = "\n".join(f"line {i} " + "x" * 80 for i in range(1, 60))
    pieces = split_with_lines(text, base_line=10, chunk_chars=500, overlap=50)
    assert len(pieces) > 1
    lines = text.splitlines()
    for start, end, content in pieces:
        assert start >= 10
        assert content.strip().splitlines()[0] in lines[start - 10]


def test_empty_text_gives_no_chunks():
    assert split_with_lines("   \n  ") == []
    assert window_lines("") == []


def test_window_lines_covers_every_nonblank_line_once():
    text = "\n".join(f"row {i}" for i in range(1, 91))
    windows = window_lines(text, window=40)
    assert [(s, e) for s, e, _ in windows] == [(1, 40), (41, 80), (81, 90)]


def test_plan_separates_added_changed_unchanged_and_deleted():
    plan = plan_incremental({"a.py": "1", "b.py": "2", "gone.py": "3"}, {"a.py": "1", "b.py": "9", "new.py": "4"})
    assert plan.unchanged == ["a.py"]
    assert plan.changed == ["b.py"]
    assert plan.added == ["new.py"]
    assert plan.deleted == ["gone.py"]
    assert plan.to_parse == ["b.py", "new.py"]


def test_plan_with_no_previous_commit_parses_everything():
    plan = plan_incremental({}, {"a.py": "1"})
    assert plan.added == ["a.py"] and plan.unchanged == [] and plan.deleted == []


def test_plan_for_identical_commits_is_a_noop():
    plan = plan_incremental({"a.py": "1"}, {"a.py": "1"})
    assert plan.to_parse == [] and plan.deleted == []


def test_hashing_embeddings_are_deterministic_normalised_and_sized():
    emb = HashingEmbeddings(1536)
    v1, v2 = emb.embed_query("reserve stock timeout"), emb.embed_query("reserve stock timeout")
    assert v1 == v2 and len(v1) == 1536
    assert abs(sum(x * x for x in v1) - 1.0) < 1e-6


def test_empty_query_embeds_to_zero_vector_without_error():
    v = HashingEmbeddings(16).embed_query("")
    assert v == [0.0] * 16


def test_vector_literal_is_pgvector_text_form():
    assert vector_literal([0.5, -0.25]).startswith("[0.50000000,-0.25000000]")
