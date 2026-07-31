"""
Smart Plug Abstraction Layer

Design goal: brand TBD -> easy swap

Usage:
  plug = get_plug(config.smart_plug)
  await plug.turn_on()
  await plug.turn_off()
  is_on = await plug.is_on()

All drivers implement PlugBase sync+async variants for reusability.
Pi 3 friendly: no background daemons, pure python.
"""
import asyncio
from abc import ABC, abstractmethod
from typing import Optional, Dict, Type

class PlugBase(ABC):
    def __init__(self, host: Optional[str]=None, timeout=5, **kwargs):
        self.host = host
        self.timeout = timeout
        self._is_on = False  # cached

    @abstractmethod
    async def turn_on(self): ...
    @abstractmethod
    async def turn_off(self): ...
    @abstractmethod
    async def is_on(self) -> bool: ...

    # sync wrappers for glue code that isn't async
    def turn_on_sync(self): return asyncio.run(self.turn_on())
    def turn_off_sync(self): return asyncio.run(self.turn_off())
    def is_on_sync(self): return asyncio.run(self.is_on())

# -------------------
# Mock driver (for development without hardware)
# -------------------
class MockPlug(PlugBase):
    async def turn_on(self):
        print("[MockPlug] ON")
        self._is_on = True
    async def turn_off(self):
        print("[MockPlug] OFF")
        self._is_on = False
    async def is_on(self) -> bool:
        return self._is_on

# -------------------
# Kasa driver (TP-Link Kasa + new Tapo unified API)
# Works for HS100, HS110, KP115, EP10, Tapo P110/P115 with new python-kasa
# -------------------
class KasaPlug(PlugBase):
    def __init__(self, host: Optional[str]=None, timeout=5, **kw):
        super().__init__(host, timeout, **kw)
        self._plug = None

    async def _ensure(self):
        if self._plug: return
        try:
            from kasa import SmartPlug  # python-kasa
            if not self.host:
                # discovery could be added here
                raise ValueError("Kasa driver needs host IP")
            self._plug = SmartPlug(self.host)
            await self._plug.update()
        except ImportError:
            raise ImportError("python-kasa not installed: pip install python-kasa")

    async def turn_on(self):
        await self._ensure()
        await self._plug.turn_on()
        await self._plug.update()
    async def turn_off(self):
        await self._ensure()
        await self._plug.turn_off()
        await self._plug.update()
    async def is_on(self) -> bool:
        await self._ensure()
        await self._plug.update()
        return self._plug.is_on

# -------------------
# Tapo driver (legacy PyP100) - many cheap Amazon plugs are Tapo clones
# -------------------
class TapoPlug(PlugBase):
    def __init__(self, host=None, timeout=5, username="", password="", **kw):
        super().__init__(host, timeout, **kw)
        self.username = username
        self.password = password
        self._plug = None

    async def _ensure(self):
        if self._plug: return
        try:
            from PyP100 import PyP100
            if not self.host or not self.username:
                raise ValueError("Tapo needs host + username + password")
            # PyP100 is sync, wrap in thread
            def _connect():
                p = PyP100.P100(self.host, self.username, self.password)
                p.handshake()
                p.login()
                return p
            self._plug = await asyncio.to_thread(_connect)
        except ImportError:
            raise ImportError("PyP100 not installed: pip install PyP100")

    async def turn_on(self):
        await self._ensure()
        await asyncio.to_thread(self._plug.turnOn)
    async def turn_off(self):
        await self._ensure()
        await asyncio.to_thread(self._plug.turnOff)
    async def is_on(self):
        await self._ensure()
        state = await asyncio.to_thread(self._plug.getDeviceInfo)
        return state.get("result", {}).get("device_on", False)

# -------------------
# Tuya generic driver
# -------------------
class TuyaPlug(PlugBase):
    async def turn_on(self):
        try:
            import tinytuya
            # Implementation left pluggable - maps to generic OutletDevice
            # See: https://github.com/jasonacox/tinytuya
            raise NotImplementedError("Tuya: fill in tinytuya device id/local key from config")
        except ImportError:
            raise ImportError("tinytuya not installed")

    async def turn_off(self): await self.turn_on()
    async def is_on(self) -> bool: return False

REGISTRY: Dict[str, Type[PlugBase]] = {
    "mock": MockPlug,
    "kasa": KasaPlug,
    "tapo": TapoPlug,
    "tuya": TuyaPlug,
}

def get_plug(cfg) -> PlugBase:
    driver = cfg.driver if hasattr(cfg, "driver") else cfg.get("driver", "mock")
    cls = REGISTRY.get(driver, MockPlug)
    # cfg can be pydantic or dict
    if hasattr(cfg, "model_dump"):
        kw = cfg.model_dump()
    else:
        kw = dict(cfg)
    kw.pop("driver", None)
    kw.pop("lamp_name", None)
    return cls(**kw)
