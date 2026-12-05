"""A set of compute nodes that share a persistent CloudLab dataset over NFS.

A dedicated node (`nfs`) maps a remote dataset (long-term or short-term) at
`/nfs` and exports it over NFSv4.2 on a private LAN; every compute node
(`node1` ... `nodeN`) mounts it at `/nfs`. The dataset can be mapped
read-write, read-only (this also works while the dataset is in its grace
period) or as a writable clone whose changes are discarded when the
experiment ends. Without a dataset, the profile only creates the compute
nodes, connected by a LAN when there are at least two of them.

Instructions:
The dataset is mounted at `/nfs` on all nodes. If you asked for local scratch
space, it is mounted at `/mydata` on each compute node. The setup scripts run
at every boot and log to `/var/log/nfs-dataset.log`.

Only the dataset is persistent: `/mydata` and everything else on the nodes
is lost when the experiment ends.
"""

# Import the Portal object.
import geni.portal as portal
# Import the ProtoGENI library.
import geni.rspec.pg as pg
# Import the Emulab specific extensions (remote datasets, link options).
import geni.rspec.emulab as emulab  # noqa: F401

# Names and paths shared with the setup scripts, which get them as arguments.
NFS_SERVER = "nfs"
NFS_LAN = "nfsLan"
NFS_DIR = "/nfs"
SCRATCH_DIR = "/mydata"
REPO_DIR = "/local/repository"

IMAGES = [
    ("urn:publicid:IDN+emulab.net+image+emulab-ops//UBUNTU24-64-STD", "Ubuntu 24.04"),
    ("urn:publicid:IDN+emulab.net+image+emulab-ops//UBUNTU22-64-STD", "Ubuntu 22.04"),
]

DATASET_MODES = [
    ("rw", "Read-write"),
    ("ro", "Read-only (also works during the dataset grace period)"),
    ("rwclone", "Writable clone (changes are lost when the experiment ends)"),
]

pc = portal.Context()
request = pc.makeRequestRSpec()

pc.defineParameter(
    "clientCount", "Number of compute nodes",
    portal.ParameterType.INTEGER, 1)

pc.defineParameter(
    "osImage", "OS image",
    portal.ParameterType.IMAGE, IMAGES[0], IMAGES,
    longDescription="Disk image of the NFS server and, unless you give "
    "per-node images below, of the compute nodes.")

pc.defineParameter(
    "datasetURN", "Dataset URN",
    portal.ParameterType.STRING, "",
    longDescription="URN of the remote dataset to share, for example "
    "urn:publicid:IDN+utah.cloudlab.us:myproject-pg0+ltdataset+mydata. "
    "Instantiate the profile on the cluster that hosts the dataset. "
    "Leave it empty to get only the compute nodes, without an NFS server.")

pc.defineParameter(
    "datasetMode", "Dataset access",
    portal.ParameterType.STRING, DATASET_MODES[0], DATASET_MODES)

pc.defineParameter(
    "phystype", "Compute node type",
    portal.ParameterType.STRING, "",
    longDescription="Hardware type of the compute nodes (for example "
    "c6525-25g). Leave it empty to let the resource mapper choose.",
    advanced=True)

pc.defineParameter(
    "serverType", "NFS server node type",
    portal.ParameterType.STRING, "",
    longDescription="Hardware type of the NFS server. Leave it empty to let "
    "the resource mapper choose.",
    advanced=True)

pc.defineParameter(
    "localStorage", "Local scratch space per compute node (GB)",
    portal.ParameterType.INTEGER, 0,
    longDescription="Size of an ephemeral file system mounted at /mydata on "
    "each compute node; 0 for none.",
    advanced=True)

pc.defineStructParameter(
    "nodeImages", "Per-node disk images", [],
    multiValue=True, itemDefaultValue={}, min=0, max=None,
    members=[
        portal.Parameter(
            "image", "Disk image URN", portal.ParameterType.STRING, ""),
    ],
    longDescription="Optional disk image URNs (for example snapshots) for "
    "node1, node2, ... in this order. Empty entries, and nodes without an "
    "entry, use the OS image above.",
    advanced=True)

