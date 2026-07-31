"""
Abstract smart plug controller. Reusable — no hardcoded brand.
"""
from abc import ABC, abstractmethod
import time
import random
from typing import Optional


class SmartPlugController(ABC):
    """Minimal interface that all real plugs must implement."""

    @abstractmethod
    def is_on(self) -> bool: ...

    @abstractmethod
    def turn_on(self) -> None: ...

    @abstractmethod
    def turn_off(self) -> None: ...

    def toggle(self) -> None:
        if self.is_on():
            self.turn_off()
        else:
            self.turn_on()


class MockPlugController(SmartPlugController):
    """For tests / dev without hardware. Logs toggles."""
    def __init__(self, initial: bool = True, simulated_lamp_bbox_idx: Optional[int] = None):
        self._on = initial
        self.log = []
        # When used with blink_identifier tests, this idx hints which lamp would react
        self.simulated_lamp_bbox_idx = simulated_lamp_bbox_idx

    def is_on(self) -> bool:
        return self._on

    def turn_on(self):
        self._on = True
        self.log.append(("on", time.time()))

    def turn_off(self):
        self._on = False
        self.log.append(("off", time.time()))


# --- Stubs to fill in later when you know the plug brand ---

class TPLinkKasaController(SmartPlugController):
    """Fill in with python-kasa when you know the IP."""
    def __init__(self, host: str):
        self.host = host
        # from kasa import SmartPlug; self.plug = SmartPlug(host)
        self._on = True  # placeholder

    def is_on(self) -> bool:
        # return await self.plug.is_on  (async) or sync wrapper
        return self._on

    def turn_on(self):
        # import asyncio; asyncio.run(self.plug.turn_on())
        self._on = True

    def turn_off(self):
        self._on = False


class TapoController(SmartPlugController):
    def __init__(self, ip: str, email: str = "", password: str = ""):
        self.ip = ip
        self._on = True

    def is_on(self) -> bool: return self._on
    def turn_on(self): self._on = True
    def turn_off(self): self._on = False


class TuyaController(SmartPlugController):
    def __init__(self, dev_id: str, address: str = "", local_key: str = ""):
        self.dev_id = dev_id
        self._on = True

    def is_on(self) -> bool: return self._on
    def turn_on(self): self._on = True
    def turn_off(self): self._on = False


class ShellyController(SmartPlugController):
    """Shelly Plug S — simple HTTP API"""
    def __init__(self, ip: str):
        self.ip = ip
        self._on = True

    def is_on(self) -> bool:
        # requests.get(f"http://{self.ip}/relay/0").json()["ison"]
        return self._on

    def turn_on(self):
        # requests.get(f"http://{self.ip}/relay/0?turn=on")
        self._on = True

    def turn_off(self):
        self._on = False
