#!/usr/bin/env bash
# scripts/build-rootfs.sh — Build reproducible minimal PK-OS rootfs via mmdebstrap
# Usage: ./scripts/build-rootfs.sh [--with-kernel] [--with-graphical] [--format=tar|dir]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

OUTPUT_DIR="${REPO_ROOT}/build/output"
OUTPUT_DIR="${PKOS_BUILD_OUTPUT_DIR:-${OUTPUT_DIR}}"
MANIFEST_BASE="${REPO_ROOT}/build/manifests/base-pkgs.list"
MANIFEST_KERNEL="${REPO_ROOT}/build/manifests/kernel-pkgs.list"
MANIFEST_GRAPHICAL="${REPO_ROOT}/build/manifests/graphical-pkgs.list"

DEBIAN_SUITE="bookworm"
DEBIAN_MIRROR="http://deb.debian.org/debian"
DEBIAN_KEYRING="/usr/share/keyrings/debian-archive-keyring.gpg"
TARGET_ARCH="amd64"

WITH_KERNEL=false
WITH_GRAPHICAL=false
FORMAT="tar"

for arg in "$@"; do
  case "$arg" in
    --with-kernel)
      WITH_KERNEL=true
      ;;
    --with-graphical)
      WITH_GRAPHICAL=true
      ;;
    --format=tar)
      FORMAT="tar"
      ;;
    --format=dir)
      FORMAT="dir"
      ;;
    --help|-h)
      echo "Usage: $0 [--with-kernel] [--with-graphical] [--format=tar|dir]"
      exit 0
      ;;
    *)
      echo "ERROR: Unknown argument: $arg" >&2
      exit 1
      ;;
  esac
done


echo "=========================================================="
echo "          PK-OS Root Filesystem Build (Phase 2A)          "
echo "=========================================================="
echo "  * Suite:          ${DEBIAN_SUITE}"
echo "  * Mirror:         ${DEBIAN_MIRROR}"
echo "  * Architecture:   ${TARGET_ARCH}"
echo "  * Format:         ${FORMAT}"
echo "  * With Kernel:    ${WITH_KERNEL}"
echo "  * With Graphical: ${WITH_GRAPHICAL}"
echo "  * Output Dir:     ${OUTPUT_DIR}"
echo ""

# 1. Validation & Pre-flight checks
if [ "$(id -u)" -ne 0 ]; then
  echo "ERROR: Root privileges required for filesystem bootstrapping." >&2
  echo "Please run inside WSL with: wsl -d Ubuntu -u root ..." >&2
  exit 1
fi

if ! command -v mmdebstrap &>/dev/null; then
  echo "ERROR: mmdebstrap is not installed. Run scripts/windows/setup.ps1" >&2
  exit 1
fi

if [ ! -f "${DEBIAN_KEYRING}" ]; then
  echo "ERROR: Debian archive keyring not found at ${DEBIAN_KEYRING}" >&2
  exit 1
fi

if [ ! -f "${MANIFEST_BASE}" ]; then
  echo "ERROR: Base manifest not found at ${MANIFEST_BASE}" >&2
  exit 1
fi

# Ensure output directory exists
mkdir -p "${OUTPUT_DIR}"

# Check available disk space (require at least 5 GB free)
AVAIL_KB=$(df -P "${OUTPUT_DIR}" | awk 'NR==2 {print $4}')
if [ "${AVAIL_KB}" -lt 5242880 ]; then
  echo "ERROR: Less than 5 GB available on output filesystem (${AVAIL_KB} KB free)." >&2
  exit 1
fi

# 2. Parse Package Manifests
parse_manifest() {
  local file="$1"
  grep -v '^[[:space:]]*#' "${file}" | grep -v '^[[:space:]]*$' | tr '\n' ',' | sed 's/,$//'
}

PKGS_BASE=$(parse_manifest "${MANIFEST_BASE}")
ALL_PKGS="${PKGS_BASE}"

if [ "${WITH_KERNEL}" = true ]; then
  if [ -f "${MANIFEST_KERNEL}" ]; then
    PKGS_KERNEL=$(parse_manifest "${MANIFEST_KERNEL}")
    ALL_PKGS="${ALL_PKGS},${PKGS_KERNEL}"
  fi
