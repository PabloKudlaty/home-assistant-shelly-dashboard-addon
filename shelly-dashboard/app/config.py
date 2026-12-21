import ipaddress
from dataclasses import dataclass, field


def address(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Expected an IPv4 address")
    ip = ipaddress.IPv4Address(value.strip())
    if (
        ip.is_multicast
        or ip.is_loopback
        or ip.is_reserved
        or ip.is_unspecified
        or ip.is_link_local
    ):
        raise ValueError("Expected a unicast device IPv4 address")
    return str(ip)


@dataclass(frozen=True)
class Config:
    devices: str = ""
    network: str = ""
    refresh: int = 15
    timeout: int = 3
    mdns_timeout: int = 5
    use_mdns: bool = True
    user: str = field(default="", repr=False)
    password: str = field(default="", repr=False)
    read_only: bool = False
    direct_access: bool = True
    log_level: str = "info"

    def __post_init__(self):
        for value, limit in (
            (self.refresh, 3600),
            (self.timeout, 60),
            (self.mdns_timeout, 60),
        ):
            if type(value) is not int or not 1 <= value <= limit:
                raise ValueError(f"Expected an interval between 1 and {limit} seconds")
        if not all(
            isinstance(x, bool)
            for x in (self.use_mdns, self.direct_access, self.read_only)
        ):
            raise ValueError("Invalid boolean option")
        if self.log_level not in ("debug", "info", "warning", "error"):
            raise ValueError("Unknown log level")
        if self.network:
            net = ipaddress.IPv4Network(self.network, strict=False)
            if net.num_addresses > 4096 or not net.is_private:
                raise ValueError("Use a private network of at most 4096 addresses")
            address(str(net.network_address))
        self.addresses()

    def addresses(self) -> set[str]:
        return {address(ip) for ip in self.devices.split(",") if ip.strip()}
