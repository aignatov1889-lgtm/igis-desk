#!/usr/bin/env python3
"""Turn igis/config.json into the settings the build workflows read.

The build workflows come from rdgen (https://github.com/bryangerlach/rdgen,
GPL-3.0). rdgen builds these settings in its web app
(rdgenerator/views.py, generate_custom_client) and hands them to GitHub
Actions as an encrypted zip. IGIS Desk keeps them in the repository instead:
this script reproduces that logic and prints the same JSON keys, so the
build steps taken from rdgen stay unchanged.

Usage: python3 igis/make_secrets.py igis/config.json > secrets.json
"""
import base64
import json
import os
import re
import sys
import uuid

RUSTDESK_SERVER = "rs-ny.rustdesk.com"
RUSTDESK_KEY = "OeVuKk5nlHiXp+APNn0Y3pC1Iwpwn44JGqrQCsWqmBw="
HEX = re.compile(r"^#?[0-9A-Fa-f]{6}$")


def warn(msg):
    # GitHub Actions shows this as a warning on the run page.
    print(f"::warning::{msg}", file=sys.stderr)


def norm_hex(value):
    value = (value or "").strip()
    if not value:
        return ""
    if not HEX.match(value):
        raise SystemExit(f"Bad colour '{value}': use #RRGGBB")
    return "#" + value.lstrip("#").upper()


def yn(flag):
    return "Y" if flag else "N"