fi

if [ "${WITH_GRAPHICAL}" = true ]; then
  if [ ! -f "${MANIFEST_GRAPHICAL}" ]; then
    echo "ERROR: Graphical manifest not found at ${MANIFEST_GRAPHICAL}" >&2
    exit 1
  fi
  PKGS_GRAPHICAL=$(parse_manifest "${MANIFEST_GRAPHICAL}")
  ALL_PKGS="${ALL_PKGS},${PKGS_GRAPHICAL}"
fi

# 3. Setup temporary working directory with cleanup trap
# Use native ext4 filesystem (/var/tmp) to avoid DrvFS/NTFS socket and permission limitations in WSL2
TMP_BUILD="$(mktemp -d /var/tmp/pkos-rootfs.XXXXXX)"
# shellcheck disable=SC2317
cleanup() {
  if [ -d "${TMP_BUILD}" ]; then
    echo "  [CLEANUP] Removing temporary build directory..."
    rm -rf "${TMP_BUILD}"
  fi
}
trap cleanup EXIT INT TERM

ROOTFS_CHROOT="${TMP_BUILD}/rootfs"
mkdir -p "${ROOTFS_CHROOT}"

# 4. Bootstrap Root Filesystem via mmdebstrap
echo "[1/3] Bootstrapping Debian 12 minimal userspace..."
echo "  * Packages: ${ALL_PKGS}"

mmdebstrap \
  --arch="${TARGET_ARCH}" \
  --variant=minbase \
  --include="${ALL_PKGS}" \
  --keyring="${DEBIAN_KEYRING}" \
  "${DEBIAN_SUITE}" \
  "${ROOTFS_CHROOT}" \
  "${DEBIAN_MIRROR}"

echo "  [OK] Bootstrap completed successfully."

# 5. Basic OS Configuration & Post-processing
echo "[2/3] Configuring base OS identity & services..."

# Hostname
echo "pk-os" > "${ROOTFS_CHROOT}/etc/hostname"

# Hosts
cat << 'EOF' > "${ROOTFS_CHROOT}/etc/hosts"
127.0.0.1   localhost
127.0.1.1   pk-os
::1         localhost ip6-localhost ip6-loopback
ff02::1     ip6-allnodes
ff02::2     ip6-allrouters
EOF

# Machine ID (systemd initializes unique on first boot)
: > "${ROOTFS_CHROOT}/etc/machine-id"

# OS Release branding
cat << 'EOF' > "${ROOTFS_CHROOT}/etc/os-release"
NAME="PK-OS"
PRETTY_NAME="PK-OS 0.1.0 LTS (Based on Debian 12 Bookworm)"
ID=pkos
ID_LIKE=debian
VERSION_ID="0.1"
VERSION="0.1.0 (Phase 1 Baseline)"
HOME_URL="https://github.com/hickytani/pk-os"
SUPPORT_URL="https://github.com/hickytani/pk-os/issues"
BUG_REPORT_URL="https://github.com/hickytani/pk-os/issues"
EOF

# Ensure systemd serial gettys are enabled on ttyS0 for headless testing
mkdir -p "${ROOTFS_CHROOT}/etc/systemd/system/getty.target.wants"
ln -sf /lib/systemd/system/serial-getty@.service \
  "${ROOTFS_CHROOT}/etc/systemd/system/getty.target.wants/serial-getty@ttyS0.service"

