"""Unit tests for artisanlib.kaleido module.

This module tests the Kaleido coffee roaster communication functionality including:
- KaleidoPort class for dual WebSocket/Serial communication
- State management with TypedDict structure for temperature and machine parameters
- Temperature data processing (BT, ET, AT, TS) and machine control (HP, FC, RC, AH, HS)
- Async communication with message parsing and request/response handling
- PID control functionality with pidON/pidOFF and setSV methods
- WebSocket and Serial protocol handling with initialization and reconnection
- Message encoding/decoding with proper type conversion
- Request/response synchronization with asyncio.Event locks

This test module implements comprehensive session-level isolation to prevent
cross-file module contamination and ensure proper mock state management.
The isolation prevents external dependency interference while testing async functionality.

Key Features:
- Session-level isolation fixtures prevent cross-file contamination
- Tests actual KaleidoPort and State implementations, not local copies
- Mock state management for external dependencies (asyncio, websockets, pymodbus)
- Type annotation compliance for Python 3.8+
- ruff, mypy, and pyright compliance
- Protocol testing without complex async/network dependencies
- Temperature processing and PID control algorithm validation

This implementation serves as a reference for proper test isolation in
modules that handle complex async communication and state management.
=============================================================================
"""

import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import TYPE_CHECKING, cast
from unittest.mock import patch

import pytest

if TYPE_CHECKING:
    import asyncio
    from typing import Any

    from artisanlib.atypes import SerialSettings
    from artisanlib.kaleido import KaleidoPort


@pytest.fixture(scope='session', autouse=True)
def ensure_kaleido_isolation() -> Generator[None]:
    """
    Ensure kaleido module is properly isolated for tests at session level.

    This fixture runs once per test session to ensure that asyncio, websockets,
    and pymodbus dependencies used by kaleido tests don't interfere with other tests.
    """
    # Store the original modules that kaleido tests need
    original_modules = {}
    modules_to_preserve = [
        'asyncio',
        'websockets',
        'pymodbus',
        'pymodbus.transport.serialtransport',
        'logging',
        'artisanlib.async_comm',
        'artisanlib.atypes',
    ]

    for module_name in modules_to_preserve:
        if module_name in sys.modules:
            original_modules[module_name] = sys.modules[module_name]

    yield

    # After all tests complete, restore the original modules if they were modified
    for module_name, original_module in original_modules.items():
        current_module = sys.modules.get(module_name)
        if current_module is not original_module:
            # Module was modified by other tests, restore the original
            sys.modules[module_name] = original_module


@pytest.fixture(autouse=True)
def reset_kaleido_state() -> Generator[None]:
    """Reset kaleido test state before each test to ensure test independence."""
    # Before each test, ensure asyncio and websockets modules are available
    # This is critical when other tests have mocked these modules

    yield

    # Clean up after each test
    # Force garbage collection to clean up any asyncio handles or websocket connections
    import gc

    gc.collect()


class TestKaleidoModuleImport:
    """Test that the Kaleido module can be imported and basic classes exist."""

    def test_kaleido_module_import(self) -> None:
        """Test that kaleido module can be imported."""
        # Arrange & Act & Assert
        with patch('asyncio.Queue'), patch('websockets.connect'), patch(
            'pymodbus.transport.serialtransport.create_serial_connection'
        ), patch('artisanlib.async_comm.AsyncLoopThread'), patch('logging.getLogger'):

            from artisanlib import kaleido

            assert kaleido is not None

    def test_kaleido_classes_exist(self) -> None:
        """Test that Kaleido classes exist and can be imported."""
        # Arrange & Act & Assert
        with patch('asyncio.Queue'), patch('websockets.connect'), patch(
            'pymodbus.transport.serialtransport.create_serial_connection'
        ), patch('artisanlib.async_comm.AsyncLoopThread'), patch('logging.getLogger'):

            from artisanlib.kaleido import KaleidoPort, State

            assert KaleidoPort is not None
            assert State is not None
            assert callable(KaleidoPort)


class TestKaleidoStateStructure:
    """Test Kaleido State TypedDict structure from actual implementation."""

    def test_state_typed_dict_from_source_inspection(self) -> None:
        """Test State TypedDict structure by inspecting the actual source code."""
        # Arrange & Act - Read the actual source file to verify State structure
        import os

        # Get the path to the kaleido.py file
        artisanlib_path = os.path.join(os.path.dirname(__file__), '..', '..', '..', 'artisanlib')
        kaleido_path = os.path.join(artisanlib_path, 'kaleido.py')

        # Assert - Read and verify State TypedDict exists in source
        with open(kaleido_path, encoding='utf-8') as f:
            source_content = f.read()

        # Test that State TypedDict is defined with all expected fields
        assert 'class State(TypedDict, total=False):' in source_content
        assert 'sid:int    # device status' in source_content
        assert 'TU:str     # temperature unit' in source_content
        assert 'BT:float   # bean temperature' in source_content
        assert 'ET:float   # environmental temperature' in source_content
        assert 'AT:float   # ambient temperature' in source_content
        assert 'TS:float   # target temperature set' in source_content
        assert 'HP:int     # heating power' in source_content
        assert 'FC:int     # fan speed' in source_content
        assert 'RC:int     # drum speed' in source_content
        assert 'AH:int     # auto heating mode (0: off, 1: on)' in source_content
        assert 'HS:int     # heating (0: off, 1: on)' in source_content

    def test_state_field_categorization_from_source_inspection(self) -> None:
        """Test State field categorization by inspecting the actual source code."""
        # Arrange & Act - Read the actual source file to verify field categorization
        import os

        # Get the path to the kaleido.py file
        artisanlib_path = os.path.join(os.path.dirname(__file__), '..', '..', '..', 'artisanlib')
        kaleido_path = os.path.join(artisanlib_path, 'kaleido.py')

        # Assert - Read and verify field categorization exists in source
        with open(kaleido_path, encoding='utf-8') as f:
            source_content = f.read()

        # Test that field categorization logic exists in the source via static methods
        assert '@staticmethod' in source_content
        assert 'def intVar(var:str) -> bool:' in source_content
        assert "return var in {'sid', 'HP', 'FC', 'RC', 'AH', 'HS', 'EV', 'CS'}" in source_content
        assert 'def strVar(var:str) -> bool:' in source_content
        assert "return var in {'TU', 'SC', 'CL', 'SN'}" in source_content
        assert 'def floatVar(var:str) -> bool:' in source_content
        assert (
            'return not KaleidoPort.intVar(var) and not KaleidoPort.strVar(var)' in source_content
        )


