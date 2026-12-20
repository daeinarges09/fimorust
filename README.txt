Filmju Rust / Render starter

Render service settings:
- Runtime: Rust
- Build Command: cargo build --release
- Start Command: ./target/release/filmju-render

Environment variables (recommended; do not hardcode credentials):
- FILMJU_MOBILE
- FILMJU_PASSWORD
- FILMJU_CAPTCHA_RESPONSE (optional; leave unset/empty to enter captcha manually)

Important limitations:
This is a foundational Rust rewrite, not a feature-complete translation of the uploaded 1,458-line PHP app. It provides a Render-compatible HTTP server, remote login/cookie handling, a captcha login form, and sanitized catalog-page rendering. The original PHP-specific movie detail redesign, advanced filters UI, pagination reconstruction, comment submission, and media-link resolver/VLC/browser playback have not yet been ported. The upstream site may also change its HTML or login flow.
