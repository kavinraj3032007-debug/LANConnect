import ipaddress
import socket
import streamlit as st


def get_server_lan_ip() -> str:
    """Detects the primary LAN IPv4 address of the host machine."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
            return ip
    except Exception:
        try:
            hostname = socket.gethostname()
            return socket.gethostbyname(hostname)
        except Exception:
            return "127.0.0.1"


def get_all_local_ips() -> list[str]:
    """Returns all IPv4 addresses bound to local network interfaces."""
    ips = {"127.0.0.1"}
    primary = get_server_lan_ip()
    if primary:
        ips.add(primary)
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ips.add(info[4][0])
    except Exception:
        pass
    return sorted(ips)


def is_private_lan_ip(ip_str: str) -> bool:
    """Checks whether an IPv4/IPv6 address or local hostname belongs to a private LAN or loopback."""
    if not ip_str:
        return True
    cleaned = ip_str.strip().lower()
    if cleaned in {"unknown", "localhost", "127.0.0.1", "::1"}:
        return True
    try:
        ip_obj = ipaddress.ip_address(cleaned)
        return ip_obj.is_private or ip_obj.is_loopback
    except ValueError:
        try:
            resolved = socket.gethostbyname(cleaned)
            ip_obj = ipaddress.ip_address(resolved)
            return ip_obj.is_private or ip_obj.is_loopback
        except Exception:
            return False


def get_client_ip() -> str:
    """
    Extracts the connecting client's IP address from Streamlit request headers/context
    when available, falling back cleanly if running behind a proxy or local session.
    """
    try:
        headers = st.context.headers
        if headers:
            forwarded = headers.get("X-Forwarded-For")
            if forwarded:
                return forwarded.split(",")[0].strip()
            real_ip = headers.get("X-Real-Ip")
            if real_ip:
                return real_ip.strip()
            host = headers.get("Host", "")
            if host and ":" in host:
                return host.split(":")[0]
    except Exception:
        pass
    return get_server_lan_ip()


def get_firewall_instructions(port: int = 8501, subnet: str = "192.168.1.0/24") -> str:
    """Returns exact Windows Defender Firewall CMD commands to restrict access to the LAN."""
    return (
        f'netsh advfirewall firewall add rule name="LANConnect_Allow_LAN" '
        f'dir=in action=allow protocol=TCP localport={port} remoteip={subnet}\n'
        f'netsh advfirewall firewall add rule name="LANConnect_Block_External" '
        f'dir=in action=block protocol=TCP localport={port} remoteip=any'
    )