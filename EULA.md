# End User License Agreement (EULA) — Mindrepo

_Last updated: 2026-12-15_

> **Template notice:** This EULA is a general-purpose template provided for convenience. It is not legal advice. Have it reviewed by a qualified lawyer before relying on it commercially.

This End User License Agreement ("Agreement") is between you ("User") and the maintainers of **Mindrepo** ("Licensor", owner: GitHub user `spiderth0n`). By installing, running, packaging, or using Mindrepo, including any desktop app, mobile app plugin, MCP server, web/PWA interface, or generated bundle ("Software"), you agree to this Agreement.

## 1. Relationship to the open-source license
The source code is licensed under the MIT License (see `LICENSE`). Nothing in this Agreement restricts the rights the MIT License grants for the source code. This Agreement adds terms for **end users of built, packaged, or hosted distributions** (for example, plugins produced by Replin and installed in Android, iOS, Claude Desktop, or other MCP clients). If the two conflict for source code, the MIT License wins.

## 2. License grant
Subject to this Agreement, Licensor grants you a worldwide, royalty-free, non-exclusive license to install and use the Software on devices you own or control, for personal or commercial purposes.

## 3. Permissions the Software may request
Depending on how you run it, Mindrepo (or a plugin generated from it) uses only the following:
- **Network access:** optional. The web/PWA interface listens on a local HTTP port (default 8780), bound to 127.0.0.1 unless you choose another host. The MCP server uses stdio and opens no network port. Network access is only needed if you expose the web interface to other devices or configure an embedding hook that calls a remote service.
- **Local files and storage:** reading and writing the Markdown memories, skills, prompts and the local search index (`.mindrepo/`) in the repo folder you choose, plus browser storage for the PWA (service worker cache and a saved access token, if you set one).
- **Running local processes:** launching the Mindrepo MCP server from your AI client, and running an embedding command you configure yourself (`MINDREPO_EMBEDDER`).

Mindrepo does not use the microphone, camera, location, contacts, or background execution.

You grant these permissions through your operating system, and you can revoke them at any time in system settings. Revoking a permission may disable related features.

## 4. Your data
The Software runs locally by default. It does not send your data to the Licensor. Any data sent to third-party services (for example GitHub, package registries, or cloud providers) happens because you configured it, and is governed by those services' terms. You are responsible for any credentials, tokens, or secrets you provide.

## 5. Acceptable use
You agree not to use the Software to:
- break the law or infringe anyone's rights;
- access systems, accounts, or data without authorization;
- distribute malware or deliberately harmful plugins;
- expose network bridges to untrusted networks without adding authentication.

## 6. Third-party components
Repositories, MCP servers, and packages you convert, bundle, or run with the Software belong to their own authors and are subject to their own licenses. You are responsible for complying with them.

## 7. Updates
Licensor may publish updates but has no obligation to do so. Updates are covered by this Agreement unless they ship with different terms.

## 8. No warranty
THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE, AND NON-INFRINGEMENT.

## 9. Limitation of liability
TO THE MAXIMUM EXTENT PERMITTED BY LAW, LICENSOR IS NOT LIABLE FOR ANY INDIRECT, INCIDENTAL, SPECIAL, CONSEQUENTIAL, OR PUNITIVE DAMAGES, OR FOR LOSS OF DATA, PROFITS, OR DEVICE FUNCTIONALITY, ARISING FROM USE OF THE SOFTWARE.

## 10. Termination
This Agreement ends automatically if you breach it. When it ends, stop using and uninstall the built distributions. Sections 4, 6, 8, 9, and 11 survive termination.

## 11. Governing law
This Agreement is governed by the laws of India, without regard to conflict-of-law rules, unless mandatory local law where you live says otherwise.

## 12. Contact
Questions: open an issue at https://github.com/spiderth0n/Mindrepo/issues.
