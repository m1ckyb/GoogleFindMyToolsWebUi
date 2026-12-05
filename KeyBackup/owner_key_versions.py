#
#  GoogleFindMyTools - A set of tools to interact with the Google Find My API
#  Copyright © 2024 Leon Böttger. All rights reserved.
#
"""Build the Home Assistant ``owner_key_versions`` bundle field.

Home Assistant decrypts a tracker with the owner-key version that tracker was
encrypted with. The flat ``owner_key`` field from Google's account-level
endpoint only holds its idea of "current", so a tracker on another version
(e.g. after an E2EE reset) needs the vault entries fetched from the Find My
Device web app. Home Assistant reads them from ``secrets.json`` as::

    "owner_key_versions": {
        "2": {"version": 2, "epoch": 9, "domain": "finder_hw",
              "key": "<lowercase hex of the wrapped owner key>"}
    }

This module is pure Python so both the sign-in flow and the exporter can use
it without pulling in the browser stack.
"""

OWNER_KEY_VERSIONS_FIELD = "owner_key_versions"
ENCRYPTED_OWNER_KEY_PREFIX = "encrypted_owner_key_v"
FINDER_HW_DOMAIN = "finder_hw"

_OWNER_KEY_LENGTH = 32
_GCM_IV_LENGTH = 12
_GCM_TAG_LENGTH = 16
# A wrapped owner key is AES-GCM IV || ciphertext || tag around a 32-byte key.
WRAPPED_OWNER_KEY_LENGTH = _GCM_IV_LENGTH + _OWNER_KEY_LENGTH + _GCM_TAG_LENGTH


def _entry(version, epoch, key):
    return {
        "version": version,
        "epoch": epoch,
        "domain": FINDER_HW_DOMAIN,
        "key": key.hex(),
    }


def from_vault_entries(entries):
    """Render the web app's ``{key, version, domain, epoch}`` entries.

    Keeps only ``finder_hw`` entries of positive version, one per version with
    the newest epoch - the same choice ``KeyBackup/response_parser.py`` makes
    for the shared key and Home Assistant makes in ``select_finder_hw``.
    Malformed entries are dropped rather than exported.
    """
    latest = {}
    for entry in entries:
        version = entry.get("version")
        epoch = entry.get("epoch")
        key = entry.get("key")
        if (
            entry.get("domain") != FINDER_HW_DOMAIN
            or not isinstance(version, int)
            or isinstance(version, bool)
            or version < 1
            or not isinstance(epoch, int)
            or isinstance(epoch, bool)
            or not isinstance(key, (bytes, bytearray))
            or len(key) != WRAPPED_OWNER_KEY_LENGTH
        ):
            continue
        current = latest.get(version)
        if current is None or epoch >= current[0]:
            latest[version] = (epoch, bytes(key))

    return {
        str(version): _entry(version, epoch, key)
        for version, (epoch, key) in sorted(latest.items())
    }


def from_wrapped_blobs(blobs):
    """Rebuild the field from cached ``encrypted_owner_key_v<version>`` blobs.

    Older sign-ins only cached the raw wrapped blobs, not the field itself.
    Their epoch was not cached either, so use 0: Home Assistant accepts any
    integer there and only compares epochs when a version appears twice, which
    a dict cannot. ``blobs`` is ``{cache name: hex blob}``.
    """
    versions = {}
    for name, blob_hex in blobs.items():
        version_text = name[len(ENCRYPTED_OWNER_KEY_PREFIX):]
        try:
            version = int(version_text)
            blob = bytes.fromhex(blob_hex)
        except (TypeError, ValueError):
            continue
        if version < 1 or len(blob) != WRAPPED_OWNER_KEY_LENGTH:
            continue
        versions[str(version)] = _entry(version, 0, blob)
    return versions
