import logging
import time
import pytest
from urllib.parse import urlparse
import os
import json
import ipaddress
import re
from typing import Iterable, List, Dict, Union
import random
from jinja2 import Environment, FileSystemLoader

import ptf.testutils as testutils
import ptf.packet as packet
import ptf.mask as mask
from tests.common.helpers.assertions import pytest_assert
from tests.common.utilities import find_duthost_on_role, wait_until
from tests.common.connections.console_host import ConsoleHost
from tests.common.platform.device_utils import list_dut_fanout_connections
from tests.common.fixtures.conn_graph_facts import get_graph_facts

def _breakout_modes(info):
    """
        Return {channel count: breakout mode string} from one entry of 'show interfaces breakout', for example
        {1: '1x800G[400G,200G,100G]', 2: '2x400G[200G,100G,50G]', 4: '4x200G[100G,25G]', ...}
    """
    modes = {}
    for mode in info.get("breakout_modes", {}):
        match = re.match(r"(\d+)x\d+G", mode)
        if match:
            modes.setdefault(int(match.group(1)), mode)
    return modes

pytest_plugins = ('tests.common.plugins.ptfadapter',
                  'tests.common.plugins.ansible_fixtures')

DEVICE_PORT_VLANS = 'device_port_vlans'
DEFAULT_TMOUT = "900"
SET_TMOUT = "10"

def remove_portchannel_config(asichost, portchannel, member, ip_cidr):
    """
        Remove the configuration below the PortChannel (member and IP address).
        The PortChannel itself is kept.
    """
    asichost.config_portchannel_member(portchannel, member, "del")
    asichost.config_ip_intf(portchannel, ip_cidr, "remove")
    restore_key = (id(asichost), portchannel, member, ip_cidr)
    if not any(
        (id(record["asichost"]), record["portchannel"], record["member"], record["ip_cidr"])
        == restore_key
        for record in pc_restore
    ):
        pc_restore.append({
            "asichost": asichost,
            "portchannel": portchannel,
            "member": member,
            "ip_cidr": ip_cidr,
        })
    if not wait_until(30, 5, 5, lambda: not asichost.get_portchannel_members(portchannel)):
        pytest.fail("Portchannel members are not removed from {}".format(portchannel))

def restore_portchannel_config():
    """
        Restore the PortChannel IP address and member removed by remove_portchannel_config.
    """
    if not pc_restore:
        return
    for restore in pc_restore:
        asichost = restore["asichost"]
        portchannel = restore["portchannel"]
        member = restore["member"]
        ip_cidr = restore["ip_cidr"]

        asichost.config_ip_intf(portchannel, ip_cidr, "add")
        asichost.config_portchannel_member(portchannel, member, "add")

        pytest_assert(
            wait_until(
                30,
                5,
                5,
                lambda asichost=asichost, portchannel=portchannel, member=member:
                    member in get_normalized_portchannel_members(asichost, portchannel),
            ),
            "PortChannel member {} was not restored to {}".format(member, portchannel),
        )
        logger.info("Restored PortChannel member %s to %s with IP %s",
                        member, portchannel, ip_cidr)

    pc_restore.clear()


def ping_validataion(output, vCSRduration):
    print(output)
    lines = output.get("stdout", "").splitlines()
    try:
        pingfailcnt = 0
        passcnt = 0
        errormsg = ""
        print("output " + str(output))
        data = ''
        for line in lines:
            line = line.strip()
            data = data + line
            print(line)
            if re.match(r"Request\s+timed\s+out", line):
                pingfailcnt +=1
                errormsg += line + "\n"
            elif re.match(r"Destination\s+host\s+unreachable", line):
                pingfailcnt +=1
                errormsg += line + "\n"
            elif re.search(r"bytes from", line):
                passcnt += 1
            elif re.match(r"TTL\s+expired\s+in\s+transit", line):
                pingfailcnt +=1
                errormsg += line + "\n"
            elif re.match(r"ICMP\s+host\s+unreachable\s+from\s+gateway", line):
                pingfailcnt += 1
                errormsg += line + "\n"
            elif re.match(r"no\s+reply\s+from\s+destination", line):
                pingfailcnt += 1
                errormsg += line + "\n"
            elif re.match(r"General\s+failure", line):
                pingfailcnt += 1
                errormsg += line + "\n"
            elif re.match(r"connect:\s+Network\s+is\s+unreachable", line):
                pingfailcnt += 1
                errormsg += line + "\n"
        passpercentage = (passcnt * 100) / int(vCSRduration)
        if passpercentage >= 50:
            return True
        return False
    except (IndexError, Exception) as error_message:
        print(error_message)
        return False

def find_interface_supported_channel(dut, transceiver_info):
    hex_values = re.findall(r'Host Assign \((0x[0-9a-fA-F]+)\)', transceiver_info)
    logger.info(f"manojr hex_values: {hex_values}")

    unique_vals = list(dict.fromkeys(hex_values))
    ones_list = [ format(int(x, 16), '08b').count('1') for x in unique_vals ]
    support_channelization = sorted(ones_list)

    logger.info(f"manojr unique_vals: {unique_vals}")
    logger.info(f"manojr support_channelization: {support_channelization}")

    return support_channelization

def get_up_mgmt_interfaces(duthost):
    """
        Return list of management interfaces that are admin-up and oper-up.

        Uses:
            - duthost.get_running_config_facts() to read MGMT_INTERFACE / MGMT_PORT
            - duthost.interface_facts(up_ports=...) to determine oper/link status

        Returns: list of interface names (e.g. ["eth0"])
    """

    cfg_facts = duthost.get_running_config_facts()
    up_ports = [p for p, v in list(cfg_facts['PORT'].items()) if v.get('admin_status', None) == 'up']
    logging.info(f"up_ports manojr {up_ports}")
    up_ports = sorted(
            up_ports,
            key=lambda x: int(x.replace("Ethernet", ""))
    )
    return up_ports


def detect_port_density(device):
    """
        Detect whether a device uses QD or OD port density based on hwsku.
        Returns PORT_DENSITY_QD or PORT_DENSITY_OD.
    """
    hwsku = ""
    try:
        if hasattr(device, 'facts'):
            hwsku = device.facts.get('hwsku', '') or device.facts.get('platform', '') or ''
        if not hwsku and hasattr(device, 'host') and hasattr(device.host, 'facts'):
            hwsku = device.host.facts.get('hwsku', '') or ''
    except Exception:
        pass

    if '-QD' in hwsku.upper() or hwsku.upper().endswith('QD'):
        logger.info("Detected QD port density for hwsku: %s", hwsku)
        return PORT_DENSITY_QD
    logger.info("Detected OD port density for hwsku: %s", hwsku)
    return PORT_DENSITY_OD

def _step_for_count(count: int) -> Union[int, None]:
    """
        Interface number step between the channelized sub-ports of the DUT port under test
        (lanes / channels). None when the lanes do not split evenly (for example 3x or 6x).
    """
    lanes = [lane for lane in dut_breakout_info.get("lanes", "").split(",") if lane]
    count = int(count)
    return len(lanes) // count if lanes and len(lanes) % count == 0 else None

def _cli_count_for_sonic(count: int) -> Union[str, None]:
    """Entire breakout mode string of the DUT port, for example '2x400G[200G,100G,50G]'."""
    return dut_breakout.get(int(count))

