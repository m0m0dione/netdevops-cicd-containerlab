import json
import subprocess
import pytest

NODES = [
    "clab-leaf-spine-spine1",
    "clab-leaf-spine-spine2",
    "clab-leaf-spine-leaf1",
    "clab-leaf-spine-leaf2",
]


def docker_prefix():
    """Utilise docker directement si autorisé, sinon sudo docker."""
    check = subprocess.run(["docker", "ps"], capture_output=True)
    return ["docker"] if check.returncode == 0 else ["sudo", "docker"]


def run_in_node(node, cmd):
    full_cmd = docker_prefix() + ["exec", node] + cmd
    return subprocess.run(full_cmd, capture_output=True, text=True, check=True)


def extract_peers(bgp_data):
    """Extrait le dictionnaire des voisins BGP quelle que soit la structure JSON FRR."""
    if "peers" in bgp_data:
        return bgp_data["peers"]
    if "ipv4Unicast" in bgp_data and "peers" in bgp_data["ipv4Unicast"]:
        return bgp_data["ipv4Unicast"]["peers"]
    for val in bgp_data.values():
        if isinstance(val, dict) and "peers" in val:
            return val["peers"]
    return {}


@pytest.mark.parametrize("node", NODES)
def test_container_running(node):
    """Vérifie que chaque routeur de la fabric Leaf-Spine est démarré."""
    res = subprocess.run(
        docker_prefix() + ["inspect", "-f", "{{.State.Running}}", node],
        capture_output=True,
        text=True,
        check=True,
    )
    assert res.stdout.strip() == "true", f"Le conteneur {node} n'est pas actif."


@pytest.mark.parametrize("node", NODES)
def test_ebgp_sessions_established(node):
    """Vérifie que toutes les sessions eBGP sont Established et reçoivent des routes."""
    res = run_in_node(node, ["vtysh", "-c", "show bgp ipv4 unicast summary json"])
    bgp_data = json.loads(res.stdout)
    peers = extract_peers(bgp_data)

    assert len(peers) == 2, f"{node} devrait avoir 2 voisins eBGP, trouvé : {len(peers)}"
    for peer_ip, info in peers.items():
        assert info["state"] == "Established", (
            f"Session BGP {node} <-> {peer_ip} non établie (état : {info['state']})"
        )
        assert info["pfxRcd"] >= 1, (
            f"Préfixes insuffisants reçus de {peer_ip} sur {node} ({info['pfxRcd']})"
        )


def test_leaf_to_leaf_connectivity():
    """Vérifie le routage ECMP de bout en bout entre la Loopback de leaf1 et leaf2."""
    res = run_in_node(
        "clab-leaf-spine-leaf1",
        ["ping", "-c", "3", "-W", "2", "-I", "10.255.1.1", "10.255.1.2"],
    )
    assert "0% packet loss" in res.stdout
