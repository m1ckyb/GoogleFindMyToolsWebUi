#
#  GoogleFindMyTools - A set of tools to interact with the Google Find My API
#  Copyright © 2024 Leon Böttger. All rights reserved.
#
import logging
import os
import platform
import re
import shutil
import subprocess

import undetected_chromedriver as uc

logger = logging.getLogger(__name__)

# "session not created" alone is NOT a version mismatch - it also covers
# "cannot connect to chrome ... chrome not reachable", which is Chrome
# crashing at startup (e.g. the non-executable crashpad handler the Docker
# image's zip extraction used to produce). Only the explicit wording below
# actually means the driver is too new for the browser.
_VERSION_MISMATCH_SIGNATURES = ("only supports chrome version",)
_CHROME_LAUNCH_FAILURE_SIGNATURES = (
    "cannot connect to chrome",
    "chrome not reachable",
    "devtoolsactiveport",
    "chrome failed to start",
)


def _version_mismatch_hint(e: Exception) -> str:
    """Distinguish the opaque "session not created" failures: a genuine
    chromedriver/browser version mismatch, versus Chrome having been found
    but crashing before it opened its debugging port. Both otherwise read
    the same, and pointing at GFMT_CHROME_BINARY for the latter sends people
    after the wrong problem."""
    text = str(e).lower()
    if any(sig in text for sig in _VERSION_MISMATCH_SIGNATURES):
        return (" This looks like a Chrome/chromedriver version mismatch - set "
                "GFMT_CHROME_BINARY to a specific Chrome executable, or use the "
                "Docker app instead (it downloads a matched Chrome build automatically).")
    if any(sig in text for sig in _CHROME_LAUNCH_FAILURE_SIGNATURES):
        return (" Chrome was found but exited before accepting a connection - the error above is "
                "Chrome's own startup failure (e.g. a missing shared library, a non-executable helper, "
                "or no display). Check the logs for Chrome's stderr.")
    return ""


_WINDOWS_REGISTRY_KEYS = (
    r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe",
    r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe",
)


def _windows_chrome_from_registry():
    """Chrome's own installer writes its install path here, which also covers
    non-default install locations the fixed path list below can't know about."""
    if platform.system() != "Windows":
        return None
    try:
        import winreg
    except ImportError:  # pragma: no cover - only reachable off Windows
        return None
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for subkey in _WINDOWS_REGISTRY_KEYS:
            try:
                with winreg.OpenKey(root, subkey) as key:
                    value, _ = winreg.QueryValueEx(key, None)
            except OSError:
                continue
            if value and os.path.exists(value):
                return value
    return None


