"""Tecnoalarm TCS Cloud client library.

Provides programmatic access to Tecnoalarm alarm panels via the TCS
(Tecnoalarm Cloud Services) REST API and MQTT.
"""

import base64
import json
import platform
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import requests

__version__ = "1.0.0"

ACCOUNT_URL = "https://evolution.tecnoalarm.com/account"
CLOUD_URL = "https://cloud.tecnoalarm.com/api"
MQTT_HOST = "app.tecnott.tecnoalarm.com"
MQTT_PORT = 8084
MQTT_PATH = "/mqtt"

MODEL_TYPES = {
    35: "TP440",
    36: "TP440E",
    38: "TP042",
    39: "TP042E",
    45: "TP888P",
    46: "TP888PE",
}


def ident_sign(panel_type: int, serial: str) -> str:
    """Build panel identifier string (e.g. 'tp042.3042053')."""
    name = MODEL_TYPES.get(panel_type)
    if not name:
        raise ValueError(f"unknown panel type {panel_type}")
    suffix = name[2:]
    if len(suffix) > 2:
        suffix = suffix[:3]
    if not suffix.isdigit():
        suffix = suffix[:-2]
    return f"tp{int(suffix):03d}.{serial}"


def deobfuscate(encoded: str) -> Any:
    """Decode obfuscated MQTT credentials (double-base64 + triplet transform)."""
    s = base64.b64decode(base64.b64decode(encoded)).decode("ascii")
    n = len(s) // 3
    remainder = s[3 * n:]
    chars = list(s[: 3 * n])

    for i in range(n // 2):
        if i % 2:
            continue
        j = len(chars) - 3 * i - 3
        for k in range(3):
            chars[3 * i + k], chars[j + k] = chars[j + k], chars[3 * i + k]

    for i in range(0, len(chars), 3):
        chars[i], chars[i + 1], chars[i + 2] = (
            chars[i + 2],
            chars[i],
            chars[i + 1],
        )

    result = "".join(chars) + remainder
    for old, new in (("??", "{"), ("^^", "}"), ("!!", "["), ("%%", "]")):
        result = result.replace(old, new)
    return json.loads(result)


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class TCSError(Exception):
    pass


class AuthError(TCSError):
    pass


class OTPRequired(AuthError):
    pass


class PanelOfflineError(TCSError):
    pass


class PanelBusyError(TCSError):
    pass


class MaintenanceError(TCSError):
    pass


class SyncTimeout(TCSError):
    pass


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------


@dataclass
class Panel:
    serial: str
    type: int
    description: str = ""
    icon: str = ""
    ip: str = ""
    port: int = 10001
    code: str = ""
    passph_tcs: str = ""
    programs: list = field(default_factory=list)
    remotes: list = field(default_factory=list)
    zones: list = field(default_factory=list)
    codes: list = field(default_factory=list)
    keys: list = field(default_factory=list)
    rcmds: list = field(default_factory=list)
    enable_isolation: bool = True
    use_fingerprint: bool = False
    idx: int = 0
    _raw: dict = field(default_factory=dict, repr=False)

    @property
    def ident_sign(self) -> str:
        return ident_sign(self.type, self.serial)

    @property
    def model_name(self) -> str:
        return MODEL_TYPES.get(self.type, f"UNKNOWN({self.type})")

    @classmethod
    def from_dict(cls, d: dict) -> "Panel":
        return cls(
            serial=d["sn"],
            type=d["type"],
            description=d.get("description", ""),
            icon=d.get("icon", ""),
            ip=d.get("ip") or "",
            port=d.get("port", 10001),
            code=d.get("code") or "",
            passph_tcs=d.get("passphTCS") or "",
            programs=d.get("programs", []),
            remotes=d.get("remotes", []),
            zones=d.get("zones", []),
            codes=d.get("codes") or [],
            keys=d.get("keys", []),
            rcmds=d.get("rcmds", []),
            enable_isolation=d.get("enable_isolation", True),
            use_fingerprint=d.get("use_fingerprint", False),
            idx=d.get("idx", 0),
            _raw=d,
        )


@dataclass
class ProgramStatus:
    index: int
    status: int
    alarm: bool = False
    mem_alarm: bool = False
    prealarm: bool = False
    free: bool = True

    @property
    def armed(self) -> bool:
        return self.status > 0

    @property
    def partial(self) -> bool:
        return self.status > 3


@dataclass
class ZoneInfo:
    index: int
    description: str = ""
    icon: str = ""
    allocated: bool = True
    status: str = "UNKNOWN"
    camera: str = ""
    in_fail: bool = False
    in_low_battery: bool = False
    in_supervision: bool = True

    @property
    def open(self) -> bool:
        return self.status == "OPEN"

    @property
    def isolated(self) -> bool:
        return self.status == "ISOLATED"


@dataclass
class Monitor:
    ident_sign: str = ""
    alive: bool = False
    armed: bool = False
    crc: int = 0
    datetime: str = ""
    fw: str = ""
    alert_live: bool = False
    alert_mem: bool = False
    anomaly_live: bool = False
    anomaly_mem: bool = False
    battery_live: bool = False
    battery_mem: bool = False
    fail: bool = False
    isolation: bool = False
    maintenance: bool = False
    mask: bool = False
    powerless_live: bool = False
    powerless_mem: bool = False
    robbery: bool = False
    tamper_live: bool = False
    tamper_mem: bool = False

    @classmethod
    def from_dict(cls, d: dict) -> "Monitor":
        return cls(
            ident_sign=d.get("identSign", ""),
            alive=d.get("alive", False),
            armed=d.get("armed", False),
            crc=d.get("crc", 0),
            datetime=d.get("datetime", ""),
            fw=d.get("fw", ""),
            alert_live=d.get("alertLive", False),
            alert_mem=d.get("alertMem", False),
            anomaly_live=d.get("anomalyLive", False),
            anomaly_mem=d.get("anomalyMem", False),
            battery_live=d.get("batteryLive", False),
            battery_mem=d.get("batteryMem", False),
            fail=d.get("fail", False),
            isolation=d.get("isolation", False),
            maintenance=d.get("maintenance", False),
            mask=d.get("mask", False),
            powerless_live=d.get("powerlessLive", False),
            powerless_mem=d.get("powerlessMem", False),
            robbery=d.get("robbery", False),
            tamper_live=d.get("tamperLive", False),
            tamper_mem=d.get("tamperMem", False),
        )


@dataclass
class Event:
    date: str
    time: str
    description: str
    category: int = 0
    event_type: int = 0
    index1: int = 0
    index2: int = 0
    index3: int = 0
    visibility: int = 0
    clip: bool = False
    clip_path: str = ""

    @classmethod
    def from_dict(cls, d: dict) -> "Event":
        return cls(
            date=d.get("date", ""),
            time=d.get("time", ""),
            description=d.get("descr", ""),
            category=d.get("category", 0),
            event_type=d.get("evento", 0),
            index1=d.get("indice1", 0),
            index2=d.get("indice2", 0),
            index3=d.get("indice3", 0),
            visibility=d.get("visibility", 0),
            clip=d.get("clip", False),
            clip_path=d.get("clipPath", ""),
        )


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------


class TCSClient:
    """Tecnoalarm TCS Cloud client."""

    def __init__(self, email: str, password: str, *, lang: str = "it"):
        self.email = email
        self.password = password
        self.lang = lang
        self._session = requests.Session()
        self._account_url = ACCOUNT_URL
        self._backend_url: str | None = None
        self._account_token: str | None = None
        self._backend_token: str | None = None
        self._app_id: int | None = None
        self._push_token = "disabled"
        self._panel: Panel | None = None
        self._mqtt_client = None
        self._mqtt_username: str | None = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        if self._mqtt_client:
            self.disconnect_mqtt()
        self._session.close()

    # -- internal HTTP helpers -----------------------------------------------

    def _headers(self, *, backend: bool = True) -> dict:
        token = self._backend_token if backend else self._account_token
        return {"Auth": token or "", "TCS-Token": self._push_token}

    def _get(self, url: str, *, backend: bool = True, **kw) -> requests.Response:
        r = self._session.get(url, headers=self._headers(backend=backend), **kw)
        _check(r)
        return r

    def _put(self, url: str, json_body=None, *, backend: bool = True, **kw) -> requests.Response:
        r = self._session.put(url, json=json_body, headers=self._headers(backend=backend), **kw)
        _check(r)
        return r

    def _post(self, url: str, json_body=None, *, backend: bool = True, **kw) -> requests.Response:
        r = self._session.post(url, json=json_body, headers=self._headers(backend=backend), **kw)
        _check(r)
        return r

    def _delete(self, url: str, *, backend: bool = True, **kw) -> requests.Response:
        r = self._session.delete(url, headers=self._headers(backend=backend), **kw)
        _check(r)
        return r

    # -- auth ----------------------------------------------------------------

    def handshake(self) -> dict:
        """Perform the initial handshake to obtain service tokens and URLs."""
        r = self._session.get(
            f"{self._account_url}/handshake",
            headers={
                "lang": self.lang,
                "token": self._account_token or "",
                "aType": "MYTCS",
            },
        )
        r.raise_for_status()
        data = r.json()

        self._app_id = data.get("appID")

        for ep in data.get("entrypoints", []):
            name = ep.get("serviceName", "").lower()
            if "tcs" in name:
                self._backend_url = ep["baseUrl"]
                self._backend_token = ep["token"]
            if "account" in name:
                self._account_url = ep["baseUrl"]
                self._account_token = ep["token"]

        if not self._backend_token:
            raise TCSError("TCS service entrypoint not found in handshake response")

        return data

    def login(self, otp: str | None = None) -> dict:
        """Authenticate with email and password. Returns account info."""
        params = {"otp": otp} if otp else {}
        r = self._session.post(
            f"{self._account_url}/login",
            json={"email": self.email, "hash": self.password},
            headers={"Auth": self._account_token or ""},
            params=params,
        )
        if r.status_code == 202:
            raise OTPRequired("OTP code required (2FA is enabled)")
        if r.status_code == 404:
            raise AuthError("Invalid email or password")
        if r.status_code == 428:
            raise AuthError("Two-factor authentication setup required")
        r.raise_for_status()
        return r.json()

    def connect(self, otp: str | None = None) -> dict:
        """Handshake, login, and register the app. Returns handshake data."""
        data = self.handshake()
        self.login(otp=otp)
        self._register_app()
        return data

    def _register_app(self):
        url = f"{self._backend_url}/app"
        headers = self._headers()
        headers.update(
            {
                "so": platform.system(),
                "lang": self.lang,
                "uuid": str(uuid.uuid4()),
                "appVer": __version__,
            }
        )
        self._session.put(url, json=[], headers=headers)

    def logout(self):
        """Logout from the TCS cloud."""
        self._get(f"{self._account_url}/logout", backend=False)

    # -- panels --------------------------------------------------------------

    def get_panels(self) -> list[Panel]:
        """List all panels linked to the account."""
        r = self._get(f"{self._backend_url}/tps")
        return [Panel.from_dict(p) for p in r.json()]

    def load_panel(self, panel: Panel, *, timeout: int = 120) -> None:
        """Select and sync a panel. Blocks until sync completes."""
        try:
            self._delete(f"{self._backend_url}/tp")
        except (TCSError, requests.HTTPError):
            pass

        raw = panel._raw or _panel_dict(panel)
        self._post(f"{self._backend_url}/tp", json_body=raw)

        status = self._wait_sync(timeout)

        confirm = dict(raw)
        confirm.update(
            {
                "programs": status.get("programs", raw.get("programs", [])),
                "zones": status.get("zones", raw.get("zones", [])),
                "remotes": [],
                "keys": [],
                "codes": [],
                "rcmds": [],
                "background_syncing": False,
                "syncCRC": None,
                "use_fingerprint": False,
                "valid_data": True,
            }
        )
        confirm.pop("status", None)
        self._post(f"{self._backend_url}/tp", json_body=confirm)

        self._panel = panel

    def _wait_sync(self, timeout: int) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                r = self._session.get(
                    f"{self._backend_url}/tpstatus",
                    params={"quick": "true"},
                    headers=self._headers(),
                )
                if r.status_code == 200:
                    data = r.json()
                    if data.get("progress", 101) > 100:
                        return data
            except requests.RequestException:
                pass
            time.sleep(0.5)
        raise SyncTimeout(f"Panel sync did not complete within {timeout}s")

    def unload_panel(self):
        """Disconnect from the currently loaded panel."""
        self._delete(f"{self._backend_url}/tp")
        self._panel = None

    def keep_alive(self):
        """Send a keep-alive to maintain the panel connection."""
        self._get(f"{self._backend_url}/tp/kamini")

    # -- programs ------------------------------------------------------------

    def get_programs(self) -> list[ProgramStatus]:
        """Get the status of all programs."""
        r = self._get(f"{self._backend_url}/program")
        return [
            ProgramStatus(
                index=i,
                status=p.get("status", 0),
                alarm=p.get("alarm", False),
                mem_alarm=p.get("memAlarm", False),
                prealarm=p.get("prealarm", False),
                free=p.get("free", True),
            )
            for i, p in enumerate(r.json())
        ]

    def arm(self, index: int, *, exclude_zones: list[int] | None = None) -> list[int]:
        """Arm a program. Returns a list of open zone indices (if any)."""
        body = exclude_zones if exclude_zones is not None else []
        r = self._put(f"{self._backend_url}/program/{index}/on", json_body=body)
        try:
            result = r.json()
            return result if isinstance(result, list) else []
        except (ValueError, TypeError):
            return []

    def disarm(self, index: int):
        """Disarm a program."""
        self._put(f"{self._backend_url}/program/{index}/off", json_body={})

    # -- remotes -------------------------------------------------------------

    def get_remotes(self) -> list[bool]:
        """Get the on/off status of all remotes."""
        r = self._get(f"{self._backend_url}/remote")
        return r.json()

    def remote_on(self, index: int):
        """Activate a remote output."""
        self._put(f"{self._backend_url}/remote/{index}/on")

    def remote_off(self, index: int):
        """Deactivate a remote output."""
        self._put(f"{self._backend_url}/remote/{index}/off")

    # -- zones ---------------------------------------------------------------

    def get_zones(self) -> list[ZoneInfo]:
        """Get the status of all zones."""
        r = self._get(f"{self._backend_url}/zone")
        return [
            ZoneInfo(
                index=z["idx"],
                description=z.get("description", ""),
                icon=z.get("icon", ""),
                allocated=z.get("allocated", True),
                status=z.get("status", "UNKNOWN"),
                camera=z.get("camera", ""),
                in_fail=z.get("inFail", False),
                in_low_battery=z.get("inLowBattery", False),
                in_supervision=z.get("inSupervision", True),
            )
            for z in r.json()
        ]

    def isolate(self, index: int):
        """Isolate (bypass) a zone."""
        self._put(f"{self._backend_url}/zone/{index}/on")

    def reintegrate(self, index: int):
        """Reintegrate (restore) a zone."""
        self._put(f"{self._backend_url}/zone/{index}/off")

    # -- memory --------------------------------------------------------------

    def clear_memory(self):
        """Clear the alarm memory."""
        self._delete(f"{self._backend_url}/tp/memory")

    # -- events --------------------------------------------------------------

    def get_events(self, page: int = 0) -> list[Event]:
        """Get the event log (page 0 = most recent)."""
        r = self._get(f"{self._backend_url}/log/{page}")
        return [
            Event.from_dict(e)
            for e in r.json()
            if e.get("time") and e.get("descr")
        ]

    # -- monitor -------------------------------------------------------------

    def get_monitor(self, panel: Panel | None = None) -> Monitor:
        """Get the panel monitor status (alive, armed, flags)."""
        p = panel or self._panel
        if not p:
            raise TCSError("No panel specified or loaded")
        r = self._get(f"{self._backend_url}/monitor/{p.ident_sign}")
        return Monitor.from_dict(r.json())

    # -- MQTT ----------------------------------------------------------------

    def get_mqtt_credentials(self) -> tuple[str, Any]:
        """Fetch and deobfuscate MQTT broker credentials from the vision endpoint."""
        headers = {"Auth": self._backend_token or ""}
        r = self._session.get(f"{CLOUD_URL}/vision/", headers=headers)
        r.raise_for_status()
        data = r.json()
        username = data["username"]
        password = deobfuscate(data["h"])
        return username, password

    def connect_mqtt(self, on_message=None):
        """Connect to the MQTT broker for real-time events.

        Requires the ``paho-mqtt`` package (``pip install paho-mqtt``).
        """
        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            raise TCSError(
                "paho-mqtt is required for MQTT: pip install 'tecnoalarm-tcs[mqtt]'"
            ) from None

        username, password = self.get_mqtt_credentials()
        pwd = password if isinstance(password, str) else json.dumps(password)

        mqtt_kwargs = {
            "client_id": str(uuid.uuid4()),
            "protocol": mqtt.MQTTv5,
            "transport": "websockets",
        }
        if hasattr(mqtt, "CallbackAPIVersion"):
            mqtt_kwargs["callback_api_version"] = mqtt.CallbackAPIVersion.VERSION2
        client = mqtt.Client(**mqtt_kwargs)
        client.username_pw_set(username, pwd)
        client.tls_set()
        client.ws_set_options(path=MQTT_PATH)

        if on_message:
            client.on_message = on_message

        client.connect(MQTT_HOST, MQTT_PORT)
        client.loop_start()

        self._mqtt_client = client
        self._mqtt_username = username
        return client

    def disconnect_mqtt(self):
        """Disconnect from the MQTT broker."""
        if self._mqtt_client:
            self._mqtt_client.loop_stop()
            self._mqtt_client.disconnect()
            self._mqtt_client = None


# ---------------------------------------------------------------------------
# Module-level helpers
# ---------------------------------------------------------------------------


def _check(r: requests.Response):
    if r.status_code == 404:
        raise PanelOfflineError("Panel not connected (HTTP 404)")
    if r.status_code == 423:
        raise MaintenanceError("Panel in maintenance mode (HTTP 423)")
    if r.status_code == 429:
        raise PanelBusyError("Panel busy, try again later (HTTP 429)")
    if r.status_code in (401, 407):
        raise AuthError("Authentication token expired or invalid")
    r.raise_for_status()


def _panel_dict(panel: Panel) -> dict:
    return {
        "sn": panel.serial,
        "type": panel.type,
        "description": panel.description,
        "icon": panel.icon,
        "ip": panel.ip,
        "port": panel.port,
        "code": panel.code,
        "passphTCS": panel.passph_tcs,
        "programs": panel.programs,
        "remotes": panel.remotes,
        "zones": panel.zones,
        "codes": panel.codes,
        "keys": panel.keys,
        "rcmds": panel.rcmds,
        "enable_isolation": panel.enable_isolation,
        "use_fingerprint": panel.use_fingerprint,
        "idx": panel.idx,
    }
