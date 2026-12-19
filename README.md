# check-jetkvm

Read-only Nagios monitoring plugin for JetKVM and JetKVM Mini. Python 3.9+ on Linux, standard library only. JetKVM Mini Ethernet: HTTPS device status and authenticated cloud state verified on two devices. The unauthenticated cloud endpoint may return 401; the Mini metrics endpoint returned 404. Original JetKVM metrics are covered by unit tests but still need live validation.

## Usage

```sh
./check-jetkvm -H https://jetkvm.example.org -m health
./check-jetkvm -H https://jetkvm.example.org -m cloud --expect-cloud disconnected
./check-jetkvm -H https://jetkvm.example.org -m metrics
```

- **health** (default): GET /device/status, checks setup status and, on Mini, whether factory reset is pending. No credential required.
- **cloud**: one request, GET /cloud/state by default. Checks the `connected` field, which actually indicates cloud registration/adoption, not necessarily a live connection. `--expect-cloud disconnected` requires no registration; `connected` requires registration; `online` requires both registration and a live connection. `any` only reports state. Missing `online` is UNKNOWN when online is required. An adopted but offline device never passes disconnected policy.
- **metrics**: GET /metrics. Supports selected original JetKVM Prometheus metrics (process uptime, RSS, heap, goroutines, time sync, configuration load, optional DC power extension). These are exported as Nagios performance data. Failed time sync is WARNING and failed config load is CRITICAL. Resource metrics are graph-only for now. Mini firmware does not expose the same Go/Prometheus endpoint; do not schedule this check on Mini without verifying the response.

## Authentication

Cloud state may be protected by the device's local session. The plugin deliberately does not log in via the web interface or open WebRTC, which could disrupt a browser session. Where the firmware supports API access, provide an API token in a file to issue one read-only JSON-RPC call to `getCloudState` (which includes actual online state):

```sh
./check-jetkvm -H https://jetkvm.example.org -m cloud \
    --expect-cloud disconnected --token-file /etc/nagios4/jetkvm.token
```

Upstream currently classifies this method as **Admin** on both models. This token is powerful, not a read-only credential: enable API access only when acceptable, use a unique token per device and protect the file (e.g. root:nagios, mode 0640). Do not disable local password protection to make monitoring work. If the endpoint is inaccessible without a session and API access is not acceptable, use the unauthenticated health check only.

Original JetKVM firmware with metrics authentication supports Basic Auth with the device's local password (username ignored):

```sh
./check-jetkvm -H https://jetkvm.example.org -m metrics \
    --password-file /etc/nagios4/jetkvm.password
```

HTTPS with certificate validation by default; use `--ca-file` for private CA. For a trusted legacy CA whose certificate fails strict X.509 validation (e.g. non-critical CA Basic Constraints), `--allow-legacy-ca` disables only OpenSSL X509_STRICT. Certificate chain trust, hostname verification and expiry checks remain enabled. Prefer replacing the non-compliant CA; remove this exception after that. HTTP requires `--allow-http` and cannot carry credentials. No redirects, no proxy, no login session, no secrets or response bodies in output. Default timeout 10 seconds.

## Monitoring

Use native Nagios ping, HTTP(S) and certificate checks for transport/TLS as needed. Health and cloud can run every five minutes; alert on mismatched cloud policy. Exit codes: 0 OK, 1 WARNING, 2 CRITICAL, 3 UNKNOWN (unsupported endpoint, transport, authentication, invalid response or configuration). Metrics availability and API support depend on hardware and firmware.

Sources: [original firmware](https://github.com/jetkvm/kvm/blob/dev/web.go), [Mini device API](https://github.com/jetkvm/mini/tree/main/components/device_api), [Mini API documentation](https://github.com/jetkvm/mini/blob/main/docs/api.md).

Run tests from repository root:

```sh
python3 -m unittest discover -s tests -v
```

## License

GPL-3.0-or-later; see [LICENSE](LICENSE).

## Example Nagios status

![Anonymized Nagios status example](docs/images/nagios-status.png)

*Illustration reconstructed from a hardware or live-monitoring screenshot for privacy; unrelated checks and identifying details were removed.*
