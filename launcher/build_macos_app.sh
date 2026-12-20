#!/bin/bash
# Generate the native applet locally; this never installs Python dependencies.
set -euo pipefail
package_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ "$(uname -s)" != Darwin ]]; then
 printf '%s\n' 'The native desktop entry must be generated on macOS.' >&2;exit 2
fi
app_dir="$package_dir/PyQuakeLoc.app"
launcher_version=1.0.3
stamp="$app_dir/Contents/Resources/pyquakeloc-launcher-version.txt"
# A valid local app can be reused without recompilation or dependency checks.
if [[ -f "$stamp" && "$(cat "$stamp")" == "$launcher_version" ]]; then
 app_exec="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleExecutable' "$app_dir/Contents/Info.plist" 2>/dev/null || true)"
 if [[ -n "$app_exec" && "$app_exec" != */* && -x "$app_dir/Contents/MacOS/$app_exec" ]] && /usr/bin/codesign --verify --strict "$app_dir" >/dev/null 2>&1; then exit 0; fi
fi
if [[ ! -w "$package_dir" ]]; then
 printf '%s\n' 'Extract the complete program into a writable folder before first start.' >&2;exit 2
fi
work_dir="$(mktemp -d "$package_dir/.macos-launcher-build.XXXXXX")"
cleanup() { if [[ -d "$work_dir" ]]; then rm -rf -- "$work_dir"; fi; }
trap cleanup EXIT
printf '%s\n' 'First start: preparing the native macOS desktop entry (no dependency installation).'
/usr/bin/osacompile -o "$work_dir/setup-check.scpt" "$package_dir/launcher/macos_setup.applescript"
/usr/bin/osacompile -o "$work_dir/PyQuakeLoc.app" "$package_dir/launcher/macos_app.applescript"
plist="$work_dir/PyQuakeLoc.app/Contents/Info.plist"
set_plist_string() {
 /usr/libexec/PlistBuddy -c "Set :$1 $2" "$plist" 2>/dev/null || /usr/libexec/PlistBuddy -c "Add :$1 string $2" "$plist"
}
set_plist_string CFBundleName PyQuakeLoc
set_plist_string CFBundleDisplayName PyQuakeLoc
set_plist_string CFBundleIdentifier org.pyquakeloc.launcher
set_plist_string CFBundleShortVersionString 1.0
set_plist_string CFBundleVersion "$launcher_version"
set_plist_string NSAppleEventsUsageDescription 'PyQuakeLoc opens Terminal only for explicitly selected environment setup.'
cp "$package_dir/launcher/PyQuakeLoc.icns" "$work_dir/PyQuakeLoc.app/Contents/Resources/PyQuakeLoc.icns"
set_plist_string CFBundleIconFile PyQuakeLoc.icns
printf '%s\n' "$launcher_version" > "$work_dir/PyQuakeLoc.app/Contents/Resources/pyquakeloc-launcher-version.txt"
/usr/bin/plutil -lint "$plist"
/usr/bin/codesign --force --sign - "$work_dir/PyQuakeLoc.app"
/usr/bin/codesign --verify --strict "$work_dir/PyQuakeLoc.app"
backup=''
if [[ -e "$app_dir" ]]; then
 backup="$package_dir/.PyQuakeLoc-app-previous-$(date +%Y%m%d-%H%M%S)-$$.app"
 mv "$app_dir" "$backup"
fi
if ! mv "$work_dir/PyQuakeLoc.app" "$app_dir"; then
 if [[ -n "$backup" ]]; then mv "$backup" "$app_dir"; fi
 printf '%s\n' 'Could not place the desktop entry; the previous entry was restored.' >&2;exit 1
fi
printf '%s\n' 'Native desktop entry ready. Future starts can use PyQuakeLoc.app.'
