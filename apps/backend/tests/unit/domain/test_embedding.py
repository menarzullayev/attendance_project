"""Tests for Embedding value object."""

from __future__ import annotations

import numpy as np
import pytest

from domain.value_objects import Embedding


class TestEmbedding:
    """Embedding VO behavior (512-dim ArcFace)."""

    def test_creates_with_512_dim_vector(self) -> None:
        vec = np.random.randn(512).astype(np.float32)
        e = Embedding(vec)
        assert e.vector.shape == (512,)

    def test_rejects_wrong_shape(self) -> None:
        with pytest.raises(ValueError):
            Embedding(np.zeros(256, dtype=np.float32))

    def test_converts_dtype(self) -> None:
        vec64 = np.random.randn(512).astype(np.float64)
        e = Embedding(vec64)
        assert e.vector.dtype == np.float32

    def test_cosine_similarity_identical(self) -> None:
        vec = np.random.randn(512).astype(np.float32)
        vec /= np.linalg.norm(vec)
        e = Embedding(vec)
        assert e.cosine_similarity(e) == pytest.approx(1.0, abs=1e-5)

    def test_cosine_similarity_orthogonal(self) -> None:
        a = np.zeros(512, dtype=np.float32)
        a[0] = 1.0
        b = np.zeros(512, dtype=np.float32)
        b[1] = 1.0
        ea = Embedding(a)
        eb = Embedding(b)
        assert ea.cosine_similarity(eb) == pytest.approx(0.0, abs=1e-5)

    def test_normalize_produces_unit_length(self) -> None:
        vec = np.random.randn(512).astype(np.float32) * 100
        e = Embedding(vec)
        n = e.normalized()
        assert np.linalg.norm(n.vector) == pytest.approx(1.0, abs=1e-5)

    def test_serialize_roundtrip_bytes(self) -> None:
        vec = np.random.randn(512).astype(np.float32)
        e1 = Embedding(vec)
        e2 = Embedding.from_bytes(e1.to_bytes())
        np.testing.assert_array_equal(e1.vector, e2.vector)

    def test_to_list_returns_512_floats(self) -> None:
        vec = np.random.randn(512).astype(np.float32)
        result = Embedding(vec).to_list()
        assert isinstance(result, list)
        assert len(result) == 512
