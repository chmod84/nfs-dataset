#!/bin/bash
#
# Export a CloudLab dataset over NFSv4.2 to the nodes on the NFS LAN.
#
# Usage: nfs-server.sh [LAN [DIR [MODE]]]
#   LAN   name of the NFS LAN in profile.py              (default: nfsLan)
#   DIR   mount point of the dataset, which is exported  (default: /nfs)
#   MODE  dataset access mode: rw, ro or rwclone         (default: rw)
#
# profile.py runs this script as root at every boot, as a startup service.
# Startup services run at the end of the Emulab boot scripts, when the
# experiment LAN is configured and the dataset is mounted. This is why the
# script, not systemd, starts the NFS server: at boot time systemd would
# start it before the dataset is mounted, and the server could export the
# empty mount point.
#
# Derived from the nfs-dataset example profile by Leigh Stoller and Mike
# Hibler (https://github.com/lbstoller/nfs-dataset), in turn derived from
# Jonathan Ellithorpe's CloudLab profile
# (https://github.com/jdellithorpe/cloudlab-generic-profile).

# Emulab paths (BINDIR), read before "set -u" in case they use unset variables.
if [ -r /etc/emulab/paths.sh ]; then
    # shellcheck source=/dev/null
    . /etc/emulab/paths.sh
fi

set -u

NFSLAN=${1:-nfsLan}
NFSDIR=${2:-/nfs}
MODE=${3:-rw}

LOGFILE=/var/log/nfs-dataset.log
EXPORTS_FILE=/etc/exports.d/nfs-dataset.exports
NFSCONF_FILE=/etc/nfs.conf.d/nfs-dataset.conf
NFSD_THREADS=32
# Hook that Emulab runs before taking an image snapshot.
HOOK="${BINDIR:-/usr/local/etc/emulab}/prepare.pre.d/nfs-server.sh"
# How long to wait for the dataset to be mounted, in seconds.
WAIT_SECS=${WAIT_SECS:-600}

# Keep a copy of the output on the node.
exec > >(tee -a "$LOGFILE") 2>&1

log() { echo "$(date '+%F %T') nfs-server: $*"; }
die() { log "ERROR: $*"; exit 1; }

case "$MODE" in
    rw|rwclone) ACCESS=rw ;;
    ro)         ACCESS=ro ;;
    *)          die "unknown dataset access mode '$MODE' (use rw, ro or rwclone)" ;;
esac

# Our address on the NFS LAN: Emulab adds "<host>-<lan>" to /etc/hosts.
NAME="$(hostname -s)-$NFSLAN"
NFSIP=$(awk -v name="$NAME" '
    $1 !~ /^#/ {
        for (i = 2; i <= NF; i++)
            if (tolower($i) == tolower(name)) { print $1; exit }
    }' /etc/hosts)
[ -n "$NFSIP" ] || die "$NAME is not in /etc/hosts"

# The LAN subnet, from the route of the interface that has our address.
NFSNET=$(ip -4 route show proto kernel scope link | awk -v ip="$NFSIP" '
    {
        for (i = 1; i < NF; i++)
            if ($i == "src" && $(i + 1) == ip) { print $1; exit }
    }')
if [ -z "$NFSNET" ]; then
    NFSNET=$(echo "$NFSIP" | awk -F. '{ printf "%s.%s.%s.0/24", $1, $2, $3 }')
    log "no route found for $NFSIP, assuming the subnet is $NFSNET"
fi

# The dataset should already be mounted, but wait for it to be sure.
deadline=$((SECONDS + WAIT_SECS))
until mountpoint -q "$NFSDIR"; do
    [ "$SECONDS" -lt "$deadline" ] ||
        die "the dataset is not mounted on $NFSDIR after $WAIT_SECS seconds"
    log "waiting for the dataset to be mounted on $NFSDIR"
    sleep 5
done

# Write the configuration before installing the server, so that its first
# start already uses it: more nfsd threads than the default 8, and the
# export. No fsid=0: with NFSv4 the clients mount the same path that the
# server exports.
mkdir -p "$(dirname "$NFSCONF_FILE")" "$(dirname "$EXPORTS_FILE")"
cat > "$NFSCONF_FILE" <<EOF
# Written by nfs-server.sh (nfs-dataset profile) at every boot.
[nfsd]
threads=$NFSD_THREADS
EOF
cat > "$EXPORTS_FILE" <<EOF
# Written by nfs-server.sh (nfs-dataset profile) at every boot.
$NFSDIR $NFSNET($ACCESS,sync,no_subtree_check,no_root_squash)
EOF

if ! dpkg -s nfs-kernel-server >/dev/null 2>&1; then
    log "installing nfs-kernel-server"
    export DEBIAN_FRONTEND=noninteractive
    apt-get -q update || log "apt-get update failed, trying to install anyway"
    apt-get -q -y -o DPkg::Lock::Timeout=300 install nfs-kernel-server ||
        die "cannot install nfs-kernel-server"
fi

# Do not let systemd start the server at boot (see the top of this file).
systemctl disable --quiet nfs-server.service

# Before an image snapshot, remove our configuration (this script recreates
# it at every boot) and the hook itself.
if [ -d "$(dirname "$HOOK")" ]; then
    cat > "$HOOK" <<EOF
#!/bin/sh
rm -f $EXPORTS_FILE $NFSCONF_FILE $HOOK
exit 0
EOF
    chmod +x "$HOOK"
fi

log "exporting $NFSDIR to $NFSNET ($ACCESS)"
if systemctl is-active --quiet nfs-server.service; then
    # Reload rather than restart: a restart starts a new NFSv4 grace period.
    systemctl reload nfs-server.service
else
    systemctl start nfs-server.service || die "cannot start the NFS server"
fi
# Re-export everything and flush the kernel export cache, in case the
# server was already running before the dataset was mounted.
exportfs -ra || die "exportfs failed"
exportfs -f
exportfs -v
log "NFS versions: $(cat /proc/fs/nfsd/versions 2>/dev/null)"
log "NFS server ready on $NFSIP"
exit 0
