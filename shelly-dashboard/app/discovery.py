import ipaddress
import logging
import time
from concurrent.futures import ThreadPoolExecutor

from zeroconf import IPVersion, ServiceBrowser, ServiceListener, Zeroconf

from .client import Client, DeviceError
from .config import address

log = logging.getLogger(__name__)


class Listener(ServiceListener):
    def __init__(self):
        self.found = set()

    def add_service(self, zc, service_type, name):
        if service_type == "_http._tcp.local." and not name.lower().startswith(
            "shelly"
        ):
            return
        info = zc.get_service_info(service_type, name)
        if info:
            for ip in info.parsed_addresses(IPVersion.V4Only):
                try:
                    self.found.add(address(ip))
                except ValueError:
                    log.debug("Skipping non-unicast address %s", ip)

    update_service = add_service

    def remove_service(self, zc, service_type, name):
        return


def discover(client: Client, known: set[str]) -> set[str]:
    cfg = client.cfg
    found = cfg.addresses()
    if cfg.use_mdns:
        listener = Listener()
        with Zeroconf(ip_version=IPVersion.V4Only) as zc:
            browser = ServiceBrowser(
                zc, ["_shelly._tcp.local.", "_http._tcp.local."], listener
            )
            time.sleep(cfg.mdns_timeout)
            browser.cancel()
        found.update(listener.found)
    if cfg.network:

        def is_shelly(ip):
            try:
                client.identify(ip)
                return ip
            except DeviceError:
                return None

        hosts = ipaddress.IPv4Network(cfg.network, strict=False).hosts()
        skip = known | found
        with ThreadPoolExecutor(max_workers=16) as pool:
            results = pool.map(is_shelly, (str(h) for h in hosts if str(h) not in skip))
            found.update(ip for ip in results if ip)
    return found