# Phase 2B: Install graphical session units when graphical build is requested
if [ "${WITH_GRAPHICAL}" = true ]; then
  echo "  [2B] Installing PK-OS graphical session units..."
  
  # 1. System-level services (started on boot under graphical.target)
  SYSTEMD_SYS_DIR="${ROOTFS_CHROOT}/lib/systemd/system"
  mkdir -p "${SYSTEMD_SYS_DIR}"
  cp "${REPO_ROOT}/shell/src/compositor/pk-session.service" "${SYSTEMD_SYS_DIR}/pk-session.service"
  cp "${REPO_ROOT}/shell/src/compositor/pk-sway-session.service" "${SYSTEMD_SYS_DIR}/pk-sway-session.service"
  cp "${REPO_ROOT}/intelligence/src/pk-intelligenced.service" "${SYSTEMD_SYS_DIR}/pk-intelligenced.service"

  # Install the opt-in Sway configuration without enabling it. Cage remains
  # the default graphical.target session until the Sway desktop is accepted.
  SWAY_CONFIG_DIR="${ROOTFS_CHROOT}/etc/pk-os/sway"
  mkdir -p "${SWAY_CONFIG_DIR}"
  cp "${REPO_ROOT}/shell/src/compositor/sway/config" "${SWAY_CONFIG_DIR}/config"
  cp "${REPO_ROOT}/shell/src/compositor/sway/wofi.css" "${SWAY_CONFIG_DIR}/wofi.css"

  mkdir -p "${ROOTFS_CHROOT}/etc/systemd/system/graphical.target.wants"
  ln -sf /lib/systemd/system/pk-session.service \
    "${ROOTFS_CHROOT}/etc/systemd/system/graphical.target.wants/pk-session.service"
  ln -sf /lib/systemd/system/pk-intelligenced.service \
    "${ROOTFS_CHROOT}/etc/systemd/system/graphical.target.wants/pk-intelligenced.service"

  # Set default systemd target to graphical.target
  ln -sf /lib/systemd/system/graphical.target "${ROOTFS_CHROOT}/etc/systemd/system/default.target"

  # 2. User-level units (for user session compatibility)
  SYSTEMD_USER_DIR="${ROOTFS_CHROOT}/usr/lib/systemd/user"
  mkdir -p "${SYSTEMD_USER_DIR}"
  cp "${REPO_ROOT}/shell/src/compositor/pk-session.service" "${SYSTEMD_USER_DIR}/pk-session.service"
  cp "${REPO_ROOT}/intelligence/src/pk-intelligenced.service" "${SYSTEMD_USER_DIR}/pk-intelligenced.service"

  mkdir -p "${SYSTEMD_USER_DIR}/graphical-session.target.wants"
  ln -sf ../pk-session.service "${SYSTEMD_USER_DIR}/graphical-session.target.wants/pk-session.service"
  ln -sf ../pk-intelligenced.service "${SYSTEMD_USER_DIR}/graphical-session.target.wants/pk-intelligenced.service"

  # 3. Install PK-OS Python libraries to /usr/lib/pk-os
  PKOS_LIB="${ROOTFS_CHROOT}/usr/lib/pk-os"
  mkdir -p "${PKOS_LIB}"
  cp -r "${REPO_ROOT}/shell" "${PKOS_LIB}/"
  cp -r "${REPO_ROOT}/intelligence" "${PKOS_LIB}/"

  # Install the real Wayland terminal entry point and desktop launcher.
  install -D -m 0755 "${REPO_ROOT}/shell/apps/pk-terminal" \
    "${ROOTFS_CHROOT}/usr/bin/pk-terminal"
  install -D -m 0644 "${REPO_ROOT}/shell/apps/pk-terminal.desktop" \
    "${ROOTFS_CHROOT}/usr/share/applications/pk-terminal.desktop"
  install -D -m 0755 "${REPO_ROOT}/shell/apps/pk-window-switcher" \
    "${ROOTFS_CHROOT}/usr/bin/pk-window-switcher"
  install -D -m 0755 "${REPO_ROOT}/shell/apps/pk-workspace-switcher" \
    "${ROOTFS_CHROOT}/usr/bin/pk-workspace-switcher"
  install -D -m 0755 "${REPO_ROOT}/shell/apps/pk-control-center" \
    "${ROOTFS_CHROOT}/usr/bin/pk-control-center"
  install -D -m 0755 "${REPO_ROOT}/shell/apps/pk-panel-status" \
    "${ROOTFS_CHROOT}/usr/bin/pk-panel-status"
  install -D -m 0755 "${REPO_ROOT}/shell/apps/pk-desktop-surface" \
    "${ROOTFS_CHROOT}/usr/bin/pk-desktop-surface"
  install -D -m 0644 "${REPO_ROOT}/shell/apps/pk-control-center.desktop" \
    "${ROOTFS_CHROOT}/usr/share/applications/pk-control-center.desktop"
  install -D -m 0644 "${REPO_ROOT}/shell/apps/pk-assistant.desktop" \
    "${ROOTFS_CHROOT}/usr/share/applications/pk-assistant.desktop"
  for app in pk-files pk-settings pk-system-monitor pk-store; do
    install -D -m 0755 "${REPO_ROOT}/shell/apps/${app}" "${ROOTFS_CHROOT}/usr/bin/${app}"
  done
  install -D -m 0755 "${REPO_ROOT}/shell/apps/pk-text-editor" "${ROOTFS_CHROOT}/usr/bin/pk-text-editor"
  install -D -m 0644 "${REPO_ROOT}/shell/apps/pk-files.desktop" \
    "${ROOTFS_CHROOT}/usr/share/applications/pk-files.desktop"
  install -D -m 0644 "${REPO_ROOT}/shell/apps/pk-control-center.desktop" \
    "${ROOTFS_CHROOT}/usr/share/applications/pk-control-center.desktop"
  install -D -m 0644 "${REPO_ROOT}/shell/apps/pk-system-monitor.desktop" \
    "${ROOTFS_CHROOT}/usr/share/applications/pk-system-monitor.desktop"
  install -D -m 0644 "${REPO_ROOT}/shell/apps/pk-store.desktop" \
    "${ROOTFS_CHROOT}/usr/share/applications/pk-store.desktop"
  install -D -m 0644 "${REPO_ROOT}/shell/apps/pk-text-editor.desktop" \
    "${ROOTFS_CHROOT}/usr/share/applications/pk-text-editor.desktop"
  install -D -m 0644 /dev/null "${ROOTFS_CHROOT}/home/pkos/.config/mimeapps.list"
  cat > "${ROOTFS_CHROOT}/home/pkos/.config/mimeapps.list" <<'EOF'
