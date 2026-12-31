# jukebox

A party queue on the TV. Guests scan the QR code and add songs from their phone, without an account or an app. The
songs play on the host's Spotify, in the order of the queue; when it is empty, the host's own playlist goes on.

- **Guests** give a name, search in Spotify, and add, move or remove songs. A song that is already in the queue, or
  played less than two hours ago, asks for a confirmation first.
- **The host** picks and switches the playlist, skips and pauses.
- **The TV** shows what plays, who picked it and what comes next. It is the Spotify speaker as well.

## How it works

Spotify does the transitions. The queue lives here, so it can be changed until about 20 seconds before the end of a
song; then the first song goes into Spotify's own queue, which plays before the playlist. Music services are behind
[selecta](https://github.com/Vishengel/selecta).

There are two containers from one image:

| | Port | For | Knows the Spotify login |
|---|---|---|---|
| `jukebox` | 4570 | the TV page on the machine itself, and the host's devices, over Tailscale or in `HOME_NETWORK` | yes |
| `jukebox-guests` | 4571 | guests, over Tailscale Funnel, only at the address in the QR | no |

Spotify's rate limit covers all requests of the app, so playing goes first: searches wait until the typing pauses, are
remembered for an hour, and stay under 30 per 30 seconds.

See [deploy/jukebox-pi/SETUP.md](deploy/jukebox-pi/SETUP.md) to run it on a Raspberry Pi.

## Development

```bash
uv sync
uv run pre-commit install
uv run pytest         # -m slow for a party of 25 guests
```

The font is [Bricolage Grotesque](https://github.com/ateliertriay/bricolage), under the SIL Open Font License.