def _cli_count_for_fanout(count: int) -> Union[str, None]:
    """Entire breakout mode string of the SONiC fanout port, for example '4x200G[100G]'."""
    return fanout_breakout.get(int(count))

def get_common_breakout_modes(supported_channels):
    """
        Return the channel counts (excluding 1x) supported by the DUT port and, for a SONiC fanout,
        by the fanout port, that also have a fixed sub-port step.
    """
    ### Entire strings of each device, kept separately: {count: '2x400G[200G,100G,50G]'}
    dut_modes = _breakout_modes(dut_breakout_info)
    fanout_modes = _breakout_modes(fanout_breakout_info)
    ### Compare only the part before '[' ('2x400G'), the bracket part differs between DUT and fanout
    dut_bases = {mode.split("[")[0] for mode in dut_modes.values()}
    fanout_bases = {mode.split("[")[0] for mode in fanout_modes.values()}
    common = dut_bases & fanout_bases if fanout_modes else dut_bases
    result = sorted(ch for ch in supported_channels
                    if ch != 1 and ch in dut_modes and dut_modes[ch].split("[")[0] in common
                    and _step_for_count(ch))
    ### Entire strings of the common modes, ready to use for the DUT breakout and the fanout breakout
    fanout_by_base = {mode.split("[")[0]: mode for mode in fanout_modes.values()}
    dut_breakout.clear()
    dut_breakout.update({ch: dut_modes[ch] for ch in result})
    fanout_breakout.clear()
    fanout_breakout.update({ch: fanout_by_base[dut_modes[ch].split("[")[0]] for ch in result if fanout_modes})
    logger.info("dut_breakout: %s", dut_breakout)
    logger.info("fanout_breakout: %s", fanout_breakout)
    logger.info("Common breakout modes: supported=%s common=%s => %s", supported_channels, sorted(common), result)
    return result

def get_normalized_portchannel_members(asichost, portchannel):
    """Return PortChannel member names without SONiC status suffixes such as (S)/(D)."""
    members = asichost.get_portchannel_members(portchannel)
    normalized = [re.sub(r"\([^)]*\)$", "", member) for member in members]
    logger.info("Normalized PortChannel %s members: %s", portchannel, normalized)
    return normalized

