"""The HA ``owner_key_versions`` field must keep its exact bundle shape.

Home Assistant parses the field strictly (``KeyBackup/vault_web_api.py`` in the
integration): a dict keyed by decimal version, each item with an int version
matching the key, an int epoch, domain ``finder_hw`` and the lowercase hex of a
60-byte wrapped owner key. One malformed item rejects the whole field, so this
module drops bad entries before they are exported.
"""

from KeyBackup.owner_key_versions import (
    ENCRYPTED_OWNER_KEY_PREFIX,
    WRAPPED_OWNER_KEY_LENGTH,
    from_vault_entries,
    from_wrapped_blobs,
)


def _blob(version):
    return bytes([version % 256]) * WRAPPED_OWNER_KEY_LENGTH


def _vault_entry(version, epoch, key=None, domain="finder_hw"):
    return {
        "key": _blob(version) if key is None else key,
        "version": version,
        "domain": domain,
        "epoch": epoch,
    }


def test_from_vault_entries_uses_the_bundle_shape():
    assert from_vault_entries([_vault_entry(2, 9)]) == {
        "2": {
            "version": 2,
            "epoch": 9,
            "domain": "finder_hw",
            "key": _blob(2).hex(),
        }
    }


def test_from_vault_entries_keeps_the_newest_epoch_per_version():
    # As in response_parser.get_fmdn_shared_key, ties go to the later entry.
    entries = [
        _vault_entry(2, 5, key=b"a" * WRAPPED_OWNER_KEY_LENGTH),
        _vault_entry(2, 9, key=b"b" * WRAPPED_OWNER_KEY_LENGTH),
        _vault_entry(2, 9, key=b"c" * WRAPPED_OWNER_KEY_LENGTH),
        _vault_entry(1, 3),
    ]

    field = from_vault_entries(entries)

    assert list(field) == ["1", "2"]
    assert field["2"]["epoch"] == 9
    assert field["2"]["key"] == (b"c" * WRAPPED_OWNER_KEY_LENGTH).hex()


def test_from_vault_entries_drops_foreign_and_malformed_entries():
    entries = [
        _vault_entry(1, 1),
        _vault_entry(2, 1, domain="other"),
        _vault_entry(0, 1),
        _vault_entry(-1, 1),
        _vault_entry(3, 1, key=b"too short"),
        {"key": b"x" * WRAPPED_OWNER_KEY_LENGTH, "version": "4", "domain": "finder_hw", "epoch": 1},
        {"key": b"x" * WRAPPED_OWNER_KEY_LENGTH, "version": 5, "domain": "finder_hw", "epoch": "1"},
        {"key": b"x" * WRAPPED_OWNER_KEY_LENGTH, "version": True, "domain": "finder_hw", "epoch": 1},
    ]

    assert from_vault_entries(entries) == {
        "1": {
            "version": 1,
            "epoch": 1,
            "domain": "finder_hw",
            "key": _blob(1).hex(),
        }
    }


def test_from_wrapped_blobs_rebuilds_older_auth_yaml_entries():
    blobs = {
        f"{ENCRYPTED_OWNER_KEY_PREFIX}1": _blob(1).hex(),
        f"{ENCRYPTED_OWNER_KEY_PREFIX}2": _blob(2).hex().upper(),
    }

    assert from_wrapped_blobs(blobs) == {
        "1": {
            "version": 1,
            "epoch": 0,
            "domain": "finder_hw",
            "key": _blob(1).hex(),
        },
        "2": {
            "version": 2,
            "epoch": 0,
            "domain": "finder_hw",
            "key": _blob(2).hex(),
        },
    }


def test_from_wrapped_blobs_skips_malformed_names_and_values():
    blobs = {
        f"{ENCRYPTED_OWNER_KEY_PREFIX}1": _blob(1).hex(),
        f"{ENCRYPTED_OWNER_KEY_PREFIX}bad": _blob(2).hex(),
        f"{ENCRYPTED_OWNER_KEY_PREFIX}0": _blob(3).hex(),
        f"{ENCRYPTED_OWNER_KEY_PREFIX}3": "not-hex",
        f"{ENCRYPTED_OWNER_KEY_PREFIX}4": "00",
        f"{ENCRYPTED_OWNER_KEY_PREFIX}5": None,
    }

    assert set(from_wrapped_blobs(blobs)) == {"1"}
