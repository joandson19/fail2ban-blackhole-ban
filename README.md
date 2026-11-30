# Blackhole Ban — Fail2Ban / RouterOS v7

**2.1.0 release candidate (standalone packaging).**

Synchronizes IPv4 host blackhole routes on Linux and RouterOS with Fail2Ban jail membership. Uses SQLite and an advisory lock to coordinate shared bans. Supports batch flush, audit, conservative orphan reconciliation and a recommended native Python action with reusable RouterOS sessions and an alternative shell-based action.

## Requirements

Linux, Python 3 with SQLite, iproute2, Fail2Ban and RouterOS-api. The original implementation was tested with Fail2Ban 1.0.2, RouterOS v7 and RouterOS-api 0.21.0. The standalone packaging revision was validated in production with matching SHA-256 hashes, successful ban/unban events and a clean consistency audit. No previous version, Zabbix, Proxmox or ISP-specific network is required.

Use a dedicated RouterOS account with the minimum necessary permissions and restrict API access to a trusted management network. The conventional API is not TLS encrypted. Blackhole routes affect all traffic toward the destination; verify routing and BGP export policies before deployment.

## Clone

```sh
git clone https://github.com/joandson19/fail2ban-blackhole-ban.git
cd fail2ban-blackhole-ban
```

## Fresh installation (recommended native Python action)

Install Fail2Ban and iproute2 through your distribution, and install the dependency in requirements.txt into the Python environment used by the action. Respect distribution restrictions on system Python packages. On a fresh installation, run as root from this directory:

```sh
install -m 700 blackhole-ban /usr/bin/blackhole-ban
install -m 600 blackhole-ban.conf.example /etc/fail2ban/blackhole-ban.conf
install -m 644 mkblackhole.py /etc/fail2ban/action.d/mkblackhole.py
```

Do not overwrite an existing configuration. Edit /etc/fail2ban/blackhole-ban.conf and replace example credentials and address. Never commit the resulting configuration.

| Setting | Description |
|---|---|
| router.host | RouterOS API host |
| router.username | Dedicated API user |
| router.password | API password |
| general.owner | Unique owner label; blank uses short hostname |
| general.route_protocol | Dedicated Linux routing protocol number; default 200 |
| general.protected_networks | Space-separated additional protected IPv4 CIDRs |
| general.jails | Space-separated names of every participating jail |

Verify the protocol is not used by another application (ip -4 route show table all proto 200). Use a unique owner on shared routers. The main routing table and IPv4 host routes are used. Built-in protected networks include private, loopback, link-local, CGNAT and reserved ranges. Also configure matching Fail2Ban ignoreip rules so protected addresses are not recorded as banned by Fail2Ban. Protect your management path and all infrastructure prefixes.

Example jail override in /etc/fail2ban/jail.d/blackhole.local:

```ini
[sshd]
enabled = true
action = mkblackhole.py
```

Adjust jail names and list every participating jail in the configuration file. The action setting replaces the jail's action list, so explicitly preserve any additional actions you need. Run fail2ban-client -t before restarting Fail2Ban. The native adapter was validated on the standalone package in production.

### File responsibilities

| File | Purpose |
|---|---|
| `/usr/bin/blackhole-ban` | Required core implementation and administrative CLI |
| `/etc/fail2ban/blackhole-ban.conf` | Required private site configuration |
| `/etc/fail2ban/action.d/mkblackhole.py` | Recommended native action; loads the core within Fail2Ban and reuses an API session per jail |
| `/etc/fail2ban/action.d/mkblackhole.conf` | Alternative shell action; not required for native mode |

### Alternative shell action (compatibility mode only)

Use this instead of the native action if you specifically need external command execution:

```sh
install -m 644 mkblackhole.conf /etc/fail2ban/action.d/mkblackhole.conf
```

Example jail override:

```ini
[sshd]
enabled = true
action = mkblackhole[name=sshd]
```

Use the actual jail name for each action instance. The shell mode starts an external process and opens a new API session for individual ban/unban operations. Do not enable both blackhole actions in the same jail. Both modes require the core executable and private configuration. Validate with `fail2ban-client -t` before restarting. The recommended mode is the native Python action described above.

## Commands

```sh
blackhole-ban --version
blackhole-ban status
blackhole-ban audit
blackhole-ban reconcile --dry-run
blackhole-ban reconcile --apply
```

Fail2Ban uses add IP JAIL, remove IP JAIL and flush JAIL internally. Do not invoke these manually against production addresses without understanding jail state.

Audit compares local SQLite membership, current Fail2Ban bans, protocol-tagged Linux routes and owner-tagged RouterOS routes. Review the complete report before applying reconciliation. Apply removes only remote orphan routes with matching ownership, static blackhole flags and host prefixes, and refuses when other discrepancies are found. Run administrative reconciliation during a controlled window without concurrent jail changes; snapshots are not atomic across Fail2Ban and RouterOS. A dry-run does not change routes.

