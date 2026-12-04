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

If ``auth.yaml`` is encrypted, set the same SECRETS_ENCRYPTION_KEY used to
write it before running this. The resulting file contains live Google
credentials - keep it private and do not commit it.
"""

import json
import os
import sys

from Auth import token_cache

# The keys the Home Assistant integration reads from a secrets.json bundle.
# shared_key is mandatory there; a bundle without it is rejected as
# "keys_missing" because locations cannot be decrypted without it.
FIELDS = ["username", "aas_token", "fcm_credentials", "shared_key", "owner_key"]


def export_secrets(output_path: str | None = None) -> str:
    data = {}
    for name in FIELDS:
        value = token_cache.get_cached_value(name)
        if value is not None:
            data[name] = value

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
