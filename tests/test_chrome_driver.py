"""Unit tests for chrome_driver.py's version-mismatch hint - detecting the
"session not created: This version of ChromeDriver only supports Chrome
version N" failure undetected_chromedriver's auto-fetched driver can hit
against a host's actual installed Chrome, and surfacing an actionable hint
instead of leaving the raw Selenium message to speak for itself."""

import logging

import pytest

import chrome_driver


@pytest.mark.parametrize("message", [
    "session not created: This version of ChromeDriver only supports Chrome version 150",
    "Message: session not created: probe failed with unhandled error",
])
def test_version_mismatch_hint_detects_known_signatures(message):
    hint = chrome_driver._version_mismatch_hint(Exception(message))
    assert "GFMT_CHROME_BINARY" in hint
    assert "Docker" in hint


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


def test_headless_fallback_reuses_the_discovered_chrome_binary(monkeypatch):
    calls = []

    class FakeDriver:
        def quit(self):
            pass

    def fake_chrome(*a, **kw):
        calls.append(kw["options"])
        if len(calls) < 3:
            raise Exception("Message: unknown error: cannot find Chrome binary")
        return FakeDriver()

    monkeypatch.setattr(chrome_driver, "_last_driver", None)
    monkeypatch.setattr(chrome_driver, "find_chrome", lambda: "/some/chrome")
    monkeypatch.setattr(chrome_driver.uc, "Chrome", fake_chrome)

    chrome_driver.create_driver()

    # default attempt, retry with the discovered path, then headless - which
    # must still point at that path rather than repeating auto-detection
    assert calls[1].binary_location == "/some/chrome"
    assert calls[2].binary_location == "/some/chrome"
    assert "--headless" in calls[2].arguments
