"""Tests for tecnoalarm_tcs.client."""

import base64
import json

import pytest

from tecnoalarm_tcs.client import (
    AuthError,
    Event,
    MaintenanceError,
    Monitor,
    OTPRequired,
    Panel,
    PanelBusyError,
    PanelOfflineError,
    ProgramStatus,
    TCSClient,
    TCSError,
    ZoneInfo,
    _check,
    deobfuscate,
    ident_sign,
)


# ---------------------------------------------------------------------------
# ident_sign
# ---------------------------------------------------------------------------


class TestIdentSign:
    def test_tp042(self):
        assert ident_sign(38, "3042053") == "tp042.3042053"

    def test_tp042e(self):
        assert ident_sign(39, "1234567") == "tp042.1234567"

    def test_tp440(self):
        assert ident_sign(35, "9999999") == "tp440.9999999"

    def test_tp440e(self):
        assert ident_sign(36, "0000001") == "tp440.0000001"

    def test_tp888p(self):
        assert ident_sign(45, "8888888") == "tp888.8888888"

    def test_tp888pe(self):
        assert ident_sign(46, "7777777") == "tp888.7777777"

    def test_unknown_type_raises(self):
        with pytest.raises(ValueError, match="unknown panel type"):
            ident_sign(99, "123")


# ---------------------------------------------------------------------------
# deobfuscate round-trip
# ---------------------------------------------------------------------------


