# Notices

IGIS Desk is a rebranded build of RustDesk.

- **RustDesk** — https://github.com/rustdesk/rustdesk, © Purslane Ltd. and contributors,
  GNU Affero General Public License v3.0. The builds check out the RustDesk source at the
  tag given as `version` and change it only through the steps in `.github/workflows/`,
  so this repository together with that tag is the corresponding source of every build.
- **rdgen** — https://github.com/bryangerlach/rdgen, © Bryan Gerlach and contributors,
  GNU General Public License v3.0. `.github/workflows/build-*.yml`, `bridge.yml`,
  `third-party-RustDeskTempTopMostWindow.yml` and `.github/patches/privacyScreen.py` are
  derived from it (see the header of each file for the exact rdgen commit), and the build
  steps download further helper files from that same rdgen commit, including the source of
  `printer_driver_adapter.dll` (rdgen's `printer-adapter` crate) built into the Windows client.
- **RustDesk Server** — https://github.com/rustdesk/rustdesk-server, AGPL-3.0; `server/install.sh`
  downloads its official release binaries.

The rest of this repository (`igis/`, `server/`, `tools/`) is distributed under GPL-3.0 (see `LICENSE`).
