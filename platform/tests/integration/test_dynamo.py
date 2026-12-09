import uuid

import pytest

pytestmark = pytest.mark.integration


@pytest.fixture
def documents(table):
    from factory.contexts.shared.infrastructure.aws import DocumentTable

    return DocumentTable(table)


@pytest.fixture
def pk():
    return f"UC#{uuid.uuid4().hex}"


class TestDocumentTable:
    def test_a_document_round_trips(self, documents, pk):
        documents.put(pk, "META", {"id": "uc-1", "facts": {"ticket": 7}, "tags": ["a", "b"]})

        assert documents.get(pk, "META") == {
            "id": "uc-1",
            "facts": {"ticket": 7},
            "tags": ["a", "b"],
        }

    def test_a_missing_document_is_none(self, documents, pk):
        assert documents.get(pk, "META") is None

    def test_put_replaces_the_document(self, documents, pk):
        documents.put(pk, "META", {"version": 1})
        documents.put(pk, "META", {"version": 2})

        assert documents.get(pk, "META") == {"version": 2}

    def test_delete_removes_only_that_document(self, documents, pk):
        documents.put(pk, "META", {"keep": True})
        documents.put(pk, "RUN#001", {"keep": False})

        documents.delete(pk, "RUN#001")

        assert documents.get(pk, "RUN#001") is None
        assert documents.get(pk, "META") == {"keep": True}

    def test_query_returns_a_partition_in_sort_key_order(self, documents, pk):
        for sk in ("RUN#002", "META", "RUN#001", "EVT#001"):
            documents.put(pk, sk, {"sk": sk})

        assert [d["sk"] for d in documents.query(pk)] == ["EVT#001", "META", "RUN#001", "RUN#002"]
        assert [d["sk"] for d in documents.query(pk, "RUN#")] == ["RUN#001", "RUN#002"]
        assert [d["sk"] for d in documents.query(pk, "RUN#", newest_first=True)] == [
            "RUN#002",
            "RUN#001",
        ]
        assert documents.query(pk, "NOPE#") == []

    def test_query_respects_the_limit(self, documents, pk):
        for n in range(5):
            documents.put(pk, f"RUN#{n:03d}", {"n": n})

        assert [d["n"] for d in documents.query(pk, limit=2)] == [0, 1]
        assert [d["n"] for d in documents.query(pk, limit=2, newest_first=True)] == [4, 3]

    def test_query_by_index_finds_documents_across_partitions(self, documents):
        tenant = f"TENANT#{uuid.uuid4().hex}"
        for n in range(3):
            documents.put(
                f"UC#{uuid.uuid4().hex}", "META", {"n": n}, gsi=(tenant, f"UC#2026010{n}")
            )
        documents.put(f"UC#{uuid.uuid4().hex}", "META", {"n": 99})

        assert [d["n"] for d in documents.query(tenant, index=True)] == [0, 1, 2]
        assert [d["n"] for d in documents.query(tenant, "UC#", index=True, newest_first=True)] == [
            2,
            1,
            0,
        ]


class TestDynamoIdempotency:
    @pytest.fixture
    def idempotency(self, table):
        from factory.contexts.shared.infrastructure.aws import DynamoIdempotency

        return DynamoIdempotency(table)

    def test_a_key_is_claimed_exactly_once(self, idempotency):
        key = uuid.uuid4().hex

        assert idempotency.claim(key) is True
        assert idempotency.claim(key) is False
        assert idempotency.claim(uuid.uuid4().hex) is True

    def test_a_released_key_can_be_claimed_again(self, idempotency):
        key = uuid.uuid4().hex
        idempotency.claim(key)

        idempotency.release(key)

        assert idempotency.claim(key) is True

    def test_an_expired_claim_can_be_taken_over(self, idempotency):
        key = uuid.uuid4().hex
        idempotency.claim(key, ttl_seconds=-60)

        assert idempotency.claim(key) is True
