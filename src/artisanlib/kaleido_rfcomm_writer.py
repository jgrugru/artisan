#
# ABOUT
# Writer end of an IOBluetooth RFCOMM channel shaped like an asyncio.StreamWriter, used by the Kaleido serial transport (macOS only)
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

from asyncio import AbstractEventLoop, Future, StreamReader, shield
from collections import deque
from logging import Logger, getLogger
from threading import Event, Lock
from typing import Any, Final

from artisanlib.kaleido_rfcomm import run_on_main


class KaleidoRfcommWriter:
    """Writer end of an RFCOMM channel to a Bluetooth serial device, offering write/drain/close/wait_closed like an asyncio.StreamWriter.

    IOBluetooth RFCOMM channels only work from the main thread, thus every IOBluetooth call is dispatched to the main run loop
    (the Qt GUI thread inside Artisan) and uses the non-blocking async variants; the delegate callbacks arrive there too.
    Received bytes are fed to the reader on the asyncio loop; the reader gets EOF once the channel is closed.
    Writes are spaced by at least 10ms on the main thread as the machine drops messages send back-to-back."""

    __slots__ = [ 'address', 'channel_id', 'reader', 'loop', 'transport', '_closing', '_opened', '_closed', '_delegate', '_channel',
            '_writes', '_in_flight', '_write_lock', '_write_scheduled' ]

    _log: Final[Logger] = getLogger(__name__)
    _write_spacing: Final[float] = 0.01 # in seconds

    def __init__(self, address:str, channel_id:int, reader:StreamReader, loop:AbstractEventLoop) -> None:
        self.address = address
        self.channel_id = channel_id
        self.reader = reader
        self.loop = loop
        self.transport = self # the serial code closes writer.transport and the writer
        self._closing = Event()
        self._opened:Future[None] = loop.create_future()
        self._closed:Future[None] = loop.create_future()
        # the delegate and channel are kept referenced for the life of the connection (IOBluetooth does not retain its delegate)
        self._delegate:Any = None
        self._channel:Any = None
        self._writes:deque[bytes] = deque()
        self._in_flight:deque[bytes] = deque() # written data kept alive until its write completed
        self._write_lock = Lock()
        self._write_scheduled = False

    # asyncio side

    # returns once the channel is open; raises ConnectionError if it fails to open
    # a cancelled open (eg. by a timeout) closes the channel, also if its open completes later
    async def open(self) -> None:
        run_on_main(self._open_main)
        try:
            await self._opened
        except BaseException:
            self.close()
            raise

    def write(self, data:bytes) -> None:
        with self._write_lock:
            self._writes.append(data)
            if self._write_scheduled:
                return
            self._write_scheduled = True
        run_on_main(self._write_main)

    async def drain(self) -> None:
        if self._closing.is_set():
            raise ConnectionError('RFCOMM channel closed')

    def close(self) -> None:
        if not self._closing.is_set():
            self._closing.set()
            try:
                run_on_main(self._close_main)
            except Exception as e: # pylint: disable=broad-except
                self._log.error(e)

    async def wait_closed(self) -> None:
        await shield(self._closed)

    def _resolve(self, future:'Future[None]', error:BaseException|None = None) -> None:
        def resolve() -> None:
            if not future.done():
                if error is None:
                    future.set_result(None)
                else:
                    future.set_exception(error)
        try:
            self.loop.call_soon_threadsafe(resolve)
        except RuntimeError: # the asyncio loop is closed already (quit)
            pass

    # main thread side

    def _open_main(self) -> None:
        if self._closing.is_set():
            return
        try:
            from IOBluetooth import IOBluetoothDevice # type:ignore[import-untyped, unused-ignore] # pylint: disable=import-error,no-name-in-module
            from artisanlib.kaleido_rfcomm_delegate import KaleidoRfcommDelegate
            delegate = KaleidoRfcommDelegate.alloc().init()
            delegate.on_open = self._open_complete_main
            delegate.on_data = self._data_main
            delegate.on_write = self._write_complete_main
            delegate.on_closed = self._close_main # closed by the remote or the stack (eg. link lost)
            self._delegate = delegate
            device = IOBluetoothDevice.deviceWithAddressString_(self.address)
            status, self._channel = device.openRFCOMMChannelAsync_withChannelID_delegate_(None, self.channel_id, delegate)
            if status != 0:
                raise ConnectionError(f'RFCOMM channel {self.channel_id} of {self.address} failed to open (status 0x{status & 0xFFFFFFFF:08X})')
        except Exception as e: # pylint: disable=broad-except
            self._fail_main(e)

    def _open_complete_main(self, status:int) -> None:
        if status != 0:
            self._fail_main(ConnectionError(f'RFCOMM channel {self.channel_id} of {self.address} failed to open (status 0x{status & 0xFFFFFFFF:08X})'))
        elif self._closing.is_set():
            self._close_main() # the open got cancelled meanwhile
        else:
            self._log.debug('RFCOMM channel %s of %s open', self.channel_id, self.address)
            self._resolve(self._opened)

    def _fail_main(self, error:Exception) -> None:
        self._log.debug(error)
        self._resolve(self._opened, error)
        self._close_main()

    def _data_main(self, data:bytes) -> None:
        try:
            self.loop.call_soon_threadsafe(self.reader.feed_data, data)
        except RuntimeError: # the asyncio loop is closed already (quit)
            self._close_main()

    def _write_main(self) -> None:
        with self._write_lock:
            if not self._writes:
                self._write_scheduled = False
                return
            data = self._writes.popleft()
        channel = self._channel
        if channel is None or self._closing.is_set():
            return # dropped, the reader gets EOF
        self._in_flight.append(data)
        status = channel.writeAsync_length_refcon_(data, len(data), None)
        if status != 0:
            self._log.error('RFCOMM write failed (status 0x%08X)', status & 0xFFFFFFFF)
            self._close_main()
            return
        with self._write_lock:
            if not self._writes:
                self._write_scheduled = False
                return
        try:
            # the next write not before _write_spacing, measured on the main thread
            self.loop.call_soon_threadsafe(self.loop.call_later, self._write_spacing, run_on_main, self._write_main)
        except RuntimeError: # the asyncio loop is closed already (quit)
            pass

    def _write_complete_main(self, status:int) -> None:
        if self._in_flight:
            self._in_flight.popleft()
        if status != 0:
            self._log.error('RFCOMM write completed with status 0x%08X', status & 0xFFFFFFFF)

    def _close_main(self) -> None:
        self._closing.set()
        channel, self._channel = self._channel, None
        if channel is not None:
            try:
                channel.setDelegate_(None) # no late callbacks (eg. a pending open completing) after the close
                channel.closeChannel()
                self._log.debug('RFCOMM channel %s of %s closed', self.channel_id, self.address)
            except Exception as e: # pylint: disable=broad-except
                self._log.error(e)
        self._finish_main()

    def _finish_main(self) -> None:
        self._closing.set()
        self._resolve(self._opened, ConnectionError('RFCOMM channel closed')) # no effect if the channel opened before
        try:
            self.loop.call_soon_threadsafe(self.reader.feed_eof)
        except RuntimeError: # the asyncio loop is closed already (quit)
            pass
        self._resolve(self._closed)
