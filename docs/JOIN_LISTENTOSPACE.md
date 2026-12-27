# Share your station on ListenToSpace

[Back to ListenToSpace](https://listentospace.com/#join) · [See the public stations](https://listentospace.com/#stations)

**Contributions are public.** You do not need to share anything to browse the site or to use your own receiver.

## Start
You need v1.5.0 or newer of this repository, and a Seeed XIAO ESP32-C6 that already works with the [receive-only firmware](../README.md#with-a-board). An ESP32-S3 cannot share yet. Then start the observatory with one more option:

```bash
python3 observatory/server.py --share-listentospace-public
```

That is all: no account and no approval. The station enrolls by itself over HTTPS. It shares only while it runs with this option; the next start without it shares nothing.

Your own page shows the state in the panel **Receiver**. Your station can appear on the site after its first complete ten-minute window, without waiting for other stations.

**Satellite names need `LAT` and `LON` in `.env`.** Your computer uses them to check that a decoded satellite really was above your horizon. They are not sent. Without them, only counts are shared.

## What everybody can see
- a random station label
- the ten-minute window, and how many scans and detections it had, rounded
- satellites your station decoded in the last minutes
- a rough area, **only** if you ask for it, see below

Not shown: raw samples, precise antenna coordinates, device IDs, credentials. As with every web server, ListenToSpace sees your internet address when your station reports; the public page does not show it.

## What it can give away
Which satellites were heard, and when, says something about where you are. Over weeks it can narrow a place down to roughly half a degree (about 55 km), perhaps better, **even if you share no area**. The label stays the same while your station keeps reporting. If that is too much for you, do not share: everything else works without it.

## Show a rough area (optional)
Add `--share-coarse-grid FM18`, with the four characters of your own Maidenhead cell. A cell is 1 degree of latitude by 2 degrees of longitude. It is public, and the site marks it as a reporting cell, not as the position of a receiver.

## Stop, and take back
- **Stop:** end the observatory. The last summary disappears from the public page 15 minutes after its window closed, its satellites after 5 minutes. On the server, the scheduled cleanup deletes the satellite list within 10 minutes of window close and the summary within 20 minutes; non-public deduplication and withdrawal records are kept for 7 days.
- **Take it back sooner:** stop the observatory, then run `python3 observatory/server.py --withdraw-listentospace-public`.

Copies that visitors already made cannot be recalled.

## If it does not start
| What happens | What to do |
|---|---|
| It complains about the host | Sharing works only while the page is open to its own computer alone. Leave out `--host`, and `OBSERVATORY_HOST` in `.env`. For a headless computer use the [tunnel](../README.md#headless-open-the-page-from-another-computer) |
| Enrollment is unavailable | The site could not be reached, or it no longer accepts this station. No report was sent. Try again later; without the option the observatory runs as always |
| `unrecognized arguments: --share-listentospace-public` | Your copy is older than v1.5.0. Update it with `git pull` |
| `unrecognized arguments: --share-listentospace` | That older, private option is gone, and reports sent with it stay private. Use the new one only if you agree to public sharing |

The key of your station is in `~/.config/listentospace/station`. Keep that folder to yourself, and never post it or your logs.

Anonymous summaries of several stations together are separate from this. They need at least five independent stations.
