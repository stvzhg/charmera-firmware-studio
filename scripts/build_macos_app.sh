#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="0.0.1-alpha"
ARCH="$(uname -m)"
APP_NAME="Charmera Firmware Studio"
APP_BUNDLE="${REPO_ROOT}/dist/${APP_NAME}.app"
DMG_NAME="Charmera-Firmware-Studio-${VERSION}-macos-${ARCH}.dmg"
ZIP_NAME="Charmera-Firmware-Studio-${VERSION}-macos-${ARCH}.zip"
DMG_PATH="${REPO_ROOT}/dist/${DMG_NAME}"
ZIP_PATH="${REPO_ROOT}/dist/${ZIP_NAME}"
SUMS_PATH="${REPO_ROOT}/dist/SHA256SUMS-macos.txt"
PYTHON="${REPO_ROOT}/.venv/bin/python"
PYINSTALLER="${REPO_ROOT}/.venv/bin/pyinstaller"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "ERROR: scripts/build_macos_app.sh must be run on macOS." >&2
  exit 1
fi

if [[ ! -x "${PYINSTALLER}" ]]; then
  echo "ERROR: PyInstaller not found in .venv. Install with:" >&2
  echo "  .venv/bin/pip install -e '.[macos]'" >&2
  exit 1
fi

echo "==> [1/5] Building React Studio frontend (web/dist)..."
(cd "${REPO_ROOT}/web" && npm run build)

echo "==> [2/5] Generating macOS AppIcon.icns..."
"${PYTHON}" "${REPO_ROOT}/packaging/macos/make_icon.py" "${REPO_ROOT}/build/macos/AppIcon.icns"

echo "==> [3/5] Freezing standalone ${APP_NAME}.app with PyInstaller..."
rm -rf "${APP_BUNDLE}" "${REPO_ROOT}/dist/${APP_NAME}" "${REPO_ROOT}/build/pyinstaller"
"${PYINSTALLER}" \
  --noconfirm \
  --clean \
  --distpath "${REPO_ROOT}/dist" \
  --workpath "${REPO_ROOT}/build/pyinstaller" \
  "${REPO_ROOT}/packaging/macos/charmera_studio.spec"

echo "==> [4/5] Ad-hoc signing and verifying ${APP_BUNDLE}..."
codesign --force --deep --sign - "${APP_BUNDLE}"
codesign --verify --deep --strict --verbose=1 "${APP_BUNDLE}"

echo "==> [5/5] Packaging DMG, ZIP, and SHA256 checksums..."
STAGE_DIR="${REPO_ROOT}/build/dmg_stage"
rm -rf "${STAGE_DIR}" "${DMG_PATH}" "${ZIP_PATH}" "${SUMS_PATH}"
mkdir -p "${STAGE_DIR}"
ditto "${APP_BUNDLE}" "${STAGE_DIR}/${APP_NAME}.app"
ln -s /Applications "${STAGE_DIR}/Applications"

hdiutil create \
  -volname "${APP_NAME}" \
  -srcfolder "${STAGE_DIR}" \
  -ov \
  -format UDZO \
  "${DMG_PATH}"

ditto -c -k --sequesterRsrc --keepParent "${APP_BUNDLE}" "${ZIP_PATH}"
(cd "${REPO_ROOT}/dist" && shasum -a 256 "${DMG_NAME}" "${ZIP_NAME}" > "${SUMS_PATH}")
rm -rf "${STAGE_DIR}"

echo ""
echo "Build complete!"
ls -lh "${DMG_PATH}" "${ZIP_PATH}" "${SUMS_PATH}"
cat "${SUMS_PATH}"
