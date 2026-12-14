"""A set of compute nodes that share one or two persistent CloudLab datasets
over NFS.

A dedicated node (`nfs`) maps a remote dataset (long-term or short-term) at
`/nfs` and exports it over NFSv4.2 on a private LAN; every compute node
(`node1` ... `nodeN`) mounts it at `/nfs`. A second dataset, if you give one,
is shared in the same way at `/nfs2`: for example, to copy one dataset into
the other. Each dataset can be mapped read-write, read-only (this also works
while the dataset is in its grace period) or as a writable clone whose
changes are discarded when the experiment ends. Without a dataset, the
profile only creates the compute nodes, connected by a LAN when there are at
least two of them.

All the nodes are placed on the cluster that hosts the dataset (or, without a
dataset, on the cluster chosen with the Cluster parameter, if any), so the
profile can also be instantiated through the Portal API, which cannot choose
a cluster. The two datasets must be on the same cluster.

Instructions:
The dataset is mounted at `/nfs` on all nodes, and the second dataset, if
any, at `/nfs2`. If you asked for local scratch space, it is mounted at
`/mydata` on each compute node. The setup scripts run at every boot and log
to `/var/log/nfs-dataset.log`.

To copy one dataset into the other, do it on the `nfs` node, where both are
local file systems: from a compute node every byte would cross NFS twice.

Only the datasets are persistent: `/mydata` and everything else on the nodes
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
NFS_DIR2 = "/nfs2"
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

# Clusters on which the nodes can be placed (component manager URNs). The web
# interface asks for a cluster when the nodes are not bound to one; the Portal
# API does not, and puts them on its default cluster. With a dataset, the
# nodes are bound to the cluster that hosts it; without, to the one chosen
# here, if any.
CLUSTERS = [
    ("", "Any (with a dataset, the cluster that hosts it)"),
    ("urn:publicid:IDN+utah.cloudlab.us+authority+cm", "Utah"),
    ("urn:publicid:IDN+wisc.cloudlab.us+authority+cm", "Wisconsin"),
    ("urn:publicid:IDN+clemson.cloudlab.us+authority+cm", "Clemson"),
    ("urn:publicid:IDN+cloudlab.umass.edu+authority+cm", "Massachusetts"),
    ("urn:publicid:IDN+emulab.net+authority+cm", "Emulab"),
    ("urn:publicid:IDN+apt.emulab.net+authority+cm", "APT"),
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
    "dataset2URN", "Second dataset URN",
    portal.ParameterType.STRING, "",
    longDescription="URN of a second remote dataset, shared at /nfs2 like "
    "the first one at /nfs: for example, to copy one dataset into the "
    "other. It needs the first dataset and must be on the same cluster. "
    "Leave it empty for a single dataset.")

pc.defineParameter(
    "dataset2Mode", "Second dataset access",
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

pc.defineParameter(
    "cluster", "Cluster",
    portal.ParameterType.STRING, CLUSTERS[0], CLUSTERS,
    longDescription="Cluster on which to place the nodes. With a dataset, "
    "leave it empty: the nodes go to the cluster that hosts the dataset. "
    "Without a dataset, leave it empty to choose the cluster when you "
    "instantiate the profile from the web interface; through the Portal "
    "API, which cannot choose, choose it here.",
    advanced=True)

params = pc.bindParameters()


def datasetCluster(urn):
    """The component manager URN of the cluster that hosts a dataset.

    In a dataset URN such as
    urn:publicid:IDN+wisc.cloudlab.us:myproject-pg0+stdataset+mydata
    the authority, between the first two "+", starts with the domain of the
    cluster. Returns "" if the URN does not have this form.
    """
    parts = urn.split("+")
    if len(parts) != 4:
        return ""
    domain = parts[1].split(":")[0]
    if not domain:
        return ""
    return "urn:publicid:IDN+%s+authority+cm" % domain


dataset = params.datasetURN.strip()
dataset2 = params.dataset2URN.strip()
phystype = params.phystype.strip()
serverType = params.serverType.strip()
nodeImages = [(item.get("image") or "").strip() for item in params.nodeImages]
cluster = params.cluster.strip()
datasetCM = datasetCluster(dataset) if dataset else ""
dataset2CM = datasetCluster(dataset2) if dataset2 else ""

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
elif dataset and not datasetCM:
    pc.reportError(portal.ParameterError(
        "Cannot tell from this URN which cluster hosts the dataset (expected "
        "urn:publicid:IDN+<cluster>:<project>+<type>+<name>).",
        ["datasetURN"]))
if cluster not in [urn for urn, _ in CLUSTERS]:
    pc.reportError(portal.ParameterError(
        "Unknown cluster.", ["cluster"]))
elif cluster and datasetCM and cluster != datasetCM:
    pc.reportError(portal.ParameterError(
        "The dataset is on another cluster (%s): leave the cluster empty or "
        "choose that one." % datasetCM, ["cluster", "datasetURN"]))
if params.datasetMode not in [mode for mode, _ in DATASET_MODES]:
    pc.reportError(portal.ParameterError(
        "Unknown dataset access mode.", ["datasetMode"]))
if dataset2 and not dataset:
    pc.reportError(portal.ParameterError(
        "The second dataset needs the first one: with a single dataset, "
        "give it as the Dataset URN.", ["dataset2URN", "datasetURN"]))
elif dataset2 and not dataset2.startswith("urn:publicid:IDN+"):
    pc.reportError(portal.ParameterError(
        "This is not a dataset URN (it should start with urn:publicid:IDN+).",
        ["dataset2URN"]))
elif dataset2 and not dataset2CM:
    pc.reportError(portal.ParameterError(
        "Cannot tell from this URN which cluster hosts the dataset (expected "
        "urn:publicid:IDN+<cluster>:<project>+<type>+<name>).",
        ["dataset2URN"]))
elif dataset2 and dataset2 == dataset:
    pc.reportError(portal.ParameterError(
        "The second dataset is the same as the first.",
        ["dataset2URN", "datasetURN"]))
elif dataset2 and datasetCM and dataset2CM != datasetCM:
    pc.reportError(portal.ParameterError(
        "The two datasets are on different clusters (%s and %s): the NFS "
        "server can only map datasets of its own cluster."
        % (datasetCM, dataset2CM), ["dataset2URN", "datasetURN"]))
if params.dataset2Mode not in [mode for mode, _ in DATASET_MODES]:
    pc.reportError(portal.ParameterError(
        "Unknown dataset access mode.", ["dataset2Mode"]))
if len(nodeImages) > params.clientCount:
    pc.reportError(portal.ParameterError(
        "There are more per-node images than compute nodes.",
        ["nodeImages", "clientCount"]))
pc.verifyParameters()


def startup(script, *args):
    """A startup service that runs a script of this repository as root."""
    command = "sudo /bin/bash %s/%s %s" % (REPO_DIR, script, " ".join(args))
    return pg.Execute(shell="sh", command=command)


# The cluster of all the nodes: the chosen one, otherwise the dataset's.
nodesCM = cluster or datasetCM


def place(node):
    """Bind a node to the cluster of the experiment, if there is one."""
    if nodesCM:
        node.component_manager_id = nodesCM


# The datasets to share: mount point, URN and access mode of each. The
# setup scripts get the mount points and the modes as arguments.
datasets = []
if dataset:
    datasets.append((NFS_DIR, dataset, params.datasetMode))
if dataset and dataset2:
    datasets.append((NFS_DIR2, dataset2, params.dataset2Mode))
shares = []
for directory, _, mode in datasets:
    shares += [directory, mode]

# The NFS LAN connects the NFS server (if any) and the compute nodes, and a
# LAN needs at least two members. It is created after the nodes, which
# avoids a portal bug with multi-cluster experiments.
useLan = params.clientCount + (1 if dataset else 0) >= 2
lanInterfaces = []

if dataset:
    # The NFS server.
    nfsServer = request.RawPC(NFS_SERVER)
    place(nfsServer)
    nfsServer.disk_image = params.osImage
    if serverType:
        nfsServer.hardware_type = serverType
    if useLan:
        lanInterfaces.append(nfsServer.addInterface())
    nfsServer.addService(startup("nfs-server.sh", NFS_LAN, *shares))

    # The first dataset is "dsnode" on "dslink", as it has always been; the
    # second is "dsnode2" on "dslink2".
    for number, (directory, urn, mode) in enumerate(datasets, 1):
        suffix = "" if number == 1 else str(number)

        # Special node that represents the iSCSI device holding the dataset.
        dsnode = request.RemoteBlockstore("dsnode" + suffix, directory)
        place(dsnode)
        dsnode.dataset = urn
        dsnode.readonly = mode == "ro"
        dsnode.rwclone = mode == "rwclone"

        # Link between the NFS server and the dataset, on an interface of
        # its own and with the attributes that links to remote datasets
        # require: with them, the links and the NFS LAN can share one
        # physical interface.
        dslink = request.Link("dslink" + suffix)
        dslink.addInterface(dsnode.interface)
        dslink.addInterface(nfsServer.addInterface())
        dslink.best_effort = True
        dslink.vlan_tagging = True
        dslink.link_multiplexing = True

# The compute nodes, which are the NFS clients.
for i in range(1, params.clientCount + 1):
    node = request.RawPC("node%d" % i)
    place(node)
    customImage = nodeImages[i - 1] if i <= len(nodeImages) else ""
    node.disk_image = customImage or params.osImage
    if phystype:
        node.hardware_type = phystype
    if useLan:
        lanInterfaces.append(node.addInterface())
    if dataset:
        # The first dataset and the server, then any further dataset.
        node.addService(startup("nfs-client.sh", NFS_LAN, NFS_DIR,
                                params.datasetMode, NFS_SERVER, *shares[2:]))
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
