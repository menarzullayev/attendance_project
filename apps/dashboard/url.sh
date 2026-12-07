#!/usr/bin/env bash
# Where is the dashboard right now, and what are the credentials?
U=$(cat "$HOME/dashboard/current-url.txt" 2>/dev/null || echo "")
S=$(systemctl --user is-active cloudflared-quick 2>/dev/null || echo unknown)
echo "tunnel : $S"
if [[ -n "$U" ]]; then
  echo "URL    : $U"
else
  echo "URL    : (hali tayyor emas — systemctl --user restart cloudflared-quick)"
fi
grep -E '^DASH_(USER|PASS)=' "$HOME/dashboard/dashboard.env" 2>/dev/null | sed 's/^/       /'