## Existing installations

Back up the executable, action files, jail overrides and SQLite database. Keep the same owner and route protocol if adopting existing managed routes. Stop Fail2Ban using its existing action during an approved maintenance window, verify its managed routes and state are cleared, install the candidate, configure it, validate and restart. Audit after restored bans finish. Do not remove unrelated or ambiguous routes. Rollback requires stopping with the current action, verifying state, restoring the backed-up configuration and executable, then starting and auditing again.

## Performance testing and analysis

Measure performance on your own installation rather than relying on fixed benchmarks. Results depend on the number of unique blocked addresses, jail overlap, network latency, RouterOS load, Linux storage and the selected action mode.

### Baseline and consistency checks

Run as root while Fail2Ban is active and ban restoration is complete:

```sh
blackhole-ban status
time blackhole-ban audit
time blackhole-ban reconcile --dry-run
```

Record the elapsed wall-clock time (`real`) and the counts reported by each command. A dry-run does not modify routes. Repeat the measurements under comparable conditions.

Example of a healthy audit (illustrative values, not measured performance):

```json
{
  "expected": 3,
  "local": 3,
  "remote": 3,
  "missing_local": [],
  "missing_remote": [],
  "orphan_local": [],
  "orphan_remote": [],
  "duplicates": {},
  "missing_state": [],
  "extra_state": []
}
```

| Field | Interpretation |
|---|---|
| expected | Unique IPv4 addresses recorded in the local state database |
| local | Managed Linux blackhole routes |
| remote | Managed RouterOS routes, including duplicates |
| missing_local / missing_remote | Expected addresses without a corresponding route |
| orphan_local / orphan_remote | Managed routes not represented in the state database |
| duplicates | Remote addresses with multiple managed routes |
| missing_state / extra_state | Differences between active Fail2Ban jail membership and SQLite |

Equal counts alone are insufficient: all discrepancy arrays and the duplicates object should also be empty. A discrepancy during active ban/unban processing may be transient; repeat the audit when the system is quiet. Investigate persistent differences before attempting reconciliation.

### Service lifecycle measurements

Use an isolated test environment or an approved maintenance window. Stopping Fail2Ban can temporarily remove protection, including unrelated jail actions. Ensure independent protection and management access are available. Do not run this test on a live network solely to collect a benchmark.

Record the initial audit and number of unique bans. Then measure shutdown and inspect the managed local state:

```sh
time systemctl stop fail2ban
systemctl is-active fail2ban
blackhole-ban status
```

Verify that managed local routes and jail membership have been cleared. Inspect the RouterOS routes belonging to your configured owner separately; unrelated routes must remain untouched.

Start the service and inspect the lifecycle logs:

```sh
START=$(date '+%Y-%m-%d %H:%M:%S')
time systemctl start fail2ban
journalctl -u fail2ban --since "$START" --no-pager
```

The systemctl start duration is not the full restoration duration. In native mode, use the timestamps of the first and last restored BAN events as an approximate restoration interval, provided no unrelated new bans are mixed into the sample. After restoration finishes, verify the result:

```sh
blackhole-ban status
time blackhole-ban audit
```

The shell action may log to the Fail2Ban log rather than the systemd journal, depending on logging configuration. Inspect the configured log destination when necessary.

### Interpreting performance

| Measurement | What to investigate if slow |
|---|---|
| Shutdown | Number of routes removed, API latency and router load |
| Restoration | Per-address route queries and inserts, jail overlap and API round trips |
| Audit | RouterOS route-table size, API response latency and local processing |
| Dry-run | Snapshot collection and state comparison |

For an approximate restoration throughput, divide the number of restored unique addresses by the measured restoration interval in seconds. For example, 60 unique restored addresses in 30 seconds would yield 2 addresses/s; these are hypothetical figures, not a project benchmark.

When comparing native and shell actions, use the same test host, router, jail configuration and initial ban population. Record the action mode, software versions, number of unique addresses, elapsed times and final audit result. Do not interpret an apparently faster run with missing routes as a successful optimization.

## Known limitations

IPv4 only; plain API transport; per-IP remote operations remain during startup; reconnection and partial failures require further testing. SQLite, Linux and RouterOS are not a single atomic transaction. Audit identifies differences but reconcile is intentionally limited to remote orphans. Shutdown benchmark for the public native action, reconnection tests and fresh-install tests remain pending. The public packaging differs from the earlier tested incremental scripts.

## References

- https://github.com/fail2ban/fail2ban/tree/1.0.2
- https://github.com/socialwifi/RouterOS-api
- https://help.mikrotik.com/docs/spaces/ROS/pages/47579160/API
- https://manual.mikrotik.com/docs/cli-reference/ip/route/

License: not yet selected by the repository owner.
