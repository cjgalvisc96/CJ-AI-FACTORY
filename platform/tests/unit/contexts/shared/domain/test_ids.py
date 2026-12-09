import re

from factory.contexts.shared.domain.ids import fingerprint, new_id


def test_new_id_is_prefixed_timestamped_and_url_safe():
    assert re.fullmatch(r"uc-\d{14}-[0-9a-f]{6}", new_id("uc"))


def test_new_ids_differ():
    assert len({new_id("uc") for _ in range(50)}) == 50


def test_fingerprint_is_stable_and_short():
    assert fingerprint("a", "b") == fingerprint("a", "b")
    assert len(fingerprint("a", "b")) == 24


def test_fingerprint_keeps_part_boundaries_apart():
    assert fingerprint("ab", "c") != fingerprint("a", "bc")
    assert fingerprint("a") != fingerprint("b")
