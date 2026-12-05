"""The HA secrets.json export must carry every owner-key version it can.

Home Assistant decrypts a tracker with the owner-key version that tracker was
encrypted with. The flat ``owner_key`` field only holds the account-level
"current" key, so a tracker on another version (e.g. after an E2EE reset)
needs the vault blobs in ``owner_key_versions``. The export must pass that
field through, and must also rebuild it from older auth.yaml files that only
cached the raw ``encrypted_owner_key_v<version>`` blobs.
"""

import json

import pytest

import export_secrets
from Auth import token_cache


@pytest.fixture
def secrets_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("GFMT_SECRETS_DIR", str(tmp_path))
    token_cache.clear_all_cached_values()
    return tmp_path


def _blob(version):
    # Wrapped owner key: 12-byte IV + 32-byte key + 16-byte GCM tag.
    return bytes([version]) * 60


def _sign_in(username="owner@example.com"):
    token_cache.set_cached_value("username", username)
    token_cache.set_cached_value("aas_token", "aas_et/example")
    token_cache.set_cached_value("shared_key", "ab" * 32)
    token_cache.set_cached_value("owner_key", "cd" * 32)


def _export(tmp_path):
    path = tmp_path / "secrets.json"
    assert export_secrets.export_secrets(str(path)) == str(path)
    return json.loads(path.read_text())


def test_export_passes_cached_owner_key_versions_through(secrets_dir, tmp_path):
    _sign_in()
    field = {
        "1": {
            "version": 1,
            "epoch": 7,
            "domain": "finder_hw",
            "key": _blob(1).hex(),
        },
        "2": {
            "version": 2,
            "epoch": 9,
            "domain": "finder_hw",
            "key": _blob(2).hex(),
        },
    }
    token_cache.set_cached_value("owner_key_versions", field)

    assert _export(tmp_path)["owner_key_versions"] == field


def test_export_rebuilds_owner_key_versions_from_legacy_blobs(
    secrets_dir, tmp_path
):
    _sign_in()
    token_cache.set_cached_value("encrypted_owner_key_v1", _blob(1).hex())
    token_cache.set_cached_value("encrypted_owner_key_v2", _blob(2).hex())

    exported = _export(tmp_path)["owner_key_versions"]

    assert set(exported) == {"1", "2"}
    assert exported["2"] == {
        "version": 2,
        "epoch": 0,  # not cached by the old flow; HA accepts any integer
        "domain": "finder_hw",
        "key": _blob(2).hex(),
    }


def test_export_ignores_malformed_legacy_blobs(secrets_dir, tmp_path):
    _sign_in()
    token_cache.set_cached_value("encrypted_owner_key_v1", _blob(1).hex())
    token_cache.set_cached_value("encrypted_owner_key_v2", "not-hex")
    token_cache.set_cached_value("encrypted_owner_key_v3", "00")  # too short
    token_cache.set_cached_value("encrypted_owner_key_vbad", _blob(4).hex())
    token_cache.set_cached_value("encrypted_owner_key_v0", _blob(5).hex())

    exported = _export(tmp_path)["owner_key_versions"]

    assert set(exported) == {"1"}


def test_cached_field_wins_over_legacy_blobs(secrets_dir, tmp_path):
    _sign_in()
    field = {
        "3": {
            "version": 3,
            "epoch": 11,
            "domain": "finder_hw",
            "key": _blob(3).hex(),
        }
    }
    token_cache.set_cached_value("owner_key_versions", field)
    token_cache.set_cached_value("encrypted_owner_key_v2", _blob(2).hex())

    assert _export(tmp_path)["owner_key_versions"] == field


def test_export_warns_when_no_owner_key_versions(secrets_dir, tmp_path, capsys):
    _sign_in()

    assert "owner_key_versions" not in _export(tmp_path)
    assert "owner_key_versions" in capsys.readouterr().err


def test_export_owner_key_carries_version_when_blob_matches(secrets_dir, tmp_path):
    """owner_key must be exported as {"key": hex, "version": N} when possible.

    HA's version-gap check (issue #246) requires the cached owner key to carry
    its version. Without it, the gap check is skipped (version is None) and
    the vault lookup for other versions never runs.
    """
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    shared_key = bytes.fromhex("ab" * 32)
    owner_key = bytes.fromhex("cd" * 32)

    token_cache.set_cached_value("username", "owner@example.com")
    token_cache.set_cached_value("aas_token", "aas_et/example")
    token_cache.set_cached_value("shared_key", shared_key.hex())
    token_cache.set_cached_value("owner_key", owner_key.hex())

    # Encrypt the owner key with the shared key (version 1 blob)
    iv = b"\x00" * 12
    ciphertext = AESGCM(shared_key).encrypt(iv, owner_key, None)
    wrapped_v1 = iv + ciphertext  # 12 + 32 + 16 = 60 bytes

    field = {
        "1": {
            "version": 1,
            "epoch": 7,
            "domain": "finder_hw",
            "key": wrapped_v1.hex(),
        },
    }
    token_cache.set_cached_value("owner_key_versions", field)

    exported = _export(tmp_path)

    # owner_key should be a dict with key and version
    assert isinstance(exported["owner_key"], dict)
    assert exported["owner_key"]["key"] == owner_key.hex()
    assert exported["owner_key"]["version"] == 1


def test_export_owner_key_falls_back_to_hex_when_no_match(secrets_dir, tmp_path):
    """When no vault blob decrypts to the flat owner_key, export plain hex."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    shared_key = bytes.fromhex("ab" * 32)
    owner_key = bytes.fromhex("cd" * 32)
    wrong_key = bytes.fromhex("ef" * 32)

    token_cache.set_cached_value("username", "owner@example.com")
    token_cache.set_cached_value("aas_token", "aas_et/example")
    token_cache.set_cached_value("shared_key", shared_key.hex())
    token_cache.set_cached_value("owner_key", owner_key.hex())

    # Encrypt a DIFFERENT key (won't match the flat owner_key)
    iv = b"\x00" * 12
    ciphertext = AESGCM(shared_key).encrypt(iv, wrong_key, None)
    wrapped_v1 = iv + ciphertext

    field = {
        "1": {
            "version": 1,
            "epoch": 7,
            "domain": "finder_hw",
            "key": wrapped_v1.hex(),
        },
    }
    token_cache.set_cached_value("owner_key_versions", field)

    exported = _export(tmp_path)

    # owner_key should fall back to plain hex
    assert exported["owner_key"] == owner_key.hex()
