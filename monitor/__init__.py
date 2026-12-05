"""mobile-app-monitor: availability and speed checks of websites, with history and alerts.

Standard library only, Python 3.9+. See docs/fr/monitoring.md.
  python3 -m monitor check  --config monitors.json --db monitor.db   run the checks that are due, once
  python3 -m monitor status --config monitors.json --db monitor.db   availability over 24 h, 7 d and 30 d
"""