class TestKaleidoImplementationDetails:
    """Test Kaleido implementation details from actual source code."""

    def test_timeout_constants_from_source_inspection(self) -> None:
        """Test Kaleido timeout constants by inspecting the actual source code."""
        # Arrange & Act - Read the actual source file to verify timeout constants
        import os

        # Get the path to the kaleido.py file
        artisanlib_path = os.path.join(os.path.dirname(__file__), '..', '..', '..', 'artisanlib')
        kaleido_path = os.path.join(artisanlib_path, 'kaleido.py')

        # Assert - Read and verify timeout constants exist in source
        with open(kaleido_path, encoding='utf-8') as f:
            source_content = f.read()

        # Test that timeout constants are defined in the source
        assert 'self._open_timeout:Final[float] = 6      # in seconds' in source_content
        assert 'self._init_timeout:Final[float] = 6      # in seconds' in source_content
        assert 'self._ping_timeout:Final[float] = 1.2    # in seconds' in source_content
        assert 'self._send_timeout:Final[float] = 0.6    # in seconds' in source_content
        assert 'self._read_timeout:Final[float] = 5      # in seconds' in source_content
        assert 'self._ping_retry_delay:Final[float] = 1  # in seconds' in source_content
        assert 'self._reconnect_delay:Final[float] = 0.5 # in seconds' in source_content
        assert 'self.send_button_timeout:Final[float] = 1.2  # in seconds' in source_content

    def test_default_constants_from_source_inspection(self) -> None:
        """Test Kaleido default constants by inspecting the actual source code."""
        # Arrange & Act - Read the actual source file to verify default constants
        import os

        # Get the path to the kaleido.py file
        artisanlib_path = os.path.join(os.path.dirname(__file__), '..', '..', '..', 'artisanlib')
        kaleido_path = os.path.join(artisanlib_path, 'kaleido.py')

        # Assert - Read and verify default constants exist in source
        with open(kaleido_path, encoding='utf-8') as f:
            source_content = f.read()

        # Test that default constants are defined in the source
        assert "self._default_data_stream:Final[str] = 'A0'" in source_content
        assert "self._single_await_var_prefix = '!'" in source_content

    def test_kaleido_methods_from_source_inspection(self) -> None:
        """Test KaleidoPort methods by inspecting the actual source code."""
        # Arrange & Act - Read the actual source file to verify methods
        import os

        # Get the path to the kaleido.py file
        artisanlib_path = os.path.join(os.path.dirname(__file__), '..', '..', '..', 'artisanlib')
        kaleido_path = os.path.join(artisanlib_path, 'kaleido.py')

        # Assert - Read and verify methods exist in source
        with open(kaleido_path, encoding='utf-8') as f:
            source_content = f.read()

        # Test that KaleidoPort methods are defined in the source
        assert 'def setLogging(self, b:bool) -> None:' in source_content
        assert 'def getBTET(self) -> tuple[float,float, int]:' in source_content
        assert 'def getSVAT(self) -> tuple[float,float]:' in source_content
        assert 'def getDrumAH(self) -> tuple[float,float]:' in source_content
        assert 'def getHeaterFan(self) -> tuple[float,float]:' in source_content
        assert 'def resetReadings(self) -> None:' in source_content
        assert 'def pidON(self) -> None:' in source_content
        assert 'def pidOFF(self) -> None:' in source_content
        assert 'def setSV(self, sv:float) -> None:' in source_content
        assert 'def get_state(self, var:str) -> str|int|float|None:' in source_content
        assert (
            'def send_msg(self, target:str, value:str|None = None, timeout:float|None = None) -> None:'
            in source_content
        )
        assert (
            'def send_request(self, target:str, value:str|None = None, var:str|None = None,'
            in source_content
        )
        assert (
            "def start(self, mode:str, host:str = '127.0.0.1', port:int = 80, path:str = 'ws',"
            in source_content
        )
        assert 'def stop(self, keep_serial:bool = False) -> bool:' in source_content
        assert 'def resume(self, mode:str, serial:SerialSettings|None) -> bool:' in source_content



class TestKaleidoSerialKeepAlive:
    """Test that a serial connection is kept open on stop(keep_serial=True) and reused by resume()."""

    @staticmethod
    def serial_settings(baudrate:int = 57600) -> 'SerialSettings':
        from artisanlib.atypes import SerialSettings

        return SerialSettings(port='/dev/null', baudrate=baudrate, bytesize=8, stopbits=1, parity='N', timeout=0.4, clear_HUPCL=False)

    def connected_port(self, serial:'SerialSettings|None') -> 'KaleidoPort':
        from unittest.mock import MagicMock

        from artisanlib.kaleido import KaleidoPort

        port = KaleidoPort()
        port._running = True # pylint: disable=protected-access
        port._serial = serial # pylint: disable=protected-access
        port._asyncLoopThread = MagicMock() # pylint: disable=protected-access
        port._state = {'sid': 0, 'TU': 'C', 'BT': 180.0} # pylint: disable=protected-access
        return port

    def test_stop_keeps_serial_connection(self) -> None:
        from artisanlib.kaleido import KaleidoPort

        port = self.connected_port(self.serial_settings())
        with patch.object(KaleidoPort, 'send_request', return_value='x') as req:
            assert port.stop(keep_serial=True)
        req.assert_called_once_with('CL', 'AR', 'SN', 1.2, True) # end guard still sent on OFF
        assert port._idle and port._running and port._asyncLoopThread is not None # pylint: disable=protected-access
        assert port.get_state('BT') == -1 # stale readings cleared

    def test_stop_closes_websocket_and_unconnected(self) -> None:
        from artisanlib.kaleido import KaleidoPort

        ws_port = self.connected_port(None)
        unconnected_port = self.connected_port(self.serial_settings())
        unconnected_port._state = {} # pylint: disable=protected-access
        with patch.object(KaleidoPort, 'send_request', return_value='x'):
            for port in (ws_port, unconnected_port):
                assert not port.stop(keep_serial=True)
                assert not port._idle and not port._running and port._asyncLoopThread is None # pylint: disable=protected-access

    def test_stop_of_idle_port_closes_without_end_guard(self) -> None:
        from artisanlib.kaleido import KaleidoPort

        port = self.connected_port(self.serial_settings())
        with patch.object(KaleidoPort, 'send_request', return_value='x') as req:
            port.stop(keep_serial=True)
            req.reset_mock()
            assert not port.stop()
        req.assert_not_called()
        assert not port._running and port._asyncLoopThread is None # pylint: disable=protected-access

    def test_resume_replays_start_sequence(self) -> None:
        from artisanlib.kaleido import KaleidoPort

        port = self.connected_port(self.serial_settings())
        with patch.object(KaleidoPort, 'send_request', return_value='0') as req:
            port.stop(keep_serial=True)
            req.reset_mock()
            assert port.resume('F', self.serial_settings())
        # each message awaits its reply (send_request), none is fired without waiting (send_msg)
        assert [c.args[:2] for c in req.call_args_list] == [('PI',), ('TU', 'F'), ('SC', 'AR')]
        assert not port._idle and port._mode == 'F' # pylint: disable=protected-access

    def test_resume_refused(self) -> None:
        from artisanlib.kaleido import KaleidoPort

        with patch.object(KaleidoPort, 'send_request', return_value='0'), patch.object(KaleidoPort, 'send_msg') as msg:
            not_idle = self.connected_port(self.serial_settings())
            assert not not_idle.resume('C', self.serial_settings())
            settings_changed = self.connected_port(self.serial_settings())
            settings_changed.stop(keep_serial=True)
            assert not settings_changed.resume('C', self.serial_settings(9600))
            assert not settings_changed.resume('C', None)
        with patch.object(KaleidoPort, 'send_request', return_value=None), patch.object(KaleidoPort, 'send_msg'):
            assert not settings_changed.resume('C', self.serial_settings()) # no ping answer
            assert settings_changed._idle # pylint: disable=protected-access
        msg.assert_not_called()

    def test_idle_reader_ignores_silence(self) -> None:
        import asyncio

        async def run() -> None:
            port = self.connected_port(self.serial_settings())
            port._read_timeout = 0.01 # type: ignore[misc] # pylint: disable=protected-access
            port._probe_timeout = 0.01 # type: ignore[misc] # pylint: disable=protected-access
            port._idle = True # pylint: disable=protected-access
            reader = asyncio.StreamReader()
            task = asyncio.create_task(port.serial_handle_reads(reader))
            await asyncio.sleep(0.1)
            assert not task.done() # no timeout while idle
            port._idle = False # pylint: disable=protected-access
            await asyncio.sleep(0.1)
            assert task.done()
            assert isinstance(task.exception(), TimeoutError) # silence while sampling (and unanswered probes) triggers a reconnect

        asyncio.run(run())


