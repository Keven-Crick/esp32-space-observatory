# Join the ListenToSpace network

[Request station access](https://github.com/Keven-Crick/esp32-space-observatory/issues/new?title=ListenToSpace%20station%20access%20request&body=I%20would%20like%20to%20request%20access%20for%20a%20receive-only%20ESP32-C6%20station.%20Please%20arrange%20a%20private%20handoff.%0A%0AThis%20issue%20is%20public.%20Do%20not%20include%20credentials%2C%20contact%20details%2C%20a%20receiver%20ID%2C%20coordinates%2C%20or%20logs.) · [Back to ListenToSpace](https://listentospace.com/#join)

Station access is available by request for up to ten independently operated, consenting receive-only stations. A maintainer verifies each operator manually and arranges a private credential handoff. There is no automatic sign-up, and no credential is issued in a public issue. Use the request link only to express interest. **Do not post credentials, contact details, device IDs, coordinates, or logs.** Browsing My Sky or watching Keven’s Founding Receiver needs no account or equipment.

## Once a maintainer enrolls your station

1. Use a live **Seeed XIAO ESP32-C6** running the project’s receive-only firmware. Follow the [board setup](../README.md#with-a-board) and use the current repository source. Do not run with `--demo`.
2. Put the credential in an owner-only file **outside the repository**. It is a 64-character hexadecimal value, not a URL, and is not placed in `.env` or on the command line. Use a private directory and `chmod 0600` on the file. Credentials are report-only, expire, and can be revoked. Never share yours or paste it in an issue.
3. Start the local receiver with its usual serial settings and explicitly opt in:

   ```bash
   python3 observatory/server.py --share-listentospace "$HOME/.config/listentospace/member.key"
   ```

   The sender automatically uploads short summaries from fully closed ten-minute windows when your real receiver is online and its receive-only audit passes. The local receiver dashboard displays the last **privately accepted** UTC window. A newly started station first needs a full closed window, so an upload is not immediate. To stop sharing, stop the receiver, restart without the flag, or remove the credential file from its configured path. No manual report button is required.

## What leaves the station

Only the closed UTC window, counters, and any locally verified public spacecraft catalog IDs. No exact coordinates, raw samples, decoded payloads, or device IDs are sent. The default is **no location**. To consent separately to a four-character coarse Maidenhead cell, also pass `--share-coarse-grid` with that cell. The server keeps private reports for no more than seven days.

An accepted private update does not publish your station. Public reporting areas and spacecraft results each require at least **five distinct eligible independent stations** in a closed window. The anonymous Network layer currently has no published areas or spacecraft results. The Founding Receiver is Keven’s separate public view, not your local connection or a contribution credential. The existing self-hosted collector is also separate.
