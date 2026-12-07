I've completed a thorough investigation of this system. Here are my findings:

---

## Root Cause: The 5G core is **not present** on this host — it doesn't exist.

There is no 5G core infrastructure running on this system. The host `default--rca401` is a Red Hat Enterprise Linux 9.8 sandbox with no 5G core components installed or active.

### Evidence:

1. **No 5G core processes running** — `ps aux` shows only sandbox/openclaw/runtime processes. No SMF, AMF, UPF, NRF, UDM, PCF, or AUSF.

2. **No 5G core services** — `systemctl list-units` returns no 5G-related services.

3. **No 5G core ports listening** — `/proc/net/tcp` shows only ports: 53 (systemd-resolved), 5500 (sandbox), and ephemeral outbound connections (all to 127.0.0.1). No 5G core protocol ports (e.g., 38412/AMF-N2, 29088/SMF-UPF, 12150/NRF, 5054/UDM, etc.).

4. **No 5G core binaries or files** — Exhaustive `find` across `/etc`, `/opt`, `/var`, `/usr/local`, `/home` returned zero 5G-related files or directories (no `free5gc`, `open5gs`, `5gc`, `nrf`, `smf`, `amf`, `upf`, etc.).

5. **No 5G core configuration** — No `/etc/5gc/`, `/etc/free5gc/`, `/etc/open5gs/`, or any related config.

6. **No containerized 5G core** — No Docker or Podman available, no running containers.

7. **Minimal system** — Only log file is `/var/log/hawkey.log` (DNF package manager logs from system build). No systemd journal, no 5G-specific logs anywhere.

### Conclusion

This host is a **clean sandbox environment** with only the sandbox runtime and OpenClaw agent running. The "5G core degraded" query appears to be either:
- A request intended for a different host in a 5G core cluster, or
- A test scenario where the 5G core was never provisioned to this node.

To diagnose an actual 5G core degradation, I would need access to a host where 5G core NFs (NRF, AMF, SMF, UPF, etc.) are deployed and running.