class FakeRoaster:
    """Writer end of a fake Kaleido serial link, replying on the reader like the machine does.

    Replies are delivered in order, a message written within 1ms of the previous one is dropped,
    and a None reply delay drops the message (like an unanswered request)."""

    def __init__(self, reader:'asyncio.StreamReader', delays:'dict[str, list[float|None]]|None' = None, mute:bool = False) -> None:
        self.reader = reader
        self.delays:dict[str, list[float|None]] = delays or {}
        self.mute = mute
        self.written:list[str] = []
        self.transport = self # writer.transport.close() on disconnect
        self.closed = False
        self._last_write = -1.0
        self._last_reply = 0.0

    def write(self, data:bytes) -> None:
        import asyncio

        loop = asyncio.get_running_loop()
        now = loop.time()
        msg = data.decode().strip()
        self.written.append(msg)
        dropped = now - self._last_write < 0.001
        self._last_write = now
        if self.mute or dropped:
            return
        tag, _, value = msg[2:-2].partition(' ')
        delays = self.delays.get(tag)
        delay = delays.pop(0) if delays else 0.005
        if delay is None:
            return
        reply = {'PI': '{0}', 'TU': f'{{0,TU:{value}}}', 'SC': '{0,SN:K1}', 'RD': '{0,BT:180.5,ET:200.1}'}.get(tag, '{0}')
        at = max(now + delay, self._last_reply + 0.002)
        self._last_reply = at
        loop.call_at(at, self.reader.feed_data, (reply + '\n').encode())

    async def drain(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True

    async def wait_closed(self) -> None:
        pass


class TestKaleidoSerialRobustness:
    """Handshake, in-place recovery and Bluetooth reset against a fake machine (not mocking the request layer)."""

    @staticmethod
    def fast_port(port_name:str = '/dev/null') -> 'KaleidoPort':
        from artisanlib.atypes import SerialSettings
        from artisanlib.kaleido import KaleidoPort

        port = KaleidoPort()
        port._running = True # pylint: disable=protected-access
        port._serial = SerialSettings(port=port_name, baudrate=57600, bytesize=8, stopbits=1, parity='N', timeout=0.4, clear_HUPCL=False) # pylint: disable=protected-access
        # timings scaled down by 10
        port._ping_timeout = 0.12 # type: ignore[misc] # pylint: disable=protected-access
        port._handshake_ping_timeout = 0.3 # type: ignore[misc] # pylint: disable=protected-access
        port._init_timeout = 0.6 # type: ignore[misc] # pylint: disable=protected-access
        port._read_timeout = 0.5 # type: ignore[misc] # pylint: disable=protected-access
        port._probe_timeout = 0.25 # type: ignore[misc] # pylint: disable=protected-access
        port._reconnect_delay = 0.01 # type: ignore[misc] # pylint: disable=protected-access
        port._open_timeout = 0.6 # type: ignore[misc] # pylint: disable=protected-access
        return port

    @staticmethod
    def handshake(port:'KaleidoPort', delays:'dict[str, list[float|None]]') -> tuple[FakeRoaster, BaseException|None]:
        import asyncio

        async def run() -> tuple[FakeRoaster, BaseException|None]:
            reader = asyncio.StreamReader()
            roaster = FakeRoaster(reader, delays)
            try:
                await port.serial_initialize(reader, cast('asyncio.StreamWriter', roaster), 'F')
            except Exception as e: # pylint: disable=broad-except
                return roaster, e
            return roaster, None

        return asyncio.run(run())

    def test_handshake_waits_for_late_first_ping(self) -> None:
        port = self.fast_port()
        # the first ping reply arrives later than _ping_timeout, but within _handshake_ping_timeout
        roaster, error = self.handshake(port, {'PI': [0.2]})
        assert error is None
        assert roaster.written == ['{[PI]}', '{[TU F]}', '{[SC AR]}'] # no resend, each awaiting its reply
        assert port.get_state('TU') == 'F'

    def test_handshake_skips_stale_ping_reply(self) -> None:
        port = self.fast_port()
        port._handshake_ping_timeout = 0.1 # type: ignore[misc] # pylint: disable=protected-access
        # the first ping is answered so late that the ping is resent; its late reply must not be taken as the TU reply
        roaster, error = self.handshake(port, {'PI': [0.15, 0.005]})
        assert error is None
        assert roaster.written == ['{[PI]}', '{[PI]}', '{[TU F]}', '{[SC AR]}']
        assert port.get_state('TU') == 'F'
        assert port.get_state('SN') == 'K1' # the SC reply

    def test_handshake_retries_lost_tu(self) -> None:
        port = self.fast_port()
        roaster, error = self.handshake(port, {'TU': [None]})
        assert error is None
        assert roaster.written == ['{[PI]}', '{[TU F]}', '{[TU F]}', '{[SC AR]}']
        assert port.get_state('TU') == 'F'

    def test_handshake_without_answer_times_out(self) -> None:
        port = self.fast_port()
        roaster, error = self.handshake(port, {'PI': [None, None, None]})
        assert isinstance(error, TimeoutError)
        assert roaster.written == ['{[PI]}', '{[PI]}'] # each ping awaited 0.3s within the 0.6s init timeout

    @staticmethod
    def reading(port:'KaleidoPort', roaster_delays:'dict[str, list[float|None]]', mute_after:float|None, duration:float) -> tuple[FakeRoaster, 'asyncio.Task[None]']:
        import asyncio

        async def run() -> tuple[FakeRoaster, 'asyncio.Task[None]']:
            reader = asyncio.StreamReader()
            roaster = FakeRoaster(reader, roaster_delays, mute=mute_after == 0)
            port._write_queue = asyncio.Queue() # pylint: disable=protected-access
            read_task = asyncio.create_task(port.serial_handle_reads(reader))
            write_task = asyncio.create_task(port.serial_handle_writes(cast('asyncio.StreamWriter', roaster), port._write_queue)) # pylint: disable=protected-access
            await asyncio.sleep(duration)
            write_task.cancel()
            if not read_task.done():
                read_task.cancel()
            await asyncio.gather(read_task, write_task, return_exceptions=True)
            return roaster, read_task

        return asyncio.run(run())

    def test_silence_is_probed_on_the_open_port(self) -> None:
        port = self.fast_port()
        port._state = {'sid': 0, 'TU': 'C'} # pylint: disable=protected-access
        # the machine misses the first probe but answers the second one: the port is kept, nothing else is sent
        roaster, task = self.reading(port, {'PI': [None]}, None, 1.2)
        assert task.cancelled() # still reading, no reconnect
        assert roaster.written[:2] == ['{[PI]}', '{[PI]}']
        assert '{[SC AR]}' not in roaster.written
        assert not roaster.closed

    def test_missing_tu_is_requested_by_probe(self) -> None:
        port = self.fast_port()
        port._state = {'sid': 0} # pylint: disable=protected-access
        roaster, task = self.reading(port, {}, None, 0.7)
        assert task.cancelled()
        assert roaster.written[0] == '{[TU C]}'
        assert port.get_state('TU') == 'C'

    def test_unanswered_probes_end_the_connection(self) -> None:
        port = self.fast_port()
        port._state = {'sid': 0, 'TU': 'C'} # pylint: disable=protected-access
        roaster, task = self.reading(port, {}, 0, 1.6) # 0.5s silence + 3 probes of 0.25s
        assert isinstance(task.exception(), TimeoutError)
        assert roaster.written == ['{[PI]}', '{[PI]}', '{[PI]}']

    def test_eof_ends_reading_at_once(self) -> None:
        import asyncio

        async def run() -> None:
            port = self.fast_port()
            reader = asyncio.StreamReader()
            reader.feed_eof()
            task = asyncio.create_task(port.serial_handle_reads(reader))
            await asyncio.sleep(0.05)
            assert task.done()
            assert isinstance(task.exception(), ConnectionError)

        asyncio.run(run())

    @staticmethod
    def connecting(port:'KaleidoPort', rfcomm:'tuple[str, int]|None', rfcomm_failures:int, duration:float) -> tuple[list[str], list[str]]:
        import asyncio

        from artisanlib.kaleido import KaleidoPort

        events:list[str] = []
        failures:list[int] = [rfcomm_failures]

        async def fake_open(url:str, **_kwargs:'int|float|str') -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
            events.append(f'serial {url}')
            reader = asyncio.StreamReader()
            return reader, cast('asyncio.StreamWriter', FakeRoaster(reader))

        async def fake_rfcomm(address:str, channel_id:int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
            events.append(f'rfcomm {address} {channel_id}')
            if failures[0] > 0:
                failures[0] -= 1
                raise ConnectionError('RFCOMM channel 1 of aa failed to open (status 0xE00002BC)')
            reader = asyncio.StreamReader()
            return reader, cast('asyncio.StreamWriter', FakeRoaster(reader))

        async def fake_lookup(_port:str) -> 'tuple[str, int]|None':
            return rfcomm

        statuses:list[str] = []

        async def run() -> None:
            assert port._serial is not None # pylint: disable=protected-access
            task = asyncio.create_task(port.serial_connect(port._serial, # pylint: disable=protected-access
                lambda: statuses.append('connected'), lambda: statuses.append('disconnected')))
            await asyncio.sleep(duration)
            port._running = False # pylint: disable=protected-access
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

        with patch.object(KaleidoPort, 'open_serial_connection', staticmethod(fake_open)), \
                patch('artisanlib.kaleido.rfcomm_lookup', fake_lookup), \
                patch('artisanlib.kaleido.open_rfcomm_connection', fake_rfcomm):
            asyncio.run(run())
        return events, statuses

    def test_bluetooth_port_connects_via_rfcomm_after_failed_opens(self) -> None:
        port = self.fast_port('/dev/cu.Roaster_SRSv6')
        port._rfcomm_retry_delay = 0.05 # type: ignore[misc] # pylint: disable=protected-access
        events, statuses = self.connecting(port, ('aa-bb', 1), 2, 0.5)
        assert events == ['rfcomm aa-bb 1'] * 3 # the serial port itself is never opened
        assert statuses == ['disconnected', 'disconnected', 'connected']
        assert port.get_state('TU') == 'C'

    def test_other_port_connects_via_serial(self) -> None:
        port = self.fast_port('/dev/ttyUSB0')
        events, statuses = self.connecting(port, None, 0, 0.3)
        assert events == ['serial /dev/ttyUSB0']
        assert statuses == ['connected']


class FakeIOBluetooth:
    """Fake IOBluetooth and Foundation modules (installed into sys.modules) behaving like a paired Kaleido on RFCOMM.

    Blocks added to the main operation queue run on a separate pump thread standing in for the main run loop,
    and all channel callbacks are delivered there. open_complete is the status of the async open completion, None never completes."""

    def __init__(self, open_status:int = 0, open_complete:int|None = 0, services:'list[tuple[int, int]]|None' = None, pump:bool = True) -> None:
        import types
        from queue import SimpleQueue
        from unittest.mock import MagicMock

        self.main_queue:SimpleQueue[Callable[[], object]|None] = SimpleQueue()
        self.pump = pump
        self.channels:list[MagicMock] = []
        self.write_times:list[float] = []
        fake = self

        class NSObject:
            @classmethod
            def alloc(cls) -> 'NSObject':
                return cls()

            def init(self) -> 'NSObject':
                return self

        def open_channel(_channel:object, _channel_id:int, delegate:'Any') -> tuple[int, object]:
            channel = MagicMock()
            current:list[Any] = [delegate]

            def write(data:bytes, length:int, _refcon:object) -> int:
                from time import monotonic
                fake.write_times.append(monotonic())
                tag = data.decode()[2:4]
                reply = {'TU': b'{0,TU:C}\n', 'SC': b'{0,SN:K1}\n', 'CL': b'{0,SN:K1}\n', 'RD': b'{0,BT:180.5,ET:200.1}\n'}.get(tag, b'{0}\n')
                del length
                fake.main_queue.put(lambda: current[0] and current[0].rfcommChannelWriteComplete_refcon_status_(channel, None, 0))
                fake.main_queue.put(lambda: current[0] and current[0].rfcommChannelData_data_length_(channel, reply, len(reply)))
                return 0

            channel.writeAsync_length_refcon_.side_effect = write
            channel.setDelegate_.side_effect = lambda d: current.__setitem__(0, d)
            channel.closeChannel.return_value = 0
            channel.delegate = current
            fake.channels.append(channel)
            if open_status == 0 and open_complete is not None:
                fake.main_queue.put(lambda: current[0] and current[0].rfcommChannelOpenComplete_status_(channel, open_complete))
            return open_status, channel

        device = MagicMock()
        device.name.return_value = 'Roaster_SRSv6'
        device.addressString.return_value = 'f4-2d-c9-8b-bb-ca'
        device.openRFCOMMChannelAsync_withChannelID_delegate_.side_effect = open_channel
        service_mocks = []
        for status, channel_id in (services or []):
            service = MagicMock()
            service.getRFCOMMChannelID_.return_value = (status, channel_id)
            service_mocks.append(service)
        device.services.return_value = service_mocks
        self.device = device

        self.iobluetooth = types.ModuleType('IOBluetooth')
        self.iobluetooth.IOBluetoothDevice = MagicMock() # type: ignore[attr-defined]
        self.iobluetooth.IOBluetoothDevice.pairedDevices.return_value = [device]
        self.iobluetooth.IOBluetoothDevice.deviceWithAddressString_.return_value = device
        self.foundation = types.ModuleType('Foundation')
        self.foundation.NSObject = NSObject # type: ignore[attr-defined]
        self.foundation.NSOperationQueue = MagicMock() # type: ignore[attr-defined]
        self.foundation.NSOperationQueue.mainQueue.return_value.addOperationWithBlock_.side_effect = self.main_queue.put
        self.foundation.NSDate = MagicMock() # type: ignore[attr-defined]
        self.foundation.NSRunLoop = MagicMock() # type: ignore[attr-defined]
        self.foundation.NSRunLoop.currentRunLoop.return_value.runUntilDate_.side_effect = lambda _date: self.run_pending()

    # one turn of the main run loop when the test's own thread stands in for the main thread (pump=False)
    def run_pending(self) -> None:
        from queue import Empty
        from time import sleep

        while True:
            try:
                block = self.main_queue.get_nowait()
            except Empty:
                break
            if block is not None:
                block()
        sleep(0.001)

    def run_main(self) -> None:
        block = self.main_queue.get()
        while block is not None:
            block()
            block = self.main_queue.get()

    @contextmanager
    def installed(self) -> Generator[None]:
        from threading import Thread

        sys.modules.pop('artisanlib.kaleido_rfcomm_delegate', None) # bind the delegate to the fake Foundation
        with patch.dict(sys.modules, {'IOBluetooth': self.iobluetooth, 'Foundation': self.foundation}):
            main = Thread(target=self.run_main, daemon=True)
            if self.pump:
                main.start()
            try:
                yield
            finally:
                self.main_queue.put(None)
                if self.pump:
                    main.join(2)


class TestKaleidoRfcomm:
    """Test the RFCOMM transport selection and the stream adapter with IOBluetooth mocked (runs on any platform)."""

    @staticmethod
    def lookup(fake:'FakeIOBluetooth|None', port:str, system:str = 'Darwin', timeout:float = 2) -> 'tuple[str, int]|None':
        import asyncio

        from artisanlib.kaleido_rfcomm import rfcomm_lookup

        with patch('artisanlib.kaleido_rfcomm.system', return_value=system):
            if fake is None:
                with patch.dict(sys.modules, {'IOBluetooth': None}):
                    return asyncio.run(rfcomm_lookup(port, timeout))
            with fake.installed():
                return asyncio.run(rfcomm_lookup(port, timeout))

    def test_selects_paired_bluetooth_device(self) -> None:
        fake = FakeIOBluetooth(services=[(1, 0), (0, 3)])
        assert self.lookup(fake, '/dev/cu.Roaster_SRSv6') == ('f4-2d-c9-8b-bb-ca', 3) # channel from the service record
        assert self.lookup(fake, '/dev/tty.roaster-srsv6') == ('f4-2d-c9-8b-bb-ca', 3)
        assert self.lookup(fake, '/dev/cu.OtherDevice') is None # not paired
        assert self.lookup(fake, '/dev/ttyUSB0') is None # not a Bluetooth serial port
        assert self.lookup(FakeIOBluetooth(), '/dev/cu.Roaster_SRSv6') == ('f4-2d-c9-8b-bb-ca', 1) # no service record: channel 1
        assert self.lookup(None, '/dev/cu.Roaster_SRSv6') is None # pyobjc-framework-IOBluetooth missing
        assert self.lookup(fake, 'COM3', 'Windows') is None
        # the main run loop is not serviced: falls back to the serial port
        assert self.lookup(FakeIOBluetooth(pump=False), '/dev/cu.Roaster_SRSv6', timeout=0.1) is None

    def test_writer_streams_spaced_and_closes(self) -> None:
        import asyncio

        from artisanlib.kaleido_rfcomm import open_rfcomm_connection

        fake = FakeIOBluetooth()

        async def run() -> None:
            reader, writer = await asyncio.wait_for(open_rfcomm_connection('f4-2d-c9-8b-bb-ca', 1), 2)
            writer.write(b'{[PI]}\n')
            writer.write(b'{[TU C]}\n') # back-to-back
            await writer.drain()
            assert await asyncio.wait_for(reader.readline(), 2) == b'{0}\n' # data -> readline
            assert await asyncio.wait_for(reader.readline(), 2) == b'{0,TU:C}\n'
            channel = fake.channels[0]
            assert [c.args[:2] for c in channel.writeAsync_length_refcon_.call_args_list] == [(b'{[PI]}\n', 7), (b'{[TU C]}\n', 9)] # write passes through
            assert fake.write_times[1] - fake.write_times[0] >= 0.009 # spaced on the main thread
            writer.transport.close()
            writer.close()
            await asyncio.wait_for(writer.wait_closed(), 2)
            assert await asyncio.wait_for(reader.readline(), 2) == b'' # close -> EOF
            channel.closeChannel.assert_called_once()
            channel.setDelegate_.assert_called_once_with(None)

        with fake.installed():
            asyncio.run(run())

    def test_remote_close_gives_eof_and_closes_channel(self) -> None:
        import asyncio

        from artisanlib.kaleido_rfcomm import open_rfcomm_connection

        fake = FakeIOBluetooth()

        async def run() -> None:
            reader, writer = await asyncio.wait_for(open_rfcomm_connection('f4-2d-c9-8b-bb-ca', 1), 2)
            channel = fake.channels[0]
            delegate = channel.delegate[0]
            fake.main_queue.put(lambda: delegate.rfcommChannelClosed_(channel)) # link lost
            assert await asyncio.wait_for(reader.readline(), 2) == b''
            await asyncio.wait_for(writer.wait_closed(), 2)
            with pytest.raises(ConnectionError):
                await writer.drain()
            channel.closeChannel.assert_called_once()

        with fake.installed():
            asyncio.run(run())

    def test_failed_open_raises_and_closes_channel(self) -> None:
        import asyncio

        from artisanlib.kaleido_rfcomm import open_rfcomm_connection

        async def run() -> None:
            with pytest.raises(ConnectionError, match='E00002BC'):
                await asyncio.wait_for(open_rfcomm_connection('f4-2d-c9-8b-bb-ca', 1), 2)

        for fake in (FakeIOBluetooth(open_complete=-536870212), FakeIOBluetooth(open_status=-536870212)):
            with fake.installed():
                asyncio.run(run())
            fake.channels[0].closeChannel.assert_called_once()

    def test_wait_on_main_runs_the_main_run_loop(self) -> None:
        from concurrent.futures import Future

        from artisanlib.kaleido_rfcomm import wait_on_main

        fake = FakeIOBluetooth(pump=False)
        future:Future[str] = Future()
        fake.main_queue.put(lambda: future.set_result('ok'))
        with fake.installed():
            assert wait_on_main(future) == 'ok'

    def test_off_on_from_the_main_thread_over_rfcomm(self) -> None:
        # the test thread is the main thread and pumps the fake main run loop like the Qt GUI loop does
        from time import monotonic

        from artisanlib.async_comm import AsyncLoopThread
        from artisanlib.atypes import SerialSettings
        from artisanlib.kaleido import KaleidoPort

        async def fake_lookup(_port:str) -> 'tuple[str, int]|None':
            return ('f4-2d-c9-8b-bb-ca', 1)

        fake = FakeIOBluetooth(pump=False)
        serial = SerialSettings(port='/dev/cu.Roaster_SRSv6', baudrate=57600, bytesize=8, stopbits=1, parity='N', timeout=0.4, clear_HUPCL=False)
        port = KaleidoPort()
        # the module import test may have left a mocked AsyncLoopThread bound in artisanlib.kaleido
        with fake.installed(), patch('artisanlib.kaleido.rfcomm_lookup', fake_lookup), patch('artisanlib.kaleido.AsyncLoopThread', AsyncLoopThread):
            port.start('C', serial=serial)
            deadline = monotonic() + 3
            while port.get_state('TU') is None and monotonic() < deadline:
                fake.run_pending()
            assert port.getBTET()[2] == 0 # RD requested from the main thread gets its reply
            assert port.getBTET()[0] == 180.5
            assert port.stop(keep_serial=True) # CL AR answered while the main thread waits
            assert port.resume('C', serial) # PI, TU, SC AR answered while the main thread waits
            assert not port.stop()
            deadline = monotonic() + 1
            while not fake.channels[0].closeChannel.called and monotonic() < deadline:
                fake.run_pending()
        fake.channels[0].closeChannel.assert_called_once()
        assert len(fake.channels) == 1 # one channel for the whole OFF/ON

    def test_open_timeout_closes_pending_channel(self) -> None:
        import asyncio

        from artisanlib.kaleido_rfcomm import open_rfcomm_connection

        fake = FakeIOBluetooth(open_complete=None) # the open never completes

        async def run() -> None:
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(open_rfcomm_connection('f4-2d-c9-8b-bb-ca', 1), 0.2)
            await asyncio.sleep(0.1)

        with fake.installed():
            asyncio.run(run())
        channel = fake.channels[0]
        channel.closeChannel.assert_called_once()
        assert channel.delegate[0] is None # a late open completion reaches nobody


# NONSES GENERATED BY AI (and not type correct!)
#
#class TestKaleidoVariableClassification:
#    """Test Kaleido variable type classification methods."""
#
#    def test_int_var_classification(self) -> None:
#        """Test integer variable classification."""
#        # Test the intVar classification logic used in the module
#
#        def is_int_var(var: str) -> bool:
#            """Local implementation of intVar classification for testing."""
#            return var in {"sid", "HP", "FC", "RC", "AH", "HS", "EV", "CS"}
#
#        # Test known int variables
#        assert is_int_var("sid") is True  # Device status
#        assert is_int_var("HP") is True  # Heating power
#        assert is_int_var("FC") is True  # Fan speed
#        assert is_int_var("RC") is True  # Drum speed
#        assert is_int_var("AH") is True  # Auto heating mode
#        assert is_int_var("HS") is True  # Heating status
#        assert is_int_var("EV") is True  # Event
#        assert is_int_var("CS") is True  # Custom status
#
#        # Test non-int variables
#        assert is_int_var("BT") is False  # Bean temperature (float)
#        assert is_int_var("ET") is False  # Environmental temperature (float)
#        assert is_int_var("TU") is False  # Temperature unit (string)
#        assert is_int_var("SC") is False  # Start guard (string)
#
#    def test_str_var_classification(self) -> None:
#        """Test string variable classification."""
#        # Test the strVar classification logic used in the module
#
#        def is_str_var(var: str) -> bool:
#            """Local implementation of strVar classification for testing."""
#            return var in {"TU", "SC", "CL", "SN"}
#
#        # Test known string variables
#        assert is_str_var("TU") is True  # Temperature unit
#        assert is_str_var("SC") is True  # Start guard
#        assert is_str_var("CL") is True  # Close guard
#        assert is_str_var("SN") is True  # Serial number
#
#        # Test non-string variables
#        assert is_str_var("BT") is False  # Bean temperature (float)
#        assert is_str_var("HP") is False  # Heating power (int)
#        assert is_str_var("sid") is False  # Device status (int)
#
#    def test_float_var_classification(self) -> None:
#        """Test float variable classification."""
#        # Test the floatVar classification logic used in the module
#
#        def is_float_var(var: str) -> bool:
#            """Local implementation of floatVar classification for testing."""
#            int_vars = {"sid", "HP", "FC", "RC", "AH", "HS", "EV", "CS"}
#            str_vars = {"TU", "SC", "CL", "SN"}
#            return var not in int_vars and var not in str_vars
#
#        # Test known float variables
#        assert is_float_var("BT") is True  # Bean temperature
#        assert is_float_var("ET") is True  # Environmental temperature
#        assert is_float_var("AT") is True  # Ambient temperature
#        assert is_float_var("TS") is True  # Target temperature set
#
#        # Test non-float variables
#        assert is_float_var("HP") is False  # Heating power (int)
#        assert is_float_var("TU") is False  # Temperature unit (string)
#        assert is_float_var("sid") is False  # Device status (int)
#
#
# class TestKaleidoStateManagement:
#    """Test Kaleido state management and data processing."""
#
#    def test_initial_state_values(self) -> None:
#        """Test initial state values for different variable types."""
#        # Test the initial state values used in the module
#
#        def get_initial_state_value(var: str) -> Optional[float]:
#            """Local implementation of initial state value logic for testing."""
#            int_vars = {"sid", "HP", "FC", "RC", "AH", "HS", "EV", "CS"}
#            str_vars = {"TU", "SC", "CL", "SN"}
#            special_vars = {"sid"} | str_vars  # Combine sid with string vars
#
#            if var in special_vars:
#                return None  # Special case variables return None
#            if var in int_vars:
#                return -1  # Integer variables return -1
#            return -1.0  # Float variables return -1.0
#
#        # Test special case variables (return None)
#        assert get_initial_state_value("sid") is None
#        assert get_initial_state_value("TU") is None
#        assert get_initial_state_value("SC") is None
#        assert get_initial_state_value("CL") is None
#        assert get_initial_state_value("SN") is None
#
#        # Test integer variables (return -1)
#        assert get_initial_state_value("HP") == -1
#        assert get_initial_state_value("FC") == -1
#        assert get_initial_state_value("RC") == -1
#
#        # Test float variables (return -1.0)
#        assert get_initial_state_value("BT") == -1.0
#        assert get_initial_state_value("ET") == -1.0
#        assert get_initial_state_value("AT") == -1.0
#
#    def test_state_value_conversion(self) -> None:
#        """Test state value conversion logic."""
#        # Test the state value conversion used in the module
#
#        def convert_state_value(var: str, value_str: str) -> float:
#            """Local implementation of state value conversion for testing."""
#            int_vars = {"sid", "HP", "FC", "RC", "AH", "HS", "EV", "CS"}
#            str_vars = {"TU", "SC", "CL", "SN"}
#
#            if var in int_vars:
#                return int(round(float(value_str)))
#            if var in str_vars:
#                return value_str  # type: ignore
#            try:
#                return float(value_str)
#            except ValueError:
#                return value_str  # type: ignore
#
#        # Test integer conversion
#        assert convert_state_value("HP", "75") == 75
#        assert convert_state_value("FC", "50.7") == 51  # Rounded
#
#        # Test string conversion
#        assert convert_state_value("TU", "C") == "C"
#        assert convert_state_value("SC", "AR") == "AR"
#
#        # Test float conversion
#        assert convert_state_value("BT", "200.5") == 200.5
#        assert convert_state_value("ET", "180.0") == 180.0
#
#        # Test fallback to string for invalid float
#        assert convert_state_value("BT", "invalid") == "invalid"
#
#
#class TestKaleidoMessageProcessing:
#    """Test Kaleido message processing and parsing."""
#
#    def test_message_format_validation(self) -> None:
#        """Test message format validation."""
#        # Test the message format validation used in the module
#
#        def is_valid_message_format(message: str) -> bool:
#            """Local implementation of message format validation for testing."""
#            return len(message) > 2 and message.startswith("{") and message.endswith("}")
#
#        # Test valid message formats
#        assert is_valid_message_format("{5,BT:200.5}") is True
#        assert is_valid_message_format("{0}") is True
#        assert is_valid_message_format("{10,TU:C,BT:200.5,ET:180.0}") is True
#
#        # Test invalid message formats
#        assert is_valid_message_format("5,BT:200.5}") is False  # Missing opening brace
#        assert is_valid_message_format("{5,BT:200.5") is False  # Missing closing brace
#        assert is_valid_message_format("{}") is False  # Too short
#        assert is_valid_message_format("[5,BT:200.5]") is False  # Wrong brackets
#
#    def test_message_parsing_logic(self) -> None:
#        """Test message parsing and element extraction."""
#        # Test the message parsing logic used in the module
#
#        def parse_message_elements(message: str) -> List[str]:
#            """Local implementation of message parsing for testing."""
#            if len(message) > 2 and message.startswith("{") and message.endswith("}"):
#                return message[1:-1].split(",")
#            return []
#
#        # Test single element message
#        elements1 = parse_message_elements("{5}")
#        assert elements1 == ["5"]
#
#        # Test multiple element message
#        elements2 = parse_message_elements("{5,BT:200.5,ET:180.0}")
#        assert elements2 == ["5", "BT:200.5", "ET:180.0"]
#
#        # Test invalid message
#        elements3 = parse_message_elements("invalid")
#        assert elements3 == []
#
#    def test_sid_extraction(self) -> None:
#        """Test SID (device status) extraction from message."""
#        # Test the SID extraction logic used in the module
#
#        def extract_sid(elements: List[str]) -> Optional[int]:
#            """Local implementation of SID extraction for testing."""
#            if len(elements) > 0:
#                try:
#                    return int(round(float(elements[0])))
#                except (ValueError, IndexError):
#                    return None
#            return None
#
#        # Test valid SID extraction
#        assert extract_sid(["5"]) == 5
#        assert extract_sid(["10", "BT:200.5"]) == 10
#        assert extract_sid(["0", "TU:C"]) == 0
#
#        # Test SID with decimal (should be rounded)
#        assert extract_sid(["5.7"]) == 6
#
#        # Test invalid SID
#        assert extract_sid(["invalid"]) is None
#        assert extract_sid([]) is None
#
#    def test_variable_value_pair_parsing(self) -> None:
#        """Test variable:value pair parsing."""
#        # Test the variable:value pair parsing used in the module
#
#        def parse_var_value_pair(element: str) -> Tuple[Optional[str], Optional[str]]:
#            """Local implementation of var:value pair parsing for testing."""
#            comp = element.split(":")
#            if len(comp) > 1:
#                return comp[0], comp[1]
#            return None, None
#
#        # Test valid pairs
#        var1, val1 = parse_var_value_pair("BT:200.5")
#        assert var1 == "BT"
#        assert val1 == "200.5"
#
#        var2, val2 = parse_var_value_pair("TU:C")
#        assert var2 == "TU"
#        assert val2 == "C"
#
#        # Test invalid pairs
#        var3, val3 = parse_var_value_pair("invalid")
#        assert var3 is None
#        assert val3 is None
#
#        var4, val4 = parse_var_value_pair("BT")
#        assert var4 is None
#        assert val4 is None
#
#    def test_single_response_detection(self) -> None:
#        """Test single response detection logic."""
#        # Test the single response detection used in the module
#
#        def is_single_response(elements: List[str]) -> bool:
#            """Local implementation of single response detection for testing."""
#            # Single response if there's exactly one var:value pair after SID
#            return len(elements[1:]) == 1
#
#        # Test single response
#        assert is_single_response(["5", "BT:200.5"]) is True
#        assert is_single_response(["0", "TU:C"]) is True
#
#        # Test multiple response
#        assert is_single_response(["5", "BT:200.5", "ET:180.0"]) is False
#        assert is_single_response(["10", "BT:200.5", "ET:180.0", "HP:75"]) is False
#
#        # Test no response data
#        assert is_single_response(["5"]) is False
#
#
#class TestKaleidoMessageEncoding:
#    """Test Kaleido message encoding and creation."""
#
#    def test_message_creation_without_value(self) -> None:
#        """Test message creation without value (query format)."""
#        # Test the message creation logic for queries
#
#        def create_query_message(tag: str) -> str:
#            """Local implementation of query message creation for testing."""
#            return f"{{[{tag}]}}\n"
#
#        # Test query message creation
#        assert create_query_message("PI") == "{[PI]}\n"  # Ping
#        assert create_query_message("RD") == "{[RD]}\n"  # Read data
#        assert create_query_message("TU") == "{[TU]}\n"  # Temperature unit query
#
#    def test_message_creation_with_value(self) -> None:
#        """Test message creation with value (command format)."""
#        # Test the message creation logic for commands
#
#        def create_command_message(tag: str, value: str) -> str:
#            """Local implementation of command message creation for testing."""
#            return f"{{[{tag} {value}]}}\n"
#
#        # Test command message creation
#        assert create_command_message("TU", "C") == "{[TU C]}\n"
#        assert create_command_message("TS", "200.0") == "{[TS 200.0]}\n"
#        assert create_command_message("AH", "1") == "{[AH 1]}\n"
#
#    def test_value_encoding_for_floats(self) -> None:
#        """Test value encoding for float variables."""
#        # Test the value encoding logic for float variables
#
#        def encode_float_value(value_str: str) -> str:
#            """Local implementation of float value encoding for testing."""
#            try:
#                # Floats expected, reduce to one decimal and strip trailing zeros
#                return f"{float(value_str):.1f}".rstrip("0").rstrip(".")
#            except ValueError:
#                return value_str
#
#        # Test float encoding
#        assert encode_float_value("200.0") == "200"
#        assert encode_float_value("200.5") == "200.5"
#        assert encode_float_value("200.50") == "200.5"
#        assert encode_float_value("200.00") == "200"
#
#        # Test invalid float (fallback to original)
#        assert encode_float_value("UP") == "UP"
#        assert encode_float_value("DW") == "DW"
#
#    def test_value_encoding_for_integers(self) -> None:
#        """Test value encoding for integer variables."""
#        # Test the value encoding logic for integer variables
#
#        def encode_int_value(value_str: str) -> str:
#            """Local implementation of integer value encoding for testing."""
#            try:
#                # Integers expected, remove decimals
#                return f"{float(value_str):.0f}"
#            except ValueError:
#                return value_str
#
#        # Test integer encoding
#        assert encode_int_value("75") == "75"
#        assert encode_int_value("75.0") == "75"
#        assert encode_int_value("75.7") == "76"  # Rounded
#        assert encode_int_value("75.3") == "75"  # Rounded down
#
#        # Test invalid integer (fallback to original)
#        assert encode_int_value("ON") == "ON"
#        assert encode_int_value("OFF") == "OFF"
#
#
#class TestKaleidoPIDControl:
#    """Test Kaleido PID control functionality."""
#
#    def test_pid_on_logic(self) -> None:
#        """Test PID ON logic and state checking."""
#        # Test the PID ON logic used in the module
#
#        def should_send_pid_on(current_ah_state: Optional[int]) -> bool:
#            """Local implementation of PID ON logic for testing."""
#            # Only send command if AH state is not already 1 (on)
#            return not bool(current_ah_state)
#
#        # Test PID ON conditions
#        assert should_send_pid_on(0) is True  # AH is off, should turn on
#        assert should_send_pid_on(None) is True  # AH is unknown, should turn on
#        assert should_send_pid_on(1) is False  # AH is already on, no action needed
#
#    def test_pid_off_logic(self) -> None:
#        """Test PID OFF logic and state checking."""
#        # Test the PID OFF logic used in the module
#
#        def should_send_pid_off(current_ah_state: Optional[int]) -> bool:
#            """Local implementation of PID OFF logic for testing."""
#            # Only send command if AH state is currently 1 (on)
#            return bool(current_ah_state)
#
#        # Test PID OFF conditions
#        assert should_send_pid_off(1) is True  # AH is on, should turn off
#        assert should_send_pid_off(0) is False  # AH is already off, no action needed
#        assert should_send_pid_off(None) is False  # AH is unknown, no action needed
#
#    def test_set_sv_logic(self) -> None:
#        """Test setSV (set target temperature) logic."""
#        # Test the setSV logic used in the module
#
#        def should_send_set_sv(current_ts: Optional[float], new_sv: float) -> bool:
#            """Local implementation of setSV logic for testing."""
#            # Only send command if TS (target temperature) is different
#            return current_ts != new_sv
#
#        # Test setSV conditions
#        assert should_send_set_sv(200.0, 210.0) is True  # Different temperature
#        assert should_send_set_sv(200.0, 200.0) is False  # Same temperature
#        assert should_send_set_sv(None, 200.0) is True  # Unknown current temperature
#
#    def test_sv_value_formatting(self) -> None:
#        """Test SV value formatting for temperature setting."""
#        # Test the SV value formatting used in the module
#
#        def format_sv_value(sv: float) -> str:
#            """Local implementation of SV value formatting for testing."""
#            return f"{sv:0.1f}".rstrip("0").rstrip(".")
#
#        # Test SV formatting
#        assert format_sv_value(200.0) == "200"
#        assert format_sv_value(200.5) == "200.5"
#        assert format_sv_value(200.50) == "200.5"
#        assert format_sv_value(200.00) == "200"
#        assert format_sv_value(185.7) == "185.7"
#
#
#class TestKaleidoDataRetrieval:
#    """Test Kaleido data retrieval methods."""
#
#    def test_bt_et_retrieval_logic(self) -> None:
#        """Test BT/ET retrieval logic and initialization check."""
#        # Test the BT/ET retrieval logic used in the module
#
#        def should_request_data(sid: Optional[int], tu: Optional[str]) -> bool:
#            """Local implementation of data request logic for testing."""
#            # Only request data if initialization is complete (sid and TU received)
#            return sid is not None and tu is not None
#
#        # Test data request conditions
#        assert should_request_data(5, "C") is True  # Initialized
#        assert should_request_data(0, "F") is True  # Initialized with different values
#        assert should_request_data(None, "C") is False  # SID not received
#        assert should_request_data(5, None) is False  # TU not received
#        assert should_request_data(None, None) is False  # Neither received
#
#    def test_temperature_data_validation(self) -> None:
#        """Test temperature data validation and return values."""
#        # Test the temperature data validation used in the module
#
#        def get_bt_et_values(
#            bt: Optional[float], et: Optional[float], sid: Optional[int]
#        ) -> Tuple[float, float, int]:
#            """Local implementation of BT/ET value retrieval for testing."""
#            if sid is not None:
#                assert isinstance(bt, float)
#                assert isinstance(et, float)
#                assert isinstance(sid, int)
#                return bt, et, sid
#            return -1.0, -1.0, 0
#
#        # Test valid data
#        result1 = get_bt_et_values(200.5, 180.0, 5)
#        assert result1 == (200.5, 180.0, 5)
#
#        # Test invalid data (sid is None)
#        result2 = get_bt_et_values(200.5, 180.0, None)
#        assert result2 == (-1.0, -1.0, 0)
#
#    def test_sv_at_retrieval(self) -> None:
#        """Test SV/AT (target/ambient temperature) retrieval."""
#        # Test the SV/AT retrieval logic used in the module
#
#        def get_sv_at_values(ts: Optional[float], at: Optional[float]) -> Tuple[float, float]:
#            """Local implementation of SV/AT value retrieval for testing."""
#            assert isinstance(ts, float)
#            assert isinstance(at, float)
#            return ts, at
#
#        # Test SV/AT retrieval (assumes values are available)
#        result = get_sv_at_values(200.0, 25.5)
#        assert result == (200.0, 25.5)
#
#    def test_drum_ah_retrieval(self) -> None:
#        """Test Drum/AH (drum speed/auto heating) retrieval."""
#        # Test the Drum/AH retrieval logic used in the module
#
#        def get_drum_ah_values(rc: Optional[int], ah: Optional[int]) -> Tuple[float, float]:
#            """Local implementation of Drum/AH value retrieval for testing."""
#            assert isinstance(rc, int)
#            assert isinstance(ah, int)
#            return float(rc), float(ah)
#
#        # Test Drum/AH retrieval (converts int to float)
#        result = get_drum_ah_values(120, 1)
#        assert result == (120.0, 1.0)
#
#    def test_heater_fan_retrieval(self) -> None:
#        """Test Heater/Fan (heating power/fan speed) retrieval."""
#        # Test the Heater/Fan retrieval logic used in the module
#
#        def get_heater_fan_values(hp: Optional[int], fc: Optional[int]) -> Tuple[float, float]:
#            """Local implementation of Heater/Fan value retrieval for testing."""
#            assert isinstance(hp, int)
#            assert isinstance(fc, int)
#            return float(hp), float(fc)
#
#        # Test Heater/Fan retrieval (converts int to float)
#        result = get_heater_fan_values(75, 50)
#        assert result == (75.0, 50.0)