[Default Applications]
text/plain=pk-text-editor.desktop
text/markdown=pk-text-editor.desktop
text/x-log=pk-text-editor.desktop
application/json=pk-text-editor.desktop
application/xml=pk-text-editor.desktop

[Added Associations]
text/plain=pk-text-editor.desktop;
text/markdown=pk-text-editor.desktop;
text/x-log=pk-text-editor.desktop;
application/json=pk-text-editor.desktop;
application/xml=pk-text-editor.desktop;
EOF
  install -D -m 0644 "${REPO_ROOT}/shell/assets/pk-wallpaper.png" \
    "${ROOTFS_CHROOT}/usr/share/pk-os/wallpaper/pk-wallpaper.png"
  install -D -m 0644 "${REPO_ROOT}/shell/assets/pk-wallpaper-light.png" \
    "${ROOTFS_CHROOT}/usr/share/pk-os/wallpaper/pk-wallpaper-light.png"
  install -D -m 0644 "${REPO_ROOT}/shell/src/compositor/mako.conf" \
    "${ROOTFS_CHROOT}/etc/xdg/mako/config"
  install -D -m 0644 "${REPO_ROOT}/shell/src/compositor/foot.ini" \
    "${ROOTFS_CHROOT}/etc/xdg/foot/foot.ini"

  # Present the unified PK Terminal instead of duplicate raw foot/xterm entries.
  install -D -m 0644 /dev/null "${ROOTFS_CHROOT}/usr/local/share/applications/foot.desktop"
  cat > "${ROOTFS_CHROOT}/usr/local/share/applications/foot.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Foot Terminal (internal)
NoDisplay=true
EOF
  install -D -m 0644 /dev/null "${ROOTFS_CHROOT}/usr/local/share/applications/xterm.desktop"
  cat > "${ROOTFS_CHROOT}/usr/local/share/applications/xterm.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=XTerm (internal)
NoDisplay=true
EOF

  echo "  [OK] Cage default and opt-in Sway session units installed."
fi

# Configure root user with passwordless login for test development
chroot "${ROOTFS_CHROOT}" passwd -d root || true

# Configure unprivileged desktop user 'pkos' for cage Wayland session
if ! chroot "${ROOTFS_CHROOT}" id -u pkos >/dev/null 2>&1; then
  chroot "${ROOTFS_CHROOT}" useradd -m -s /bin/bash -u 1000 -G video,input,render,audio,tty pkos || true
  chroot "${ROOTFS_CHROOT}" passwd -d pkos || true
