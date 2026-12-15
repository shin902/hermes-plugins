# sites-delivery

A send-only Hermes platform named `sites`, posting to Home's Activity API.
Requires Home's `/activity/api/deliver` endpoint. Existing cron output files
remain available to Activity independently of this plugin.

## Install and use

Link this directory into the intended profile's `plugins/sites-delivery`, then
run `hermes -p <profile> plugins enable sites-delivery`. Follow the enable
command's activation/restart message for the gateway; an already-running
consumer needs to load the platform registration. No chat ID configuration is
needed. In a cron job use `--deliver sites`; use `--failure-deliver sites` to
route failure notices separately. For example:

```sh
hermes -p <profile> cron edit <job-id> --deliver sites --failure-deliver sites
```

The default endpoint is `http://127.0.0.1:8790/activity/api/deliver`.
`SITES_DELIVERY_URL` overrides it (loopback HTTP only); configure it in the
process environment of the relevant gateway or cron worker. The HTTP timeout is
10 seconds. JSON over 64 KiB is shortened only at the end of `text` and marked
`truncated: true`. Attachments are not supported.

The cron execution context supplies job identity and profile when
available; `run_at` is the delivery time, which matches the name of the run's output
file (written when the run ends). Cron bodies lose the header and footer that `cron.wrap_response` adds. A live send can also identify a cron job from its metadata; unavailable
fields are null. When neither execution context nor job metadata reaches the
sender, it cannot distinguish cron from a message and uses `source: message`.
Failure detection matches the two Hermes failure-notice prefixes, including
Hermes' default cron wrapper. Other failures and blocked-config notices are not
classified as failures here; Home overlays the output-file status separately.

## Checks

```sh
python3 -m unittest discover -s sites-delivery -p 'test_*.py' -v
hermes plugins validate ./sites-delivery
hermes plugins doctor ./sites-delivery --ci
```
Tests importing Hermes modules need Hermes' own Python environment.
