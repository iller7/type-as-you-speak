"""The settings store's own-write record (#1069): one digest scheme for
both sides — the writer digests the bytes it wrote, a settings window
digests the text it read back, through ``config_digest`` (#1091). The
content here is synthetic; the scheme is pinned against the plain
SHA-256 of the UTF-8 bytes, so a scheme change is a deliberate act."""

import hashlib

from type_as_you_speak import settings_store

SYNTHETIC = "strict_offline = true\n[hotwords]\nexample = synthetic probe\n"


def test_config_digest_agrees_across_str_and_bytes():
    """The two sides of the comparison hold different representations
    (written bytes vs read-back text) and must land on one digest."""
    assert settings_store.config_digest(SYNTHETIC) == settings_store.config_digest(
        SYNTHETIC.encode("utf-8")
    )


def test_config_digest_is_the_plain_sha256_of_the_utf8_bytes():
    assert (
        settings_store.config_digest(SYNTHETIC)
        == hashlib.sha256(SYNTHETIC.encode("utf-8")).hexdigest()
    )