def _obfuscate(data):
    """Inverse of deobfuscate, for testing."""
    s = json.dumps(data, separators=(",", ":"))
    s = s.replace("{", "??").replace("}", "^^").replace("[", "!!").replace("]", "%%")

    n = len(s) // 3
    remainder = s[3 * n :]
    chars = list(s[: 3 * n])

    for i in range(0, len(chars), 3):
        chars[i], chars[i + 1], chars[i + 2] = (
            chars[i + 1],
            chars[i + 2],
            chars[i],
        )

    for i in range(n // 2):
        if i % 2:
            continue
        j = len(chars) - 3 * i - 3
        for k in range(3):
            chars[3 * i + k], chars[j + k] = chars[j + k], chars[3 * i + k]

    result = "".join(chars) + remainder
    return base64.b64encode(base64.b64encode(result.encode("ascii"))).decode("ascii")


class TestDeobfuscate:
    def test_roundtrip_string(self):
        assert deobfuscate(_obfuscate("hello world")) == "hello world"

    def test_roundtrip_dict(self):
        d = {"user": "test", "pass": "abc123"}
        assert deobfuscate(_obfuscate(d)) == d

    def test_roundtrip_list(self):
        assert deobfuscate(_obfuscate([1, 2, 3])) == [1, 2, 3]

    def test_roundtrip_nested(self):
        d = {"a": [1, {"b": "c"}], "d": True}
        assert deobfuscate(_obfuscate(d)) == d

    def test_roundtrip_empty_dict(self):
        assert deobfuscate(_obfuscate({})) == {}

    def test_roundtrip_short_string(self):
        assert deobfuscate(_obfuscate("ab")) == "ab"


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------


class TestPanel:
    SAMPLE = {
        "sn": "3042053",
        "type": 38,
        "description": "Casa",
        "icon": "home",
        "ip": "192.168.1.100",
        "port": 10001,
        "code": "1234",
        "passphTCS": "abc",
        "programs": [{"status": 0}],
        "remotes": [],
        "zones": [{"idx": 0, "description": "Ingresso"}],
        "codes": [],
        "keys": [],
        "rcmds": [],
        "enable_isolation": True,
        "use_fingerprint": False,
        "idx": 0,
    }

    def test_from_dict(self):
        p = Panel.from_dict(self.SAMPLE)
        assert p.serial == "3042053"
        assert p.type == 38
        assert p.description == "Casa"
        assert p.port == 10001
        assert p.passph_tcs == "abc"

    def test_ident_sign(self):
        p = Panel.from_dict(self.SAMPLE)
        assert p.ident_sign == "tp042.3042053"

    def test_model_name(self):
        p = Panel.from_dict(self.SAMPLE)
        assert p.model_name == "TP042"

    def test_model_name_unknown(self):
        p = Panel(serial="1", type=99)
        assert "UNKNOWN" in p.model_name

    def test_raw_preserved(self):
        p = Panel.from_dict(self.SAMPLE)
        assert p._raw is self.SAMPLE

    def test_missing_optional_fields(self):
        p = Panel.from_dict({"sn": "1", "type": 35})
        assert p.serial == "1"
        assert p.ip == ""
        assert p.programs == []


class TestProgramStatus:
    def test_disarmed(self):
        p = ProgramStatus(index=0, status=0)
        assert not p.armed
        assert not p.partial

    def test_armed(self):
        p = ProgramStatus(index=0, status=1)
        assert p.armed
        assert not p.partial

    def test_partial(self):
        p = ProgramStatus(index=0, status=4)
        assert p.armed
        assert p.partial


class TestZoneInfo:
    def test_open(self):
        z = ZoneInfo(index=0, status="OPEN")
        assert z.open
        assert not z.isolated

    def test_isolated(self):
        z = ZoneInfo(index=0, status="ISOLATED")
        assert z.isolated
        assert not z.open

    def test_closed(self):
        z = ZoneInfo(index=0, status="CLOSED")
        assert not z.open
        assert not z.isolated


class TestMonitor:
    def test_from_dict(self):
        d = {
            "identSign": "tp042.3042053",
            "alive": True,
            "armed": False,
            "crc": 12345,
            "datetime": "2027-01-01 12:00:00",
            "fw": "1.2.3",
            "alertLive": True,
            "robbery": True,
        }
        m = Monitor.from_dict(d)
        assert m.ident_sign == "tp042.3042053"
        assert m.alive is True
        assert m.armed is False
        assert m.alert_live is True
        assert m.robbery is True
        assert m.tamper_live is False

    def test_from_empty_dict(self):
        m = Monitor.from_dict({})
        assert m.alive is False
        assert m.ident_sign == ""


class TestEvent:
    def test_from_dict(self):
        d = {
            "date": "01/01/27",
            "time": "12:00:00",
            "descr": "Allarme zona 1",
            "category": 1,
            "evento": 5,
            "indice1": 1,
            "clip": True,
            "clipPath": "/video/1.mp4",
        }
        e = Event.from_dict(d)
        assert e.date == "01/01/27"
        assert e.time == "12:00:00"
        assert e.description == "Allarme zona 1"
        assert e.event_type == 5
        assert e.clip is True
        assert e.clip_path == "/video/1.mp4"


# ---------------------------------------------------------------------------
# _check (HTTP error mapping)
# ---------------------------------------------------------------------------


class _FakeResponse:
    def __init__(self, status_code):
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise Exception(f"HTTP {self.status_code}")


class TestCheck:
    def test_200_ok(self):
        _check(_FakeResponse(200))

    def test_404_panel_offline(self):
        with pytest.raises(PanelOfflineError):
            _check(_FakeResponse(404))

    def test_423_maintenance(self):
        with pytest.raises(MaintenanceError):
            _check(_FakeResponse(423))

    def test_429_busy(self):
        with pytest.raises(PanelBusyError):
            _check(_FakeResponse(429))

    def test_401_auth(self):
        with pytest.raises(AuthError):
            _check(_FakeResponse(401))

    def test_407_auth(self):
        with pytest.raises(AuthError):
            _check(_FakeResponse(407))


# ---------------------------------------------------------------------------
# TCSClient construction
# ---------------------------------------------------------------------------


class TestClientInit:
    def test_defaults(self):
        c = TCSClient("a@b.com", "pass")
        assert c.email == "a@b.com"
        assert c.password == "pass"
        assert c.lang == "it"
        assert c._panel is None
        assert c._mqtt_client is None
        c.close()

    def test_context_manager(self):
        with TCSClient("a@b.com", "pass") as c:
            assert c.email == "a@b.com"

    def test_custom_lang(self):
        c = TCSClient("a@b.com", "pass", lang="en")
        assert c.lang == "en"
        c.close()


# ---------------------------------------------------------------------------
# Exception hierarchy
# ---------------------------------------------------------------------------


class TestExceptions:
    def test_hierarchy(self):
        assert issubclass(AuthError, TCSError)
        assert issubclass(OTPRequired, AuthError)
        assert issubclass(PanelOfflineError, TCSError)
        assert issubclass(PanelBusyError, TCSError)
        assert issubclass(MaintenanceError, TCSError)
