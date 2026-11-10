"""Simulation-only radio control state machine. Transmit is intentionally disabled."""
from dataclasses import dataclass


@dataclass(frozen=True)
class RadioState:
    mode: str = "RX"
    frequency_hz: int = 7_100_000
    operating_mode: str = "USB"
    ptt: bool = False
    tx_enabled: bool = False
    fault: str | None = None


class TransceiverController:
    def __init__(self, backend=None):
        self.backend = backend or MockRadioBackend()
        self.state = RadioState()

    def set_frequency(self, frequency_hz):
        if not isinstance(frequency_hz, int) or not 0 <= frequency_hz <= 60_000_000:
            raise ValueError("frequency must be an integer from 0 to 60 MHz")
        self.state = RadioState(frequency_hz=frequency_hz)
        return self.state

    def set_mode(self, mode):
        if mode not in {"USB", "LSB", "CW", "AM", "FM"}:
            raise ValueError("unsupported radio mode")
        self.state = RadioState(frequency_hz=self.state.frequency_hz, operating_mode=mode)
        return self.state

    def request_tx(self, enabled):
        if enabled:
            self.backend.ptt(False)
            self.state = RadioState(frequency_hz=self.state.frequency_hz, operating_mode=self.state.operating_mode, fault="TX_DISABLED_NO_QUALIFIED_RF_PATH")
            raise RuntimeError("TX is disabled: no qualified RF chain, interlocks, or fail-safe PTT hardware")
        self.backend.ptt(False)
        self.state = RadioState(frequency_hz=self.state.frequency_hz, operating_mode=self.state.operating_mode)
        return self.state

    def fail_safe(self, reason):
        self.backend.ptt(False)
        self.state = RadioState(fault=reason)
        return self.state


class MockRadioBackend:
    def __init__(self):
        self.ptt_state = False
    def ptt(self, value):
        self.ptt_state = bool(value)
