#
# ABOUT
# Selection and opening of an IOBluetooth RFCOMM channel replacing a macOS Bluetooth serial port (/dev/cu.<name>) for the Kaleido
#
# A /dev/cu.<name> Bluetooth serial port does not answer anymore once it got closed and reopened,
# while an RFCOMM channel to the same paired device can be closed and reopened any time.
#
# LICENSE
# This program or module is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

from asyncio import Future, StreamReader, StreamWriter, get_running_loop, wait_for
from collections.abc import Callable
from concurrent.futures import Future as ConcurrentFuture
from functools import partial
from logging import Logger, getLogger
from platform import system
from re import sub
from typing import Any, Final, cast

_log: Final[Logger] = getLogger(__name__)


# returns the device name of a macOS serial port /dev/cu.<name> (or /dev/tty.<name>), None otherwise
def device_name(port:str) -> str|None:
    for prefix in ('/dev/cu.', '/dev/tty.'):
        if port.startswith(prefix) and len(port) > len(prefix):
            return port[len(prefix):]
    return None


def normalized(name:str) -> str:
    return sub(r'[^0-9a-z]', '', name.lower())


# runs fn on the main thread's run loop (inside Artisan the Qt GUI thread; a headless script has to pump the main NSRunLoop)
# IOBluetooth RFCOMM channels only open from the main thread; fn must not block
def run_on_main(fn:Callable[[], None]) -> None:
    from Foundation import NSOperationQueue # type:ignore[import-untyped, unused-ignore] # pylint: disable=import-error,no-name-in-module
    NSOperationQueue.mainQueue().addOperationWithBlock_(fn)


# returns the result of fn run on the main thread; raises TimeoutError if the main run loop does not run it in time
async def call_on_main[T](fn:Callable[[], T], timeout:float) -> T:
    loop = get_running_loop()
    future:Future[T] = loop.create_future()

    def resolve(result:T|None, error:Exception|None) -> None:
        if not future.done():
            if error is None:
                future.set_result(cast(T, result))
            else:
                future.set_exception(error)

    def block() -> None:
        try:
            result = fn()
        except Exception as e: # pylint: disable=broad-except
            loop.call_soon_threadsafe(resolve, None, e)
        else:
            loop.call_soon_threadsafe(resolve, result, None)

    run_on_main(block)
    return await wait_for(future, timeout)


# waits on the main thread for the result of the future while running the main run loop, as RFCOMM channel callbacks are delivered there
# (a blocked main thread would hold back the reply until the request timed out); like processEvents() this also runs pending GUI events
def wait_on_main[T](future:ConcurrentFuture[T]) -> T:
    from Foundation import NSDate, NSRunLoop # type:ignore[import-untyped, unused-ignore] # pylint: disable=import-error,no-name-in-module
    run_loop = NSRunLoop.currentRunLoop()
    while not future.done():
        run_loop.runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.005))
    return future.result()


# returns the Bluetooth address and RFCOMM channel of the paired device of the given name, or None; call on the main thread
def paired_device(name:str) -> tuple[str, int]|None:
    from IOBluetooth import IOBluetoothDevice # type:ignore[import-untyped, unused-ignore] # pylint: disable=import-error,no-name-in-module
    for device in cast(list[Any], IOBluetoothDevice.pairedDevices() or []):
        if normalized(str(device.name() or '')) == normalized(name):
            # the channel of the first service record offering RFCOMM, as cached by macOS (no SDP query); channel 1 otherwise
            channel_id:int = 1
            for service in cast(list[Any], device.services() or []):
                status, service_channel = service.getRFCOMMChannelID_(None)
                if status == 0:
                    channel_id = int(service_channel)
                    break
            return str(device.addressString()), channel_id
    return None


# returns the Bluetooth address and RFCOMM channel of the paired device behind the given macOS Bluetooth serial port,
# or None (with a log line saying why) if the port is to be used as a plain serial port
async def rfcomm_lookup(port:str, timeout:float = 5) -> tuple[str, int]|None:
    if system() != 'Darwin':
        _log.debug('serial port %s used directly: RFCOMM only on macOS', port)
        return None
    name = device_name(port)
    if name is None:
        _log.info('serial port %s used directly: not a Bluetooth serial port (/dev/cu.<name>)', port)
        return None
    try:
        import IOBluetooth # type:ignore[import-untyped, unused-ignore] # noqa: F401 # pylint: disable=import-error,unused-import
    except ImportError:
        _log.info('serial port %s used directly: pyobjc-framework-IOBluetooth not installed', port)
        return None
    try:
        target = await call_on_main(partial(paired_device, name), timeout)
    except TimeoutError:
        _log.error('serial port %s used directly: the main run loop did not run the Bluetooth device lookup within %ss', port, timeout)
        return None
    except Exception as e: # pylint: disable=broad-except
        _log.error('serial port %s used directly: Bluetooth device lookup failed: %s', port, e)
        return None
    if target is None:
        _log.info('serial port %s used directly: no paired Bluetooth device named %s', port, name)
    else:
        _log.info('serial port %s: talking to the paired Bluetooth device %s (%s) via RFCOMM channel %s instead', port, name, target[0], target[1])
    return target


# opens an RFCOMM channel and returns a (reader, writer) pair shaped like the one of a serial connection
async def open_rfcomm_connection(address:str, channel_id:int) -> tuple[StreamReader, StreamWriter]:
    from artisanlib.kaleido_rfcomm_writer import KaleidoRfcommWriter
    loop = get_running_loop()
    reader = StreamReader(limit=2 ** 16, loop=loop)
    writer = KaleidoRfcommWriter(address, channel_id, reader, loop)
    await writer.open()
    return reader, cast(StreamWriter, writer)
