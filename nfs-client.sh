#!/bin/bash
#
# Mount over NFSv4.2 the dataset exported by nfs-server.sh.
#
# Usage: nfs-client.sh [LAN [DIR [MODE [SERVER]]]]
#   LAN     name of the NFS LAN in profile.py               (default: nfsLan)
#   DIR     exported directory, also the local mount point  (default: /nfs)
#   MODE    dataset access mode: rw, ro or rwclone          (default: rw)
#   SERVER  name of the NFS server node                     (default: nfs)
#
# profile.py runs this script as root at every boot, as a startup service.
# The mount is not in /etc/fstab because at boot time the experiment LAN is
# not configured yet, while startup services run after the Emulab boot
# scripts. The script returns only when the dataset is mounted (or, with an
# error, after a timeout), so that later startup scripts can rely on it.
#
# Derived from the nfs-dataset example profile by Leigh Stoller and Mike
# Hibler (https://github.com/lbstoller/nfs-dataset), in turn derived from
# Jonathan Ellithorpe's CloudLab profile
# (https://github.com/jdellithorpe/cloudlab-generic-profile).

set -u

NFSLAN=${1:-nfsLan}
NFSDIR=${2:-/nfs}
MODE=${3:-rw}
SERVER=${4:-nfs}

LOGFILE=/var/log/nfs-dataset.log
# How long to keep trying to mount the dataset, in seconds.
WAIT_SECS=${WAIT_SECS:-900}

# Keep a copy of the output on the node.
exec > >(tee -a "$LOGFILE") 2>&1

log() { echo "$(date '+%F %T') nfs-client: $*"; }
die() { log "ERROR: $*"; exit 1; }

case "$MODE" in
    rw|rwclone) ACCESS=rw ;;
    ro)         ACCESS=ro ;;
    *)          die "unknown dataset access mode '$MODE' (use rw, ro or rwclone)" ;;
esac

# Mount options. Neither "sync", which makes every write synchronous, nor
# "intr", which Linux ignores since 2.6.25.
OPTS="$ACCESS,vers=4.2,hard"
# Several TCP connections to the server, on Linux 5.3 and later (older
# kernels, e.g. in old custom images, refuse the option).
kernel=$(uname -r | cut -d- -f1)
if [ "$(printf '%s\n' 5.3 "$kernel" | sort -V | head -n 1)" = "5.3" ]; then
    OPTS="$OPTS,nconnect=4"
fi

# The server's name on the NFS LAN, which Emulab adds to /etc/hosts.
NFSSERVER="$SERVER-$NFSLAN"
awk -v name="$NFSSERVER" '
    $1 !~ /^#/ {
        for (i = 2; i <= NF; i++)
            if (tolower($i) == tolower(name)) { found = 1; exit }
    }
    END { exit !found }' /etc/hosts || die "$NFSSERVER is not in /etc/hosts"

if ! dpkg -s nfs-common >/dev/null 2>&1; then
    log "installing nfs-common"
    export DEBIAN_FRONTEND=noninteractive
    apt-get -q update || log "apt-get update failed, trying to install anyway"
    apt-get -q -y -o DPkg::Lock::Timeout=300 install nfs-common ||
        die "cannot install nfs-common"
fi

mkdir -p "$NFSDIR"
if mountpoint -q "$NFSDIR"; then
    log "$NFSDIR is already mounted"
    exit 0
fi

# The server may still be starting: retry until the deadline. With retry=0
# each attempt fails fast instead of retrying for two minutes by itself.
log "mounting $NFSSERVER:$NFSDIR on $NFSDIR ($OPTS)"
deadline=$((SECONDS + WAIT_SECS))
until timeout -k 10 120 mount -t nfs -o "$OPTS,retry=0" "$NFSSERVER:$NFSDIR" "$NFSDIR"; do
    [ "$SECONDS" -lt "$deadline" ] ||
        die "cannot mount $NFSSERVER:$NFSDIR after $WAIT_SECS seconds"
    log "the NFS server is not ready yet, retrying in 10 seconds"
    sleep 10
done
log "mounted $(findmnt -n -o SOURCE,FSTYPE,OPTIONS "$NFSDIR")"
exit 0
