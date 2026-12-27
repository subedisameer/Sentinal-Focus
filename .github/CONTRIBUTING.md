# Contributing

Bug reports and pull requests are welcome.

- Run `python -m pytest -q tests` before sending a change. The end-to-end check is `python tests/integration_proxy.py` (it binds port 443 and edits /etc/hosts, so run it as root in a throwaway container).
- Site selectors in `sentinel/platforms.py` break when sites change. Prefer address (`paths`) rules, which are stable. A fix to one selector is a great first contribution.
