"""Unit tests for chrome_driver.py's failure hints and Chrome discovery -
telling a real chromedriver/browser version mismatch apart from Chrome
exiting at startup, and finding a Chrome install that isn't in a default
location (per-user Windows installs, env-var overrides)."""

import logging

import pytest

import chrome_driver


@pytest.mark.parametrize("message", [
    "session not created: This version of ChromeDriver only supports Chrome version 150",
    "This version of ChromeDriver only supports Chrome version 150",
])
def test_version_mismatch_hint_detects_known_signatures(message):
    hint = chrome_driver._version_mismatch_hint(Exception(message))
    assert "GFMT_CHROME_BINARY" in hint
    assert "Docker" in hint


def test_chrome_launch_failure_is_not_reported_as_a_version_mismatch():
    # The Docker image used to leave chrome_crashpad_handler non-executable,
    # which makes Chrome abort before opening its debug port. chromedriver
    # reports that as "session not created: cannot connect to chrome ...",
    # which the old "session not created" signature misreported as a version
    # mismatch and sent people after GFMT_CHROME_BINARY instead.
    hint = chrome_driver._version_mismatch_hint(Exception(
        "session not created: cannot connect to chrome at 127.0.0.1:46851\n"
        "from chrome not reachable"
    ))
    assert "version mismatch" not in hint
    assert "startup failure" in hint


def test_version_mismatch_hint_ignores_unrelated_failures():
    assert chrome_driver._version_mismatch_hint(Exception("Chrome not found")) == ""


def test_create_driver_raises_with_the_hint_on_a_version_mismatch(monkeypatch, caplog):
    def raise_version_mismatch(*a, **kw):
        raise Exception(
            "session not created: This version of ChromeDriver only supports "
            "Chrome version 150; Current browser version is 149.0.7827.156"
        )

    monkeypatch.setattr(chrome_driver, "find_chrome", lambda: None)
    monkeypatch.setattr(chrome_driver.uc, "Chrome", raise_version_mismatch)

    with caplog.at_level(logging.WARNING, logger="chrome_driver"):
        with pytest.raises(Exception, match="GFMT_CHROME_BINARY"):
            chrome_driver.create_driver()

    # both the default and the headless-fallback attempt logged the hint
    assert sum("GFMT_CHROME_BINARY" in r.message for r in caplog.records) >= 2


def test_create_driver_does_not_add_the_hint_for_unrelated_failures(monkeypatch, caplog):
    def raise_plain(*a, **kw):
        raise Exception("Message: unknown error: cannot find Chrome binary")

    monkeypatch.setattr(chrome_driver, "find_chrome", lambda: None)
    monkeypatch.setattr(chrome_driver.uc, "Chrome", raise_plain)

    with caplog.at_level(logging.WARNING, logger="chrome_driver"):
        with pytest.raises(Exception):
            chrome_driver.create_driver()

    assert "version mismatch" not in caplog.text


def test_create_driver_quits_only_the_driver_it_created_last(monkeypatch):
    class FakeDriver:
        def __init__(self, *a, **kw):
            self.quit_calls = 0

        def quit(self):
            self.quit_calls += 1

    def no_shell(*a, **kw):
        raise AssertionError("create_driver must not shell out to kill processes")

    monkeypatch.setattr(chrome_driver, "_last_driver", None)
    monkeypatch.setattr(chrome_driver, "find_chrome", lambda: None)
    monkeypatch.setattr(chrome_driver.uc, "Chrome", FakeDriver)
    monkeypatch.setattr(chrome_driver.os, "system", no_shell)

    first = chrome_driver.create_driver()
    second = chrome_driver.create_driver()

    assert first.quit_calls == 1
    assert second.quit_calls == 0
    assert chrome_driver._last_driver is second


def test_find_chrome_expands_the_override_path(monkeypatch, tmp_path):
    exe = tmp_path / "chrome"
    exe.write_text("")
    monkeypatch.setenv("GFMT_TEST_CHROME", str(exe))
    monkeypatch.setenv("GFMT_CHROME_BINARY", "$GFMT_TEST_CHROME")

    assert chrome_driver.find_chrome() == str(exe)


def test_chrome_candidates_build_the_per_user_path_from_localappdata(monkeypatch, tmp_path):
    # The old list carried a literal r"C:\Users\%USERNAME%\..." entry, which
    # os.path.exists() never resolves - a per-user Chrome install (the default
    # for a non-admin install) could not be found.
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    expected = str(tmp_path / "Google" / "Chrome" / "Application" / "chrome.exe")
    assert expected in chrome_driver._chrome_candidates()


