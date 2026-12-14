# nfs-dataset

A [CloudLab](https://www.cloudlab.us) profile in which a set of compute nodes
share one or two persistent datasets over NFS.

A dedicated node (`nfs`) maps a CloudLab remote dataset at `/nfs` and exports
it over NFSv4.2 on a private LAN (`nfsLan`); every compute node (`node1` ...
`nodeN`) mounts it at `/nfs`. A second dataset, if you give one, is shared in
the same way at `/nfs2`. Without a dataset, the profile only creates the
compute nodes.

It is derived from the [nfs-dataset](https://github.com/lbstoller/nfs-dataset)
example profile by Leigh Stoller and Mike Hibler.

## Parameters

| Parameter | Default | Description |
|---|---|---|
| Number of compute nodes (`clientCount`) | 1 | NFS clients `node1` ... `nodeN`. |
| OS image (`osImage`) | Ubuntu 24.04 | Ubuntu 24.04 or 22.04, for the NFS server and the compute nodes. |
| Dataset URN (`datasetURN`) | empty | Remote dataset (long-term or short-term) to share. Leave it empty for no NFS server. |
| Dataset access (`datasetMode`) | read-write | `rw`; `ro`, which also works while the dataset is in its grace period; `rwclone`, a writable clone whose changes are lost when the experiment ends. |
| Second dataset URN (`dataset2URN`) | empty | A second remote dataset, shared at `/nfs2`. It needs the first dataset and must be on the same cluster. Leave it empty for a single dataset. |
| Second dataset access (`dataset2Mode`) | read-write | As `datasetMode`, for the second dataset. |
| Compute node type (`phystype`) | any | Hardware type of the compute nodes. Advanced. |
| NFS server node type (`serverType`) | any | Hardware type of the NFS server. Advanced. |
| Local scratch space (`localStorage`) | 0 | GB of ephemeral storage mounted at `/mydata` on each compute node. Advanced. |
| Per-node disk images (`nodeImages`) | none | Disk image URNs (for example snapshots) for `node1`, `node2`, ... in order. Advanced. |
| Cluster (`cluster`) | any | Cluster of all the nodes. With a dataset, leave it empty: the nodes go to the cluster that hosts the dataset (another cluster is an error). Without a dataset, empty means the cluster you pick when you instantiate from the web interface. Advanced. |

## Notes

- A remote dataset lives on one cluster: the profile reads it from the dataset
  URN and binds all the nodes there. This also makes the profile usable
  through the [Portal API](https://gitlab.flux.utah.edu/emulab/portal-api),
  which cannot choose a cluster and puts unbound nodes on its default one.
  Without a dataset, give the cluster with the `cluster` parameter when you
  use the API.
- With two datasets, the NFS server maps each one over a link of its own
  (`dslink` and `dslink2`); the links and the NFS LAN can share one physical
  interface. Both datasets must be on the cluster of the NFS server, and a
  dataset can be mapped read-write by one experiment at a time.
- To copy one dataset into the other, do it on the `nfs` node, where both are
  local file systems (for example `rsync -aHAX /nfs/ /nfs2/`): from a compute
  node every byte would cross NFS twice.
- Only the datasets are persistent. `/mydata` and everything else on the
  nodes is lost when the experiment ends.
- The setup scripts run at every boot and log to `/var/log/nfs-dataset.log`.
  The server starts the NFS service only once the datasets are mounted; the
  clients mount them with `vers=4.2,hard` (plus `nconnect=4` on Linux 5.3 and
  later) and wait up to 15 minutes for the server.
- The exports are in `/etc/exports.d/nfs-dataset.exports` on the server. If
  you take a snapshot of the server, a hook removes the NFS configuration
  from the image; the script recreates it at the next boot.

## Files

- `profile.py`: the geni-lib script that defines the profile.
- `nfs-server.sh`: startup script of the NFS server. It takes the name of the
  LAN and one `DIR MODE` pair per dataset.
- `nfs-client.sh`: startup script of the compute nodes. It takes the name of
  the LAN, the first dataset's `DIR MODE`, the name of the server and one
  `DIR MODE` pair per further dataset.
- `.github/workflows/check.yml`: checks that `profile.py` compiles with
  Python 3 and that the scripts pass `shellcheck`.

To have CloudLab update the profile at every push, add the push URL shown in
the Repository Info panel of the profile page as a webhook of this
repository.
