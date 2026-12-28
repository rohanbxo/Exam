"""Connects to the public internet only.

On a server, "add a web page" would otherwise let a visitor read pages that only the server
can reach, such as its cloud provider's settings.
"""

import asyncio
import ipaddress
import socket

import httpcore
import httpx


class NotPublicError(ValueError):
    def __init__(self) -> None:
        super().__init__("This address isn't on the public web.")


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.version == 6 and ip not in ipaddress.ip_network("2000::/3"):
        return False  # Includes the ranges that lead back to IPv4 addresses.
    return ip.is_global and not ip.is_multicast


class _PublicOnly(httpcore.AsyncNetworkBackend):
    """Checks the address it is about to connect to, so redirects are covered as well.

    It connects to the very address it checked. Looking the name up again could give another.
    """

    def __init__(self) -> None:
        self._backend = httpcore.AnyIOBackend()

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        try:
            found = await asyncio.get_running_loop().getaddrinfo(
                host, port, type=socket.SOCK_STREAM
            )
        except OSError as e:
            raise httpcore.ConnectError(str(e)) from e
        addresses = [info[4][0] for info in found]
        if not addresses or not all(map(is_public, addresses)):
            raise NotPublicError
        return await self._backend.connect_tcp(
            addresses[0], port, timeout, local_address, socket_options
        )

    async def sleep(self, seconds: float) -> None:
        await self._backend.sleep(seconds)


def public_transport() -> httpx.AsyncHTTPTransport:
    transport = httpx.AsyncHTTPTransport()
    # httpx has no setting for this.
    transport._pool = httpcore.AsyncConnectionPool(
        ssl_context=httpx.create_ssl_context(), network_backend=_PublicOnly()
    )
    return transport
