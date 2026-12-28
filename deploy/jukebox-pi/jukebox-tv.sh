#!/bin/sh
# Shows the jukebox on the TV in place of Gloomraven, in Gloomraven's kiosk (~/.local/bin/gloomraven-tv).
# Stays that way after a restart of the Pi. Run it as the user of the Pi's desktop.
#   jukebox-tv.sh on    the jukebox
#   jukebox-tv.sh off   Gloomraven again
KIOSK="$HOME/.local/bin/gloomraven-tv"
AUTOSTART="$HOME/.config/autostart/gloomraven-tv.desktop"
MAP="$HOME/.local/share/tv-kaart/tv-kaart.sh"  # A map that may lie on top of the kiosk

case "$1" in
  on) URL="http://localhost:4570" ;;
  off) URL="http://localhost:4568" ;;
  *) echo "Usage: jukebox-tv.sh on|off"; exit 2 ;;
esac
if [ ! -x "$KIOSK" ]; then
  echo "Gloomraven's kiosk is not installed: $KIOSK"
  exit 1
fi

[ "$1" = on ] && [ -f "$MAP" ] && sh "$MAP" uit >/dev/null
[ -f "$AUTOSTART" ] && sed -i "s|^Exec=.*|Exec=env GLOOMRAVEN=$URL $KIOSK|" "$AUTOSTART"
pkill -f "$KIOSK"
sleep 1
# setsid: so it survives the SSH session. The kiosk closes the browser of its previous run itself
GLOOMRAVEN="$URL" setsid "$KIOSK" </dev/null >/dev/null 2>&1 &
echo "The TV shows $URL/tv"
