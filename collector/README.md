# Collector: many stations, one map

This guide is for operating your **own** collector. Do not set `AGGREGATOR_URL` to [ListenToSpace.com](https://listentospace.com/): its [automatic opt-in member network](../docs/JOIN_LISTENTOSPACE.md) uses a separate native sender, and the public Network layer has no published areas. The site's location-free, one-way Founding Receiver feed is separate from this software and does not accept community reports. Local station viewing is also separate and opt-in; if you authorize a page to read a local receiver, it can read its exact antenna coordinates.

Optional, and off by default on both sides. A station reports to nobody unless its owner sets `AGGREGATOR_URL`. The collector is one Python file with SQLite, for anybody who wants to run a network of $6 receivers.

```bash
COLLECTOR_TOKEN=$(python3 -c "import secrets; print(secrets.token_urlsafe(24))") python3 collector/server.py
```
On each station, in `.env`:
```
AGGREGATOR_URL=https://collector.example.org
AGGREGATOR_TOKEN=the token above
SHARE_LOCATION_PRECISION=grid
```
To show a network without joining it, set only `NETWORK_VIEW_URL`. The stations appear on the globe of the page.

## What a station sends, every 10 minutes
Counts of decoded cells, the best signal, level and excess per band, hardware tags, the 10-minute period, an optional name you choose, and a place:

| `SHARE_LOCATION_PRECISION` | Place | Names of decoded satellites |
|---|---|---|
| `grid` (default) | centre of a 0.5 degree cell, about 55 km | yes |
| `coarse` | centre of a 5 degree cell, about 550 km | no |
| `none` | nothing | no |

There is no setting that sends exact coordinates. The cell is fixed, so averaging many reports reveals nothing more.

**Rounding the coordinates would not be enough.** Doppler, area code and time place a receiver to within about 20 km (`positioning/`), so the report has no field for them, nor for cell numbers, satellite directions or exact times. Names of satellites say who was overhead, which over weeks narrows a place down to roughly a grid cell; therefore they go only with `grid`. `schema.py` checks every report before it leaves the station and again when it arrives.

**What remains:** the collector sees your internet address, as every web server does. This one writes no address to disk and keeps no access log, but you have to trust whoever runs it, and the proxy in front of it.

## Endpoints
| | |
|---|---|
| `POST /api/v1/ingest` | one report, at most 16 KB. Unknown fields are refused, not ignored |
| `GET /api/v1/stations` | public name, cell, hardware, last report |
| `GET /api/v1/feed?limit=50` | newest reports |
| `GET /api/v1/health` | |

## Running it for others
- Stations with `REGION=EU` or `APAC` send names of bands that an older collector does not know, and it refuses the whole report. Update the collector first.
- It listens on 127.0.0.1. Put a reverse proxy with TLS in front (Caddy: `collector.example.org { reverse_proxy 127.0.0.1:8090 }`), set `TRUST_PROXY=1`, and switch off the proxy's access log.
- One shared token for all contributors keeps strangers out, not a contributor who lies. Treat the data accordingly.
- A station is known by a random key made on first use. The collector stores its hash; the public number is part of that hash, so nobody can write in the name of another station.
- Upgrading a collector from v1.4.0 or older: stop it, then copy `collector.sqlite3` and, if it is there, `collector.sqlite3-wal`. The first start adds a column for the full hash of each key, and a station already in the file is tied to its key at its next report. Older versions cannot write to the upgraded file; to go back, run `ALTER TABLE stations DROP COLUMN key_hash` on it (SQLite 3.35 or newer).
- Bounds: `KEEP_DAYS` 30, `MAX_REPORTS` 200,000, `MAX_STATIONS` 5,000, `RATE_PER_MINUTE` 30 per address.
- The rules of your country on personal data apply to you as the operator. Tell people what you keep, and delete a station when its owner asks.
