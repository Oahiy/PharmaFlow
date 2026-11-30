import sys
from hashlib import sha256
from unittest.mock import Mock

import pytest
from qdrant_client import QdrantClient

from rag import index
from rag.embedding import MODEL_NAMES


@pytest.fixture
def index_cli(monkeypatch, tmp_path):
    corpus = tmp_path / "chunks.jsonl"
    corpus.write_bytes(b"corpus snapshot")
    corpus_digest = sha256(corpus.read_bytes()).hexdigest()
    metadata = index.IndexMetadata(
        chunk_count=2, corpus_sha256=corpus_digest, bm25_avg_len=20.0, **MODEL_NAMES
    )
    client = Mock(spec=QdrantClient)
    client.collection_exists.return_value = False
    client.get_collection.return_value.config.metadata = metadata.model_dump()
    client.count.return_value.count = metadata.chunk_count

    def build(*args, **kwargs):
        client.collection_exists.return_value = True
        return metadata

    builder = Mock(side_effect=build)
    monkeypatch.setattr(sys, "argv", ["rag.index", "--if-needed"])
    monkeypatch.setattr(index, "QdrantClient", lambda **kwargs: client)
    monkeypatch.setattr(index, "CHUNKS_PATH", corpus)
    monkeypatch.setattr(index, "build_index", builder)
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", str(tmp_path))
    return client, builder, corpus, metadata


def test_if_needed_builds_once_then_verifies(index_cli, tmp_path, capsys):
    client, builder, corpus, metadata = index_cli
    index.main()
    created = capsys.readouterr().out
    builder.assert_called_once_with(
        client, corpus.read_bytes(), tmp_path, replace_existing=False
    )
    client.get_collection.assert_not_called()

    index.main()
    assert capsys.readouterr().out == created
    assert index.IndexMetadata.model_validate_json(created) == metadata
    builder.assert_called_once()
    client.get_collection.assert_called_once_with(index.COLLECTION_NAME)
    client.delete_collection.assert_not_called()


@pytest.mark.parametrize("mismatch", ["corpus_sha256", "chunk_count"])
def test_if_needed_rejects_mismatched_existing_index(index_cli, mismatch):
    client, builder, corpus, _ = index_cli
    client.collection_exists.return_value = True
    if mismatch == "corpus_sha256":
        corpus.write_bytes(b"new corpus snapshot")
    else:
        client.count.return_value.count = 1

    with pytest.raises(ValueError, match=mismatch):
        index.main()
    builder.assert_not_called()
    client.delete_collection.assert_not_called()
