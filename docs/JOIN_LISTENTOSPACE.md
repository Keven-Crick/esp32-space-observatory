# Contribute to ListenToSpace

[Back to ListenToSpace](https://listentospace.com/#join) · [View public station readings](https://listentospace.com/#stations)

**Contributions are public.** Browsing and local receiver use do not require contributing. If you want to contribute, use the current repository source and a live XIAO ESP32-C6 with the [receive-only firmware](../README.md#with-a-board). Opt in once when you start the observatory:

```bash
python3 observatory/server.py --share-listentospace-public
```

The native client enrolls automatically over HTTPS. No account, issue, approval queue or fixed enrollment cap. Sharing is off unless you run this command. The older private-sharing command no longer submits contributions. If you previously opted in under private terms, use the new command only if you agree to public sharing. Older reports will not be published.

Each eligible new contribution can appear on its own after the first complete ten-minute observation window, without waiting for other stations. The public page shows a generic station label, rounded counts, and fresh station-reported decoded spacecraft when available—not raw samples, precise antenna coordinates, device IDs or credentials. No area is shown unless you also supply `--share-coarse-grid` with a four-character Maidenhead cell. That cell is public, not a receiver position. Anonymous pooled area and craft summaries still require five eligible independent stations; an automatic credential is not proof of independence.

Stop the observatory to stop new reports. To withdraw a visible summary sooner, stop the contributing process and run `python3 observatory/server.py --withdraw-listentospace-public`. Without an acknowledged withdrawal the summary expires automatically (15 minutes from the observation window close; five minutes for decoded spacecraft). Copies already made by visitors cannot be recalled. Keep the station credential directory owner-only; never post credentials or logs.