params = pc.bindParameters()

dataset = params.datasetURN.strip()
phystype = params.phystype.strip()
serverType = params.serverType.strip()
nodeImages = [(item.get("image") or "").strip() for item in params.nodeImages]

if params.clientCount < 1:
    pc.reportError(portal.ParameterError(
        "You need at least one compute node.", ["clientCount"]))
if params.localStorage < 0:
    pc.reportError(portal.ParameterError(
        "The scratch space cannot be negative.", ["localStorage"]))
if dataset and not dataset.startswith("urn:publicid:IDN+"):
    pc.reportError(portal.ParameterError(
        "This is not a dataset URN (it should start with urn:publicid:IDN+).",
        ["datasetURN"]))
if params.datasetMode not in [mode for mode, _ in DATASET_MODES]:
    pc.reportError(portal.ParameterError(
        "Unknown dataset access mode.", ["datasetMode"]))
if len(nodeImages) > params.clientCount:
    pc.reportError(portal.ParameterError(
        "There are more per-node images than compute nodes.",
        ["nodeImages", "clientCount"]))
pc.verifyParameters()


def startup(script, *args):
    """A startup service that runs a script of this repository as root."""
    command = "sudo /bin/bash %s/%s %s" % (REPO_DIR, script, " ".join(args))
    return pg.Execute(shell="sh", command=command)


# The NFS LAN connects the NFS server (if any) and the compute nodes, and a
# LAN needs at least two members. It is created after the nodes, which
# avoids a portal bug with multi-cluster experiments.
useLan = params.clientCount + (1 if dataset else 0) >= 2
lanInterfaces = []

if dataset:
    # The NFS server.
    nfsServer = request.RawPC(NFS_SERVER)
    nfsServer.disk_image = params.osImage
    if serverType:
        nfsServer.hardware_type = serverType
    if useLan:
        lanInterfaces.append(nfsServer.addInterface())
    nfsServer.addService(startup("nfs-server.sh", NFS_LAN, NFS_DIR,
                                 params.datasetMode))

    # Special node that represents the iSCSI device holding the dataset.
    dsnode = request.RemoteBlockstore("dsnode", NFS_DIR)
    dsnode.dataset = dataset
    dsnode.readonly = params.datasetMode == "ro"
    dsnode.rwclone = params.datasetMode == "rwclone"

    # Link between the NFS server and the dataset, with the attributes
    # that links to remote datasets require.
    dslink = request.Link("dslink")
    dslink.addInterface(dsnode.interface)
    dslink.addInterface(nfsServer.addInterface())
    dslink.best_effort = True
    dslink.vlan_tagging = True
    dslink.link_multiplexing = True

# The compute nodes, which are the NFS clients.
for i in range(1, params.clientCount + 1):
    node = request.RawPC("node%d" % i)
    customImage = nodeImages[i - 1] if i <= len(nodeImages) else ""
    node.disk_image = customImage or params.osImage
    if phystype:
        node.hardware_type = phystype
    if useLan:
        lanInterfaces.append(node.addInterface())
    if dataset:
        node.addService(startup("nfs-client.sh", NFS_LAN, NFS_DIR,
                                params.datasetMode, NFS_SERVER))
    if params.localStorage > 0:
        bs = node.Blockstore("node%d-bs" % i, SCRATCH_DIR)
        bs.size = "%dGB" % params.localStorage

if useLan:
    nfsLan = request.LAN(NFS_LAN)
    nfsLan.best_effort = True
    nfsLan.vlan_tagging = True
    nfsLan.link_multiplexing = True
    for iface in lanInterfaces:
        nfsLan.addInterface(iface)

# Print the RSpec to the enclosing page.
pc.printRequestRSpec(request)
