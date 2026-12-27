# Security

## Reporting a vulnerability
Please use GitHub's **Report a vulnerability** (Security tab) rather than a public issue. Include steps to reproduce. You will get a reply as soon as possible.

## Design
- The proxy and the settings dashboard listen on `127.0.0.1` only.
- The dashboard requires a random per-session token, validates `Host` and `Origin`, and sends a strict Content-Security-Policy. UI text is inserted without `innerHTML`.
- Pages Sentinel shows inside a browser use a nonce-based CSP. For the sites it restyles, a per-response nonce is added to the site's own CSP so Sentinel's inline code can run without removing the site's protection.
- Control endpoints on decrypted sites need a custom header (so other websites cannot call them) and unguessable single-use tokens.
- The certificate authority is generated on each computer at first run and trusted for the current Windows user only. It is never shipped in the installer. Its private key sits in the user's data folder (owner-only). Anyone who copies that key could impersonate websites to that user, so keep the folder private. Uninstalling removes the certificate.
- Hosts containing sign-in, banking, payment, wallet, password-manager and mail fragments are never decrypted (editable list).
- Optional browser policies (proxy lock, private-window block) are written under the current user only, never overwrite existing values, and are restored exactly on exit, repair or uninstall.

## Known limits
Local malware running as the same user can read the key or change settings. Sentinel is a self-control and focus tool, not an endpoint-security product.