def test_find_chrome_checks_candidate_paths_first(monkeypatch, tmp_path):
    exe = tmp_path / "chrome.exe"
    exe.write_text("")
    monkeypatch.delenv("GFMT_CHROME_BINARY", raising=False)
    monkeypatch.setattr(chrome_driver, "_chrome_candidates", lambda: [str(exe)])
    monkeypatch.setattr(chrome_driver, "_windows_chrome_from_registry", lambda: None)
    monkeypatch.setattr(chrome_driver.shutil, "which", lambda *a, **kw: None)

    assert chrome_driver.find_chrome() == str(exe)


def test_find_chrome_falls_back_to_the_registry_then_which(monkeypatch):
    monkeypatch.delenv("GFMT_CHROME_BINARY", raising=False)
    monkeypatch.setattr(chrome_driver, "_chrome_candidates", lambda: [])
    monkeypatch.setattr(chrome_driver, "_windows_chrome_from_registry", lambda: "/registry/chrome")
    monkeypatch.setattr(chrome_driver.shutil, "which", lambda *a, **kw: "/path/chrome")

    assert chrome_driver.find_chrome() == "/registry/chrome"

    monkeypatch.setattr(chrome_driver, "_windows_chrome_from_registry", lambda: None)
    assert chrome_driver.find_chrome() == "/path/chrome"


def test_find_chrome_asks_which_for_chrome_exe_on_windows(monkeypatch):
    looked_up = []

    def fake_which(name):
        looked_up.append(name)
        return "/path/chrome.exe" if name == "chrome.exe" else None

    monkeypatch.delenv("GFMT_CHROME_BINARY", raising=False)
    monkeypatch.setattr(chrome_driver, "_chrome_candidates", lambda: [])
    monkeypatch.setattr(chrome_driver, "_windows_chrome_from_registry", lambda: None)
    monkeypatch.setattr(chrome_driver.platform, "system", lambda: "Windows")
    monkeypatch.setattr(chrome_driver.shutil, "which", fake_which)

    assert chrome_driver.find_chrome() == "/path/chrome.exe"
    assert "chrome.exe" in looked_up


def test_create_driver_uses_the_discovered_binary_and_its_major_version(monkeypatch):
    calls = []

    class FakeDriver:
        def quit(self):
            pass

    def fake_chrome(*a, **kw):
        calls.append(kw)
        if len(calls) < 3:
            raise Exception("Message: unknown error: cannot find Chrome binary")
        return FakeDriver()

    monkeypatch.setattr(chrome_driver, "_last_driver", None)
    monkeypatch.setattr(chrome_driver, "find_chrome", lambda: "/some/chrome")
    monkeypatch.setattr(chrome_driver, "_chrome_major_version", lambda path: 143)
    monkeypatch.setattr(chrome_driver.uc, "Chrome", fake_chrome)

    chrome_driver.create_driver()

    # The discovered binary is tried first, with version_main pinned to its
    # own major - version_main=None would download the newest chromedriver,
    # which can be a release ahead of Chrome for Testing in the Docker image.
    assert calls[0]["options"].binary_location == "/some/chrome"
    assert calls[0]["version_main"] == 143

    # Headless last resort still points at it, rather than repeating the
    # auto-detection that just failed.
    assert calls[2]["options"].binary_location == "/some/chrome"
    assert calls[2]["version_main"] == 143
    assert "--headless" in calls[2]["options"].arguments


@pytest.mark.skipif(chrome_driver.platform.system() == "Windows", reason="needs a POSIX executable script")
def test_chrome_major_version_parses_the_binary_version(tmp_path):
    exe = tmp_path / "chrome"
    exe.write_text("#!/bin/sh\necho 'Google Chrome 143.0.7499.169'\n")
    exe.chmod(0o755)

    assert chrome_driver._chrome_major_version(str(exe)) == 143


def test_chrome_major_version_is_none_when_it_cannot_be_determined():
    assert chrome_driver._chrome_major_version(None) is None
    assert chrome_driver._chrome_major_version("/does/not/exist") is None


def test_docker_image_without_a_chrome_binary_points_at_the_web_sign_in(monkeypatch):
    def raise_not_found(*a, **kw):
        raise Exception("Could not determine browser executable.")

    monkeypatch.setattr(chrome_driver, "_last_driver", None)
    monkeypatch.setattr(chrome_driver, "find_chrome", lambda: None)
    monkeypatch.setattr(chrome_driver, "_running_in_docker", lambda: True)
    monkeypatch.setattr(chrome_driver.uc, "Chrome", raise_not_found)

    with pytest.raises(Exception, match="Sign in with Google"):
        chrome_driver.create_driver()
