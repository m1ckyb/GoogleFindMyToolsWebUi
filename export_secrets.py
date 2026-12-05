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


def export_secrets(output_path: str | None = None) -> str:
    data = {}
    for name in FIELDS:
        value = token_cache.get_cached_value(name)
        if value is not None:
            data[name] = value

    owner_key_versions = _cached_owner_key_versions()
    if owner_key_versions:
        data[OWNER_KEY_VERSIONS_FIELD] = owner_key_versions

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