def verify_breakout_interface(duthost, dut_port, fanout, fanout_port, counts, vlan_ids, ipv4_local_addrs, force=True
    dut_port1=dut_port
    fanout.assign_vlan_switching(fanout_port, counts)
    step = _CHANNEL_STEP_MAP[dut_density].get(int(counts))
    for i in range(counts):
        duthost.shell(f"config interface startup {dut_port1}")
        num = int(dut_port1.replace("Ethernet", ""))
        dut_port1 = f"Ethernet{num + step}"

def get_ip_address(dut, selected_ports, up_ports):
    data = dut.get_running_config_facts()['BGP_NEIGHBOR']
    logger.info("get_running_config_facts **** : %s", data)

    ipv4_local_addrs = []
    ipv6_local_addrs = []
    ipv4_neighbor = []
    ipv6_neighbor = []
    local_addrs = [v['local_addr'] for v in data.values()]
    for neighbor, details in data.items():
        logger.info("get_running_config_facts neighbor : %s", neighbor)
        logger.info("get_running_config_facts details : %s", details)
        ip = ipaddress.ip_address(neighbor)
        if ip.version == 4:
            ipv4_local_addrs.append(details['local_addr'])
            ipv4_neighbor.append(neighbor)
        else:
            ipv6_local_addrs.append(details['local_addr'])
            ipv6_neighbor.append(neighbor)

    ipv4_local_addrs = sorted(ipv4_local_addrs, key=lambda x: ipaddress.ip_address(x))
    ipv6_local_addrs = sorted(ipv6_local_addrs, key=lambda x: ipaddress.ip_address(x))
    ipv4_neighbor = sorted(ipv4_neighbor, key=lambda x: ipaddress.ip_address(x))
    ipv6_neighbor = sorted(ipv6_neighbor, key=lambda x: ipaddress.ip_address(x))
    logger.info("Filtered IPv4 local: %s", ipv4_local_addrs)
    logger.info("Filtered IPv4 local: %s", ipv4_local_addrs)

    filtered_ipv4_local = []
    filtered_ipv4_neighbor = []
    filtered_ipv6_local = []
    filtered_ipv6_neighbor = []

    for i, port in enumerate(up_ports):
        if port not in selected_ports:
            continue

        if i < len(ipv4_local_addrs):
            filtered_ipv4_local.append(ipv4_local_addrs[i])
            filtered_ipv4_neighbor.append(ipv4_neighbor[i])

        if i < len(ipv6_local_addrs):
            filtered_ipv6_local.append(ipv6_local_addrs[i])
            filtered_ipv6_neighbor.append(ipv6_neighbor[i])

    logger.info("Filtered IPv4 local: %s", filtered_ipv4_local)
    logger.info("Filtered IPv4 neighbor: %s", filtered_ipv4_neighbor)

    return filtered_ipv4_local, filtered_ipv4_neighbor, filtered_ipv6_local, filtered_ipv6_neighbor


def get_breakout_info(device, port):
    """
        Return the entry of `port` from 'show interfaces breakout' (JSON) run on the DUT or a SONiC fanout:
        {"index": ..., "lanes": ..., "breakout_modes": {...}, "default_brkout_mode": ..., "Current Breakout Mode": ...}
    """
    res = device.shell("show interfaces breakout")
    stdout = res.get("stdout") or "\n".join(res.get("stdout_lines", []))
    start, end = stdout.find("{"), stdout.rfind("}")
    pytest_assert(start != -1 and end != -1, "Unable to read the 'show interfaces breakout' output")
    info = json.loads(stdout[start:end + 1]).get(port)
    pytest_assert(info, "No breakout information found for {}".format(port))
    logger.info("breakout info for %s: %s", port, info)
    return info

def get_portchannel_info(duthost):
    """
        Return {member_port: {"portchannel": name, "local_ip": ip, "local_cidr": ip/prefix, "neighbor_ip": ip}} for every
        PortChannel member whose PortChannel has an IPv4 address with a BGP neighbor.
        In T0 the IP address is on the PortChannel, not on the Ethernet port.
    """
    cfg_facts = duthost.get_running_config_facts()

    pc_ipv4 = {}
    pc_cidr = {}
    for key, addrs in cfg_facts.get('PORTCHANNEL_INTERFACE', {}).items():
        entries = [tuple(key.split('|', 1))] if '|' in key else [(key, a) for a in addrs]
        for pc, addr in entries:
            if '/' in addr and ipaddress.ip_interface(addr).version == 4:
                pc_ipv4[pc] = str(ipaddress.ip_interface(addr).ip)
                pc_cidr[pc] = str(ipaddress.ip_interface(addr))

    neighbor_by_local = {}
    for neighbor, details in cfg_facts.get('BGP_NEIGHBOR', {}).items():
        if ipaddress.ip_address(neighbor).version == 4:
            neighbor_by_local[details['local_addr']] = neighbor

    info = {}
    for key, members in cfg_facts.get('PORTCHANNEL_MEMBER', {}).items():
        entries = [tuple(key.split('|', 1))] if '|' in key else [(key, m) for m in members]
        for pc, member in entries:
            local_ip = pc_ipv4.get(pc)
            if local_ip and local_ip in neighbor_by_local:
                info[member] = {
                    "portchannel": pc,
                    "local_ip": local_ip,
                    "local_cidr": pc_cidr[pc],
                    "neighbor_ip": neighbor_by_local[local_ip],
                }
    logger.info("PortChannel member info: %s", info)
    return info

def find_supported_channels_from_breakout(breakout_output, port):
    """
        Parse the 'show interfaces breakout current-mode <port>' table, for example
        Ethernet248 | 1x800G[400G,200G,100G]  ->  [1, 2, 4, 8]
        (channels = base speed / each supported sub-speed, plus 1 for the base mode)
    """
    match = re.search(rf"{re.escape(port)}\s*\|\s*(\d+)x(\d+)G\[([^\]]*)\]", breakout_output)
    if not match:
        return []
    base_channels = int(match.group(1))
    base_speed = int(match.group(2))
    channels = {base_channels}
    for speed in re.findall(r"(\d+)G", match.group(3)):
        speed = int(speed)
        if speed and base_speed % speed == 0:
            channels.add(base_channels * base_speed // speed)
    return sorted(channels)

def support_channels_per_interface(duthost, up_ports):
    """
        Select INTF_CHANNELIZATON_NO random interfaces and return {interface: [supported channel counts]},
        taken from the breakout_modes of 'show interfaces breakout'.
    """
    selected_keys = random.sample(
            up_ports,
            min(INTF_CHANNELIZATON_NO, len(up_ports))
        )
    selected_ports = {}
    for port in selected_keys:
        info = get_breakout_info(duthost, port)
        supported_channels = sorted(_breakout_modes(info))
        pytest_assert(supported_channels, "Unable to read the breakout modes of {}".format(port))
        selected_ports[port] = supported_channels

    sorted_ports_channels = dict(
            sorted(selected_ports.items(), key=lambda x: int(x[0].replace("Ethernet", "")))
    )
    logger.info("Selected random ports: %s", sorted_ports_channels)
    return sorted_ports_channels

def get_vlan_member_info(duthost):
    """
        Return {port: {"vlan": "Vlan1000", "vlan_id": 1000, "tagging_mode": "tagged"}} for every
        Ethernet VLAN member of the DUT that is not a PortChannel member.
    """
    cfg_facts = duthost.get_running_config_facts()
    pc_members = set()
    for key, members in cfg_facts.get("PORTCHANNEL_MEMBER", {}).items():
        if "|" in key:
            pc_members.add(key.split("|", 1)[1])
        else:
            pc_members.update(members)

    info = {}
    for key, value in cfg_facts.get("VLAN_MEMBER", {}).items():
        if "|" in key:
            vlan, port = key.split("|", 1)
            entries = {port: value}
        else:
            vlan, entries = key, value
        for port, attrs in entries.items():
            if port in pc_members or not port.startswith("Ethernet"):
                continue
            info[port] = {
                "vlan": vlan,
                "vlan_id": int(re.sub(r"\D", "", vlan)),
                "tagging_mode": attrs.get("tagging_mode", "untagged"),
            }
    logger.info("VLAN member info (non PortChannel): %s", info)
    return info

def apply_breakout_acl(duthost, acl_port):
    """Apply ingress DATA_INGRESS_IPV4_BREAKOUT_TEST ACL table and rules to acl_port."""
    table_config = {
        "ACL_TABLE": {
            BREAKOUT_ACL_TABLE: {
                "policy_desc": BREAKOUT_ACL_TABLE,
                "type": "L3",
                "stage": "ingress",
                "ports": [acl_port],
            }
        }
    }
    rule_config = {
        "ACL_RULE": {
            f"{BREAKOUT_ACL_TABLE}|RULE_1": {
                "PRIORITY": "9999",
                "PACKET_ACTION": "DROP",
                "IP_PROTOCOL": "17",
                "L4_DST_PORT": str(BREAKOUT_ACL_UDP_PORT),
            },
            f"{BREAKOUT_ACL_TABLE}|RULE_2": {
                "PRIORITY": "9000",
                "PACKET_ACTION": "FORWARD",
                "IP_PROTOCOL": "1",
            },
        }
    }
    duthost.shell(
        "config acl add table {} L3 -s ingress -p {}".format(
            BREAKOUT_ACL_TABLE,
            acl_port,
        ),
        module_ignore_errors=True,
    )
    duthost.copy(content=json.dumps(rule_config), dest="/tmp/bind_acl_rules.json")
    duthost.shell("sonic-cfggen -j /tmp/bind_acl_rules.json --write-to-db")

def remove_breakout_acl(duthost):
    """Delete every rule and the table of the breakout ACL (and its PortChannel binding), then clear the counters."""
    # Remove all rules of the table, not only RULE_1 and RULE_2.
    duthost.shell(
        "for key in $(redis-cli -n 4 KEYS 'ACL_RULE|{}|*'); do redis-cli -n 4 DEL \"$key\"; done".format(
            BREAKOUT_ACL_TABLE
        ),
        module_ignore_errors=True,
    )
    # Removing the table also removes its PortChannel binding.
    duthost.shell(
        "config acl remove table {}".format(BREAKOUT_ACL_TABLE),
        module_ignore_errors=True,
    )
    # Fallback when the CLI left the table in CONFIG_DB.
    if duthost.shell(
        "redis-cli -n 4 EXISTS 'ACL_TABLE|{}'".format(BREAKOUT_ACL_TABLE),
        module_ignore_errors=True,
    ).get("stdout", "").strip() == "1":
        duthost.shell(
            "redis-cli -n 4 DEL 'ACL_TABLE|{}'".format(BREAKOUT_ACL_TABLE),
            module_ignore_errors=True,
        )

    # Clear the ACL counters so a later run starts from zero.
    duthost.shell("aclshow -c", module_ignore_errors=True)

    removed = wait_until(
        30,
        2,
        0,
        lambda: duthost.shell(
            "show acl table {}".format(BREAKOUT_ACL_TABLE),
            module_ignore_errors=True,
        ).get("rc", 1) != 0
        or BREAKOUT_ACL_TABLE not in duthost.shell(
            "show acl table", module_ignore_errors=True
        ).get("stdout", ""),
    )
    logger.info("Breakout ACL table %s removed=%s", BREAKOUT_ACL_TABLE, removed)

def backup_acl_config(duthost):
    """Save the existing ACL_TABLE and ACL_RULE (for example DATAACL) once, before they are deleted."""
    global acl_backup_taken
    if acl_backup_taken:
        return
    result = duthost.shell(
        "sonic-cfggen -d --print-data | python3 -c \"import json,sys; d=json.load(sys.stdin); "
        "print(json.dumps({k: d[k] for k in ('ACL_TABLE', 'ACL_RULE') if k in d}))\" > " + ACL_BACKUP_FILE,
        module_ignore_errors=True,
    )
    acl_backup_taken = result.get("rc", 1) == 0
    logger.info("ACL configuration backup to %s: saved=%s", ACL_BACKUP_FILE, acl_backup_taken)

def restore_acl_config(duthost):
    """Restore the ACL configuration saved by backup_acl_config."""
    global acl_backup_taken
    if not acl_backup_taken:
        return
    result = duthost.shell(
        "sonic-cfggen -j {} --write-to-db".format(ACL_BACKUP_FILE),
        module_ignore_errors=True,
    )
    logger.info("ACL configuration restored from %s: rc=%s", ACL_BACKUP_FILE, result.get("rc", 1))
    acl_backup_taken = False

def remove_all_acl_config(duthost):
    """Delete every ACL rule and every ACL table (with its bindings), then clear the counters."""
    rule_keys = duthost.shell("redis-cli -n 4 KEYS 'ACL_RULE|*'", module_ignore_errors=True).get("stdout_lines", [])
    for key in rule_keys:
        if key.strip():
            duthost.shell("redis-cli -n 4 DEL '{}'".format(key.strip()), module_ignore_errors=True)

    table_keys = duthost.shell("redis-cli -n 4 KEYS 'ACL_TABLE|*'", module_ignore_errors=True).get("stdout_lines", [])
    for key in table_keys:
        if "|" not in key:
            continue
        table = key.strip().split("|", 1)[1]
        duthost.shell("config acl remove table {}".format(table), module_ignore_errors=True)
        if duthost.shell("redis-cli -n 4 EXISTS '{}'".format(key.strip()),
                            module_ignore_errors=True).get("stdout", "").strip() == "1":
            duthost.shell("redis-cli -n 4 DEL '{}'".format(key.strip()), module_ignore_errors=True)

    duthost.shell("aclshow -c", module_ignore_errors=True)

    removed = wait_until(
        30,
        2,
        0,
        lambda: not duthost.shell(
            "redis-cli -n 4 KEYS 'ACL_TABLE|*'", module_ignore_errors=True
        ).get("stdout", "").strip(),
    )
    logger.info("All ACL tables and rules removed=%s\n%s", removed,
                duthost.shell("show acl table", module_ignore_errors=True).get("stdout", ""))

def get_breakout_acl_counter(duthost, rule_name):
    time.sleep(3)
    rows = duthost.show_and_parse("aclshow -a")
    for row in rows:
        if row.get("table name") == BREAKOUT_ACL_TABLE and row.get("rule name") == rule_name:
            value = row.get("packets count")
            try:
                return int(value)
            except (TypeError, ValueError):
                return 0
    return None

def verify_breakout_acl_binding(duthost, acl_port):
    """Verify the temporary ingress ACL table, PortChannel binding, and rules."""
    wait_until(
        30,
        2,
        0,
        lambda: duthost.shell(
            "show acl table {}".format(BREAKOUT_ACL_TABLE),
            module_ignore_errors=True,
        ).get("rc", 1) == 0,
    )

    table_rows = duthost.show_and_parse("show acl table {}".format(BREAKOUT_ACL_TABLE))
    bound = any(
        row.get("name") == BREAKOUT_ACL_TABLE
        and acl_port in str(row.get("binding", "")).replace(" ", "")
        for row in table_rows
    )
    pytest_assert(bound, "{} is not bound to {}".format(BREAKOUT_ACL_TABLE, acl_port))

    rule_rows = duthost.show_and_parse("show acl rule {}".format(BREAKOUT_ACL_TABLE))
    rule_names = {
        str(row.get("rule", row.get("rule name", "")))
        for row in rule_rows
    }
    pytest_assert("RULE_1" in rule_names and "RULE_2" in rule_names,
                    "ACL rules RULE_1/RULE_2 missing from {}: {}".format(
                        BREAKOUT_ACL_TABLE, sorted(rule_names)))
    logger.info("Verified ACL table %s bound to %s with rules RULE_1 and RULE_2",
                BREAKOUT_ACL_TABLE, acl_port)

    # Log the existing DATAACL table and rules for reference; they are not asserted on.
    for acl_cmd in ("show acl table DATAACL", "show acl rule DATAACL"):
        acl_output = duthost.shell(acl_cmd, module_ignore_errors=True)
        logger.info("%s (rc=%s):\n%s", acl_cmd, acl_output.get("rc", 1),
                    acl_output.get("stdout", "") or acl_output.get("stderr", ""))


def send_breakout_acl_traffic(duthost, ptfadapter, tbinfo,
                                src_port, dut_ip, udp_packet=False,
                                count=10, dst_port=None, should_forward=True,
                                parent_port=None, breakout_count=None):
    """Send ICMP echo or UDP9999 from one breakout PTF child port."""
    minigraph_facts = duthost.get_extended_minigraph_facts(tbinfo)
    ptf_indices = minigraph_facts["minigraph_ptf_indices"]

    def resolve_breakout_ptf_port(port):
        """Resolve an exact PTF index for a channelized DUT child port."""
        exact_index = ptf_indices.get(port)
        if exact_index is not None:
            try:
                exact_index = int(exact_index)
            except (TypeError, ValueError):
                exact_index = None
            if exact_index is not None:
                dataplane_ports = set()
                for port_key in ptfadapter.dataplane.ports.keys():
                    if isinstance(port_key, (tuple, list)):
                        dataplane_ports.add(port_key[-1])
                    else:
                        dataplane_ports.add(port_key)
                if exact_index in dataplane_ports:
                    logger.info("Exact PTF index for %s: %s", port, exact_index)
                    return exact_index
                logger.warning("PTF index %s for %s is not present in dataplane ports",
                                exact_index, port)
        return None

    src_ptf_port = resolve_breakout_ptf_port(src_port)
    pytest_assert(
        src_ptf_port is not None,
        "PTF index missing for breakout source {} (parent {})".format(src_port, parent_port),
    )

    src_mac = ptfadapter.dataplane.get_mac(0, src_ptf_port)
    router_mac = duthost.facts["router_mac"]

    if udp_packet:
        pkt = testutils.simple_udp_packet(
                eth_dst=router_mac,
                eth_src=src_mac,
                ip_src="192.0.2.100",
                ip_dst=dut_ip,
                udp_sport=12345,
                udp_dport=BREAKOUT_ACL_UDP_PORT,
                ip_ttl=64,
        )
    else:
        pkt = testutils.simple_icmp_packet(
                eth_dst=router_mac,
                eth_src=src_mac,
                ip_src="192.0.2.100",
                ip_dst=dut_ip,
                icmp_type=8,
                icmp_code=0,
                ip_ttl=64,
        )

    ptfadapter.dataplane.flush()
    testutils.send(ptfadapter, src_ptf_port, pkt, count=count)

    if dst_port:
        dst_ptf_port = resolve_breakout_ptf_port(dst_port)
        pytest_assert(
            dst_ptf_port is not None,
            "PTF index missing for breakout destination {} (parent {})".format(dst_port, parent_port),
        )
        if should_forward:
            exp_pkt = pkt.copy()
            exp_pkt = mask.Mask(exp_pkt)
            exp_pkt.set_do_not_care_scapy(packet.Ether, "dst")
            exp_pkt.set_do_not_care_scapy(packet.Ether, "src")
            exp_pkt.set_do_not_care_scapy(packet.IP, "chksum")
            exp_pkt.set_do_not_care_scapy(packet.IP, "ttl")
            testutils.verify_packet(ptfadapter, exp_pkt, dst_ptf_port, timeout=5)
        else:
            testutils.verify_no_packet(ptfadapter, pkt, dst_ptf_port, timeout=5)

    time.sleep(3)

def send_explicit_acl_traffic(duthost, ptfadapter, dst_ip,
                                  src_ptf_port, dst_ptf_port,
                                  udp_packet=False, count=100,
                                  should_forward=True):
    """Send uplink-to-downlink traffic and verify on the downlink PTF port."""
    dataplane_ports = set()
    for port_key in ptfadapter.dataplane.ports.keys():
        if isinstance(port_key, (tuple, list)):
            dataplane_ports.add(port_key[-1])
        else:
            dataplane_ports.add(port_key)

    pytest_assert(src_ptf_port in dataplane_ports,
                    "Uplink PTF port {} is not available in dataplane ports {}".format(
                        src_ptf_port, sorted(dataplane_ports)))
    pytest_assert(dst_ptf_port in dataplane_ports,
                    "Downlink PTF port {} is not available in dataplane ports {}".format(
                        dst_ptf_port, sorted(dataplane_ports)))

    src_mac = ptfadapter.dataplane.get_mac(0, src_ptf_port)
    router_mac = duthost.facts["router_mac"]

    if udp_packet:
        pkt = testutils.simple_udp_packet(
                eth_dst=router_mac,
                eth_src=src_mac,
                ip_src="192.0.2.100",
                ip_dst=dst_ip,
                udp_sport=12345,
                udp_dport=BREAKOUT_ACL_UDP_PORT,
                ip_ttl=64,
        )
    else:
        pkt = testutils.simple_icmp_packet(
                eth_dst=router_mac,
                eth_src=src_mac,
                ip_src="192.0.2.100",
                ip_dst=dst_ip,
                icmp_type=8,
                icmp_code=0,
                ip_ttl=64,
        )

    ptfadapter.dataplane.flush()
    testutils.send(ptfadapter, src_ptf_port, pkt, count=count)

    if should_forward:
        exp_pkt = pkt.copy()
        exp_pkt = mask.Mask(exp_pkt)
        exp_pkt.set_do_not_care_scapy(packet.Ether, "dst")
        exp_pkt.set_do_not_care_scapy(packet.Ether, "src")
        exp_pkt.set_do_not_care_scapy(packet.IP, "chksum")
        exp_pkt.set_do_not_care_scapy(packet.IP, "ttl")
        testutils.verify_packet(ptfadapter, exp_pkt, dst_ptf_port, timeout=5)
    else:
        testutils.verify_no_packet(ptfadapter, pkt, dst_ptf_port, timeout=5)

    time.sleep(3)


def get_acl_direction_ptf_ports(duthost, tbinfo):
    """
        Return (uplink_ptf_ports, downlink_ptf_ports, downstream_ip, vlan_gateway_ip) for T0.

        Uplink ports are the T1/PT0 neighbors. Downlink ports are the members of the DUT VLAN that
        has an IPv4 address (for example Vlan1000 192.168.0.1/21). The destination IP is a free
        address inside that DUT VLAN subnet, so the packet is routed to a downlink port.
    """
    mg_facts = duthost.get_extended_minigraph_facts(tbinfo)
    ptf_indices = mg_facts.get("minigraph_ptf_indices", {})
    neighbors = mg_facts.get("minigraph_neighbors", {})

    uplink_ptf_ports = sorted({
            int(ptf_indices[interface])
            for interface, neighbor in neighbors.items()
            if interface in ptf_indices
            and any(tag in str(neighbor.get("name", "")).upper() for tag in ("T1", "PT0"))
    })

    vlan_name = None
    vlan_network = None
    vlan_gateway = None
    for vlan_interface in mg_facts.get("minigraph_vlan_interfaces", []):
        if not isinstance(vlan_interface, dict) or not vlan_interface.get("addr"):
            continue
        prefix = vlan_interface.get("prefixlen")
        if prefix is None:
            prefix = vlan_interface.get("mask")
        try:
            vlan_iface = ipaddress.ip_interface("{}/{}".format(vlan_interface["addr"], prefix))
        except ValueError:
            continue
        if vlan_iface.version == 4:
            vlan_name = str(vlan_interface.get("attachto"))
            vlan_network = vlan_iface.network
            vlan_gateway = vlan_iface.ip
            break
    pytest_assert(vlan_name, "No IPv4 VLAN interface found in the DUT minigraph")

    vlan_members = mg_facts.get("minigraph_vlans", {}).get(vlan_name, {}).get("members", [])
    downlink_ptf_ports = sorted({
        int(ptf_indices[member]) for member in vlan_members if member in ptf_indices
    })

    downstream_ip = None
    preferred = vlan_network.network_address + 123
    if preferred in vlan_network and preferred != vlan_gateway:
        downstream_ip = str(preferred)
    else:
        for candidate in vlan_network.hosts():
            if candidate != vlan_gateway:
                downstream_ip = str(candidate)
                break

    logger.info(
        "T0 ACL direction: uplink_ptf=%s downlink_ptf=%s vlan=%s vlan_network=%s "
        "vlan_gateway=%s downstream_ip=%s",
        uplink_ptf_ports, downlink_ptf_ports, vlan_name, vlan_network, vlan_gateway, downstream_ip,
    )

    return uplink_ptf_ports, downlink_ptf_ports, downstream_ip, str(vlan_gateway)

def populate_downstream_arp(duthost, ptfadapter, host_ip, gateway_ip, host_ptf_port,
                                host_mac="00:06:07:08:09:0a"):
    """
        Make the DUT learn ARP and FDB for a VLAN host that sits behind a downlink PTF port.
        The PTF sends an ARP request and an ARP reply for host_ip from host_ptf_port.
    """
    router_mac = duthost.facts["router_mac"]
    arp_request = testutils.simple_arp_packet(
            eth_dst="ff:ff:ff:ff:ff:ff", eth_src=host_mac, arp_op=1,
            ip_snd=host_ip, ip_tgt=gateway_ip, hw_snd=host_mac,
    )
    arp_reply = testutils.simple_arp_packet(
            eth_dst=router_mac, eth_src=host_mac, arp_op=2,
            ip_snd=host_ip, ip_tgt=gateway_ip, hw_snd=host_mac, hw_tgt=router_mac,
    )
    testutils.send(ptfadapter, host_ptf_port, arp_request, count=2)
    testutils.send(ptfadapter, host_ptf_port, arp_reply, count=2)

def arp_learned():
    output = duthost.shell("ip -4 neigh show {}".format(host_ip), module_ignore_errors=True)
    text = output.get("stdout", "").lower()
    return host_mac in text and "failed" not in text and "incomplete" not in text

    pytest_assert(wait_until(30, 2, 0, arp_learned),
                      "DUT did not learn ARP for {} ({}) from PTF port {}".format(
                          host_ip, host_mac, host_ptf_port))
    logger.info("DUT learned ARP for %s (%s) via PTF port %s", host_ip, host_mac, host_ptf_port)

def apply_channelization(duthost, dut_port, fanout, fanout_port, dut_mode: str,
                             fanout_mode: Union[str, None] = None, force: bool = True) -> Dict:
    """
        Apply channelization (breakout) on the DUT port and on the fanout port, each with its own mode string.
        DUT:            config interface breakout <dut_port> <dut_mode> [-f -y]       e.g. 2x400G[200G,100G,50G]
        SONiC fanout:   config interface breakout <fanout_port> <fanout_mode> [-f -y]  e.g. 2x400G[200G]
        SONIC fanout:   set interfaces <fanout_port> speed <speed> number-of-sub-ports <count>, taken from dut_mode
        Returns {"count", "mode", "cmd", "rc", "stdout", "stderr"} of the DUT command.
    """
    logger.info(f"apply_channelization dut_port {dut_port} mode {dut_mode}")
    logger.info(f"apply_channelization fanout_port {fanout_port} mode {fanout_mode}")
    pytest_assert(dut_port and dut_mode, "apply_channelization: no DUT port or breakout mode")

    # Fetch cable length before changing the DUT port breakout mode.
    if dut_port not in cable_length_restore:
        cable_length_result = duthost.shell(
            f'sudo sonic-db-cli CONFIG_DB HGET "CABLE_LENGTH|AZURE" {dut_port}',
            module_ignore_errors=True,
        )
        original_cable_length = (cable_length_result.get("stdout") or "").strip()
        # sonic-db-cli prints "None" when the field does not exist; it is not a valid length.
        if not re.fullmatch(r"[0-9]+m", original_cable_length):
            original_cable_length = ""
        cable_length_restore[dut_port] = {
            "cable_length": original_cable_length,
            "sub_ports": [],
        }
        logger.info("Stored cable length for DUT port %s: %s",
                    dut_port, original_cable_length)

    ### '2x400G[200G,100G,50G]' => count 2, speed 400G
    match = re.match(r"(\d+)x(\d+)G", dut_mode)
    pytest_assert(match, "Unable to parse the DUT breakout mode {}".format(dut_mode))
    count, speed = int(match.group(1)), "{}g".format(match.group(2))

    cmd = f"config interface breakout {dut_port} {dut_mode}"
    if force:
         cmd = f"{cmd} -f -y"
    logger.info("apply_channelization: running on DUT: %s", cmd)
    res = duthost.shell(cmd, module_ignore_errors=True)
    entry = {
        "count": count,
        "mode": dut_mode,
        "cmd": cmd,
        "rc": res.get("rc", 1),
        "stdout": res.get("stdout", "") or "\n".join(res.get("stdout_lines", [])),
        "stderr": res.get("stderr", ""),
    }
    pytest_assert(entry["rc"] == 0, "apply_channelization: command failed for {} -> rc={} stdout={} stderr={}".format(
        dut_mode, entry["rc"], entry["stdout"], entry["stderr"]))
    logger.info("apply_channelization: applied %s on %s OK", dut_mode, dut_port)

    dut_step = _step_for_count(count)
    if dut_step:
        dut_base = int(dut_port.replace("Ethernet", ""))
        dut_sub_ports = [f"Ethernet{dut_base + i * dut_step}" for i in range(count)]
        cable_length = cable_length_restore[dut_port]["cable_length"]

        if cable_length:
            for dut_sub_port in dut_sub_ports:
                cable_result = duthost.shell(
                    f'sudo sonic-db-cli CONFIG_DB HSET "CABLE_LENGTH|AZURE" {dut_sub_port} {cable_length}',
                    module_ignore_errors=True,
                )
                logger.info("Applied cable length %s to breakout port %s: %s",
                                cable_length, dut_sub_port, cable_result)
            cable_length_restore[dut_port]["sub_ports"] = dut_sub_ports
                #duthost.shell("sudo config save -y", module_ignore_errors=True)
        else:
            logger.warning("No cable length found for DUT port %s before breakout", dut_port)

    time.sleep(15)
    if fanout.os == 'sonic':
        pytest_assert(fanout_mode, "No common fanout breakout mode for DUT mode {}".format(dut_mode))
        fanout_cmd = f"sudo config interface breakout {fanout_port} {fanout_mode}"
        if force:
            fanout_cmd = f"{fanout_cmd} -f -y"
        logger.info("apply_channelization: running on fanout: %s", fanout_cmd)
        fanout_res = fanout.shell(fanout_cmd, module_ignore_errors=True)
        pytest_assert(fanout_res.get("rc", 1) == 0, "Fanout breakout failed for {}: {}".format(
            fanout_mode, fanout_res.get("stderr", "")))

    time.sleep(45)
    return entry

def run_channelization_test(duthost, asichost, selected_ports, pc_info,
                                candidates, selected_vlan_map, ipv4_neigbor,
                                ipv4_local_addrs=None, ipv6_neigbor=None,
                                ipv6_local_addrs=None, topo_type="t0",
                                breakout_count=2, vlan_acl=False, acl=False,
                                ptfadapter=None, tbinfo=None):
    """
    Apply and verify breakout modes for selected DUT ports.

    This method is shared by T0 and T1 test cases. It does not depend on
    topology type, only on the selected ports, fanout candidates, VLAN map,
    PortChannel information, and BGP neighbor addresses.
    """
    global dut_port
    global vlan_id
    global fanout_port
    global fanout

    for loop, (dut_port, supported_channels) in enumerate(selected_ports.items()):
        dut_breakout_info.clear()
         dut_breakout_info.update(get_breakout_info(duthost, dut_port))

        pc = pc_info[dut_port]
        remove_portchannel_config(asichost, pc["portchannel"], dut_port,
                                        pc["local_cidr"])

        for cand_port, cand_fanout, cand_fanout_port in candidates:
            if cand_port != dut_port:
                continue

            fanout = cand_fanout
            fanout_port = cand_fanout_port

            fanout_breakout_info.clear()
            if fanout.os == 'sonic':
                fanout_breakout_info.update(get_breakout_info(fanout, fanout_port))

            get_common_breakout_modes(supported_channels)

            vlan_id = selected_vlan_map[loop]
            neighbor_ip = ipv4_neigbor[loop] if loop < len(ipv4_neigbor) else None

            for breakout, dut_mode in list(dut_breakout.items()):
                if breakout != breakout_count:
                    continue
                fanout_mode = fanout_breakout.get(breakout)

                if not any(tp[0] == dut_port and tp[2] == fanout_port
                            for tp in tested_port_pairs):
                    dut_default_mode = dut_breakout_info.get("default_brkout_mode")
                    fanout_default_mode = None
                    if fanout.os == 'sonic':
                        fanout_default_mode = fanout_breakout_info.get("default_brkout_mode")
                    tested_port_pairs.append((
                        dut_port,
                        fanout,
                        fanout_port,
                        vlan_id,
                        dut_default_mode,
                        fanout_default_mode,
                    ))

                logger.info("supported fanout_port: %s", fanout_port)
                logger.info("supported dut_port: %s", dut_port)
                logger.info("supported supported_channels: %s", breakout)
                logger.info("supported selected_vlan_map: %s", vlan_id)
                logger.info("supported ipv4_neigbor: %s", neighbor_ip)
                if ipv4_local_addrs:
                    logger.info("supported ipv4_local_addrs: %s",
                                ipv4_local_addrs[loop] if loop < len(ipv4_local_addrs) else 'N/A')
                if ipv6_neigbor:
                    logger.info("supported ipv6_neigbor: %s",
                                    ipv6_neigbor[loop] if loop < len(ipv6_neigbor) else 'N/A')
                if ipv6_local_addrs:
                    logger.info("supported ipv6_local_addrs: %s",
                                ipv6_local_addrs[loop] if loop < len(ipv6_local_addrs) else 'N/A')

                pytest_assert(neighbor_ip, "No IPv4 BGP neighbor available for {}".format(dut_port))
                vlan_members = fanout.get_running_config_facts().get("VLAN_MEMBER", {})
                vlan_member_key = "{}|{}".format(vlan_id, fanout_port)
                vlan_member_exists = vlan_member_key in vlan_members
                if vlan_member_exists:
                    fanout.del_member_from_vlan(vlan_id, fanout_port)

                apply_channelization(duthost, dut_port, fanout, fanout_port,
                                            dut_mode, fanout_mode, force=True)
                if acl==True:
                    #add the acl binding code here and sedn the traffic here
                    pytest_assert(ptfadapter is not None and tbinfo is not None,
                                    "PTF adapter and topology data are required for ACL verification")

                    verify_acl_on_channelized_inft(
                                                duthost, asichost, dut_port,
                                                pc["portchannel"], pc["local_cidr"], fanout, fanout_port,
                                                vlan_id, neighbor_ip, breakout, topo_type, ptfadapter, tbinfo
                                            )
                elif vlan_acl==True:
                    #add the vlan acl code

                else:
                    verify_ping_on_channelized_inft(
                        duthost, asichost, dut_port,
                        pc["portchannel"], pc["local_cidr"], fanout, fanout_port,
                        vlan_id, neighbor_ip, breakout, topo_type
                    )

def verify_ping_on_channelized_inft(duthost, asichost, dut_port, portchannel,
                                        ip_cidr, fanout, fanout_port, vlan_id,
                                        bgp_neighbor_ip, counts, topo_type):
    """
        Bring up each channelized DUT/fanout interface, derive sub-port names
        from breakout lane metadata, and ping through the selected PortChannel.
    """
    dut_step = _step_for_count(int(counts))
    pytest_assert(dut_step is not None,
                    "Unable to calculate DUT sub-port step for {} channels".format(counts))

    dut_base = int(dut_port.replace("Ethernet", ""))
    dut_ports = [f"Ethernet{dut_base + i * dut_step}" for i in range(counts)]

    fanout_ports = None
    if fanout.os == 'sonic':
        fanout_lanes = [lane for lane in fanout_breakout_info.get("lanes", "").split(",") if lane]
        fanout_step = len(fanout_lanes) // counts if fanout_lanes and len(fanout_lanes) % counts == 0 else None
        fanout_ports = [fanout_port]
        if fanout_step:
            match = re.search(r"(\d+)$", fanout_port)
            if match:
                base = int(match.group(1))
                prefix = fanout_port[:match.start()]
                fanout_ports = [f"{prefix}{base + i * fanout_step}" for i in range(counts)]

    for index, dut_channel in enumerate(dut_ports):
        duthost.shell(f"sudo config interface startup {dut_channel}", module_ignore_errors=True)

        if fanout.os == 'sonic':
            fanout_channel = fanout_ports[index]
            fanout.shell(f"sudo config interface startup {fanout_channel}", module_ignore_errors=True)
        else:
            fanout_channel = f"{fanout_port}:{index}"
            fanout.assign_vlan_id(fanout_channel, vlan_id)

    for index, dut_channel in enumerate(dut_ports):
        if fanout.os == 'sonic':
            fanout_channel = fanout_ports[index]
        else:
            fanout_channel = f"{fanout_port}:{index}"

        fanout.add_member_to_vlan(vlan_id, fanout_channel, False)
        if topo_type.lower() == "t0":
            asichost.config_portchannel_member(portchannel, dut_channel, "add")

            pytest_assert(
                wait_until(30, 5, 5,
                            lambda: dut_channel in get_normalized_portchannel_members(asichost, portchannel)),
                "{} was not added to {}".format(dut_channel, portchannel)
            )
            logger.info("Iteration %s: %s is now a member of %s",
                        index + 1, dut_channel, portchannel)
            logger.info("PortChannel %s members: %s",
                        portchannel, get_normalized_portchannel_members(asichost, portchannel))

            asichost.config_ip_intf(portchannel, ip_cidr, "add")
        elif topo_type.lower() == "t1":
            logger.info("still need to add the code for t1")

        pytest_assert(
            wait_until(30, 5, 5,
                        lambda: dut_channel in get_normalized_portchannel_members(asichost, portchannel)),
            "{} was not added to {}".format(dut_channel, portchannel)
        )
        logger.info("Iteration %s: %s is now a member of %s",
                    index + 1, dut_channel, portchannel)
        logger.info("PortChannel %s members: %s",
                    portchannel, get_normalized_portchannel_members(asichost, portchannel))

        asichost.config_ip_intf(portchannel, ip_cidr, "add")
        try:
            time.sleep(30)

            if topo_type.lower() == "t0":
                output = duthost.shell(
                    f"ping {bgp_neighbor_ip} -I {portchannel} -c 10",
                    module_ignore_errors=True
                )
                status = ping_validataion(output, 10)
                logger.info("T0 ping through PortChannel %s result=%s", portchannel, status)
            elif topo_type.lower() == "t1":
                output = duthost.shell(
                    f"ping {bgp_neighbor_ip} -I {dut_channel} -c 3",
                    module_ignore_errors=True
                )
                status = ping_validataion(output, 3)
                logger.info("T1 ping through channelized interface %s result=%s", dut_channel, status)
        finally:
            fanout.del_member_from_vlan(vlan_id, fanout_channel)
            if topo_type.lower() == "t0":
                asichost.config_ip_intf(portchannel, ip_cidr, "remove")
                asichost.config_portchannel_member(portchannel, dut_channel, "del")
            elif topo_type.lower() == "t1":
                logger.info("still need to add the code for t1")
            pytest_assert(
                wait_until(30, 5, 5,
                            lambda: dut_channel not in get_normalized_portchannel_members(asichost, portchannel)),
                "{} was not removed from {}".format(dut_channel, portchannel)
            )

        if not status:
            logger.error("Channelization interface ping failure on %s (%s)", portchannel, dut_channel)
            assert False, "Ping failed on channelized interface"

def verify_acl_on_channelized_inft(duthost, asichost, dut_port, portchannel,
                                            ip_cidr, fanout, fanout_port, vlan_id,
                                            bgp_neighbor_ip, counts, topo_type, ptfadapter, tbinfo):
    """
        Bring up each channelized DUT/fanout interface, derive sub-port names
        from breakout lane metadata, and ping through the selected PortChannel.
    """
    dut_step = _step_for_count(int(counts))
    pytest_assert(dut_step is not None,
                    "Unable to calculate DUT sub-port step for {} channels".format(counts))

    dut_base = int(dut_port.replace("Ethernet", ""))
    dut_ports = [f"Ethernet{dut_base + i * dut_step}" for i in range(counts)]

    fanout_ports = None
    if fanout.os == 'sonic':
        fanout_lanes = [lane for lane in fanout_breakout_info.get("lanes", "").split(",") if lane]
        fanout_step = len(fanout_lanes) // counts if fanout_lanes and len(fanout_lanes) % counts == 0 else None
        fanout_ports = [fanout_port]
        if fanout_step:
            match = re.search(r"(\d+)$", fanout_port)
            if match:
                base = int(match.group(1))
                prefix = fanout_port[:match.start()]
                fanout_ports = [f"{prefix}{base + i * fanout_step}" for i in range(counts)]

    for index, dut_channel in enumerate(dut_ports):
        duthost.shell(f"sudo config interface startup {dut_channel}", module_ignore_errors=True)

        if fanout.os == 'sonic':
            fanout_channel = fanout_ports[index]
            fanout.shell(f"sudo config interface startup {fanout_channel}", module_ignore_errors=True)
        else:
            fanout_channel = f"{fanout_port}:{index}"
            fanout.assign_vlan_id(fanout_channel, vlan_id)

    for index, dut_channel in enumerate(dut_ports):
        if fanout.os == 'sonic':
            fanout_channel = fanout_ports[index]
        else:
            fanout_channel = f"{fanout_port}:{index}"

        fanout.add_member_to_vlan(vlan_id, fanout_channel, False)
        if topo_type.lower() == "t0":
            asichost.config_portchannel_member(portchannel, dut_channel, "add")

            pytest_assert(
                wait_until(30, 5, 5,
                            lambda: dut_channel in get_normalized_portchannel_members(asichost, portchannel)),
                "{} was not added to {}".format(dut_channel, portchannel)
            )
            logger.info("Iteration %s: %s is now a member of %s",
                        index + 1, dut_channel, portchannel)
            logger.info("PortChannel %s members: %s",
                        portchannel, get_normalized_portchannel_members(asichost, portchannel))

            asichost.config_ip_intf(portchannel, ip_cidr, "add")
        elif topo_type.lower() == "t1":
            logger.info("still need to add the code for t1")

        pytest_assert(
                wait_until(30, 5, 5,
                        lambda: dut_channel in get_normalized_portchannel_members(asichost, portchannel)),
                "{} was not added to {}".format(dut_channel, portchannel)
        )
        logger.info("Iteration %s: %s is now a member of %s",
                    index + 1, dut_channel, portchannel)
        logger.info("PortChannel %s members: %s",
                    portchannel, get_normalized_portchannel_members(asichost, portchannel))

        try:
            time.sleep(30)

            if topo_type.lower() == "t0":
                minigraph_facts = duthost.get_extended_minigraph_facts(tbinfo)
                portchannel_ptf_index = minigraph_facts["minigraph_ptf_indices"].get(dut_channel)

                acl_port = portchannel
                backup_acl_config(duthost)
                apply_breakout_acl(duthost, acl_port)
                verify_breakout_acl_binding(duthost, acl_port)
                uplink_ptf_ports, downlink_ptf_ports, downstream_ip, vlan_gateway_ip = \
                        get_acl_direction_ptf_ports(duthost, tbinfo)
                pytest_assert(uplink_ptf_ports,
                                "No T0 uplink PTF ports found for uplink-to-downlink traffic")
                pytest_assert(downlink_ptf_ports,
                                "No T0 downlink PTF ports found for uplink-to-downlink traffic")
                pytest_assert(downstream_ip,
                                "No downstream IPv4 destination address found for uplink-to-downlink traffic")
                # Channelized children share the parent port PTF index.
                uplink_ptf_port = minigraph_facts["minigraph_ptf_indices"].get(dut_port)
                try:
                    uplink_ptf_port = int(uplink_ptf_port)
                except (TypeError, ValueError):
                    pytest.fail(
                        "Unable to derive PTF index for active PortChannel {} parent/member {}/{}".format(
                            acl_port, dut_port, dut_channel
                        )
                    )

                pytest_assert(
                    uplink_ptf_port in uplink_ptf_ports,
                    "PortChannel {} parent {} PTF index {} is not in uplink PTF indexes {}".format(
                         acl_port, dut_port, uplink_ptf_port, uplink_ptf_ports
                    ),
                )

                downlink_ptf_port = downlink_ptf_ports[0]

                # The DUT only routes to a VLAN host after it has ARP and FDB entries for it.
                populate_downstream_arp(
                    duthost, ptfadapter, downstream_ip, vlan_gateway_ip, downlink_ptf_port,
                )

                udp_before = get_breakout_acl_counter(duthost, "RULE_1") or 0
                icmp_before = get_breakout_acl_counter(duthost, "RULE_2") or 0

                send_explicit_acl_traffic(
                    duthost, ptfadapter, dst_ip=downstream_ip,
                    src_ptf_port=uplink_ptf_port, dst_ptf_port=downlink_ptf_port,
                    udp_packet=True, count=100, should_forward=False,
                )
                udp_after = None
                udp_after = wait_until(
                    30,
                    2,
                    0,
                    lambda: (
                        (lambda value: value is not None and value > udp_before)(
                            get_breakout_acl_counter(duthost, "RULE_1")
                        )
                    ),
                )
                udp_after = get_breakout_acl_counter(duthost, "RULE_1")
                pytest_assert(
                    udp_before is not None and udp_after is not None and udp_after > udp_before,
                    "RULE_1 did not increment for UDP9999 on {} ({})".format(acl_port, dut_channel),
                )

                send_explicit_acl_traffic(
                    duthost, ptfadapter, dst_ip=downstream_ip,
                    src_ptf_port=uplink_ptf_port, dst_ptf_port=downlink_ptf_port,
                    udp_packet=False, count=100, should_forward=True,
                )
                icmp_after = None
                icmp_after = wait_until(
                    30,
                    2,
                    0,
                    lambda: (
                        (lambda value: value is not None and value > icmp_before)(
                            get_breakout_acl_counter(duthost, "RULE_2")
                        )
                    ),
                )
                icmp_after = get_breakout_acl_counter(duthost, "RULE_2")
                pytest_assert(
                    icmp_before is not None and icmp_after is not None and icmp_after > icmp_before,
                    "RULE_2 did not increment for ICMP on {} ({})".format(acl_port, dut_channel),
                )
                # All ACL asserts above passed, so the ACL verification for this member succeeded.
                status = True
                logger.info("T0 ACL verification on PortChannel %s (%s) result=%s",
                            portchannel, dut_channel, status)
            elif topo_type.lower() == "t1":
                output = duthost.shell(
                    f"ping {bgp_neighbor_ip} -I {dut_channel} -c 3",
                    module_ignore_errors=True
                )
                status = ping_validataion(output, 3)
                logger.info("T1 ping through channelized interface %s result=%s", dut_channel, status)
        finally:
            fanout.del_member_from_vlan(vlan_id, fanout_channel)
            if topo_type.lower() == "t0":
                remove_all_acl_config(duthost)
                asichost.config_ip_intf(portchannel, ip_cidr, "remove")
                asichost.config_portchannel_member(portchannel, dut_channel, "del")
            elif topo_type.lower() == "t1":
                logger.info("still need to add the code for t1")
            pytest_assert(
                wait_until(30, 5, 5,
                            lambda: dut_channel not in get_normalized_portchannel_members(asichost, portchannel)),
                "{} was not removed from {}".format(dut_channel, portchannel)
            )

        if not status:
            logger.error("Channelization interface ping failure on %s (%s)", portchannel, dut_channel)
            assert False, "Ping failed on channelized interface"
