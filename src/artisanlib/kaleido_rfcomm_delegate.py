#
# ABOUT
# IOBluetooth RFCOMM channel delegate used by the Kaleido RFCOMM transport (macOS only)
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

from collections.abc import Callable
from typing import Any

from Foundation import NSObject # type:ignore[import-untyped, unused-ignore] # pylint: disable=import-error,no-name-in-module


class KaleidoRfcommDelegate(NSObject): # type:ignore[misc, no-any-unimported, unused-ignore]
    """Forwards the events of an IOBluetoothRFCOMMChannel (delivered on the main run loop) to the callbacks set after init()."""

    on_open: Callable[[int], None]|None = None
    on_data: Callable[[bytes], None]|None = None
    on_write: Callable[[int], None]|None = None
    on_closed: Callable[[], None]|None = None

    def rfcommChannelOpenComplete_status_(self, _channel:Any, status:int) -> None: # pylint: disable=invalid-name
        if self.on_open is not None:
            self.on_open(status)

    def rfcommChannelData_data_length_(self, _channel:Any, data:Any, length:int) -> None: # pylint: disable=invalid-name
        if self.on_data is not None:
            self.on_data(data[:length] if isinstance(data, bytes) else bytes(data[:length]))

    def rfcommChannelWriteComplete_refcon_status_(self, _channel:Any, _refcon:Any, status:int) -> None: # pylint: disable=invalid-name
        if self.on_write is not None:
            self.on_write(status)

    def rfcommChannelClosed_(self, _channel:Any) -> None: # pylint: disable=invalid-name
        if self.on_closed is not None:
            self.on_closed()