def main(path):
    root = os.path.dirname(os.path.dirname(os.path.abspath(path)))
    with open(path, encoding="utf-8") as f:
        p = json.load(f)

    server = (p.get("serverIP") or "").strip()
    key = (p.get("key") or "").strip()
    own_server = bool(server and key)
    if not own_server:
        warn("serverIP or key is empty in igis/config.json: this is a test build "
             "that uses RustDesk's public server and accepts connections by IP address. "
             "Fill both in for a production build.")
    server = server or RUSTDESK_SERVER
    key = key or RUSTDESK_KEY
    server_port = str(p.get("serverPort") or "21116")
    if not server_port.isdigit():
        raise SystemExit("serverPort must be a number")
    api_server = (p.get("apiServer") or "").strip() or f"{server}:21114"

    # One word, Latin letters and digits only. RustDesk puts this name, unquoted,
    # into Windows registry and service commands and into the macOS service paths
    # (/Applications/<name>.app), and rdgen names the built files after it with
    # the spaces removed: a name with a space installs a client whose service
    # and "installed" checks look for the wrong name.
    appname_display = (p.get("appname") or "rustdesk").strip()
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", appname_display):
        raise SystemExit(
            f"appname '{appname_display}' must be one word of Latin letters and "
            "digits (for example IGISDesk): no spaces, hyphens or other characters")
    appname = appname_display
    if appname.lower() == "rustdesk":
        appname = "rustdesk"

    filename = (p.get("exename") or appname).strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", filename):
        raise SystemExit(
            f"exename '{filename}' may hold only Latin letters, digits, - and _")

    compname = (p.get("compname") or "Purslane Ltd").replace("&", "\\&")
    # macOS keys privacy permissions and login items on the bundle identifier. Left
    # empty, the app keeps RustDesk's own (com.carriez.rustdesk) and shares them with it.
    mac_bundle_id = (p.get("macBundleId") or "").strip()
    if mac_bundle_id and not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]*(\.[A-Za-z0-9-]+)+", mac_bundle_id):
        raise SystemExit(f"macBundleId '{mac_bundle_id}' must look like space.igis.desk: "
                         "Latin letters, digits and hyphens in parts joined by dots")
    perm_pass = p.get("permanentPassword") or ""
    verification = p.get("verificationMethod") or "use-both-passwords"
    if verification not in ("use-temporary-password", "use-permanent-password",
                            "use-both-passwords"):
        verification = "use-both-passwords"

    remove_notif = bool(p.get("removeNewVersionNotif", True))
    update_key = p.get("update_public_key") or ""
    if update_key:
        remove_notif = False

    # ---- custom_.txt (same structure as rdgen) ----
    custom = {}
    direction = p.get("direction", "both")
    if direction != "both":
        custom["conn-type"] = direction
    if p.get("installation", "installationY") == "installationN":
        custom["disable-installation"] = "Y"
    if p.get("settings", "settingsY") == "settingsN":
        custom["disable-settings"] = "Y"
    if appname.lower() != "rustdesk":
        custom["app-name"] = appname_display
    override = custom["override-settings"] = {}
    default = custom["default-settings"] = {}
    override["hide-powered-by-me"] = "Y"
    if perm_pass:
        custom["password"] = perm_pass

    theme = p.get("theme", "system")
    if theme != "system":
        target = override if p.get("themeDorO") == "override" else default
        target["theme"] = theme

    override["enable-lan-discovery"] = yn(not p.get("denyLan", False))
    override["allow-auto-disconnect"] = yn(p.get("autoClose", False))

    perms = {
        "enableKeyboard": "enable-keyboard",
        "enableClipboard": "enable-clipboard",
        "enableFileTransfer": "enable-file-transfer",
        "enableAudio": "enable-audio",
        "enableTCP": "enable-tunnel",
        "enableRemoteRestart": "enable-remote-restart",
        "enableRecording": "enable-record-session",
        "enableBlockingInput": "enable-block-input",
        "enableRemoteModi": "allow-remote-config-modification",
        "enablePrinter": "enable-remote-printer",
        "enableCamera": "enable-camera",
        "enableTerminal": "enable-terminal",
    }
    ptype = p.get("permissionsType", "custom")
    for src, dst in perms.items():
        if ptype == "full":
            val = True
        elif ptype == "view":
            val = False
        else:
            val = p.get(src, src != "enableRemoteModi")
        override[dst] = yn(val)

    default["verification-method"] = verification
    override["access-mode"] = ptype
    # Direct IP access keeps port 21118 open on every computer, so it follows the setting
    # only when there is a server of our own. A test build always has it: connecting by
    # IP address inside one network is its only path that does not need RustDesk's server.
    override["direct-server"] = yn(p.get("enableDirectIP", False) or not own_server)
    hidecm = bool(p.get("hidecm") and perm_pass
                  and verification == "use-permanent-password")
    override["approve-mode"] = "password" if hidecm else p.get(
        "passApproveMode", "password-click")
    override["allow-hide-cm"] = yn(hidecm)
    override["allow-remove-wallpaper"] = yn(p.get("removeWallpaper", True))
    if direction == "incoming":
        override["custom-rendezvous-server"] = server
        override["api-server"] = api_server

    hard_keys = {"conn-type", "password", "salt", "app-name",
                 "disable-installation", "disable-settings",
                 "disable-tcp-listen", "disable-ab", "disable-account"}

    def manual(lines, target):
        for line in (lines or "").splitlines():
            if "=" in line:
                k, v = (s.strip() for s in line.split("=", 1))
                (custom if k in hard_keys else target)[k] = v

    manual(p.get("defaultManual"), default)
    manual(p.get("overrideManual"), override)

    encoded_custom = base64.b64encode(
        json.dumps(custom).encode("ascii")).decode("ascii")

    def asset(name):
        rel = (p.get(name) or "").strip()
        if rel and os.path.isfile(os.path.join(root, rel)):
            return "local", "local", os.path.basename(rel)
        if rel:
            warn(f"{name}: file {rel} not found, using the stock image")
        return "false", "false", "false"

    icon = asset("icon")
    logo = asset("logo")
    privacy = asset("privacy")

    out = {
        "server": server,
        "serverPort": server_port,
        "key": key,
        "apiServer": api_server,
        "custom": encoded_custom,
        "uuid": str(uuid.uuid4()),
        "iconlink_url": icon[0], "iconlink_uuid": icon[1], "iconlink_file": icon[2],
        "logolink_url": logo[0], "logolink_uuid": logo[1], "logolink_file": logo[2],
        "privacylink_url": privacy[0], "privacylink_uuid": privacy[1],
        "privacylink_file": privacy[2],
        "appname": appname,
        "genurl": "",
        "themeColor": norm_hex(p.get("themeColor")),
        "themeSurfaceLight": norm_hex(p.get("themeSurfaceLight")),
        "themeSurfaceDark": norm_hex(p.get("themeSurfaceDark")),
        "themeMeColor": norm_hex(p.get("themeMeColor")),
        "urlLink": p.get("urlLink") or "https://rustdesk.com",
        "downloadLink": p.get("downloadLink") or "https://rustdesk.com/download",
        # Only useful with a third-party API login; it removes the key exchange with the
        # ID server from the client, so it stays off unless asked for.
        "delayFix": "true" if p.get("delayFix", False) else "false",
        # Neither "true" nor "false": the rdgen upload steps stay skipped.
        "rdgen": "none",
        "xOffline": "true" if p.get("xOffline") else "false",
        "removeNewVersionNotif": "true" if remove_notif else "false",
        "update_public_key": update_key,
        "compname": compname,
        "androidappid": "com.carriez.flutter_hbb",
        "filename": filename,
        "macBundleId": mac_bundle_id,
        # Where the build is published: a test build (no own server yet) goes to
        # its own pre-release so it is not mistaken for the one to hand out.
        "release_suffix": "igis" if own_server else "igis-test",
        "release_note": "" if own_server else "(пробная сборка, общий сервер RustDesk)",
        "prerelease": "false" if own_server else "true",
    }
    json.dump(out, sys.stdout, ensure_ascii=False, indent=1)
    print()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "igis/config.json")
