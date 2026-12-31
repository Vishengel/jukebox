# On the Raspberry Pi

Needs Docker, Tailscale, a Spotify Premium account, and Chromium with Widevine for the TV page.

1. Put `compose.yaml` and a filled in `.env` (see `.env.example`) in a folder of its own and start the stack.
   The redirect URI must be one of those of your app on Spotify's dashboard.
2. Log in to Spotify once: `docker exec -it jukebox python -m jukebox.authorize`
3. Show the TV page: `sh jukebox-tv.sh on`. It is the Spotify speaker too. Without Gloomraven's kiosk: open
   `http://localhost:4570/tv` in Chromium on the Pi, with `--kiosk --autoplay-policy=no-user-gesture-required`.
4. Open `http://<pi>.<tailnet>.ts.net:4570` on a device in your tailnet, pick a playlist and start the music.
   To open it without Tailscale at home, on `http://<address of the pi>:4570`, put your network in `HOME_NETWORK`.
   Anybody on that network can then skip and pause, so let guests use a separate guest wifi.

## Guests, only during the party

Guests don't need Tailscale. Funnel puts their page, and nothing else, on the internet:

```bash
sudo tailscale funnel --bg --https=8443 http://127.0.0.1:4571
```

`GUEST_URL` is then `https://<pi>.<tailnet>.ts.net:8443`. After the party:

```bash
sudo tailscale funnel --https=8443 off
```

Never point Funnel at port 4570, which has the host's pages. For a new party,
put a new `PARTY_CODE` in `.env`, so old links stop working.

## Updating

Pull the new image and start the stack again; the queue stays. While the music is on, the TV keeps its old page, as that
page is the speaker. Show the new one with `sh jukebox-tv.sh on`: the music stops for some seconds and comes back.