def _chrome_candidates():
    """Known install paths, with environment variables expanded.

    Building the per-user path from LOCALAPPDATA rather than a hardcoded
    %USERNAME% matters on Windows: the old literal "%USERNAME%" string was
    never expanded before os.path.exists() ran, so a per-user Chrome install
    - the default when a normal user installs Chrome without admin rights -
    could never match.
    """
    possiblePaths = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\ProgramData\chocolatey\bin\chrome.exe",
        "/usr/bin/google-chrome",
        "/usr/local/bin/google-chrome",
        "/opt/google/chrome/chrome",
        "/snap/bin/chromium",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for env_name in ("LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)"):
        base = os.environ.get(env_name)
        if base:
            possiblePaths.append(os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"))
    return [os.path.expanduser(os.path.expandvars(path)) for path in possiblePaths]


def find_chrome():
    """Find Chrome executable using known paths and system commands."""
    env_path = os.environ.get("GFMT_CHROME_BINARY")
    if env_path:
        env_path = os.path.expanduser(os.path.expandvars(env_path))
    if env_path and os.path.exists(env_path):
        return env_path

    # Check predefined paths
    for path in _chrome_candidates():
        if os.path.exists(path):
            return path

    registry_path = _windows_chrome_from_registry()
    if registry_path:
        return registry_path

    # Use system command to find Chrome
    try:
        if platform.system() == "Windows":
            chrome_path = shutil.which("chrome") or shutil.which("chrome.exe")
        else:
            chrome_path = shutil.which("google-chrome") or shutil.which("chromium")
        if chrome_path:
            return chrome_path
    except Exception as e:
        logger.warning("Error while searching system paths: %s", e)
    return None

def _chrome_major_version(chrome_path):
    """Chrome's major version, so undetected_chromedriver downloads the
    chromedriver build for *that* release instead of whichever one is
    newest.

    Passing version_main=None makes undetected_chromedriver fetch the
    chromedriver for the Chrome for Testing Stable channel at call time,
    which can be a release ahead of the Chrome binary actually on disk - a
    build cached by an earlier Docker sign-in, or a host Chrome that hasn't
    taken the staged update yet. That surfaces as "session not created: This
    version of ChromeDriver only supports Chrome version N" even though
    Chrome was found.

    Returns None when it can't be determined - Windows' chrome.exe has no
    console for --version to print to - so callers fall back to auto."""
    if not chrome_path or platform.system() == "Windows":
        return None
    try:
        result = subprocess.run(
            [chrome_path, "--version"], capture_output=True, text=True, timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"(\d+)\.\d+", f"{result.stdout}\n{result.stderr}")
    return int(match.group(1)) if match else None


def get_options():
    chrome_options = uc.ChromeOptions()
    chrome_options.add_argument("--start-maximized")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    return chrome_options

_last_driver = None


def create_driver():
    """Create a Chrome WebDriver with undetected_chromedriver."""
    global _last_driver
    if _last_driver is not None:
        try:
            _last_driver.quit()
        except Exception:
            pass
        _last_driver = None
    _last_driver = _create_driver()
    return _last_driver


def _running_in_docker():
    return os.path.exists("/.dockerenv")


def _create_driver():
    chrome_path = find_chrome()
    version_main = _chrome_major_version(chrome_path) if chrome_path else None
    if chrome_path:
        logger.info("Using Chrome at %s (major version %s).", chrome_path, version_main or "unknown")
    else:
        logger.warning("No Chrome executable found in known paths.")

    # The discovered binary first - it's known to exist, and pinning
    # version_main lines the chromedriver download up with it. Then uc's own
    # detection (covers a Chrome find_chrome() missed), then headless with
    # the same binary as a last resort.
    options = get_options()
    if chrome_path:
        options.binary_location = chrome_path
    headless_options = get_options()
    if chrome_path:
        headless_options.binary_location = chrome_path
    headless_options.add_argument("--headless")

    attempts = []
    if chrome_path:
        attempts.append((f"using {chrome_path}", options, version_main))
    attempts.append(("default detection", get_options(), None))
    attempts.append(("headless mode", headless_options, version_main))

    last_error = None
    for label, chrome_options, major in attempts:
        try:
            driver = uc.Chrome(options=chrome_options, version_main=major)
            logger.info("ChromeDriver started (%s).", label)
            return driver
        except Exception as e:
            last_error = e
            logger.warning("ChromeDriver creation failed (%s): %s%s", label, e, _version_mismatch_hint(e))

    docker_note = ""
    if not chrome_path and _running_in_docker():
        # The image ships no Chrome by design (the web UI provisions it on
        # demand), so reaching here without one means the CLI was run inside
        # the container instead of the Config page's sign-in flow.
        docker_note = (
            "\nThis looks like the Docker image, where Chrome is only installed on demand - sign in "
            "from the web UI's Config page (\"Sign in with Google\") instead of running the CLI "
            "directly inside the container."
        )

    raise Exception(
        "[ChromeDriver] Failed to install ChromeDriver. A current version of Chrome was not detected on your system.\n"
        "If you know that Chrome is installed, update Chrome to the latest version. If the script is still not working, "
        "set the path to your Chrome executable manually inside the script, or set GFMT_CHROME_BINARY to point at it "
        "(typical Windows locations are C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe and "
        "%LOCALAPPDATA%\\Google\\Chrome\\Application\\chrome.exe), or use the Docker app instead (it downloads a "
        "matched Chrome build automatically)." + docker_note
    ) from last_error

if __name__ == '__main__':
    create_driver()