fi

# Lock empty test-build passwords and keep only narrow session power actions in sudoers.
python3 "${REPO_ROOT}/scripts/guest_security.py" "${ROOTFS_CHROOT}"

if [ "${WITH_GRAPHICAL}" = true ]; then
  mkdir -p "${ROOTFS_CHROOT}/home/pkos/.config/mako" "${ROOTFS_CHROOT}/home/pkos/.config/pk-os"
  cp "${REPO_ROOT}/shell/src/compositor/mako.conf" "${ROOTFS_CHROOT}/home/pkos/.config/mako/config"
  cp "${REPO_ROOT}/shell/src/compositor/sway/wofi.css" "${ROOTFS_CHROOT}/home/pkos/.config/pk-os/wofi.css"
  cat > "${ROOTFS_CHROOT}/home/pkos/.config/pk-os/sway-theme.conf" <<'EOF'
set $pk_bg #0d1115
set $pk_surface #141b20
set $pk_raised #1a2429
set $pk_border #2a373c
set $pk_focus #83e1da
set $pk_text #ecf1ef
set $pk_muted #a4b0b7
set $pk_accent #70d7cf
EOF
  chown -R 1000:1000 "${ROOTFS_CHROOT}/home/pkos/.config"
  chown -R 1000:1000 "${ROOTFS_CHROOT}/home/pkos"
  chmod 0755 "${ROOTFS_CHROOT}/home/pkos"
fi

# Clean apt caches to save image space
chroot "${ROOTFS_CHROOT}" apt-get clean || true
rm -rf "${ROOTFS_CHROOT}/var/lib/apt/lists/"*

echo "  [OK] System configuration applied."

# 6. Artifact Generation
echo "[3/3] Packaging rootfs artifact (${FORMAT})..."

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
MANIFEST_DUMP="${OUTPUT_DIR}/rootfs-manifest-${TIMESTAMP}.txt"
# shellcheck disable=SC2016
chroot "${ROOTFS_CHROOT}" dpkg-query -W -f='${Package}\t${Version}\t${Architecture}\n' > "${MANIFEST_DUMP}"
cp "${MANIFEST_DUMP}" "${OUTPUT_DIR}/rootfs-manifest.latest.txt"

if [ "${FORMAT}" = "tar" ]; then
  OUTPUT_TAR="${OUTPUT_DIR}/pk-os-rootfs-${TIMESTAMP}.tar.zst"
  LATEST_TAR="${OUTPUT_DIR}/pk-os-rootfs.latest.tar.zst"
  
  echo "  * Creating compressed archive: ${OUTPUT_TAR}"
  tar -C "${ROOTFS_CHROOT}" --xattrs --xattrs-include='*' -c . | zstd -T0 -3 > "${OUTPUT_TAR}"
  ln -sf "$(basename "${OUTPUT_TAR}")" "${LATEST_TAR}"
  
  # Checksum
  (cd "${OUTPUT_DIR}" && sha256sum "$(basename "${OUTPUT_TAR}")" >> "SHA256SUMS")
  
  SIZE_MB=$(du -m "${OUTPUT_TAR}" | cut -f1)
  SHA256=$(sha256sum "${OUTPUT_TAR}" | cut -d' ' -f1)
  
  echo ""
  echo "=========================================================="
  echo "          ROOTFS BUILD SUCCESSFUL (Milestone 1A)          "
  echo "=========================================================="
  echo "  * Artifact:   ${OUTPUT_TAR}"
  echo "  * Symlink:    ${LATEST_TAR}"
  echo "  * Size:       ${SIZE_MB} MB"
  echo "  * SHA256:     ${SHA256}"
  echo "  * Manifest:   ${MANIFEST_DUMP}"
  echo "=========================================================="
elif [ "${FORMAT}" = "dir" ]; then
  FINAL_DIR="${OUTPUT_DIR}/rootfs"
  rm -rf "${FINAL_DIR}"
  cp -a --reflink=auto "${ROOTFS_CHROOT}" "${FINAL_DIR}"
  echo "  [OK] Rootfs directory created at: ${FINAL_DIR}"
fi

exit 0
