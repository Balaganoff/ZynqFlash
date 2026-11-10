"""Future radio control API. TX is hard-disabled until real interlocks exist."""
from dataclasses import asdict, dataclass

TX_ENABLED = False
MODES = {"USB", "LSB", "CW", "AM", "FM"}


@dataclass
class RadioStatus:
    frequency_hz: int = 7_100_000
    mode: str = "USB"
    profile: str = "SOFTWARE TEST SOURCE"
    tx_enabled: bool = False
    ptt_asserted: bool = False
    fault: str | None = None


class RadioController:
    def __init__(self, ptt_backend=None):
        self.ptt_backend = ptt_backend or MockPTT()
        self.status = RadioStatus()

    def set_frequency(self, frequency_hz):
        if not isinstance(frequency_hz, int) or not 0 <= frequency_hz <= 60_000_000:
            raise ValueError("frequency must be an integer from 0 to 60 MHz")
        self.status.frequency_hz = frequency_hz
        return self.snapshot()

    def set_mode(self, mode):
        if mode not in MODES:
            raise ValueError("unsupported mode")
        self.status.mode = mode
        return self.snapshot()

    def request_ptt(self, asserted):
        # Always drive the mock/qualified backend to the deasserted state first.
        self.ptt_backend.set(False)
        if asserted and not TX_ENABLED:
            self.status.ptt_asserted = False
            self.status.tx_enabled = False
            self.status.fault = "TX_DISABLED_NO_QUALIFIED_RF_PATH_OR_INTERLOCKS"
            raise PermissionError("TX is disabled; no qualified RF chain or hardware interlocks")
        self.status.ptt_asserted = False
        self.status.tx_enabled = False
        return self.snapshot()

    def fail_safe(self, reason):
        self.ptt_backend.set(False)
        self.status.ptt_asserted = False
        self.status.tx_enabled = False
        self.status.fault = str(reason)
        return self.snapshot()

    def snapshot(self):
        return asdict(self.status)


class MockPTT:
    def __init__(self):
        self.asserted = False
    def set(self, value):
        self.asserted = bool(value)
