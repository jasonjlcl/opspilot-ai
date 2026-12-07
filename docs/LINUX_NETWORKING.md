# Private networking for the Ubuntu lab

The browser opens a loopback port on macOS. SSH carries that connection to the guest, where a dedicated NGINX instance serves the React build and passes API requests to Uvicorn. SSH uses the guest address that Multipass reports. Each loopback address belongs to the machine on which the service runs.

```mermaid
flowchart LR
    Browser["Mac browser"] --> Mac["Mac loopback · 18088"]
    Mac -->|"SSH over the private VM network"| Guest["Ubuntu SSH · 22"]
    Guest -->|"Forward to guest loopback only"| Proxy["Ubuntu NGINX · 18088"]
    Proxy -->|"Guest loopback · HTTP and SSE"| Api["Ubuntu FastAPI · 18080"]
```

| Listener | Reachability and purpose |
| --- | --- |
| macOS `127.0.0.1:18088` | The browser entry point while the SSH forward runs. |
| Ubuntu guest SSH `:22` | The existing SSH service, activated through `ssh.socket`. The Mac connects over the Multipass private network. |
| Ubuntu `127.0.0.1:18088` | Dedicated OpsPilot NGINX instance. Serves React and proxies same-origin API calls. |
| Ubuntu `127.0.0.1:18080` | Uvicorn, reached by the dedicated NGINX instance. |
| Ubuntu `:80` and `127.0.0.1:8000` | Existing home-lab NGINX and API. They use their own service units. |

The OpsPilot SSH account uses a separate public key. Its current SSH profile permits local forwarding only to the guest's `127.0.0.1:18088` and `127.0.0.1:3000`. Grafana was added in Phase 5. [Monitoring access](LINUX_MONITORING.md#access-and-privacy) It blocks command execution and agent, remote TCP, and Unix socket forwarding. The Mac checks the guest host key when opening the tunnel. The account gates access to the fixture workspace. Demo identities inside that workspace are selectable, so keep business data synthetic and use a separate verified identity before giving anyone access to real diagnostics. [Tunnel account profile](../deploy/linux/opspilot-tunnel.conf) · [OpenSSH forwarding controls](https://man.openbsd.org/sshd_config#PermitOpen)

NGINX rejects unknown Host values and removes the forwarded client-address headers. Uvicorn passes the actual loopback connection to FastAPI. FastAPI checks the HTTP host and browser origin and enforces the actor’s fixture scope. NGINX disables API proxy buffering so the browser can receive server-sent events as they arrive. [Proxy configuration](../deploy/linux/nginx.conf) · [NGINX proxy reference](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)

The guest uses a private IPv4 subnet and a default route through the VM network gateway. UFW was inactive during verification. OpsPilot's access boundary comes from loopback listeners and SSH scope. The existing lab's port 80 and SSH listeners bind to guest interfaces. Their wider reach depends on the host, VM network, and any routed or forwarded ports. No firewall rule is required for this loopback setup.

## Inspect and reconnect

Run these checks in a trusted guest administrator session.

```sh
ip -4 route show
ss -lnt '( sport = :18080 or sport = :18088 )'
systemctl is-enabled ssh.socket opspilot.service opspilot-proxy.service
curl --noproxy '*' -fsS http://127.0.0.1:18088/api/v1/health
```

Expect both OpsPilot listeners on `127.0.0.1` and the health response to report `synthetic-fixtures`. If the guest health check passes while the Mac cannot connect, check the SSH forward and recalculate the guest address from Multipass. Both systemd services start at boot. A Mac SSH forward needs to be reestablished when the guest reboots. [Linux deployment and connection commands](LINUX_DEPLOYMENT.md#connect-from-macos)

## Reboot verification

On 7 December 2026, restarted the Ubuntu guest during a check with no active interactive sessions or package jobs. Confirmed a new Linux boot ID, then established a fresh SSH forward using the stored host key. OpsPilot, the existing lab API, and the existing lab NGINX recovered. Both existing lab HTTP checks returned 200.

After the reboot, direct connections to both OpsPilot ports on the guest network address failed. SSH forwarded to NGINX and denied forwarding straight to Uvicorn or running a shell command. Through the allowed tunnel, invalid Host and Origin checks returned 400 and 403, respectively. The East-only actor received 404 for the all-hub investigation, stream, and report. The saved run, event sequence, and simulation receipts matched the pre-reboot records. Stream replay resumed after the supplied event ID. This was one planned reboot check. [Milestone record](../PLANS.md#linux-lab-phase-2)
