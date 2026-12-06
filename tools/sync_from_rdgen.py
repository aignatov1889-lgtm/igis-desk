#!/usr/bin/env python3
"""Rebuild IGIS Desk's build workflows from an rdgen checkout.

rdgen (https://github.com/bryangerlach/rdgen, GPL-3.0) maintains the GitHub
Actions that rebrand and build RustDesk. Its workflows expect settings from
the rdgen web server; this script copies them and swaps those parts for
settings kept in igis/config.json. Every edit checks that the text it
replaces still exists, so a changed rdgen fails here instead of in CI.

Usage:
  git clone https://github.com/bryangerlach/rdgen /tmp/rdgen
  python3 tools/sync_from_rdgen.py /tmp/rdgen
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF_OUT = os.path.join(HERE, ".github", "workflows")


def sub(text, old, new, count=1, regex=False, label=""):
    if regex:
        found = len(re.findall(old, text, flags=re.S))
    else:
        found = text.count(old)
    if found == 0 or (count and found != count):
        raise SystemExit(f"[{label}] expected {count or '>=1'} match(es) of "
                         f"{old[:80]!r}, found {found}")
    if regex:
        return re.sub(old, new, text, flags=re.S)
    return text.replace(old, new)


def drop_step(text, name, label):
    """Remove a whole step, from '- name: <name>' to the next step/job."""
    pat = (r"\n      - name: " + re.escape(name) +
           r"\n.*?(?=\n      - (?:name|uses):|\n  [a-z][a-z0-9-]*:\n|\Z)")
    return sub(text, pat, "", count=0, regex=True, label=label)


COMMON_ENV_DROP = '  STATUS_URL: "${{ secrets.GENURL }}/updategh"\n'

STASH_STEP = """
      - name: Stash IGIS assets
        shell: bash
        run: |
          mkdir -p "$RUNNER_TEMP/igis"
          cp igis/*.png "$RUNNER_TEMP/igis/" 2>/dev/null || true
          ls -l "$RUNNER_TEMP/igis"
"""


MAC_ICON_STEP = """
      - name: IGIS Dock icon and menu bar glyph
        if: ${{ env.iconlink_url != 'false' }}
        continue-on-error: true
        shell: bash
        run: |
          # flutter_launcher_icons has just rebuilt the Dock icon set from the 128 px
          # res/mac-icon.png, which blurs the large sizes: redraw it from the full-size icon.
          SRC="$RUNNER_TEMP/igis/icon-mac.png"
          [ -f "$SRC" ] || SRC="$RUNNER_TEMP/igis/${{ env.iconlink_file }}"
          SET=flutter/macos/Runner/Assets.xcassets/AppIcon.appiconset
          for s in 16 32 64 128 256 512 1024; do
            magick "$SRC" -resize "${s}x${s}" "$SET/app_icon_${s}.png"
          done
          ls -l "$SET"
          # macOS draws the menu bar image as a template (its shape only), so the coloured
          # app icon would show there as a solid square: keep the built-in glyph instead.
          if [ -f "$RUNNER_TEMP/igis/tray-mac.png" ]; then
            cp "$RUNNER_TEMP/igis/tray-mac.png" ./res/mac-tray-dark-x2.png
            cp "$RUNNER_TEMP/igis/tray-mac.png" ./res/mac-tray-light-x2.png
            perl -pi -e 's|Resources/flutter_assets/assets/icon\\.png|Resources/flutter_assets/assets/tray-template.png|' ./src/tray.rs
            grep -n 'tray-template.png' ./src/tray.rs
          fi
"""

MAC_ID_STEP = """
      - name: IGIS bundle identifier
        if: ${{ env.macBundleId != '' }}
        shell: bash
        run: |
          # rdgen sets the identifier only in AppInfo.xcconfig, which the Xcode project
          # overrides, so the app would still be com.carriez.rustdesk. macOS keys privacy
          # permissions and login items on this identifier: the app gets its own.
          export BID="${{ env.macBundleId }}"
          PBX=flutter/macos/Runner.xcodeproj/project.pbxproj
          perl -pi -e 's|PRODUCT_BUNDLE_IDENTIFIER = com\\.carriez\\.rustdesk;|PRODUCT_BUNDLE_IDENTIFIER = "$ENV{BID}";|' "$PBX"
          perl -pi -e 's|^PRODUCT_BUNDLE_IDENTIFIER = .*|PRODUCT_BUNDLE_IDENTIFIER = $ENV{BID}|' flutter/macos/Runner/Configs/AppInfo.xcconfig
          perl -pi -e 's|<string>com\\.carriez\\.rustdesk</string>|<string>$ENV{BID}</string>|' flutter/macos/Runner/Info.plist
          grep -n "PRODUCT_BUNDLE_IDENTIFIER" "$PBX" flutter/macos/Runner/Configs/AppInfo.xcconfig
          if ! grep -q "PRODUCT_BUNDLE_IDENTIFIER = .$BID.;" "$PBX" || grep -q "com.carriez.rustdesk" "$PBX"; then
            echo "::error::the Xcode project did not take the bundle identifier $BID"
            exit 1
          fi
"""

MAC_ID_CHECK_STEP = """
      - name: Check the identity of the built app
        shell: bash
        run: |
          APP=$(find ./flutter/build/macos/Build/Products/Release -maxdepth 1 -name "*.app" | head -n 1)
          GOT=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$APP/Contents/Info.plist")
          NAME=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleName' "$APP/Contents/Info.plist")
          echo "bundle: $APP, name: $NAME, identifier: $GOT"
          WANT="${{ env.macBundleId }}"
          if [ -n "$WANT" ] && [ "$GOT" != "$WANT" ]; then
            echo "::error::bundle identifier is $GOT, expected $WANT"
            exit 1
          fi
"""

# The release tag names the newest build of its kind (test or production), not one
# commit: a rebuild after a settings change publishes under the same tag.
MOVE_TAG_STEP = """
      - name: Point the release tag at this build
        continue-on-error: true
        shell: bash
        env:
          GH_TOKEN: ${{ github.token }}
        run: |
          TAG="v${{ env.VERSION }}-${{ env.release_suffix }}"
          gh api -X PATCH "repos/${{ github.repository }}/git/refs/tags/$TAG" \\
            -f sha="${{ github.sha }}" -F force=true --jq '.object.sha' \\
            || echo "tag $TAG does not exist yet: the release step creates it"
"""


def common(text, sha, label):
    # Inputs: no zip_url; build RustDesk 1.5.3 (the version rdgen tests) unless told otherwise.
    text = sub(text,
               "      zip_url:\n        description: 'url to zip of json'\n"
               "        required: true\n        default: ''\n        type: string\n",
               "", label=label + ":zip_url")
    text = sub(text,
               "      version:\n        description: 'version to buld'\n"
               "        required: true\n        default: ''",
               "      version:\n        description: 'RustDesk version (git tag) to build'\n"
               "        required: true\n        default: '1.5.3'",
               label=label + ":version")
    # Publishing to a GitHub release needs write access to contents; the
    # clean-up job deletes the settings artifact, which needs actions.
    text = sub(text, "\nenv:\n",
               "\npermissions:\n  contents: write\n  actions: write\n\nenv:\n",
               label=label + ":permissions")
    # Settings come from the repository, not from the rdgen server.
    text = sub(text,
               "    uses: ./.github/workflows/fetch-encrypted-secrets.yml\n"
               "    with:\n      zip_url_json: ${{ inputs.zip_url }}\n",
               "    uses: ./.github/workflows/prepare-config.yml\n",
               label=label + ":setup")
    text = drop_step(text, "Finalize and Cleanup zip/json", label)
    text = sub(text,
               "          zip_password: ${{ secrets.ZIP_PASSWORD }}\n",
               "          zip_password: unused\n" + STASH_STEP,
               label=label + ":stash")
    # Pin rdgen helper files to the commit these workflows were taken from.
    text = text.replace("bryangerlach/rdgen/refs/heads/master/",
                        f"bryangerlach/rdgen/{sha}/")
    text = text.replace("          repository: bryangerlach/rdgen\n          ref: master\n",
                        f"          repository: bryangerlach/rdgen\n          ref: {sha}\n")
    return text


def windows(src, sha):
    t = open(src, encoding="utf-8").read()
    label = "windows"
    t = sub(t, "name: Custom Windows Client Generator\nrun-name: Custom Windows Client Generator",
            "name: IGIS Desk - Windows\nrun-name: IGIS Desk - Windows ${{ inputs.version }}",
            label=label)
    t = sub(t, COMMON_ENV_DROP, "", label=label + ":status")
    t = drop_step(t, "Set rdgen value", label)
    t = common(t, sha, label)
    t = sub(t,
            r'Invoke-WebRequest -Uri \$\{\{ env\.iconlink_url \}\}/get_png\?[^\n]*-OutFile \./res/iconx\.png[ ]*',
            'Copy-Item "$env:RUNNER_TEMP/igis/${{ env.iconlink_file }}" ./res/iconx.png',
            regex=True, label=label + ":icon")
    t = sub(t,
            r'Invoke-WebRequest -Uri \$\{\{ env\.logolink_url \}\}/get_png\?[^\n]*-OutFile \./rustdesk/data/flutter_assets/assets/logo\.png',
            'Copy-Item "$env:RUNNER_TEMP/igis/${{ env.logolink_file }}" ./rustdesk/data/flutter_assets/assets/logo.png',
            regex=True, label=label + ":logo")
    publish = """
      - name: Upload IGIS Desk for Windows
        uses: actions/upload-artifact@v7
        with:
          name: ${{ env.filename }}-windows-x64
          path: |
            ./SignOutput/${{ env.filename }}.exe
            ./SignOutput/${{ env.filename }}.msi
          if-no-files-found: error

MOVE_TAG_PLACEHOLDER
      - name: Publish to GitHub release
        continue-on-error: true
        uses: softprops/action-gh-release@v2
        with:
          tag_name: v${{ env.VERSION }}-${{ env.release_suffix }}
          name: ${{ env.appname }} ${{ env.VERSION }} ${{ env.release_note }}
          target_commitish: ${{ github.sha }}
          body: "RustDesk ${{ env.VERSION }}, сервер связи: ${{ env.server }}. Собрано из коммита ${{ github.sha }}, настройки сборки: igis/config.json."
          prerelease: ${{ env.prerelease }}
          files: |
            ./SignOutput/${{ env.filename }}.exe
            ./SignOutput/${{ env.filename }}.msi
"""
    publish = publish.replace("\nMOVE_TAG_PLACEHOLDER\n", MOVE_TAG_STEP.rstrip("\n") + "\n\n")
    t = sub(t, r"\n      - name: send file to rdgen server\n.*?(?=\n  cleanup:\n)",
            lambda m: publish.rstrip("\n") + "\n", regex=True, count=0, label=label + ":publish")
    return t


def macos(src, sha):
    t = open(src, encoding="utf-8").read()
    label = "macos"
    t = sub(t, "name: Custom macOS Client Generator\nrun-name: Custom macOS Client Generator",
            "name: IGIS Desk - macOS\nrun-name: IGIS Desk - macOS ${{ inputs.version }}",
            label=label)
    t = sub(t, '    env:\n      STATUS_URL: "${{ secrets.GENURL }}/updategh"\n', "",
            label=label + ":status")
    t = common(t, sha, label)
    t = sub(t,
            r"          # Download icon using curl.*?\n          curl -k -L[^\n]*\n[^\n]*\n[^\n]*get_png[^\n]*\n[^\n]*get_png[^\n]*\n",
            '          cp "$RUNNER_TEMP/igis/icon-mac.png" ./res/icon.png 2>/dev/null'
            ' || cp "$RUNNER_TEMP/igis/${{ env.iconlink_file }}" ./res/icon.png\n',
            regex=True, label=label + ":icon")
    t = sub(t, "\n      - name: fix connection delay\n",
            MAC_ID_STEP + MAC_ICON_STEP + "\n      - name: fix connection delay\n",
            label=label + ":mac-icons")
    t = sub(t, "\n      - name: Install rcodesign tool\n",
            MAC_ID_CHECK_STEP + "\n      - name: Install rcodesign tool\n",
            label=label + ":mac-id-check")
    t = sub(t,
            r'          curl -k -L --tlsv1\.2[^\n]*\n[^\n]*\n[^\n]*logolink_url[^\n]*\n[^\n]*-o "\$ASSETS_DIR/logo\.png"[^\n]*\n[^\n]*\n[^\n]*\n[^\n]*logolink_url[^\n]*\n',
            '          cp "$RUNNER_TEMP/igis/${{ env.logolink_file }}" "$ASSETS_DIR/logo.png"\n',
            regex=True, label=label + ":logo")
    publish = """
      - name: Upload IGIS Desk for macOS
        uses: actions/upload-artifact@v7
        with:
          name: ${{ env.filename }}-macos-${{ matrix.job.arch }}
          path: ${{ github.workspace }}/${{ env.filename }}-${{ matrix.job.arch }}.dmg
          if-no-files-found: error

MOVE_TAG_PLACEHOLDER
      - name: Publish to GitHub release
        continue-on-error: true
        uses: softprops/action-gh-release@v2
        with:
          tag_name: v${{ env.VERSION }}-${{ env.release_suffix }}
          name: ${{ env.appname }} ${{ env.VERSION }} ${{ env.release_note }}
          target_commitish: ${{ github.sha }}
          body: "RustDesk ${{ env.VERSION }}, сервер связи: ${{ env.server }}. Собрано из коммита ${{ github.sha }}, настройки сборки: igis/config.json."
          prerelease: ${{ env.prerelease }}
          files: ${{ github.workspace }}/${{ env.filename }}-${{ matrix.job.arch }}.dmg
"""
    publish = publish.replace("\nMOVE_TAG_PLACEHOLDER\n", MOVE_TAG_STEP.rstrip("\n") + "\n\n")
    t = sub(t, r"\n      - name: send file to rdgen server\n.*?(?=\n  cleanup:\n)",
            lambda m: publish.rstrip("\n") + "\n", regex=True, count=0, label=label + ":publish")
    return t


def topmost(src, sha):
    t = open(src, encoding="utf-8").read()
    label = "topmost"
    t = drop_step(t, "Finalize and Cleanup zip/json", label)
    t = sub(t, "          zip_password: ${{ secrets.ZIP_PASSWORD }}\n",
            "          zip_password: unused\n" + STASH_STEP, label=label + ":stash")
    t = sub(t,
            r'Invoke-WebRequest -Uri \$\{\{ env\.privacylink_url \}\}/get_png\?[^\n]*-OutFile privacy\.png',
            'Copy-Item "$env:RUNNER_TEMP/igis/${{ env.privacylink_file }}" privacy.png',
            regex=True, label=label + ":privacy")
    # privacyScreen.py is read from this repository after the checkout above.
    return t


_PINS = {}


def resolve_ref(repo, ref):
    """Commit SHA that owner/repo@ref points at now (tag first, then branch)."""
    key = (repo, ref)
    if key not in _PINS:
        out = subprocess.run(
            ["git", "ls-remote", f"https://github.com/{repo}",
             f"refs/tags/{ref}", f"refs/tags/{ref}^{{}}", f"refs/heads/{ref}"],
            capture_output=True, text=True, timeout=120).stdout
        found = dict(reversed(line.split("\t")) for line in out.splitlines() if "\t" in line)
        # An annotated tag lists the tag object and, as ^{}, the commit: Actions wants the commit.
        _PINS[key] = (found.get(f"refs/tags/{ref}^{{}}") or found.get(f"refs/tags/{ref}")
                      or found.get(f"refs/heads/{ref}"))
    return _PINS[key]


# rdgen still restores build artifacts with actions/download-artifact@master. That
# branch is a 2020 snapshot (v2.0.0) that talks to GitHub's retired artifact service,
# so it cannot see what upload-artifact v4+ stored and the step fails with "Unable to
# list artifacts for the run". Use the versions rdgen already uses for its other steps.
LEGACY_ARTIFACT_REFS = {
    "actions/download-artifact@master": "actions/download-artifact@v8",
    "actions/upload-artifact@master": "actions/upload-artifact@v7",
}


def modern_artifact_actions(text):
    for old, new in LEGACY_ARTIFACT_REFS.items():
        text = re.sub(rf"(uses: +){re.escape(old)}(?=\s)", rf"\g<1>{new}", text)
    return text


def pin_actions(text):
    """Pin every third-party action to the commit its tag names today.

    A tag can be moved to different code later; a commit SHA cannot. These
    workflows build a remote-access client, so they should not start running
    new action code without a change in this repository.
    """
    def repl(m):
        action, ref = m.group(2), m.group(3)
        if re.fullmatch(r"[0-9a-f]{40}", ref):
            return m.group(0)
        repo = "/".join(action.split("/")[:2])
        sha = resolve_ref(repo, ref)
        if not sha:
            print(f"warning: could not resolve {action}@{ref}, left as is", file=sys.stderr)
            return m.group(0)
        return f"{m.group(1)}{action}@{sha} # {ref}"
    return re.sub(r"(uses: +)([A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+)@([^\s#]+)(?: *#[^\n]*)?", repl, text)


def main(rdgen):
    sha = subprocess.check_output(["git", "-C", rdgen, "rev-parse", "HEAD"],
                                  text=True).strip()
    wf = os.path.join(rdgen, ".github", "workflows")
    os.makedirs(WF_OUT, exist_ok=True)
    outputs = {
        "build-windows.yml": windows(os.path.join(wf, "generator-windows.yml"), sha),
        "build-macos.yml": macos(os.path.join(wf, "generator-macos.yml"), sha),
        "third-party-RustDeskTempTopMostWindow.yml":
            topmost(os.path.join(wf, "third-party-RustDeskTempTopMostWindow.yml"), sha),
        "bridge.yml": open(os.path.join(wf, "bridge.yml"), encoding="utf-8").read(),
    }
    header = (f"# Generated by tools/sync_from_rdgen.py from rdgen {sha}\n"
              "# (https://github.com/bryangerlach/rdgen, GPL-3.0). Edit that script, not this file.\n")
    for name, text in outputs.items():
        with open(os.path.join(WF_OUT, name), "w", encoding="utf-8") as f:
            f.write(header + pin_actions(modern_artifact_actions(text)))
    # prepare-config.yml is written by hand; pin its actions the same way.
    own = os.path.join(WF_OUT, "prepare-config.yml")
    with open(own, encoding="utf-8") as f:
        text = f.read()
    with open(own, "w", encoding="utf-8") as f:
        f.write(pin_actions(text))
    for (repo, ref), commit in sorted(_PINS.items()):
        print(f"  {repo}@{ref} -> {commit}")
    patches = os.path.join(HERE, ".github", "patches")
    os.makedirs(patches, exist_ok=True)
    with open(os.path.join(rdgen, ".github", "patches", "privacyScreen.py"), encoding="utf-8") as f:
        data = f.read()
    with open(os.path.join(patches, "privacyScreen.py"), "w", encoding="utf-8") as f:
        f.write(data)
    print(f"Synced from rdgen {sha}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/rdgen")
