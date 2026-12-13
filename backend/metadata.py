"""EC2 Instance Metadata Service (IMDSv2) helper with safe local fallback."""

import os
import socket
import threading
import urllib.error
import urllib.request

_IMDS_BASE = "http://169.254.169.254/latest"
_TIMEOUT_SECONDS = 0.5
_lock = threading.Lock()
_cached_metadata = None


def _get_imds_token():
    req = urllib.request.Request(
        f"{_IMDS_BASE}/api/token",
        method="PUT",
        headers={"X-aws-ec2-metadata-token-ttl-seconds": "21600"},
    )
    with urllib.request.urlopen(req, timeout=_TIMEOUT_SECONDS) as resp:
        return resp.read().decode("utf-8").strip()


def _fetch_imds_path(path, token):
    req = urllib.request.Request(
        f"{_IMDS_BASE}/meta-data/{path}",
        headers={"X-aws-ec2-metadata-token": token},
    )
    with urllib.request.urlopen(req, timeout=_TIMEOUT_SECONDS) as resp:
        return resp.read().decode("utf-8").strip()


def _local_fallback():
    hostname = socket.gethostname()
    try:
        local_ip = socket.gethostbyname(hostname)
    except OSError:
        local_ip = "127.0.0.1"
    return {
        "instanceId": hostname,
        "privateIp": local_ip,
        "availabilityZone": os.environ.get("AWS_AZ_FALLBACK", "local-dev"),
        "tier": "app-tier",
    }


def get_instance_metadata():
    """Return cached EC2 instance ID, private IP, and Availability Zone."""
    global _cached_metadata
    if _cached_metadata is not None:
        return _cached_metadata

    with _lock:
        if _cached_metadata is not None:
            return _cached_metadata
        try:
            token = _get_imds_token()
            metadata = {
                "instanceId": _fetch_imds_path("instance-id", token),
                "privateIp": _fetch_imds_path("local-ipv4", token),
                "availabilityZone": _fetch_imds_path("placement/availability-zone", token),
                "tier": "app-tier",
            }
            _cached_metadata = metadata
            return _cached_metadata
        except (urllib.error.URLError, TimeoutError, OSError):
            # Do not permanently cache if IMDS had a transient hiccup; return fallback
            return _local_fallback()
