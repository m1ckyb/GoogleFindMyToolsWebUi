#
#  GoogleFindMyTools - A set of tools to interact with the Google Find My API
#  Copyright © 2024 Leon Böttger. All rights reserved.
#
"""Export the credentials in Auth/auth.yaml as a legacy secrets.json bundle.

The BSkando GoogleFindMy Home Assistant integration imports a JSON
``secrets.json`` file, not this project's ``auth.yaml``. Run this from the
project root after signing in (and after locating a device once, so the shared
key is cached):

    python export_secrets.py

The export includes ``owner_key_versions`` (the vault keys fetched from the
Find My Device web app during sign-in), which Home Assistant needs to decrypt
trackers whose owner-key version differs from the account-level current key.

If ``auth.yaml`` is encrypted, set the same SECRETS_ENCRYPTION_KEY used to
write it before running this. The resulting file contains live Google
credentials - keep it private and do not commit it.
"""

import json
import os
import sys

from Auth import token_cache
from KeyBackup.owner_key_versions import (
    ENCRYPTED_OWNER_KEY_PREFIX,
    OWNER_KEY_VERSIONS_FIELD,
    from_wrapped_blobs,
)

# The keys the Home Assistant integration reads from a secrets.json bundle.
# shared_key is mandatory there; a bundle without it is rejected as
# "keys_missing" because locations cannot be decrypted without it.
FIELDS = ["username", "aas_token", "fcm_credentials", "shared_key", "owner_key"]


def _cached_owner_key_versions() -> dict:
    """Return the ``owner_key_versions`` bundle field, building it if needed.

    Newer sign-ins cache the field directly. Older auth.yaml files only hold
    the raw wrapped blobs under ``encrypted_owner_key_v<version>``; synthesize
    the bundle field from those so an existing sign-in keeps working without
    having to sign in again.
    """
    cached = token_cache.get_cached_value(OWNER_KEY_VERSIONS_FIELD)
    if isinstance(cached, dict) and cached:
        return cached

    return from_wrapped_blobs(
        token_cache.get_cached_values_with_prefix(ENCRYPTED_OWNER_KEY_PREFIX)
    )


def _owner_key_with_version(owner_key_hex: str, owner_key_versions: dict) -> dict | str:
    """Return ``owner_key`` as ``{"key": hex, "version": N}`` if possible.

    Home Assistant's gap check (issue #246) requires the cached owner key to
    carry its version. A plain hex string has no version, so the gap check is
    skipped and the vault lookup for other versions never runs. By exporting
    the flat ``owner_key`` as a dict with the version, HA can detect the gap
    and use the vault blobs in ``owner_key_versions`` to decrypt trackers on
    other versions.

    The version is determined by decrypting each ``encrypted_owner_key_vN``
    blob with the shared key and comparing to the flat ``owner_key``. If no
    match is found (e.g., the shared key is missing), the plain hex string
    is returned as a fallback (the old behavior).
    """
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    shared_key_hex = token_cache.get_cached_value("shared_key")
    if not shared_key_hex or not owner_key_versions:
        return owner_key_hex

    try:
        shared_key = bytes.fromhex(shared_key_hex)
    except (ValueError, TypeError):
        return owner_key_hex

    for version_str, entry in owner_key_versions.items():
        try:
            version = int(version_str)
            wrapped_blob_hex = entry.get("key")
            if not wrapped_blob_hex:
                continue
            wrapped_blob = bytes.fromhex(wrapped_blob_hex)
            # AES-GCM: 12-byte IV + ciphertext + 16-byte tag
            if len(wrapped_blob) < 28:  # 12 IV + 16 tag minimum
                continue
            iv = wrapped_blob[:12]
            ciphertext = wrapped_blob[12:]
            decrypted = AESGCM(shared_key).decrypt(iv, ciphertext, None)
            if decrypted.hex() == owner_key_hex:
                return {"key": owner_key_hex, "version": version}
        except Exception:
            continue

    return owner_key_hex


def export_secrets(output_path: str | None = None) -> str:
    data = {}
    for name in FIELDS:
        value = token_cache.get_cached_value(name)
        if value is not None:
            data[name] = value

    owner_key_versions = _cached_owner_key_versions()
    if owner_key_versions:
        data[OWNER_KEY_VERSIONS_FIELD] = owner_key_versions

    # Export owner_key with version if possible (HA gap check needs it)
    if "owner_key" in data and isinstance(data["owner_key"], str):
        data["owner_key"] = _owner_key_with_version(data["owner_key"], owner_key_versions)

    if not data.get("username") or not data.get("aas_token"):
        raise RuntimeError(
            "No usable signed-in credentials found. Sign in first, and set "
            "SECRETS_ENCRYPTION_KEY if auth.yaml is encrypted."
        )

    if not data.get("shared_key"):
        print(
            "WARNING: no shared_key cached. Home Assistant will reject the "
            "import with 'keys_missing'. Run a locate for one device first so "
            "the shared key is retrieved.",
            file=sys.stderr,
        )

    if not owner_key_versions:
        print(
            "WARNING: no owner_key_versions cached. Home Assistant will only "
            "have the account's current owner key, so devices encrypted with "
            "an older/newer owner-key version (e.g. after an E2EE reset) will "
            "fail with 'Identity key decryption failed'. Sign in again so the "
            "Find My Device web app's vault keys are fetched.",
            file=sys.stderr,
        )

    path = output_path or os.path.join(
        os.path.dirname(token_cache._auth_store_path()), "secrets.json"
    )
    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass  # Windows and filesystems without POSIX permissions

    return path


if __name__ == "__main__":
    try:
        print(f"Wrote {export_secrets()}")
    except RuntimeError as error:
        print(error, file=sys.stderr)
        raise SystemExit(1) from None
