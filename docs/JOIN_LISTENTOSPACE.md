# Join the ListenToSpace network

[Back to ListenToSpace](https://listentospace.com/#join)

Sharing is off by default. You can explore the sky and watch the Founding Receiver without joining. To share from a live XIAO ESP32-C6 with the project's receive-only firmware, use the current repository source and follow the [board setup](../README.md#with-a-board), then run:

```bash
python3 observatory/server.py --share-listentospace
```

The native sender enrolls automatically over HTTPS. No account, GitHub issue, manual approval, or fixed enrollment cap. Credentials are created locally in `~/.config/listentospace/station/`; keep this directory private. The report credential is scoped to submission, expires within 30 days, and can be revoked. Do not post credentials or logs. Demo mode cannot share.

The sender submits summaries automatically for fully closed ten-minute windows while a real receiver is online and its receive-only audit passes. Look for the last **privately accepted** UTC window in the local dashboard. Stop the receiver, restart without the flag, or remove the reporting credential from its configured location to stop future sends. You don't need to submit reports by hand.

Summaries contain the closed UTC window, counters, and any locally verified public spacecraft catalog IDs. No precise coordinates, raw samples, decoded payloads, or device IDs are sent. Location is omitted unless you separately opt in using `--share-coarse-grid` and a four-character Maidenhead cell. Private report retention is seven days.

Private acceptance does not publish your station. Public reporting areas and spacecraft results require at least five distinct eligible independent stations in a closed window. An automatically enrolled identity is not evidence of independent eligibility. The Founding Receiver and the self-hosted collector are separate.
