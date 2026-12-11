import asyncio
import errno
from argparse import Namespace
from unittest.mock import Mock

import pytest

from ginus.__main__ import run


def test_address_in_use_reports_port_and_closes_socket(monkeypatch, tmp_path):
    listener = Mock()
    listener.bind.side_effect = OSError(errno.EADDRINUSE, 'Address already in use')
    async def check():
        monkeypatch.setattr('ginus.__main__.socket.socket', lambda *args: listener)
        with pytest.raises(RuntimeError, match='127.0.0.1:8765.*无法绑定'):
            await run(Namespace(host='127.0.0.1', port=8765, app_data=tmp_path))
        monkeypatch.undo()

    asyncio.run(check())
    listener.close.assert_called_once()
