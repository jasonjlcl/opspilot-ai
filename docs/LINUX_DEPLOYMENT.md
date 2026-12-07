# Run OpsPilot in a private Ubuntu lab

Phase 1 runs the existing synthetic fixture application on Ubuntu ARM64. NGINX serves the React build and sends API requests to one Uvicorn process. The browser connects through a loopback SSH forward. The fixture uses deterministic analysis and a private SQLite journal. [Local Mac setup](SETUP_GUIDE.md) · [Linux configuration](../deploy/linux/)

| Path | Purpose |
| --- | --- |
| `/opt/opspilot/releases/<release>` | Versioned source, build, Python interpreter, and virtual environment. The service reads these files. |
| `/opt/opspilot/current` | Symlink to the release that systemd and NGINX use. |
| `/etc/opspilot` | Root-managed proxy and environment configuration. |
| `/var/lib/opspilot` | Persistent runs, event history, proposals, and receipts. systemd creates this directory for the `opspilot` account with mode 0700. |
| `/run/opspilot-proxy` | Temporary NGINX PID and request files. systemd creates and removes this runtime directory. |

The deployed lab used Ubuntu 24.04.5 ARM64, 2 vCPUs, and 3.8 GiB usable memory. The examples use guest port `18080` for FastAPI and `18088` for NGINX to coexist with services already bound to 8000 and 80. Check both ports with `ss -lnt` before installing. Both OpsPilot ports bind to guest loopback. [Ubuntu Server documentation](https://documentation.ubuntu.com/server/)

## Build a release on Ubuntu

Use a trusted administrator session in the guest. Install or reuse the Ubuntu NGINX binary and its MIME configuration. If NGINX is absent, use the guest's approved package setup to keep the stock service stopped before bringing up the dedicated proxy. The tested ARM64 build used uv 0.13.7 and Node 26.13.0 from their official archives. Verify the published checksums and place the binaries on your build shell's PATH. Use a new release name for each build. [uv release](https://github.com/astral-sh/uv/releases/tag/0.13.7) · [Node release checksum](https://nodejs.org/dist/v26.13.0/SHASUMS256.txt)

From an approved source checkout containing these deployment templates, create a release directory and copy only the deployment inputs. Keep the release path stable once the virtual environment is built.

```sh
release=/opt/opspilot/releases/example-linux-1
sudo install -d -m 0755 /opt/opspilot/releases
sudo mkdir -m 0755 "$release"
sudo chown "$(id -u):$(id -g)" "$release"
git archive HEAD .python-version pyproject.toml uv.lock apps scripts tests | tar -x -C "$release"
install -d "$release/deploy"
cp -R deploy/linux "$release/deploy/"
cd "$release"

umask 022
export UV_PYTHON_INSTALL_DIR="$release/.python"
uv python install 3.13.18
uv sync --locked --python 3.13.18
npm --prefix apps/web ci
sh scripts/verify-local.sh
```

On the first install, make sure the `opspilot` account, `/opt/opspilot/current`, `/etc/opspilot`, and both named service units are available. Root owns the completed release. The API service may write its state directory. The proxy runs under its own systemd-managed identity. Both write service output to journald. [systemd execution settings](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html)

```sh
sudo chown -hR root:root "$release"
sudo chmod -R go-w "$release"
sudo useradd --system --user-group --home-dir /var/lib/opspilot --no-create-home --shell /usr/sbin/nologin opspilot
sudo install -d -m 0755 /etc/opspilot
sudo install -m 0600 "$release/deploy/linux/fixture.env.example" /etc/opspilot/fixture.env
sudo install -m 0644 "$release/deploy/linux/nginx.conf" /etc/opspilot/nginx.conf
sudo ln -s "$release" /opt/opspilot/current
sudo install -m 0644 "$release/deploy/linux/opspilot.service" "$release/deploy/linux/opspilot-proxy.service" /etc/systemd/system/
sudo systemd-analyze verify /etc/systemd/system/opspilot.service /etc/systemd/system/opspilot-proxy.service
sudo systemctl daemon-reload
sudo systemctl start opspilot.service opspilot-proxy.service
curl --noproxy '*' -fsS --retry 5 --retry-all-errors http://127.0.0.1:18088/api/v1/health
sudo systemctl enable opspilot.service opspilot-proxy.service
```

The health response has mode `synthetic-fixtures`. Use the workflow and restart checks below to verify that the journal and worker are serving requests. NGINX checks its independent configuration during unit startup and disables buffering on API responses so investigation progress can stream to the browser. [NGINX proxy reference](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)

## Connect from macOS

[Listener map and reboot verification](LINUX_NETWORKING.md)

Use the guest address confirmed through Multipass and verify the SSH host key against a trusted guest console. With an existing authorized operator key, replace the example destination while keeping both forward endpoints on loopback.

```sh
ssh -NT -o ExitOnForwardFailure=yes -L 127.0.0.1:18088:127.0.0.1:18088 operator@guest-address
```

If the lab uses a separate tunnel account, use that account and its dedicated key instead. The [tunnel account profile](../deploy/linux/opspilot-tunnel.conf) permits a local forward only to the OpsPilot proxy and blocks commands and interactive terminals. Validate any new SSH drop-in with `sshd -t`, inspect the effective settings for that account, and retain an open administrator session when reloading SSH. Keep private keys on the Mac and out of the repository.

Open the [local workspace](http://127.0.0.1:18088/) and follow the [four-workflow demo](../README.md#two-minute-walkthrough). Use the synthetic actor selector only in this private fixture lab.

## Verify, troubleshoot, and roll back

[Repeatable health checks and release switches](LINUX_OPERATIONS.md)

- `systemctl status opspilot.service opspilot-proxy.service` shows the process and service status. `journalctl -u opspilot.service -u opspilot-proxy.service -n 40` shows the latest startup or failure output. Check the unit, working directory, and service user if Uvicorn fails before opening its port.
- In the guest, `ss -lnt` should show `127.0.0.1:18080` and `127.0.0.1:18088`. Test the guest loopback proxy first. If only the Mac URL fails, check the SSH tunnel and the Mac's local port.
- Complete the prefilled delivery run and note its entry in **Recent investigations**. During an agreed restart window, run `sudo systemctl restart opspilot.service`, then reload the browser. The API should have a new PID while the same saved facts and progress are still available. An East-only analyst should be unable to open the all-hub run or export its report.
- For a subsequent release rollback, select a known-good release at `/opt/opspilot/current` and restart both OpsPilot units. Build the venv inside each release directory so its interpreter remains available when switching. Retain the state directory and check schema compatibility before switching. To stop the first deployment, use `sudo systemctl disable --now opspilot-proxy.service opspilot.service`. The journal stays on disk.

The [Ubuntu database and recovery guide](LINUX_DATABASE.md) documents the optional PostgreSQL-backed profile and its restore drill.

## Phase 1 evidence

On 7 December 2026, all four fixture workflows ran in the browser through the SSH forward and NGINX on Ubuntu ARM64. The existing verifier passed 54 Python tests, the locked dependency check, the frontend build, and the fixture graders. Fourteen optional tests were skipped in the fixture-only environment. The deployment check verified stream replay from a subscriber's last event ID, scope denial for an investigation and its stream and export, the same saved investigation and simulation receipt after restart, and rejection of direct access on the VM's network interface. [Detailed milestone record](../PLANS.md#linux-lab-phase-1)
