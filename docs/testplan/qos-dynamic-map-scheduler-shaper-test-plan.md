- [Overview](#overview)
   - [Scope](#scope)
   - [Testbed](#testbed)
   - [Setup Configuration](#setup-configuration)
      - [LogAnalyzer policy for QoS checks](#loganalyzer-policy-for-qos-checks)
      - [Interfaces and packet path used in every test case (T0 and T1)](#interfaces-and-packet-path-used-in-every-test-case-t0-and-t1)
      - [Complete default QoS configuration on the packet path](#complete-default-qos-configuration-on-the-packet-path-before-any-test-case)
      - [Setup of DUT switch](#setup-of-dut-switch)
      - [Setup of PTF host](#setup-of-ptf-host)
      - [QoS tables and CLI used in this plan](#qos-tables-and-cli-used-in-this-plan)
      - [Note](#note)
      - [Polling for conditions instead of fixed sleeps](#polling-for-conditions-instead-of-fixed-sleeps)
      - [Shell helpers on the DUT](#shell-helpers-on-the-dut)
- [Test cases](#test-cases)
   - [Test case 1 - Dynamic DSCP to TC remap under traffic](#test-case--1---dynamic-dscp-to-tc-remap-under-traffic)
   - [Test case 2 - Dynamic TC to queue remap under traffic](#test-case--2---dynamic-tc-to-queue-remap-under-traffic)
   - [Test case 3 - Per-Port DSCP-to-TC Mapping Override and Queue Selection](#test-case--3---per-port-dscp-to-tc-mapping-override-and-queue-selection)
   - [Test case 4 - Strict and DWRR scheduler programming on two queues](#test-case--4---strict-and-dwrr-scheduler-programming-on-two-queues)
   - [Test case 5 - Add and remove a queue scheduler binding under traffic](#test-case--5---add-and-remove-a-queue-scheduler-binding-under-traffic)
   - [Test case 6 - Egress shaper (pir) on a queue](#test-case--6---egress-shaper-pir-on-a-queue)
   - [Test case 7 - Shaper above the offered rate and shaper removal](#test-case--7---shaper-above-the-offered-rate-and-shaper-removal)
   - [Test case 8 - Apply and modify a shaper under traffic](#test-case--8---apply-and-modify-a-shaper-under-traffic)
   - [Test case 9 - Scheduler configuration validation through Generic Config Updater and orchagent robustness](#test-case--9---scheduler-configuration-validation-through-generic-config-updater-and-orchagent-robustness)
   - [Test case 10 - Persistence of runtime QoS configuration across config save, config reload and swss restart](#test-case--10---persistence-of-runtime-qos-configuration-across-config-save-config-reload-and-swss-restart)
   - [Test case 11 - Shaper rate is metered in bytes and does not depend on the frame size](#test-case--11---shaper-rate-is-metered-in-bytes-and-does-not-depend-on-the-frame-size)
   - [Test case 12 - One shared scheduler profile on two queues shapes each queue separately](#test-case--12---one-shared-scheduler-profile-on-two-queues-shapes-each-queue-separately)
   - [Test case 13 - DSCP entry removed from the active DSCP_TO_TC_MAP](#test-case--13---dscp-entry-removed-from-the-active-dscp_to_tc_map)
   - [Test case 14 - DSCP_TO_TC_MAP, TC_TO_QUEUE_MAP and PORT_QOS_MAP validation through Generic Config Updater](#test-case--14---dscp_to_tc_map-tc_to_queue_map-and-port_qos_map-validation-through-generic-config-updater)
   - [Test case 15 - Delete a DSCP_TO_TC_MAP that is still bound to a port](#test-case--15---delete-a-dscp_to_tc_map-that-is-still-bound-to-a-port)

## Overview
The Overview section provides a high-level understanding of what the document is about. It sets the context for runtime QoS testing (DSCP/TC/queue maps, schedulers and shapers) and validation on the DUT (Device Under Test). The same test cases and the same configuration steps run on a T0 and on a T1 testbed; only the three ports, the PTF interfaces and the addresses used by the traffic differ; both name sets are listed in "Interfaces and packet path".

## Scope
The test targets a running SONiC system with its normal T0 or T1 deployment configuration (VLAN, PortChannel, BGP to the ARISTA peers) and PTF traffic only: every flow is sent by the scapy script `/tmp/send_flow.py` on the PTF host, no hardware traffic generator is used.

The purpose of this test is to verify QoS behaviour that is driven through the SONiC CONFIG_DB QoS tables while traffic is running: runtime changes of `DSCP_TO_TC_MAP` and `TC_TO_QUEUE_MAP` (and rebinding a different `DSCP_TO_TC_MAP` to one ingress port), the `SCHEDULER` object (`STRICT` and `DWRR`, `weight`, `pir`) bound to a queue through `QUEUE|<port>|<queue>`, and validation of invalid scheduler configuration. Cases 10 to 15 extend this with: persistence of the runtime QoS configuration across `config save`/`config reload`/`swss` restart, byte-based shaper metering for different frame sizes, one scheduler profile shared by two queues, a DSCP entry removed from the active map, Generic Config Updater validation of the map tables, and deleting a map that a port still references.

These cases are additions to `tests/qos`. The existing SAI/PTF suite there (`test_qos_sai.py`, `qos_sai_base.py`) checks the static ASIC data path (buffer, PFC, DWRR share, DSCP-to-queue mapping). It does not change a map or a scheduler at runtime, test strict priority, test a queue shaper, or validate scheduler configuration, which is what this plan covers. The DWRR bandwidth-share matrix and the runtime DWRR weight change are already covered by `testQosSaiDwrr` and `testQosSaiDwrrWeightChange` and are not repeated here.

## Testbed
The supported base topologies are T0 and T1 with one DUT and a PTF host. The DUT keeps its deployment configuration: the ARISTA peers, BGP sessions, VLAN and PortChannel configuration are provided by the testbed deployment and are **not created, modified, moved or removed** by this plan. The plan adds no IP address to any DUT port and none to the PTF; the only DUT routing change is one static `/32` test route that is removed in the last setup step.

Every case needs three DUT ports connected to the PTF host: one egress port and two ingress ports (the second ingress port is only used by case 4 and the multi-flow cases). All traffic comes from the PTF host, so the offered rate is limited to what scapy sends (tens of Mbps): the plan never congests the 10G egress port, and the shaper cases use a low `pir` below the offered rate instead of a line-rate flow. Multi-ASIC execution is conditional: see the Note section.

| | T0 | T1 |
|---|---|---|
| DUT role | Server-facing ToR: servers are untagged members of VLAN 1000 (`192.168.0.1/21`, `fc02:1000::1/64`), uplinks are PortChannels to the ARISTA T1 peers | Leaf: routed `/31` and `/127` point-to-point links to the ARISTA T2 peers and to the ARISTA T0 peers |
| BGP | DUT AS 65100, 4 ARISTA T1 peers, AS 64600 (`10.0.0.57`, `.59`, `.61`, `.63`; `fc00::72`, `::76`, `::7a`, `::7e`) | ARISTA T2 peers AS 65200 (`10.0.0.1` ... `10.0.0.31`), ARISTA T0 peers AS 64001 ... 64010 (`10.0.0.33` ...) |
| Traffic enters on | Two untagged VLAN 1000 member ports (server ports) | Two routed downlinks to ARISTA T0 peers |
| Traffic leaves on | One member port of an uplink PortChannel toward an ARISTA T1 peer | One routed uplink to an ARISTA T2 peer |

## Setup Configuration
This section defines how the three ports and the addresses are chosen on a T0 or a T1 testbed, the DUT and PTF preparation, the QoS tables and the helpers the test cases use. Every test case then lists exactly what to configure on the DUT and what to send from the PTF.

#### LogAnalyzer policy for QoS checks

- Run LogAnalyzer from immediately before the first config change of a test case through its cleanup; an interrupted or missing capture is not a pass.
- Pass only with no new `orchagent`/`syncd` errors, crashes or exceptions; the ignore list is empty unless exact approved exceptions are documented. Test case 9 injects invalid scheduler entries on purpose; its only allowed exceptions are log lines that contain `qos_test_bad`, `qos_test_bad2` or `qos_test_ref`. Test case 15 deletes a map that a port still references; its only allowed exceptions are log lines that contain `qos_test_gone`. Test case 10 reloads the system: its LogAnalyzer window starts after the reload has completed (start-up noise of `config reload`/`swss` restart is not evaluated, and this is the only case with that rule). Test cases 11 to 14 allow no exceptions.

```text
(?i)(orchagent|syncd).*(error|critical|fatal|exception|assert|crash|segmentation fault|core dump|abnormal exit)
(?i)(error|critical|fatal|exception|assert|crash|segmentation fault|core dump|abnormal exit).*(orchagent|syncd)
```

#### Interfaces and packet path used in every test case (T0 and T1)

The commands of every test case use shell variables for the items that differ between T0 and T1 (`$IN_PORT`, `$IN_PORT2`, `$NEXTHOP`, `$PTF_IF1`, `$PTF_IF2`, `$SRC1`, `$SRC2`). They are set once by the file `/tmp/qos_env.sh`, which is created on the DUT and on the PTF host (same content) and sourced at the start of every shell. Nothing in a test case has to be edited when the testbed is T0 or T1: choose `TOPO` once. The QoS configuration itself (DSCP, TC, queue, scheduler names, weights, `pir`) and the egress port `Ethernet0` are identical on T0 and T1. The T0 and T1 columns of the table below and of the "Interfaces and datapath" table of each case only document what the variables resolve to.

**Topology selector** (create on the DUT and on the PTF host; set `TOPO` to `t0` or `t1`; if your DUT uses other ports, pick them as in "Setup of DUT switch" step 1 and change only the values below):

```text
cat > /tmp/qos_env.sh <<'EOF'
TOPO=t0                                  # t0 or t1: the only line to change
if [ "$TOPO" = t0 ]; then
  IN_PORT=Ethernet8   ; IN_PORT2=Ethernet16   ; NEXTHOP=10.0.0.57
  PTF_IF1=eth2        ; PTF_IF2=eth4
  SRC1=192.168.0.100  ; SRC2=192.168.0.101
else
  IN_PORT=Ethernet64  ; IN_PORT2=Ethernet68   ; NEXTHOP=10.0.0.1
  PTF_IF1=eth16       ; PTF_IF2=eth17
  SRC1=10.0.0.33      ; SRC2=10.0.0.35
fi
export TOPO IN_PORT IN_PORT2 NEXTHOP PTF_IF1 PTF_IF2 SRC1 SRC2
EOF
. /tmp/qos_env.sh ; echo "$TOPO $IN_PORT $IN_PORT2 $NEXTHOP $PTF_IF1 $PTF_IF2 $SRC1 $SRC2"
```

The DUT does not use `PTF_IF*`/`SRC*` and the PTF does not use `IN_PORT*`/`NEXTHOP`, so a copy of the same file on both hosts is harmless.

**Interface table** (the one place where T0 and T1 differ):

| Item | T0 (name used in the commands) | T1 | Meaning |
|---|---|---|---|
| Ingress port 1 (DUT) | `Ethernet8` | `Ethernet64` | Receives flow 1 from the PTF. `PORT_QOS_MAP\|<this port>` `dscp_to_tc_map` classifies the packet. T0: untagged member of VLAN 1000. T1: routed /31 link to an ARISTA T0 peer. |
| Ingress port 2 (DUT) | `Ethernet16` | `Ethernet68` | Receives flow 2 (only in the cases that need two flows from two ports: 3 and 4). Same kind of port as ingress port 1. |
| Egress port (DUT) | `Ethernet0` | `Ethernet0` | Every packet leaves here. `tc_to_queue_map`, `QUEUE\|Ethernet0\|<queue>` and all queue counters are on this port. T0: a member of `PortChannel101`. T1: routed /31 link to an ARISTA T2 peer. |
| PTF interface to ingress port 1 | `eth2` | `eth16` | The interface `send_flow.py` sends on for flow 1. |
| PTF interface to ingress port 2 | `eth4` | `eth17` | The interface for flow 2. |
| PTF interface to the egress port | `eth0` | `eth0` | Optional receive check. |
| IP source of flow 1 | `192.168.0.100` | `10.0.0.33` | T0: unused address in the VLAN 1000 subnet `192.168.0.1/21`. T1: the ARISTA T0 peer address of the ingress link. |
| IP source of flow 2 | `192.168.0.101` | `10.0.0.35` | Same, for ingress port 2. |
| IP destination of every flow | `198.51.100.10` | `198.51.100.10` | A documentation address that exists nowhere on the testbed; it is reached only through the static test route. |
| Next hop of the test route | `10.0.0.57` | `10.0.0.1` | The ARISTA peer on the egress link. T0: ARISTA01T1 over `PortChannel101`. T1: ARISTA01T2. |
| Ethernet destination of every flow | `00:11:22:33:44:55` | same | The DUT MAC (example value). Read the real one with `sonic-db-cli CONFIG_DB HGET "DEVICE_METADATA\|localhost" mac` and use it everywhere. |

**Packet path on T0** (every step is an interface of the DUT or the PTF):

```text
PTF eth2   src 192.168.0.100, dst MAC <DUT MAC>, dst IP 198.51.100.10, UDP 1234 -> 5678, DSCP per flow
   |  cable
   v
DUT Ethernet8        VLAN 1000 untagged member, ingress port 1
                     PORT_QOS_MAP|Ethernet8  dscp_to_tc_map = AZURE   (packet DSCP -> TC)
   |
   v
DUT Vlan1000         192.168.0.1/21, the DUT routes the packet
                     static route 198.51.100.10/32 via 10.0.0.57        (added in setup step 3)
   |
   v
DUT PortChannel101   10.0.0.56/31, LAG hash picks the member Ethernet0
   |
   v
DUT Ethernet0        egress port
                     PORT_QOS_MAP|Ethernet0  tc_to_queue_map = AZURE   (TC -> queue 0..7)
                     QUEUE|Ethernet0|<queue> scheduler = <name>        (how the queue is served)
                     show queue counters Ethernet0  row UC<queue>      (the check)
   |  cable
   v
ARISTA01T1 10.0.0.57  (BGP AS 64600, owned by the deployment, not touched)
```

**Packet path on T1**:

```text
PTF eth16  src 10.0.0.33, dst MAC <DUT MAC>, dst IP 198.51.100.10, UDP 1234 -> 5678, DSCP per flow
   |  cable
   v
DUT Ethernet64       routed port 10.0.0.32/31 (peer ARISTA T0 10.0.0.33), ingress port 1
                     PORT_QOS_MAP|Ethernet64 dscp_to_tc_map = AZURE   (packet DSCP -> TC)
   |
   v
DUT routing          static route 198.51.100.10/32 via 10.0.0.1           (added in setup step 3)
   |
   v
DUT Ethernet0        routed port 10.0.0.0/31, egress port
                     PORT_QOS_MAP|Ethernet0  tc_to_queue_map = AZURE   (TC -> queue 0..7)
                     QUEUE|Ethernet0|<queue> scheduler = <name>
                     show queue counters Ethernet0  row UC<queue>      (the check)
   |  cable
   v
ARISTA01T2 10.0.0.1  (BGP AS 65200, owned by the deployment, not touched)
```

Flow 2 takes the same path from `eth4` -> `Ethernet16` (T0) or `eth17` -> `Ethernet68` (T1) to the same egress port.

Notes:

- The PTF interface index N (`eth2`, `eth4`, ...) is what pytest reads from `mg_facts["minigraph_ptf_indices"]["Ethernet8"]` (`tests/qos/qos_sai_base.py` uses the same lookup). On a standard layout it equals the DUT port index (`Ethernet0` -> `eth0`, `Ethernet8` -> `eth2`, ...). Confirm once: send a few packets on `eth2` and check that `show interfaces counters -i Ethernet8` RX_OK increases.
- T0 only: `Ethernet0` is one member of `PortChannel101`. If the chosen PortChannel has more members, the member that carries the flows is the one whose `UC` counters increase when the first flow of test case 1 is sent; use that member as the egress port everywhere. The flow tuple (IP addresses, UDP ports 1234/5678) is the same in every case, so the LAG hash keeps using that member.
- The ARISTA, BGP, VLAN and PortChannel configuration is read-only. The ports are used exactly as the deployment configured them; nothing is released from a VLAN or PortChannel, so there is nothing to restore except what this plan itself changes.

**Existing T0 and T1 configuration that these values come from (read-only reference):**

T0 `show vlan brief` (VLAN 1000, untagged server ports):

```text
+-----------+-----------------+-------------+----------------+-------------+-----------------------+
|   VLAN ID | IP Address      | Ports       | Port Tagging   | Proxy ARP   | DHCP Helper Address   |
+===========+=================+=============+================+=============+=======================+
|      1000 | 192.168.0.1/21  | Ethernet8   | untagged       | disabled    | 192.0.0.1             |
|           | fc02:1000::1/64 | Ethernet16  | untagged       |             |                       |
|           |                 | ...         | ...            |             |                       |
|           |                 | Ethernet192 | untagged       |             |                       |
+-----------+-----------------+-------------+----------------+-------------+-----------------------+
```

T0 BGP (`show ip bgp summary`, `show ipv6 bgp summary`): local AS 65100, four established neighbors, all AS 64600.

| Neighbor (IPv4) | Neighbor (IPv6) | Name | AS |
|---|---|---|---|
| `10.0.0.57` | `fc00::72` | ARISTA01T1 | 64600 |
| `10.0.0.59` | `fc00::76` | ARISTA02T1 | 64600 |
| `10.0.0.61` | `fc00::7a` | ARISTA03T1 | 64600 |
| `10.0.0.63` | `fc00::7e` | ARISTA04T1 | 64600 |

T1 BGP: ARISTA T2 neighbors AS 65200 at `10.0.0.1`, `10.0.0.3`, ... `10.0.0.31` (16 peers); ARISTA T0 neighbors AS 64001, 64002, ... at `10.0.0.33` and following odd addresses. Each is a `/31` (IPv4) or `/127` (IPv6) link, DUT on the even address.

**How a DSCP value ends up in a queue (the three CONFIG_DB steps the test cases change):**

```text
 packet DSCP --(DSCP_TO_TC_MAP|AZURE)--> TC --(TC_TO_QUEUE_MAP|AZURE)--> queue 0..7
                                                                              |
                          QUEUE|Ethernet0|<queue>  field "scheduler"  -->  SCHEDULER|<name>
                          (decides how this queue is served: STRICT, DWRR weight, pir shaper)
```

- `DSCP_TO_TC_MAP` is applied on the port where the packet **enters** (`Ethernet8`, `Ethernet16` on T0; `Ethernet64`, `Ethernet68` on T1), through the field `dscp_to_tc_map` of `PORT_QOS_MAP|<ingress port>`.
- `TC_TO_QUEUE_MAP` and the `QUEUE|...|scheduler` binding are applied on the port where the packet **leaves** (`Ethernet0`).
- By default all ports point to the same map named `AZURE`, so one change to `DSCP_TO_TC_MAP|AZURE` affects all of them. This is the same on T0 and T1.

**Other fixed values:**

| Item | Value | Meaning |
|---|---|---|
| DSCP to TC map name | `AZURE` | Field `dscp_to_tc_map` of `PORT_QOS_MAP\|Ethernet8`, `PORT_QOS_MAP\|Ethernet16` and `PORT_QOS_MAP\|Ethernet0` (T1: `Ethernet64`, `Ethernet68`, `Ethernet0`) |
| TC to queue map name | `AZURE` | Field `tc_to_queue_map` of `PORT_QOS_MAP\|Ethernet0` |
| Lossless queues | 3 and 4 | `PORT_QOS_MAP\|Ethernet0` field `pfc_enable` = `3,4`. PFC/lossless queues are never remapped or rescheduled in this plan. |
| Port speed assumed in the rate numbers | 10G on all three ports | 10G = 10000 Mbps. The PTF-only rates of this plan do not depend on the port speed. |

**Default mapping of the DSCP values used by the test cases** (check it on your image in "Setup of DUT switch", step 4).

How to read the table: the PTF puts the **DSCP** number in the IP header (the `--dscp` argument). The IP **TOS** byte is DSCP x 4 (DSCP 18 -> 18 x 4 = 72 = `0x48`); that is the value you see in `tcpdump` (`tos 0x48`). The DUT maps DSCP to a **TC** (traffic class) and the TC to a **queue**; the packet is counted on that queue in `show queue counters Ethernet0` (row `UC<queue>`).

| DSCP | IP TOS (hex) | TC (default) | Queue (default) | Used for |
|---|---|---|---|---|
| 8 | `0x20` | 0 | 0 | lossy low queue, control flow |
| 18 | `0x48` | 1 | 1 | lossy queue under test |
| 5 | `0x14` | 2 | 2 | lossy queue under test |
| 46 | `0xb8` | 5 | 5 | lossy queue under test |
| 48 | `0xc0` | 6 | 6 | lossy, not used by the tests |
| 3 | `0x0c` | 3 | 3 | lossless, not used by the tests |

#### Complete default QoS configuration on the packet path (before any test case)

This is the configuration every test case starts from and returns to. It is what "Setup of DUT switch" step 4 and step 5 read back; if your image prints other values, record them and use those wherever a test case says "default". Nothing below is changed by the setup; the test cases change only the entries they list.

**1. Ports, with the CONFIG_DB entry that binds each QoS map to the port**

| Port (T0 / T1) | Role | `PORT_QOS_MAP\|<port>` fields that this plan relies on |
|---|---|---|
| `Ethernet8` / `Ethernet64` | ingress 1 | `dscp_to_tc_map` = `AZURE` |
| `Ethernet16` / `Ethernet68` | ingress 2 | `dscp_to_tc_map` = `AZURE` |
| `Ethernet0` / `Ethernet0` | egress | `dscp_to_tc_map` = `AZURE`, `tc_to_queue_map` = `AZURE`, `pfc_enable` = `3,4` |

Other fields (`pfc_to_queue_map`, `pfc_to_pg_map`, ...) are never touched.

**2. `DSCP_TO_TC_MAP|AZURE`** (all 64 entries, shown as `DSCP:TC`; read it with `sonic-db-cli CONFIG_DB HGETALL "DSCP_TO_TC_MAP|AZURE"`)

```text
DSCP  0- 7 :   0:1   1:1   2:1   3:3   4:4   5:2   6:1   7:1
DSCP  8-15 :   8:0   9:1  10:1  11:1  12:1  13:1  14:1  15:1
DSCP 16-23 :  16:1  17:1  18:1  19:1  20:1  21:1  22:1  23:1
DSCP 24-31 :  24:1  25:1  26:1  27:1  28:1  29:1  30:1  31:1
DSCP 32-39 :  32:1  33:1  34:1  35:1  36:1  37:1  38:1  39:1
DSCP 40-47 :  40:1  41:1  42:1  43:1  44:1  45:1  46:5  47:1
DSCP 48-55 :  48:6  49:1  50:1  51:1  52:1  53:1  54:1  55:1
DSCP 56-63 :  56:1  57:1  58:1  59:1  60:1  61:1  62:1  63:1
```

The entries the test cases use: DSCP 8 -> TC 0, DSCP 18 -> TC 1, DSCP 5 -> TC 2, DSCP 46 -> TC 5.

**3. `TC_TO_QUEUE_MAP|AZURE`** (read it with `sonic-db-cli CONFIG_DB HGETALL "TC_TO_QUEUE_MAP|AZURE"`)

```text
TC 0 -> queue 0     TC 1 -> queue 1     TC 2 -> queue 2     TC 3 -> queue 3
TC 4 -> queue 4     TC 5 -> queue 5     TC 6 -> queue 6     TC 7 -> queue 7
```

**4. Scheduler binding of each queue of the egress port** (after the range keys are split in setup step 5; read it with `sonic-db-cli CONFIG_DB KEYS "QUEUE|Ethernet0|*"`)

```text
QUEUE|Ethernet0|0   scheduler = scheduler.0     (lossy)
QUEUE|Ethernet0|1   scheduler = scheduler.0     (lossy)
QUEUE|Ethernet0|2   scheduler = scheduler.0     (lossy)
QUEUE|Ethernet0|3   scheduler = scheduler.1     (lossless, never changed)
QUEUE|Ethernet0|4   scheduler = scheduler.1     (lossless, never changed)
QUEUE|Ethernet0|5   scheduler = scheduler.0     (lossy)
QUEUE|Ethernet0|6   scheduler = scheduler.0     (lossy)
```

**5. Default schedulers** (read it with `sonic-db-cli CONFIG_DB HGETALL "SCHEDULER|scheduler.0"`)

```text
SCHEDULER|scheduler.0   type = DWRR   weight = 14
SCHEDULER|scheduler.1   type = DWRR   weight = 15
```

No default scheduler has `pir`, so no queue is shaped by default.

**6. What the DUT does with one packet** (flow DSCP 18 as the example, T0 names; the test cases give this table for each of their flows)

| Step | Where | Table and field | Value |
|---|---|---|---|
| 1. Packet enters | `Ethernet8` | the IP header | DSCP 18 (TOS `0x48`) |
| 2. Classification | `Ethernet8` | `PORT_QOS_MAP\|Ethernet8` `dscp_to_tc_map` = `AZURE`, then `DSCP_TO_TC_MAP\|AZURE` entry `18` | TC 1 |
| 3. Routing | DUT | static route `198.51.100.10/32` via `10.0.0.57` | out of `PortChannel101`, member `Ethernet0` |
| 4. Queue selection | `Ethernet0` | `PORT_QOS_MAP\|Ethernet0` `tc_to_queue_map` = `AZURE`, then `TC_TO_QUEUE_MAP\|AZURE` entry `1` | queue 1 |
| 5. Scheduling | `Ethernet0` | `QUEUE\|Ethernet0\|1` `scheduler` = `scheduler.0`, then `SCHEDULER\|scheduler.0` | DWRR weight 14, no shaper |
| 6. Counter | `Ethernet0` | `show queue counters Ethernet0`, row `UC1` | packets of the flow |

#### DSCP, TC, PG, PFC priority and queue: what each field is and how one packet flows through them

The test cases below change only the DSCP-to-TC map, the TC-to-queue map and the schedulers. Before reading them, keep apart five identifiers that often carry the same number but are different things. The worked example uses a DSCP 3 packet because DSCP 3, TC 3, PG 3 and queue 3 are the lossless path in the default configuration; the test cases themselves use the lossy DSCP 18, 8, 5 and 46.

**1. The five identifiers**

| Term | What it identifies | Where it is used |
|---|---|---|
| DSCP | IP Differentiated Services Code Point, 0 to 63 | In the IP header of the packet. Used for ingress classification and, if configured, for remarking at egress. |
| TC | Internal traffic class, usually 0 to 7 | Internal to the DUT. Selects the ingress priority group and the egress queue. It is never sent on the wire. |
| PG | Ingress priority group, usually 0 to 7 | Ingress buffering and the lossless/PFC buffer thresholds of the ingress port. |
| PFC priority | 802.1Qbb priority, 0 to 7 | Link-level pause of one priority on one Ethernet link. |
| Queue | Egress transmit queue, usually 0 to 7 | Buffering and scheduling before the packet leaves the egress port (the `UC0` to `UC7` rows of `show queue counters`). |

Do not infer "PG 3 means queue 3". In the default configuration both are 3 only because two different maps happen to be identity maps: `TC 3 -> PG 3` and `TC 3 -> queue 3`.

**2. Which PFC priorities are enabled**

`PORT_QOS_MAP|<port>` contains `pfc_enable = 3,4`:

| PFC priority | State | Meaning |
|---|---|---|
| 0, 1, 2 | Disabled | No PFC pause for these priorities on these ports. |
| 3 | Enabled | PFC pause is allowed for priority 3. |
| 4 | Enabled | PFC pause is allowed for priority 4. |
| 5, 6, 7 | Disabled | No PFC pause for these priorities on these ports. |

`pfc_enable` only says which priorities may be paused. It does not say which PFC priority a packet with a given DSCP receives; that is decided by the separate DSCP-to-flow-control map (field 3 below).

**3. Field-by-field meaning of the QoS configuration**

| Field or object | Purpose | Value in the default configuration of this plan |
|---|---|---|
| `dscp_to_tc_map` (field of `PORT_QOS_MAP\|<port>`) | Binds the DSCP-to-TC map to the port. | `AZURE` |
| `DSCP_TO_TC_MAP\|AZURE` | The table itself: incoming DSCP to internal TC. | DSCP 3 -> TC 3; DSCP 18 -> TC 1 (changed by test case 1). |
| `tc_to_pg_map` | Binds the TC-to-PG map to the port. | `AZURE` |
| `TC_TO_PRIORITY_GROUP_MAP\|AZURE` | The table itself: TC to ingress priority group. | TC 3 -> PG 3 in the supplied configuration (identity). Read it, do not assume it for other TCs. |
| `dscp_to_fc_map` | Binds the DSCP-to-flow-control-priority map to the port. A separate classification, not the same as `dscp_to_tc_map`. | `AZURE` |
| `DSCP_TO_FC_MAP\|AZURE` | The table itself: incoming DSCP to the PFC priority that is paused for it. | Contents not part of the supplied data: read it before stating the PFC priority of any DSCP. |
| `pfc_enable` | Which PFC priorities are enabled on the port. | `3,4` |
| `pfc_to_queue_map` | Maps a PFC priority received from the peer to the local queue that is paused. It is not the DSCP classifier. | `AZURE`: priority 3 -> queue 3, priority 4 -> queue 4. |
| `BUFFER_PG\|<port>\|<pg>` | Ingress buffer profile of a PG of the ingress port. | Lossless profile on PG 3-4 for the ports that carry lossless traffic. A profile shown for `Ethernet0` is no proof for `Ethernet8` or `Ethernet50`: read the exact ingress port. |
| `tc_to_queue_map` | Binds the TC-to-queue map to the egress port. | `AZURE` |
| `TC_TO_QUEUE_MAP\|AZURE` | The table itself: TC to egress queue. | Identity: TC n -> queue n. |
| `BUFFER_QUEUE\|<port>\|<queues>` | Egress buffer profile of the queues of the egress port. | Queues 3-4 use a lossless profile on the egress ports that carry lossless traffic; read the exact egress port. |
| `TC_TO_DSCP_MAP` (remarking) | Maps TC to the DSCP written into the packet at egress, only when remarking is configured. | Only TC 5 -> DSCP 10 and TC 6 -> DSCP 20 in the supplied data; no TC 3 entry. |
| `QUEUE\|<port>\|<q>` `scheduler` and `SCHEDULER\|<name>` | How the egress queue is serviced (type, weight, `pir`). | See "Complete default QoS configuration", sections 4 and 5. This is what test cases 4 to 8 change. |

**4. End-to-end flow of one DSCP 3 packet (example port `Ethernet50`; in this plan the ingress port is `Ethernet8` or `Ethernet64`)**

| Step | What happens | Table that decides | Result for the example |
|---|---|---|---|
| 1 | The packet arrives on the ingress port with IP DSCP 3. The DSCP is a header field, not a PFC priority. | the IP header | DSCP 3 |
| 2 | The DSCP is classified into a traffic class with the map bound by `dscp_to_tc_map`. | `DSCP_TO_TC_MAP\|AZURE` | TC 3 |
| 3 | The TC selects the ingress priority group, where the DUT accounts for and buffers the packet while it is processed. | `TC_TO_PRIORITY_GROUP_MAP\|AZURE`, then `BUFFER_PG\|<ingress port>\|3` | PG 3 (the PG profile must be checked on the actual ingress port) |
| 4 | The DSCP is classified into a PFC priority with the separate map bound by `dscp_to_fc_map`. | `DSCP_TO_FC_MAP\|AZURE` (contents to be read) | Unknown until read. If it gives priority 3 or 4, PFC is eligible (`pfc_enable = 3,4`); priority 0 would not be (not enabled). |
| 5 | PFC pause is generated hop by hop: when the occupancy of the lossless PG reaches its XOFF threshold, the DUT sends a PFC pause frame for that priority to the directly connected upstream device; when occupancy falls to XON, the pause is released. | PG buffer profile (XOFF/XON) of the ingress port | Not established by the configuration alone: it needs congestion and a PFC-capable peer. |
| 6 | The forwarding lookup selects the egress port, then the TC selects the egress queue. | route or MAC lookup, then `TC_TO_QUEUE_MAP\|AZURE` | TC 3 -> queue 3 (the egress port may differ from the ingress port) |
| 7 | The egress scheduler decides when the queue is serviced and the packet is transmitted. | `QUEUE\|<egress port>\|3` `scheduler`, `SCHEDULER\|<name>` | Depends on the scheduler attached to queue 3 of the egress port; read it. If no `TC_TO_DSCP_MAP` entry or other remarking policy applies to TC 3, the packet leaves with DSCP 3. |

Facts about the PFC step (step 5): XOFF is the congestion threshold at which the pause is sent, XON is the resume threshold at which it is lifted. PFC is per priority and per link, it does not pause the packet end to end, and it does not select the egress queue. The upstream neighbor must support and configure PFC compatibly.

**5. Two separate paths (do not mix them)**

| Ingress classification and PFC path | Egress forwarding and queue path |
|---|---|
| DSCP -> TC -> PG | forwarding selects the egress port |
| DSCP -> flow-control (PFC) priority, separate map | TC -> queue |
| `pfc_enable` selects which PFC priorities are enabled | `BUFFER_QUEUE` gives the queue its buffer profile |
| The ingress PG buffer (XOFF) may trigger a pause towards the upstream device | The scheduler services the queue and the packet is transmitted |

**6. Commands that read every table named above (DUT; replace the ports)**

The ingress port is `$IN_PORT` (T0 `Ethernet8`, T1 `Ethernet64`) and the egress port is `Ethernet0`. `sonic-db-cli CONFIG_DB` and `redis-cli -n 4` read the same CONFIG_DB.

```text
sonic-db-cli CONFIG_DB HGETALL "DSCP_TO_TC_MAP|AZURE"                  # DSCP -> TC (64 fields)
sonic-db-cli CONFIG_DB HGETALL "TC_TO_PRIORITY_GROUP_MAP|AZURE"        # TC -> PG
sonic-db-cli CONFIG_DB HGETALL "DSCP_TO_FC_MAP|AZURE"                  # DSCP -> PFC priority (separate map)
sonic-db-cli CONFIG_DB HGETALL "PORT_QOS_MAP|$IN_PORT"                # which maps the ingress port uses, and pfc_enable
sonic-db-cli CONFIG_DB HGETALL "PORT_QOS_MAP|Ethernet0"                # which maps the egress port uses
sonic-db-cli CONFIG_DB HGETALL "MAP_PFC_PRIORITY_TO_QUEUE|AZURE"       # PFC priority -> paused queue
sonic-db-cli CONFIG_DB KEYS "BUFFER_PG|$IN_PORT|*"                    # PG buffer profile of the ingress port
sonic-db-cli CONFIG_DB KEYS "BUFFER_QUEUE|Ethernet0|*"                 # queue buffer profile of the egress port
sonic-db-cli CONFIG_DB HGETALL "TC_TO_QUEUE_MAP|AZURE"                 # TC -> queue
sonic-db-cli CONFIG_DB HGETALL "TC_TO_DSCP_MAP|AZURE"                  # TC -> DSCP remarking, if any
show pfc counters                                                      # PFC pause frames received and sent per priority
```

Table names and `show` command support vary by SONiC release and platform. If a key is absent, read the corresponding table of the generated platform QoS configuration (`/usr/share/sonic/device/<platform>/<hwsku>/buffers.json.j2` and `qos.json.j2`) and record what the image uses.

**7. What is confirmed and what must be verified on the DUT before a case relies on it**

| Item | Status from the supplied configuration |
|---|---|
| DSCP 3 -> TC 3 | Confirmed |
| TC 3 -> PG 3 | Confirmed |
| TC 3 -> queue 3 | Confirmed |
| PFC priorities 3 and 4 enabled | Confirmed for the ports covered by the shown `PORT_QOS_MAP` |
| DSCP 3 -> PFC priority | Not confirmed: needs the contents of `DSCP_TO_FC_MAP\|AZURE` |
| Ingress PG 3 lossless profile on the ingress port | Not confirmed: the supplied `BUFFER_PG` examples were for `Ethernet0` to `Ethernet2` |
| Egress queue 3 lossless profile | Shown for `Ethernet50`, `Ethernet52`, `Ethernet54`, `Ethernet56`; verify the actual egress port |
| Queue 3 scheduler attachment and behaviour | Not confirmed from the supplied entries |
| TC 3 DSCP remarking | No TC 3 entry supplied; check for other remarking policies |

A configured PFC priority does not mean pause frames are being sent. Actual pause behaviour depends on classification, buffer thresholds, congestion, link configuration and peer support. This is why the test cases below use lossy traffic (DSCP 18, 8, 5, 46) and treat any increase of `show pfc counters` as unexpected.


#### Setup of DUT switch
Run once, in this order, before the first test case. The DUT must be on its default QoS configuration (`sudo config qos reload` if unsure). Steps 1 and 2 only read the configuration.

1. Create `/tmp/qos_env.sh` as shown in "Topology selector" (set `TOPO` to `t0` or `t1`), source it, then read the topology and confirm that the ports of the interface table exist and have the roles shown there (read-only). If your DUT uses other ports, pick them from this output and change only their values in `/tmp/qos_env.sh`.

   ```text
   . /tmp/qos_env.sh
   show vlan brief                                  # T0: VLAN 1000 and its untagged member ports -> Ethernet8, Ethernet16
   show interfaces portchannel                      # T0: PortChannel101..104 and their member ports -> Ethernet0
   show ip interfaces                               # T1: the routed /31 links to the T2 and T0 peers
   show ip bgp summary                              # peers must be Established: T0 AS 64600, T1 AS 65200 (T2) and AS 64001... (T0)
   show ipv6 bgp summary
   show interfaces status                           # chosen ports oper up, speed 10G (see the rate numbers)
   sonic-db-cli CONFIG_DB HGET "DEVICE_METADATA|localhost" mac       # 00:11:22:33:44:55
   ip neigh show $NEXTHOP                          # next hop resolved (REACHABLE/STALE) because BGP is up
   ```

2. Check that the chosen ports are usable as they are. Nothing is added, removed or moved.

   ```text
   show interfaces status Ethernet0                  # oper up
   show interfaces status $IN_PORT                # oper up
   show interfaces status $IN_PORT2                # oper up
   ```

   The three ports must have the roles of the interface table (T0: `Ethernet8` and `Ethernet16` are VLAN 1000 members and `Ethernet0` is a PortChannel101 member; T1: `Ethernet64`, `Ethernet68` and `Ethernet0` are routed links). If a port is not up, choose another port of the same role and change its value in `/tmp/qos_env.sh`.

3. Add the one static test route that forces every flow out of `Ethernet0` (the only routing change of the plan; removed in step 7), and confirm it.

   ```text
   sudo config route add prefix 198.51.100.10/32 nexthop $NEXTHOP
   show ip route 198.51.100.10/32                         # via $NEXTHOP (T0 10.0.0.57, T1 10.0.0.1)
   ip route get 198.51.100.10                             # T0: dev PortChannel101 (the PortChannel of Ethernet0); T1: dev Ethernet0
   ```

   `$NEXTHOP` is `10.0.0.57` (ARISTA01T1) on T0 and `10.0.0.1` (ARISTA01T2) on T1, so the same command is used on both.

4. Confirm the default QoS mapping for the DSCP values used by the plan.

   ```text
   sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|Ethernet0" dscp_to_tc_map       # AZURE
   sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT" dscp_to_tc_map     # AZURE (ingress port 1, the map that classifies the flows)
   sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT2" dscp_to_tc_map     # AZURE (ingress port 2)
   sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|Ethernet0" tc_to_queue_map      # AZURE
   sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|Ethernet0" pfc_enable           # 3,4
   sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|AZURE" 8                      # 0
   sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|AZURE" 18                     # 1
   sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|AZURE" 5                      # 2
   sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|AZURE" 46                     # 5
   sonic-db-cli CONFIG_DB HGETALL "TC_TO_QUEUE_MAP|AZURE"                    # TC n -> queue n
   ```

   If the printed values differ (different map name, `[DSCP_TO_TC_MAP|AZURE]` reference format on older images, different TC for a DSCP), use the DSCP values that land on lossy queues 0, 1, 2 and 5 on your image and substitute them in the whole plan.

5. Check how the per-queue scheduler is stored. The test cases bind a scheduler to one queue with the key `QUEUE|Ethernet0|<queue>`, so each of queues 0, 1, 2 and 5 needs its own key.

   ```text
   sonic-db-cli CONFIG_DB KEYS "QUEUE|Ethernet0|*"
   sonic-db-cli CONFIG_DB HGETALL "QUEUE|Ethernet0|0-2"
   ```

   If the first command returns range keys such as `QUEUE|Ethernet0|0-2` or `QUEUE|Ethernet0|5-6`, split the range into per-queue keys (the example splits `0-2`; repeat for every range that contains queue 0, 1, 2 or 5, with the same `scheduler` value that `HGETALL` printed):

   ```text
   sonic-db-cli CONFIG_DB DEL "QUEUE|Ethernet0|0-2"
   sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|0" scheduler scheduler.0
   sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|1" scheduler scheduler.0
   sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|2" scheduler scheduler.0
   ```

   On images where the stored value looks like `[SCHEDULER|scheduler.0]`, write the same bracket form in every `scheduler` field of this plan.

6. Queue counters and back up.

   ```text
   counterpoll show | grep -i QUEUE                      # note the current queue interval, restore it at the end
   sudo counterpoll queue interval 1000
   sudo counterpoll queue enable

   sonic-cfggen -d --var-json DSCP_TO_TC_MAP   > /tmp/bak_dscp_tc.json
   sonic-cfggen -d --var-json TC_TO_QUEUE_MAP  > /tmp/bak_tc_q.json
   sonic-cfggen -d --var-json QUEUE            > /tmp/bak_queue.json
   sonic-cfggen -d --var-json SCHEDULER        > /tmp/bak_sched.json
   ```

7. After the last test case (or after a failed run), remove the test route and restore QoS. `sudo config qos reload` rebuilds the default QoS tables only; it does not touch VLAN, PortChannel or BGP. Then confirm the tables match the backups above.

   ```text
   sudo config route del prefix 198.51.100.10/32 nexthop $NEXTHOP
   show ip route 198.51.100.10/32                         # no longer present
   sudo config qos reload
   show ip bgp summary                               # the peers are still Established
   ```

#### Setup of PTF host
Run once on the PTF host (inside the ptf container). The PTF is part of the testbed already: it keeps its deployment configuration, the ARISTA peers own the peer addresses, and no IP address is added to a PTF interface (the flows are raw Ethernet frames built by scapy).

1. Create the same `/tmp/qos_env.sh` as on the DUT (same `TOPO`), source it in every PTF shell, and check the three PTF interfaces of the interface table are present and up:

   ```text
   . /tmp/qos_env.sh
   ip link show $PTF_IF1
   ip link show $PTF_IF2
   ip link show eth0
   ```

2. Create the traffic script `/tmp/send_flow.py`. Every PTF step in the test cases calls it with the variables of `/tmp/qos_env.sh`, so the same command runs on T0 and T1.

   ```text
   cat > /tmp/send_flow.py <<'EOF'
   #!/usr/bin/env python3
   import argparse
   from scapy.all import Ether, IP, UDP, Raw, sendp
   p = argparse.ArgumentParser()
   p.add_argument("--iface", required=True)          # PTF interface wired to the ingress port, eth2 or eth4
   p.add_argument("--dst-mac", required=True)        # 00:11:22:33:44:55
   p.add_argument("--src-ip", required=True)         # 192.168.0.100 (from eth2) or 192.168.0.101 (from eth4)
   p.add_argument("--dst-ip", required=True)         # 198.51.100.10, routed out of Ethernet0 by the static test route
   p.add_argument("--dscp", type=int, required=True)
   p.add_argument("--pps", type=int, default=1000)
   p.add_argument("--duration", type=int, default=10)  # seconds
   p.add_argument("--payload", type=int, default=200)  # UDP payload bytes; frame = 42 + payload (958 gives 1000 bytes)
   a = p.parse_args()
   pkt = (Ether(dst=a.dst_mac)
          / IP(src=a.src_ip, dst=a.dst_ip, tos=a.dscp << 2, ttl=64)
          / UDP(sport=1234, dport=5678)
          / Raw(b"x" * a.payload))
   count = a.pps * a.duration
   sendp(pkt, iface=a.iface, inter=1.0 / a.pps, count=count, verbose=False)
   print("sent %d packets, DSCP %d, %d pps, on %s" % (count, a.dscp, a.pps, a.iface))
   EOF
   ```

   Example (DSCP 18 for 10 seconds at 1000 pps from the first ingress port, T0 and T1): `python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 18 --pps 1000 --duration 10` (T0 expands to `--iface eth2 --src-ip 192.168.0.100`, T1 to `--iface eth16 --src-ip 10.0.0.33`). Use `&` at the end of the command to keep a flow running while you change the DUT configuration.

3. Receive-side check (optional per step, the DUT queue counters are the primary check). Counts the packets that arrive on `eth0` for one DSCP, here DSCP 18 (TOS `0x48`):

   ```text
   timeout 15 tcpdump -i eth0 -nn -Q in -w /tmp/rx.pcap 'udp and dst port 5678'
   tcpdump -r /tmp/rx.pcap -nn -v 2>/dev/null | grep -c 'tos 0x48'
   ```

   On a T0 or T1 testbed the egress port is wired to an ARISTA peer, so the receive check depends on how the testbed forwards the peer's side to the PTF; when no packet is seen on `eth0`, rely on the DUT queue counters.

4. Rate cases (6, 7, 8): the shaper cases use `--payload 958` (a 1000-byte frame, 42 bytes of headers + 958) at 2000 to 5000 packets per second, that is 16 to 40 Mbps, which scapy sends reliably. If `pgrep` shows the flow running but the DUT counts less than the offered rate, the scapy process is CPU bound: start a second `send_flow.py` for the same DSCP and halve `--pps` on both. No flow of this plan needs more than 40 Mbps.

#### QoS tables and CLI used in this plan

| Tool | Database / purpose | Used for |
|---|---|---|
| `sonic-db-cli CONFIG_DB ...` (equivalent `redis-cli -n 4 ...`) | CONFIG_DB (db 4) | Read and write the QoS tables |
| `redis-cli -n 2 ...` (equivalent `sonic-db-cli COUNTERS_DB ...`) | COUNTERS_DB (db 2) | Per-queue counters via `COUNTERS_QUEUE_NAME_MAP` |
| `redis-cli -n 1 ...` | ASIC_DB (db 1) | Confirm orchagent programmed the SAI object |
| `show queue counters Ethernet0` | Click CLI | Human-readable counters, rows `UC0`..`UC7` |
| `sonic-clear queuecounters` | Click CLI | Resets the numbers `show queue counters` prints (COUNTERS_DB values are not reset) |
| `counterpoll queue interval <ms>` | Click CLI | Queue-counter refresh interval |
| `sonic-cfggen -d --var-json <TABLE>` | CONFIG_DB dump | Read a whole table as JSON |
| `config qos reload` | Click CLI | Rebuild the default QoS tables |
| `config checkpoint` / `config apply-patch` / `config rollback` | Generic Config Updater | Validated config changes (test case 9) |

CONFIG_DB keys:

| Table / key | Fields |
|---|---|
| `DSCP_TO_TC_MAP\|AZURE` | `<dscp>` = `<tc>`, for example `18` = `1` |
| `TC_TO_QUEUE_MAP\|AZURE` | `<tc>` = `<queue>`, for example `1` = `1` |
| `PORT_QOS_MAP\|Ethernet0` | `dscp_to_tc_map`, `tc_to_queue_map`, `pfc_enable` |
| `SCHEDULER\|<name>` | `type` (`STRICT` or `DWRR`), `weight`, `meter_type` (`bytes` or `packets`), `pir` (shaper, in the unit of `meter_type`) |
| `QUEUE\|Ethernet0\|<queue>` | `scheduler` (name of a `SCHEDULER` entry) |

#### How to read the `config_db.json` snippets of each test case

Every test case shows its configuration twice: as the `sonic-db-cli` commands that are executed, and as a `config_db.json` snippet of the same data, so the resulting configuration can be read at a glance. The snippets use the layout of `/etc/sonic/config_db.json`:

```json
"SCHEDULER": {
    "qos_test_shape": {
        "type": "DWRR",
        "weight": "10",
        "meter_type": "bytes",
        "pir": "1250000"
    }
},
"QUEUE": {
    "Ethernet0|1": {
        "scheduler": "[SCHEDULER|qos_test_shape]"
    }
}
```

- The top-level keys are the CONFIG_DB tables. The key of a table entry is the part after the table name in the Redis key (`SCHEDULER|qos_test_shape` becomes `"qos_test_shape"`, `QUEUE|Ethernet0|1` becomes `"Ethernet0|1"`).
- Every value is a string, also numbers (`"weight": "10"`, `"pir": "1250000"`).
- A reference to another table is written `"[TABLE|name]"`, for example `"scheduler": "[SCHEDULER|qos_test_shape]"`. Some images store the plain name (`"scheduler": "qos_test_shape"`, which is what the `sonic-db-cli HSET` commands write); both mean the same entry. Use the form that `sonic-db-cli CONFIG_DB HGET "QUEUE|Ethernet0|1" scheduler` prints on your image.
- `pir` is the maximum rate in the unit of `meter_type`; with `"meter_type": "bytes"` it is bytes per second (`"1250000"` = 10 Mbps). The optional field `pbs` (peak burst size) is not set by this plan, so the default burst applies.
- The snippets are a reading aid. The test executes the `sonic-db-cli` commands of the case. If you prefer to load a snippet, save it to a file inside a top-level `{ ... }` and run `sonic-cfggen -j /tmp/<file>.json --write-to-db` on the DUT; this writes the same CONFIG_DB entries.
- A line `...` inside a snippet only means "the other entries of this table are not shown and are unchanged".

#### Note
- Ports, PTF interfaces and addresses are the literal T0 names of "Interfaces and packet path" (`Ethernet0`, `Ethernet8`, `Ethernet16`, `eth2`, `eth4`, `eth0`, `198.51.100.10`, `192.168.0.100`, `192.168.0.101`, `00:11:22:33:44:55`, `10.0.0.57`); on a T1 testbed replace them by the T1 column of that table everywhere. Queue numbers, DSCP values, scheduler and map names (`qos_test_*`, `AZURE`) are literal and identical on T0 and T1. The pytest implementation picks the ports, DSCP values and queues at run time (log the random seed) and substitutes them wherever these examples appear.
- Multi-ASIC DUT: add the namespace and use the ASIC that owns `Ethernet0`, for example `sonic-db-cli -n asic0 CONFIG_DB ...`, `show queue counters -n asic0 Ethernet0`, `sudo ip netns exec asic0 redis-cli -n 2 ...`.
- `SCHEDULER|<name>` field `pir` is the maximum rate in the unit of `meter_type` (sonic-swss `swss-schema.md`). Test cases 6 to 8 always set `meter_type bytes`, so `pir` is bytes per second (1250000 = 10 Mbps, 12500000 = 100 Mbps) and the SAI meter type must read `SAI_METER_TYPE_BYTES` (`SAI_SCHEDULER_ATTR_METER_TYPE`) in ASIC_DB; `SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE` must read the same number as `pir`.
- Queue shaping (`pir`) is platform gated. If the SAI scheduler object created by the test has no `SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE`, or the rate is not enforced, skip test cases 6 to 8 with the reason "queue shaping unsupported" and record the platform.
- Whether a runtime edit of `DSCP_TO_TC_MAP` / `TC_TO_QUEUE_MAP` takes effect without a port flap or `config qos reload` is platform dependent. Test cases 1 and 2 record what the platform needs and mark the platform gated when a reload is required.
- Counters: `sonic-clear queuecounters` stores the current totals as a starting line, and `show queue counters` then prints only the packets counted since the clear (it does not reset COUNTERS_DB). Test case 1 uses exactly these two commands with no helper. The helpers below read COUNTERS_DB directly and are used by test cases 2 to 9 with a baseline (`q_mark`) and a difference (`q_delta`), never an absolute value.
- Rate tolerance for every rate assertion is +/-10% (the PTF flows are software paced by scapy) unless a test case says otherwise.

#### Polling for conditions instead of fixed sleeps

No assertion in this plan follows a fixed `sleep`. Each step waits on the named condition it is about to assert, with an upper bound, using this helper on the DUT shell (define it once per session):

```text
# wait_until <timeout_s> <interval_s> '<condition command>'
wait_until() {
  local timeout=$1 interval=$2; shift 2
  local deadline=$((SECONDS + timeout))
  until bash -c "$*" >/dev/null 2>&1; do
    if [ "$SECONDS" -ge "$deadline" ]; then echo "TIMEOUT after ${timeout}s: $*"; return 1; fi
    sleep "$interval"
  done
}
export -f wait_until
```

- The condition is a command that exits `0` when the awaited state is reached. The first argument is the upper bound, not a delay: the step continues as soon as the condition holds.
- A timeout is a test failure. Record the printed condition, stop the step, and do not run the assertions that follow.
- Queue counters are refreshed by the flex-counter poll (1000 ms after `counterpoll queue interval 1000`), so use a poll interval of `2` seconds or more for packet counters.
- Rates (`rate_between`) and "no traffic" checks (`q_quiet`) use a fixed measurement window (default 10 seconds for rates, 5 seconds for quiet). That window is the measurement itself, not a wait.

#### Shell helpers on the DUT

**Why helpers are needed.** The queue packet counter in COUNTERS_DB is a running total since the DUT started. It is never reset (`sonic-clear queuecounters` does not reset it) and it is refreshed only once per `counterpoll` interval (1 second here). So a test cannot check "queue 1 has 10000 packets". It must check "queue 1 gained 10000 packets since I started the traffic". The helpers do exactly that, and nothing else. Each one is a thin wrapper around `redis-cli`, shown below so you can also run the same thing by hand. In every command of this plan `Ethernet0` is the egress port of the interface table (the same name on T0 and T1). Run `. /tmp/qos_env.sh` in every DUT and PTF shell before the first command of a case (the test cases repeat it in their first step), so that `$IN_PORT`, `$IN_PORT2`, `$NEXTHOP`, `$PTF_IF1`, `$PTF_IF2`, `$SRC1` and `$SRC2` are defined.

**Reading a queue counter by hand (what `q_pkts` does):**

```text
# 1. COUNTERS_DB keeps one object id (OID) per queue. "Ethernet0:1" means queue 1 (row UC1) of Ethernet0.
redis-cli -n 2 HGET COUNTERS_QUEUE_NAME_MAP "Ethernet0:1"
#    prints, for example:  oid:0x1500000000052b

# 2. Read the counters of that OID.
redis-cli -n 2 HGET "COUNTERS:oid:0x1500000000052b" SAI_QUEUE_STAT_PACKETS            # packets sent out of the queue, for example 120345
redis-cli -n 2 HGET "COUNTERS:oid:0x1500000000052b" SAI_QUEUE_STAT_BYTES              # bytes sent out of the queue
redis-cli -n 2 HGET "COUNTERS:oid:0x1500000000052b" SAI_QUEUE_STAT_DROPPED_PACKETS    # packets dropped by the queue
```

**What each helper does:**

| Helper | Arguments | What it does | Result | Example |
|---|---|---|---|---|
| `q_pkts` | `<port> <queue>` | Prints the current total packet count of one queue. | prints a number | `q_pkts Ethernet0 1` prints `120345` |
| `q_bytes` | `<port> <queue>` | Same for the byte count. | prints a number | `q_bytes Ethernet0 1` prints `30808320` |
| `q_drops` | `<port> <queue>` | Same for packets dropped by the queue (for example tail drop when congested). | prints a number | `q_drops Ethernet0 0` prints `0` |
| `q_mark` | `<port> <queue>` | Starting line: saves the current packet count of the queue into the file `/tmp/qmark_<port>_<queue>`. Call it **before** the PTF starts sending. | prints nothing | `q_mark Ethernet0 1` |
| `q_delta` | `<port> <queue>` | Prints how many packets the queue gained **since the last `q_mark`** of the same port and queue (current count minus saved count). | prints a number | after the PTF sent 10000 packets with DSCP 18: `q_delta Ethernet0 1` prints `10000` |
| `q_quiet` | `<port> <queue> <window_s> <max_pkts>` | Checks that a queue is **not** carrying traffic: reads the count, waits `window_s` seconds, reads it again, and passes if the queue gained at most `max_pkts` packets. `max_pkts` allows a few stray packets (ARP, LLDP, BGP keepalives). | exit code `0` = quiet (pass), `1` = traffic seen (fail) | `q_quiet Ethernet0 2 5 50` passes if queue 2 gained 50 packets or fewer in 5 seconds |
| `q_rate_mbps` | `<port> <queue> [window_s]` | Measures the egress rate of a queue: bytes gained in `window_s` seconds (default 10) x 8 / window_s / 1,000,000. | prints Mbps | `q_rate_mbps Ethernet0 1 10` prints `99.8` |
| `rate_between` | `<port> <queue> <min_mbps> <max_mbps> [window_s]` | Runs `q_rate_mbps` over `window_s` seconds (default 10), prints the measured rate and the wanted range, and passes if the rate is inside the range. | prints a line; exit code `0` = inside, `1` = outside | `rate_between Ethernet0 1 95 105` prints `Ethernet0 queue 1 rate=99.8 Mbps (want 95..105)` and passes |
| `rate_stable` | `<port> <queue> <min_mbps> <max_mbps>` | Runs `rate_between` over three consecutive 30 s windows and passes only if all three are inside the range. | exit code `0` = all three inside, `1` = any outside | `rate_stable Ethernet0 1 95 105` |
| `wait_until` | `<timeout_s> <interval_s> '<command>'` | Runs `<command>` every `interval_s` seconds until it succeeds (exit code `0`) or `timeout_s` seconds have passed. Replaces a fixed `sleep`. | exit code `0` = condition reached, `1` = timeout (prints `TIMEOUT ...`) | see the next paragraph |

**How to read a `wait_until` line:**

```text
wait_until 30 2 '[ "$(q_delta Ethernet0 1)" -gt 3000 ]'
```

In words: "every 2 seconds, for at most 30 seconds, check whether queue 1 of `Ethernet0` has gained more than 3000 packets since `q_mark`. Continue as soon as it has. If it has not after 30 seconds, the test step fails." Why 3000: a flow of 1000 packets per second has sent about 3000 packets after 3 seconds, so the number only proves that the flow is being counted in this queue; the exact count is checked where a test case says so.

**Worked example (flow with DSCP 18 sent from the PTF for 10 seconds at 1000 packets per second):**

```text
# DUT
q_mark Ethernet0 1                        # starting line for queue 1
q_mark Ethernet0 2                        # starting line for queue 2
# PTF:  python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 18 --pps 1000 --duration 10
# DUT, after the PTF finished
q_delta Ethernet0 1                       # prints about 10000  -> the flow is counted on queue 1 (DSCP 18 -> TC 1 -> queue 1)
q_delta Ethernet0 2                       # prints about 0      -> nothing on queue 2
q_quiet Ethernet0 2 5 50 ; echo $?        # prints 0            -> queue 2 stayed quiet for 5 seconds
```

**Definitions.** Define once per DUT shell session (paste the block into the shell). They take the port and queue as arguments, so every command in the test cases is literal.

```text
# Packet, byte and drop counters of one queue from COUNTERS_DB: q_pkts Ethernet0 1
q_pkts()  { redis-cli -n 2 HGET "COUNTERS:$(redis-cli -n 2 HGET COUNTERS_QUEUE_NAME_MAP "$1:$2")" SAI_QUEUE_STAT_PACKETS; }
q_bytes() { redis-cli -n 2 HGET "COUNTERS:$(redis-cli -n 2 HGET COUNTERS_QUEUE_NAME_MAP "$1:$2")" SAI_QUEUE_STAT_BYTES; }
q_drops() { redis-cli -n 2 HGET "COUNTERS:$(redis-cli -n 2 HGET COUNTERS_QUEUE_NAME_MAP "$1:$2")" SAI_QUEUE_STAT_DROPPED_PACKETS; }

# Baseline and difference: q_mark Ethernet0 1 ; ... ; q_delta Ethernet0 1  (packets since q_mark)
q_mark()  { q_pkts "$1" "$2" > "/tmp/qmark_$1_$2"; }
q_delta() { echo $(( $(q_pkts "$1" "$2") - $(cat "/tmp/qmark_$1_$2") )); }

# q_quiet <port> <queue> <window_s> <max_pkts>: true if the queue counted at most max_pkts in the window
q_quiet() { local a b; a=$(q_pkts "$1" "$2"); sleep "$3"; b=$(q_pkts "$1" "$2"); [ $((b - a)) -le "$4" ]; }

# q_rate_mbps <port> <queue> [window_s]: egress rate of a queue over a measurement window
q_rate_mbps() {
  local b1 b2 w=${3:-10}
  b1=$(q_bytes "$1" "$2"); sleep "$w"; b2=$(q_bytes "$1" "$2")
  awk -v a="$b1" -v b="$b2" -v w="$w" 'BEGIN {printf "%.1f\n", (b-a)*8/w/1000000}'
}

# rate_between <port> <queue> <min_mbps> <max_mbps> [window_s]: true if the rate over the window (default 10 s) is inside the range
rate_between() {
  local r w=${5:-10}; r=$(q_rate_mbps "$1" "$2" "$w"); echo "$1 queue $2 rate=${r} Mbps over ${w}s (want $3..$4)"
  awk -v r="$r" -v lo="$3" -v hi="$4" 'BEGIN {exit !(r >= lo && r <= hi)}'
}

# rate_stable <port> <queue> <min_mbps> <max_mbps>: three consecutive 30 s windows must all be inside the range
rate_stable() { local i; for i in 1 2 3; do rate_between "$1" "$2" "$3" "$4" 30 || return 1; done; }

export -f q_pkts q_bytes q_drops q_mark q_delta q_quiet q_rate_mbps rate_between rate_stable
```

**Measuring a queue rate and judging a shaper.** The rate of a queue is never read from a CLI. It is the difference of the queue byte counter (`SAI_QUEUE_STAT_BYTES`, refreshed every 1 s by the flex-counter poll) over a measured window: `rate (Mbps) = (bytes_end - bytes_start) x 8 / window_s / 1,000,000` (that is what `q_rate_mbps` computes). The rules used by test cases 6 to 8 (the shapers are 5 to 100 Mbps, so the PTF offers more than the shaper allows):

- After every configuration change, first wait for the new value in ASIC_DB (`wait_until` on `SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE`), then wait until one 10 s window is inside the range. That first window absorbs the settling time and the shaper burst (the token bucket releases its burst at the start) and is not part of the verdict.
- The verdict is `rate_stable`: three consecutive 30 s windows, each inside the range (+/-10% of the shaper rate, because the PTF-sent flows are software paced).
- The counted bytes are L2 frame bytes (no preamble or inter-frame gap), so the offered rate in the ranges is computed from the frame bytes (1000 bytes x pps x 8).

SAI check for a scheduler object (used by the cases that create schedulers):

```text
redis-cli -n 1 KEYS 'ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*'
redis-cli -n 1 HGETALL <one key from above>
# SAI_SCHEDULER_ATTR_SCHEDULING_TYPE, SAI_SCHEDULER_ATTR_SCHEDULING_WEIGHT, SAI_SCHEDULER_ATTR_METER_TYPE (SAI_METER_TYPE_BYTES), SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE
redis-cli -n 1 KEYS 'ASIC_STATE:SAI_OBJECT_TYPE_QOS_MAP:*'
```

## Test cases
### Test case # 1 - Dynamic DSCP to TC remap under traffic

**Topology:** T0 and T1  
**Purpose:** Verify that changing a `DSCP_TO_TC_MAP` entry while traffic is running moves that DSCP to the queue of the new traffic class, other DSCPs stay on their queues, and restoring the entry returns the traffic to the original queue.

#### Prerequisites

- "Setup of DUT switch" and "Setup of PTF host" are done; the DUT is on its default QoS configuration.
- No other test traffic is running (the DSCP map `AZURE` is shared by every port that uses it).

#### Interfaces and datapath of this case

| Item | T0 (`TOPO=t0`) | T1 (`TOPO=t1`) |
|---|---|---|
| PTF interface that sends F1 and F2 | `eth2` | `eth16` |
| DUT ingress port | `Ethernet8` (untagged VLAN 1000 member) | `Ethernet64` (routed 10.0.0.32/31) |
| IP source of F1 and F2 | `192.168.0.100` | `10.0.0.33` |
| Ethernet destination | `00:11:22:33:44:55` (DUT MAC) | same |
| IP destination | `198.51.100.10` | `198.51.100.10` |
| Test route (setup step 3) | `198.51.100.10/32` via `10.0.0.57` | `198.51.100.10/32` via `10.0.0.1` |
| DUT egress port | `Ethernet0` (member of `PortChannel101`) | `Ethernet0` (routed 10.0.0.0/31) |
| Peer that receives the packets | ARISTA01T1 `10.0.0.57` | ARISTA01T2 `10.0.0.1` |

```text
T0: PTF eth2 -> DUT Ethernet8 -> Vlan1000 -> route 198.51.100.10/32 via 10.0.0.57 -> PortChannel101 -> DUT Ethernet0 -> ARISTA01T1
T1: PTF eth16 -> DUT Ethernet64 -> route 198.51.100.10/32 via 10.0.0.1 -> DUT Ethernet0 -> ARISTA01T2
```

#### Configuration in force (what is on the DUT when the case starts, and what this case changes)

Only `DSCP_TO_TC_MAP|AZURE` entry `18` is changed. Everything else stays at the default shown in "Complete default QoS configuration on the packet path".

1. Port bindings (not changed):

   ```text
   PORT_QOS_MAP|Ethernet8    dscp_to_tc_map = AZURE        (T1: Ethernet64)   <- classifies F1 and F2 on entry
   PORT_QOS_MAP|Ethernet0    dscp_to_tc_map = AZURE, tc_to_queue_map = AZURE, pfc_enable = 3,4
   ```

2. `DSCP_TO_TC_MAP|AZURE`, all 64 entries (`DSCP:TC`). Left: before. Right: after, only entry `18` differs.

   ```text
   BEFORE (default)                                              AFTER (this case)
   DSCP  0- 7 :  0:1  1:1  2:1  3:3  4:4  5:2  6:1  7:1          same
   DSCP  8-15 :  8:0  9:1 10:1 11:1 12:1 13:1 14:1 15:1          same
   DSCP 16-23 : 16:1 17:1 18:1 19:1 20:1 21:1 22:1 23:1          16:1 17:1 18:2 19:1 20:1 21:1 22:1 23:1   <- 18: 1 -> 2
   DSCP 24-31 : 24:1 25:1 26:1 27:1 28:1 29:1 30:1 31:1          same
   DSCP 32-39 : 32:1 33:1 34:1 35:1 36:1 37:1 38:1 39:1          same
   DSCP 40-47 : 40:1 41:1 42:1 43:1 44:1 45:1 46:5 47:1          same
   DSCP 48-55 : 48:6 49:1 50:1 51:1 52:1 53:1 54:1 55:1          same
   DSCP 56-63 : 56:1 57:1 58:1 59:1 60:1 61:1 62:1 63:1          same
   ```

3. `TC_TO_QUEUE_MAP|AZURE` (not changed): TC 0->queue 0, 1->1, 2->2, 3->3, 4->4, 5->5, 6->6, 7->7.

4. Queue schedulers on `Ethernet0` (not changed): queues 0, 1, 2 -> `scheduler.0` (DWRR weight 14, no `pir`); queues 3, 4 -> `scheduler.1`.

5. Chain of each flow (T0 names shown; the T1 names are in the table at the top of the case):

   | Flow | Enters | DSCP | TC before -> after | Egress | Queue before -> after | Scheduler | Counter row on `Ethernet0` |
   |---|---|---|---|---|---|---|---|
   | F1 | `Ethernet8` | 18 (TOS `0x48`) | 1 -> 2 | `Ethernet0` | 1 -> 2 | `scheduler.0` (unchanged) | `UC1` -> `UC2` |
   | F2 (control) | `Ethernet8` | 8 (TOS `0x20`) | 0 -> 0 | `Ethernet0` | 0 -> 0 | `scheduler.0` | `UC0` -> `UC0` |

6. PG and PFC side of this case (what the change does not touch). The change edits one entry of `DSCP_TO_TC_MAP|AZURE`; it does not edit `DSCP_TO_FC_MAP|AZURE`, `TC_TO_PRIORITY_GROUP_MAP|AZURE`, `pfc_enable` or any `BUFFER_PG` / `BUFFER_QUEUE` entry. The DSCP-to-PFC-priority classification of both flows is therefore unchanged. The ingress PG of F1 follows its TC (TC 1 before, TC 2 after, through `TC_TO_PRIORITY_GROUP_MAP|AZURE`), so F1 moves between two PGs, both outside the enabled PFC priorities `3,4`. Both flows are lossy, there is no congestion (2000 pps), so no PFC pause frame is expected: `show pfc counters` must not increase for any priority during the case. Read `TC_TO_PRIORITY_GROUP_MAP|AZURE` entries 1 and 2 before the case and confirm neither is PG 3 or 4; if the image maps one of them to a PFC-enabled PG, stop and record it.

#### DUT configuration (the command of this case)

```text
sonic-db-cli CONFIG_DB HSET "DSCP_TO_TC_MAP|AZURE" 18 2
# redis-cli equivalent: redis-cli -n 4 HSET "DSCP_TO_TC_MAP|AZURE" 18 2
```

Read back the complete resulting entry (64 fields, `18` is `2`, all others as in the BEFORE column):

```text
sonic-db-cli CONFIG_DB HGETALL "DSCP_TO_TC_MAP|AZURE"
```

The same change as a `config_db.json` snippet (only the DSCP values used by the flows are shown; `...` stands for the other 60 unchanged entries):

```text
BEFORE                                  AFTER (this case)
"DSCP_TO_TC_MAP": {                     "DSCP_TO_TC_MAP": {
    "AZURE": {                              "AZURE": {
        "5": "2",                               "5": "2",
        "8": "0",                               "8": "0",
        "18": "1",                              "18": "2",      <-- changed
        "46": "5",                              "46": "5",
        ...                                     ...
    }                                       }
}                                       }
```

#### PTF traffic

Both flows are sent from the PTF interface of the table above (T0 `eth2`; T1 `eth16` with source `10.0.0.33`).

| Flow | PTF iface | Source IP | Destination IP | DSCP (TOS) | Rate | Duration | Queue before | Queue after |
|---|---|---|---|---|---|---|---|---|
| F1 | `eth2` | `192.168.0.100` | `198.51.100.10` | 18 (`0x48`) | 1000 pps | 120 s (background) | 1 | 2 |
| F2 (control) | `eth2` | `192.168.0.100` | `198.51.100.10` | 8 (`0x20`) | 1000 pps | 120 s (background) | 0 | 0 |

#### Test procedure

1. **Reset the queue counters shown by the DUT (run on the DUT, before any traffic)**

   **Purpose.** `show queue counters` normally prints totals since the DUT booted. `sonic-clear queuecounters` stores the current totals as a starting line, and from then on `show queue counters` prints only what was counted after the clear. So after this step every number you read is "packets since the start of the test".

   ```text
   sonic-clear queuecounters
   show queue counters Ethernet0
   ```

   **Expected result:** `sonic-clear queuecounters` prints `Cleared counters`. The `show` command prints one row per queue of `Ethernet0` (`UC0` to `UC7`, plus multicast rows `MC8` and above on some platforms) with every counter at `0`, or at a few packets if control traffic (ARP, LLDP, BGP keepalives) passed in between:

   ```text
        Port    TxQ    Counter/pkts    Counter/bytes    Drop/pkts    Drop/bytes
   ---------  -----  --------------  ---------------  -----------  ------------
   Ethernet0    UC0               0                0            0             0
   Ethernet0    UC1               0                0            0             0
   Ethernet0    UC2               0                0            0             0
   ...
   ```

   **Notes.**
   - The clear is stored per Linux user. Run `sonic-clear` and `show` as the same user (do not mix `sudo` and non-`sudo`).
   - Counters are refreshed by the flex-counter poll once per second, so a `show` right after traffic can lag by about 1 s.
   - Run this step before step 2. A clear done after the PTF started would hide the first packets.
   - If the `show` command prints `No counters` or no `UC` rows, queue counters are not enabled: `sudo counterpoll queue enable`, then repeat the step (Setup of DUT switch, step 6).

   **Which rows are read in this case** (egress port `Ethernet0`, same name on T0 and T1):

   | Row | Queue | Why it is read |
   |---|---|---|
   | `UC0` | 0 | F2 (DSCP 8 -> TC 0 -> queue 0). Control flow: must stay on queue 0 the whole case. |
   | `UC1` | 1 | F1 (DSCP 18 -> TC 1 -> queue 1) before the map change. After the change F1 must leave this queue. |
   | `UC2` | 2 | F1 (DSCP 18 -> TC 2 -> queue 2) after the map change. Must be empty before the change. |

2. **Start the two flows (run on the PTF, both in the background)**

   **Purpose.** Send two continuous packet streams into the DUT that differ only in the DSCP value, so that the DUT classifies them into two different queues. F1 (DSCP 18) is the flow under test; F2 (DSCP 8) is the control flow that must not be affected by the map change.

   **Packet path of both flows (T0):** PTF `eth2` -> DUT `Ethernet8` (classified here with `DSCP_TO_TC_MAP|AZURE`) -> routed by `198.51.100.10/32` via `10.0.0.57` -> `PortChannel101` -> DUT `Ethernet0` (queue chosen here with `TC_TO_QUEUE_MAP|AZURE`) -> ARISTA01T1.

   **Commands:**

   ```text
   python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 18 --pps 1000 --duration 120 &
   python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 8  --pps 1000 --duration 120 &
   ```

   **Meaning of every argument (`/tmp/send_flow.py` is the scapy sender created in "Setup of PTF host"):**

   | Argument | F1 value | F2 value | Meaning |
   |---|---|---|---|
   | `--iface` | `eth2` | `eth2` | PTF port the packets leave from. It is cabled to DUT `Ethernet8` (T1: `eth16` -> `Ethernet64`). |
   | `--dst-mac` | `00:11:22:33:44:55` | `00:11:22:33:44:55` | Ethernet destination = DUT router MAC, so the DUT routes the packet instead of dropping it as "not for me". |
   | `--src-ip` | `192.168.0.100` | `192.168.0.100` | IP source, an address of the VLAN 1000 subnet (T1: `10.0.0.33`). |
   | `--dst-ip` | `198.51.100.10` | `198.51.100.10` | IP destination. It matches the test route from setup step 3, which forces the packets out of `Ethernet0`. |
   | `--dscp` | `18` | `8` | DSCP value written into the IP header. The sender sets the IP TOS byte to `DSCP x 4`: 18 -> `0x48`, 8 -> `0x20`. This value alone decides TC and queue. |
   | `--pps` | `1000` | `1000` | Packets per second. Two flows give 2000 packets per second on `eth2`. |
   | `--duration` | `120` | `120` | Seconds the flow runs. It is long enough for steps 3 to 5; step 6 stops it earlier. |
   | `&` | | | Run in the background, so the same PTF shell can start the second flow. |

   **Expected result:** the shell prints two job lines (for example `[1] 4121` and `[2] 4122`) and returns immediately; the senders stay active. Check on the PTF:

   ```text
   pgrep -fa send_flow.py       # two lines, one with --dscp 18 and one with --dscp 8
   ```

   After `t` seconds each flow has sent about `1000 x t` packets (120000 over the full 120 s).

   **If it fails:** `ModuleNotFoundError: scapy` or `Permission denied` on the interface means the PTF setup is incomplete (run as root and install scapy as in "Setup of PTF host"). Only one `send_flow.py` process in `pgrep` means the other command was not started; start it again.

3. **Verify the baseline mapping, before the change (run on the DUT)**

   **Purpose.** Prove that the starting state is what the test assumes: F1 on queue 1, F2 on queue 0, nothing on queue 2. Without this proof, a later move of F1 to queue 2 could not be attributed to the map change.

   **Commands:**

   ```text
   sleep 10
   show queue counters Ethernet0 | grep -E "Port|UC(0|1|2) "
   ```

   `sleep 10` is the measurement window: about 10 s of traffic at 1000 packets per second per flow. The `grep` keeps only the header and the rows `UC0`, `UC1`, `UC2` (the trailing space avoids matching `UC10` or similar).

   **Expected output** (about 10 s after the flows started; the numbers are close to 10000, not exact):

   ```text
        Port    TxQ    Counter/pkts    Counter/bytes    Drop/pkts    Drop/bytes
   Ethernet0    UC0          10002          640128            0             0
   Ethernet0    UC1           9998          639872            0             0
   Ethernet0    UC2              2             128            0             0
   ```

   **Pass criteria (read `Counter/pkts`):**

   | Row | Must be | Meaning |
   |---|---|---|
   | `UC0` | above 3000 | F2 is counted on queue 0 (DSCP 8 -> TC 0 -> queue 0). |
   | `UC1` | above 3000 | F1 is counted on queue 1 (DSCP 18 -> TC 1 -> queue 1). |
   | `UC2` | 50 or less | Nothing is on queue 2 yet. 50 allows stray control packets; a flow would add about 10000. |

   Why 3000: about 3 s of one flow at 1000 packets per second, so it proves the flow is counted without depending on the exact packet count.

   **If a criterion fails, stop the case:**

   | Observation | Likely cause |
   |---|---|
   | `UC1` is about 0 | F1 is not arriving or DSCP 18 is not mapped to TC 1. Check `sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP\|AZURE" 18` (must print `1`), `pgrep -fa send_flow.py` on the PTF, and the route of setup step 3. |
   | `UC0` is about 0 | F2 is not arriving or DSCP 8 is not mapped to TC 0. |
   | `UC2` is about 10000 | The starting map is not the default, or another test traffic is running. Read `sonic-db-cli CONFIG_DB HGETALL "DSCP_TO_TC_MAP\|AZURE"`. |
   | All rows 0 | The counters are not refreshed or not enabled (`sudo counterpoll queue enable`), or the clear and the `show` were run as different users. |

   **Result of step 3:** the starting chain `DSCP 18 -> TC 1 -> queue 1` for F1 and `DSCP 8 -> TC 0 -> queue 0` for F2 is proven. Only then continue with step 4.

4. **Change the map at runtime (run on the DUT)**

   ```text
   sonic-db-cli CONFIG_DB HSET "DSCP_TO_TC_MAP|AZURE" 18 2
   sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|AZURE" 18       # must print 2
   redis-cli -n 1 KEYS 'ASIC_STATE:SAI_OBJECT_TYPE_QOS_MAP:*'  # map object still present
   ```

   **Why the old chain `DSCP 18 -> TC 1 -> queue 1` is not deleted in this step:**

   | Link of the old chain | What the step does to it | Why |
   |---|---|---|
   | `DSCP 18 -> TC 1` | Overwritten by `HSET ... 18 2`. | Entry `18` is one hash field and holds one value, so writing `2` replaces `1`; nothing is left to delete. An `HDEL` would leave DSCP 18 with no entry, and what the DUT then does with it (default TC, rejected update) is not defined by this test. |
   | `TC 1 -> queue 1` | Not touched. | It is entry `1` of `TC_TO_QUEUE_MAP\|AZURE`, shared by almost every DSCP (0, 1, 2, 6, 7, 9 to 17, 19 and others all map to TC 1). Removing it would break all of those flows, not only F1. |

   **Expected result:** `HSET` prints `0` (the field already existed and was updated), `HGET` prints `2`, and `KEYS` lists at least one `ASIC_STATE:SAI_OBJECT_TYPE_QOS_MAP:oid:0x...` entry. The flows keep running; do not stop them.

   **What each of the three commands does:**

   | Command | What it does | What it proves |
   |---|---|---|
   | `sonic-db-cli CONFIG_DB HSET "DSCP_TO_TC_MAP\|AZURE" 18 2` | Writes one field of the map `AZURE` in CONFIG_DB: "DSCP 18 -> TC 2" (it was `18 -> 1`). It is the only change of the whole case. Nothing is written for the port, the queue or the scheduler. | This is the configuration change. |
   | `sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP\|AZURE" 18` | Reads the field back from CONFIG_DB. | The new value `2` is stored in the configuration. It does not yet prove that the ASIC uses it; step 5 proves that with traffic. |
   | `redis-cli -n 1 KEYS 'ASIC_STATE:SAI_OBJECT_TYPE_QOS_MAP:*'` | Lists the QoS map objects that orchagent created in ASIC_DB (database 1). | The map object still exists, so the map was edited in place and not deleted and re-created. |

   **Why packets leave queue 1 and are counted on queue 2 (the packets are not lost).**

   "Packets leave queue 1" does not mean they are dropped. The same packets of F1 are still sent out of `Ethernet0` towards ARISTA01T1; only the queue that carries and counts them changes. `Drop/pkts` stays `0` on every row, and PTF `eth0` still receives everything that was sent. The reason is the order in which the DUT decides the queue for each packet. **Only lookup 2 is changed by the `HSET` of this step; lookup 4 is not changed at all.** The packet reaches queue 2 because lookup 4 receives a different TC, not because lookup 4 was edited:

   ```text
   1. A packet of F1 (DSCP 18) enters the DUT on Ethernet8.
   2. Ingress classification  <-- CHANGED BY THIS STEP (the HSET on DSCP_TO_TC_MAP|AZURE entry 18)
      The DUT looks up the DSCP of the packet in the map bound to the ingress port
      (PORT_QOS_MAP|Ethernet8 dscp_to_tc_map = AZURE) and attaches a traffic class (TC) to the packet.
          before the change:  DSCP 18 -> TC 1
          after  the change:  DSCP 18 -> TC 2
   3. The packet is routed to the egress port Ethernet0.
   4. Egress queue selection  <-- NOT CHANGED (TC_TO_QUEUE_MAP|AZURE keeps TC 1 -> queue 1 and TC 2 -> queue 2)
      The DUT looks up the TC in the map bound to the egress port
      (PORT_QOS_MAP|Ethernet0 tc_to_queue_map = AZURE) and puts the packet into that queue.
      The table is the same before and after; only the TC that arrives at this lookup is different.
          before the change:  TC 1 (from lookup 2) -> queue 1   (counted on row UC1)
          after  the change:  TC 2 (from lookup 2) -> queue 2   (counted on row UC2)
   5. The scheduler of that queue (scheduler.0, DWRR weight 14, same for queues 1 and 2) sends the packet out of Ethernet0.
   ```

   The table that changes the queue mapping is `TC_TO_QUEUE_MAP|AZURE`; it is changed only in test case 2 (`HSET "TC_TO_QUEUE_MAP|AZURE" 2 6`).

   So queue 1 stops receiving F1 for one reason: the packet is given TC 2 instead of TC 1 at step 2, and the unchanged TC-to-queue map then sends TC 2 to queue 2. The queue, the port and the scheduler configuration are not touched; the packet is simply placed into a different queue. F2 (DSCP 8) has no entry changed (`8 -> TC 0 -> queue 0`), so it stays on queue 0; that is why F2 is the control flow.

   **How the single `HSET` reaches the ASIC (why no port or queue is reconfigured):**

   ```text
   CONFIG_DB  DSCP_TO_TC_MAP|AZURE  field 18: 1 -> 2       (the HSET of this step)
        |  orchagent (QosOrch) is subscribed to this table and sees the changed field
        v
   ASIC_DB    ASIC_STATE:SAI_OBJECT_TYPE_QOS_MAP:oid:0x...  attribute SAI_QOS_MAP_ATTR_MAP_TO_VALUE_LIST: the entry "dscp 18" now has "tc 2"
        |  syncd applies the attribute to the same QoS map object in the ASIC
        v
   ASIC       every port whose SAI_PORT_ATTR_QOS_DSCP_TO_TC_MAP points to this object (Ethernet8, Ethernet16, ... all bound to AZURE) now maps DSCP 18 to TC 2
   ```

   The ports are bound to the map object, not to its content, so editing the content applies at once to all ports that use `AZURE`. The consequence for the test: the change affects every ingress port bound to `AZURE`, not only `Ethernet8`; this is why the case must run alone, without other DSCP 18 traffic on the DUT.

   **Optional deep check that the ASIC database holds the new value** (T0 and T1; run on the DUT after the `HSET`):

   ```text
   # 1. object id of the QoS map that $IN_PORT uses for DSCP -> TC (T1: Ethernet64)
   redis-cli -n 2 HGET COUNTERS_PORT_NAME_MAP $IN_PORT                                   # prints the port oid, for example oid:0x1000000000009
   redis-cli -n 1 HGET "ASIC_STATE:SAI_OBJECT_TYPE_PORT:oid:0x1000000000009" SAI_PORT_ATTR_QOS_DSCP_TO_TC_MAP   # prints the map oid, for example oid:0x14000000000d2a

   # 2. content of that map; the entry with dscp 18 must now show tc 2
   redis-cli -n 1 HGET "ASIC_STATE:SAI_OBJECT_TYPE_QOS_MAP:oid:0x14000000000d2a" SAI_QOS_MAP_ATTR_MAP_TO_VALUE_LIST
   ```

   The oids in the examples are illustrative; use the values printed on your DUT. The second command prints one JSON list of 64 pairs. The pair whose `key` has `"dscp":"18"` has a `value` with `"tc":"2"` (before the change: `"tc":"1"`).

   **If the ASIC does not apply the change:** when `CONFIG_DB` shows `2` but step 5 still counts F1 on queue 1, the platform does not apply a runtime edit of the map. This is a platform behaviour, not a test error; see step 5 for the reload check and the "gated" record.

5. **Verify F1 moved to queue 2 and F2 stayed on queue 0 (run on the DUT)**

   Clear the counters again so that the numbers start at 0 for the new mapping, wait for the measurement window, and read them:

   ```text
   sonic-clear queuecounters
   sleep 10
   show queue counters Ethernet0 | grep -E "Port|UC(0|1|2) "
   ```

   **Expected output** (illustrative):

   ```text
        Port    TxQ    Counter/pkts    Counter/bytes    Drop/pkts    Drop/bytes
   Ethernet0    UC0          10001          640064            0             0
   Ethernet0    UC1              1              64            0             0
   Ethernet0    UC2           9999          639936            0             0
   ```

   **Pass criteria:**

   | Row | Must be | Meaning |
   |---|---|---|
   | `UC2` | above 3000 | F1 is now counted on queue 2 (DSCP 18 -> TC 2 -> queue 2). |
   | `UC1` | 50 or less | F1 no longer uses queue 1. |
   | `UC0` | above 3000 | F2 is unaffected and still on queue 0. |

   If `UC1` is still about 10000 and `UC2` about 0, the runtime edit was not applied by the ASIC. Check whether `sudo config qos reload` or a port flap is needed for the change to apply; if so, record the platform as gated and stop.

6. **Stop the flows (on the PTF) and restore the entry (on the DUT)**

   ```text
   pkill -f send_flow.py                                        # PTF

   sonic-db-cli CONFIG_DB HSET "DSCP_TO_TC_MAP|AZURE" 18 1     # DUT
   sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|AZURE" 18       # must print 1
   ```

7. **Verify the restore: send F1 for 10 seconds (PTF), then read the counters (DUT)**

   ```text
   sonic-clear queuecounters                                    # DUT
   python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 18 --pps 1000 --duration 10     # PTF, runs 10 s in the foreground
   sleep 3                                                      # DUT, let the 1 s counter poll catch up
   show queue counters Ethernet0 | grep -E "Port|UC(0|1|2) "    # DUT
   ```

   **Expected output** (illustrative):

   ```text
        Port    TxQ    Counter/pkts    Counter/bytes    Drop/pkts    Drop/bytes
   Ethernet0    UC0              3             192            0             0
   Ethernet0    UC1          10000          640000            0             0
   Ethernet0    UC2              0               0            0             0
   ```

   **Pass criteria:** `UC1` is 9900 or more (F1 is back on queue 1; it sent 10 s x 1000 packets per second), and `UC0` and `UC2` are 50 or less.

   **Automation note.** The numbers in `show queue counters` are printed with thousands separators on some images (`10,000`). A script reads one value with `show queue counters Ethernet0 | awk '$2=="UC1" {gsub(",","",$3); print $3}'` (prints the `Counter/pkts` of `UC1` as a plain number) and compares it with the thresholds above.

**Expected result:**

| Step | Queue 0 | Queue 1 | Queue 2 |
|---|---|---|---|
| 3 (before change) | F2 counted | F1 counted | no traffic |
| 5 (after change) | F2 counted | no traffic | F1 counted |
| 7 (after restore) | no traffic | F1 counted (about 10000 packets) | no traffic |

Packets received on PTF `eth0` equal the packets sent, except for the short window around step 4.

**Cleanup:**

```text
sonic-db-cli CONFIG_DB HSET "DSCP_TO_TC_MAP|AZURE" 18 1
sudo counterpoll queue interval 10000          # the value noted in "Setup of DUT switch" step 6
```

If `sonic-cfggen -d --var-json DSCP_TO_TC_MAP` differs from `/tmp/bak_dscp_tc.json`, run `sudo config qos reload`.

### Test case # 2 - Dynamic TC to queue remap under traffic

**Topology:** T0 and T1  
**Purpose:** Verify that changing a `TC_TO_QUEUE_MAP` entry while traffic is running moves only the traffic of that TC to the new queue, and restoring the entry moves it back.

#### Prerequisites

- "Setup of DUT switch" and "Setup of PTF host" are done; the DUT is on its default QoS configuration; no other test traffic is running.

#### Interfaces and datapath of this case

| Item | T0 (`TOPO=t0`) | T1 (`TOPO=t1`) |
|---|---|---|
| PTF interface that sends F1 and F2 | `eth2` | `eth16` |
| DUT ingress port | `Ethernet8` (untagged VLAN 1000 member) | `Ethernet64` (routed 10.0.0.32/31) |
| IP source of F1 and F2 | `192.168.0.100` | `10.0.0.33` |
| Ethernet destination | `00:11:22:33:44:55` (DUT MAC) | same |
| IP destination | `198.51.100.10` | `198.51.100.10` |
| Test route (setup step 3) | `198.51.100.10/32` via `10.0.0.57` | `198.51.100.10/32` via `10.0.0.1` |
| DUT egress port | `Ethernet0` (member of `PortChannel101`) | `Ethernet0` (routed 10.0.0.0/31) |
| Peer that receives the packets | ARISTA01T1 `10.0.0.57` | ARISTA01T2 `10.0.0.1` |

```text
T0: PTF eth2 -> DUT Ethernet8 -> Vlan1000 -> route 198.51.100.10/32 via 10.0.0.57 -> PortChannel101 -> DUT Ethernet0 -> ARISTA01T1
T1: PTF eth16 -> DUT Ethernet64 -> route 198.51.100.10/32 via 10.0.0.1 -> DUT Ethernet0 -> ARISTA01T2
```

#### Configuration in force (what is on the DUT when the case starts, and what this case changes)

Only `TC_TO_QUEUE_MAP|AZURE` entry `2` is changed (the map is applied on the egress port `Ethernet0`).

1. Port bindings (not changed):

   ```text
   PORT_QOS_MAP|Ethernet8    dscp_to_tc_map = AZURE        (T1: Ethernet64)   <- classifies F1 and F2 on entry
   PORT_QOS_MAP|Ethernet0    dscp_to_tc_map = AZURE, tc_to_queue_map = AZURE, pfc_enable = 3,4   <- queue selection
   ```

2. `DSCP_TO_TC_MAP|AZURE` (not changed, entries used here): DSCP 5 -> TC 2, DSCP 8 -> TC 0. The other 62 entries are as in "Complete default QoS configuration on the packet path".

3. `TC_TO_QUEUE_MAP|AZURE`, all 8 entries:

   ```text
   BEFORE (default)                         AFTER (this case)
   TC 0 -> queue 0                          TC 0 -> queue 0
   TC 1 -> queue 1                          TC 1 -> queue 1
   TC 2 -> queue 2                          TC 2 -> queue 6     <- 2: 2 -> 6
   TC 3 -> queue 3                          TC 3 -> queue 3
   TC 4 -> queue 4                          TC 4 -> queue 4
   TC 5 -> queue 5                          TC 5 -> queue 5
   TC 6 -> queue 6                          TC 6 -> queue 6
   TC 7 -> queue 7                          TC 7 -> queue 7
   ```

4. Queue schedulers on `Ethernet0` (not changed): queues 0, 1, 2, 5, 6 -> `scheduler.0` (DWRR weight 14, no `pir`); queues 3, 4 -> `scheduler.1`. Queue 6 is already bound to `scheduler.0`, so F1 is served by the same kind of scheduler before and after.

5. Chain of each flow (T0 names shown; the T1 names are in the table at the top of the case):

   | Flow | Enters | DSCP | TC | Egress | Queue before -> after | Scheduler | Counter row on `Ethernet0` |
   |---|---|---|---|---|---|---|---|
   | F1 | `Ethernet8` | 5 (TOS `0x14`) | 2 | `Ethernet0` | 2 -> 6 | `scheduler.0` | `UC2` -> `UC6` |
   | F2 (control) | `Ethernet8` | 8 (TOS `0x20`) | 0 | `Ethernet0` | 0 -> 0 | `scheduler.0` | `UC0` -> `UC0` |

6. PG and PFC side of this case (not changed): `TC_TO_QUEUE_MAP` only selects the egress queue. The ingress priority group and the PFC priority come from other maps (`TC_TO_PRIORITY_GROUP_MAP`, `DSCP_TO_FC_MAP`, `pfc_enable = 3,4`), which this case does not touch. F1 (TC 2) and F2 (TC 0) are lossy, so no pause frames are expected before or after the change, and `show pfc counters` must not increase. See "DSCP, TC, PG, PFC priority and queue" above.

#### DUT configuration (the command of this case)

```text
sonic-db-cli CONFIG_DB HSET "TC_TO_QUEUE_MAP|AZURE" 2 6
# redis-cli equivalent: redis-cli -n 4 HSET "TC_TO_QUEUE_MAP|AZURE" 2 6
```

Read back the complete resulting entry (8 fields, `2` is `6`):

```text
sonic-db-cli CONFIG_DB HGETALL "TC_TO_QUEUE_MAP|AZURE"
```

The same change as a `config_db.json` snippet (the complete map, 8 entries):

```text
BEFORE                                  AFTER (this case)
"TC_TO_QUEUE_MAP": {                    "TC_TO_QUEUE_MAP": {
    "AZURE": {                              "AZURE": {
        "0": "0",                               "0": "0",
        "1": "1",                               "1": "1",
        "2": "2",                               "2": "6",       <-- changed
        "3": "3",                               "3": "3",
        "4": "4",                               "4": "4",
        "5": "5",                               "5": "5",
        "6": "6",                               "6": "6",
        "7": "7"                                "7": "7"
    }                                       }
}                                       }
```

Queue 6 now receives both TC 2 (moved) and TC 6 traffic; only TC 2 traffic is sent in this case, so queue 6 counts F1 alone.

#### PTF traffic

Both flows are sent from the PTF interface of the table above (T0 `eth2`; T1 `eth16` with source `10.0.0.33`).

| Flow | PTF iface | Source IP | Destination IP | DSCP (TOS) | Rate | Duration | Queue before | Queue after |
|---|---|---|---|---|---|---|---|---|
| F1 | `eth2` | `192.168.0.100` | `198.51.100.10` | 5 (`0x14`, TC 2) | 1000 pps | 120 s (background) | 2 | 6 |
| F2 (control) | `eth2` | `192.168.0.100` | `198.51.100.10` | 8 (`0x20`, TC 0) | 1000 pps | 120 s (background) | 0 | 0 |

#### Test procedure

1. **Reset the queue counters shown by the DUT (run on the DUT, before any traffic)**

   **Purpose.** `sonic-clear queuecounters` stores the current totals as a starting line; from then on `show queue counters` prints only what was counted after the clear. After this step every number you read is "packets since the start of the test".

   ```text
   sonic-clear queuecounters
   show queue counters Ethernet0
   ```

   **Expected result:** `sonic-clear queuecounters` prints `Cleared counters`. The `show` command prints one row per queue of `Ethernet0` (`UC0` to `UC7`) with every counter at `0`, or at a few packets if control traffic (ARP, LLDP, BGP keepalives) passed in between:

   ```text
        Port    TxQ    Counter/pkts    Counter/bytes    Drop/pkts    Drop/bytes
   ---------  -----  --------------  ---------------  -----------  ------------
   Ethernet0    UC0               0                0            0             0
   Ethernet0    UC1               0                0            0             0
   Ethernet0    UC2               0                0            0             0
   ...
   Ethernet0    UC6               0                0            0             0
   ```

   **Notes.**
   - Run `sonic-clear` and `show` as the same Linux user (do not mix `sudo` and non-`sudo`).
   - Counters are refreshed once per second by the flex-counter poll, so a `show` right after traffic can lag by about 1 s.
   - If the `show` command prints `No counters` or no `UC` rows, run `sudo counterpoll queue enable` and repeat (Setup of DUT switch, step 6).

   **Which rows are read in this case** (egress port `Ethernet0`, same name on T0 and T1):

   | Row | Queue | Why it is read |
   |---|---|---|
   | `UC0` | 0 | F2 (DSCP 8 -> TC 0 -> queue 0). Control flow: must stay on queue 0 the whole case. |
   | `UC2` | 2 | F1 (DSCP 5 -> TC 2 -> queue 2) before the map change. After the change F1 must leave this queue. |
   | `UC6` | 6 | F1 (DSCP 5 -> TC 2 -> queue 6) after the map change. Must be (almost) empty before the change. |

2. **Start the two flows (run on the PTF, both in the background)**

   **Purpose.** Send two continuous streams that differ only in the DSCP value, so they use two different TCs and two different queues. F1 (DSCP 5, TC 2) is the flow under test; F2 (DSCP 8, TC 0) is the control flow that must not be affected by the change of the TC 2 entry.

   **Packet path of both flows (T0):** PTF `eth2` -> DUT `Ethernet8` (DSCP to TC with `DSCP_TO_TC_MAP|AZURE`, **not changed in this case**) -> routed by `198.51.100.10/32` via `10.0.0.57` -> `PortChannel101` -> DUT `Ethernet0` (queue chosen with `TC_TO_QUEUE_MAP|AZURE`, **changed in this case**) -> ARISTA01T1. T1: `eth16` -> `Ethernet64` -> via `10.0.0.1` -> `Ethernet0` -> ARISTA01T2.

   **Commands:**

   ```text
   python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 5 --pps 1000 --duration 120 &
   python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 8 --pps 1000 --duration 120 &
   ```

   **Meaning of the arguments** (`/tmp/send_flow.py` is the scapy sender created in "Setup of PTF host"):

   | Argument | F1 value | F2 value | Meaning |
   |---|---|---|---|
   | `--iface` | `eth2` | `eth2` | PTF port the packets leave from, cabled to DUT `Ethernet8` (T1: `eth16` -> `Ethernet64`). |
   | `--dst-mac` | `00:11:22:33:44:55` | `00:11:22:33:44:55` | DUT router MAC, so the DUT routes the packet. |
   | `--src-ip` | `192.168.0.100` | `192.168.0.100` | IP source in the VLAN 1000 subnet (T1: `10.0.0.33`). |
   | `--dst-ip` | `198.51.100.10` | `198.51.100.10` | Matches the test route of setup step 3, which forces the packets out of `Ethernet0`. |
   | `--dscp` | `5` | `8` | DSCP written into the IP header; the TOS byte is `DSCP x 4`: 5 -> `0x14`, 8 -> `0x20`. DSCP 5 maps to TC 2 and DSCP 8 maps to TC 0. |
   | `--pps` | `1000` | `1000` | Packets per second per flow. |
   | `--duration` | `120` | `120` | Seconds the flow runs; step 6 stops it earlier. |
   | `&` | | | Run in the background so the same shell can start the second flow. |

   **Expected result:** the shell prints two job lines and returns at once. Check on the PTF:

   ```text
   pgrep -fa send_flow.py       # two lines, one with --dscp 5 and one with --dscp 8
   ```

   After `t` seconds each flow has sent about `1000 x t` packets.

3. **Verify the baseline mapping, before the change (run on the DUT)**

   **Purpose.** Prove the starting state: F1 on queue 2, F2 on queue 0, nothing on queue 6. Without it, a later move to queue 6 could not be attributed to the map change.

   ```text
   sleep 10
   show queue counters Ethernet0 | grep -E "Port|UC(0|2|6) "
   ```

   **Expected output** (about 10 s after the flows started; the numbers are close to 10000, not exact):

   ```text
        Port    TxQ    Counter/pkts    Counter/bytes    Drop/pkts    Drop/bytes
   Ethernet0    UC0          10001          640064            0             0
   Ethernet0    UC2           9999          639936            0             0
   Ethernet0    UC6              2             128            0             0
   ```

   **Pass criteria (read `Counter/pkts`):**

   | Row | Must be | Meaning |
   |---|---|---|
   | `UC0` | above 3000 | F2 is counted on queue 0 (DSCP 8 -> TC 0 -> queue 0). |
   | `UC2` | above 3000 | F1 is counted on queue 2 (DSCP 5 -> TC 2 -> queue 2). |
   | `UC6` | 50 or less | Nothing of the flows is on queue 6 yet. 50 allows stray control packets; a flow would add about 10000. |

   **If a criterion fails, stop the case:**

   | Observation | Likely cause |
   |---|---|
   | `UC2` is about 0 | F1 is not arriving, DSCP 5 is not mapped to TC 2, or TC 2 is not mapped to queue 2. Check `sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP\|AZURE" 5` (must print `2`), `sonic-db-cli CONFIG_DB HGET "TC_TO_QUEUE_MAP\|AZURE" 2` (must print `2`), `pgrep -fa send_flow.py` on the PTF and the route of setup step 3. |
   | `UC0` is about 0 | F2 is not arriving or DSCP 8 is not mapped to TC 0. |
   | `UC6` is about 10000 | The starting map is not the default, or other test traffic is running. Read `sonic-db-cli CONFIG_DB HGETALL "TC_TO_QUEUE_MAP\|AZURE"`. |
   | All rows 0 | Counters not enabled (`sudo counterpoll queue enable`), or clear and `show` run as different users. |

   **Result of step 3:** the starting chain `DSCP 5 -> TC 2 -> queue 2` for F1 and `DSCP 8 -> TC 0 -> queue 0` for F2 is proven. Only then continue with step 4.

4. **Change the TC to queue map at runtime (run on the DUT)**

   ```text
   sonic-db-cli CONFIG_DB HSET "TC_TO_QUEUE_MAP|AZURE" 2 6
   sonic-db-cli CONFIG_DB HGET "TC_TO_QUEUE_MAP|AZURE" 2       # must print 6
   redis-cli -n 1 KEYS 'ASIC_STATE:SAI_OBJECT_TYPE_QOS_MAP:*'  # map object still present
   ```

   **Expected result:** `HSET` prints `0` (the field already existed and was updated), `HGET` prints `6`, and `KEYS` lists at least one `ASIC_STATE:SAI_OBJECT_TYPE_QOS_MAP:oid:0x...` entry. The flows keep running; do not stop them.

   **What each of the three commands does:**

   | Command | What it does | What it proves |
   |---|---|---|
   | `sonic-db-cli CONFIG_DB HSET "TC_TO_QUEUE_MAP\|AZURE" 2 6` | Writes one field of the map `AZURE` in CONFIG_DB: "TC 2 -> queue 6" (it was `2 -> 2`). It is the only change of the case. | This is the configuration change. |
   | `sonic-db-cli CONFIG_DB HGET "TC_TO_QUEUE_MAP\|AZURE" 2` | Reads the field back from CONFIG_DB. | The new value `6` is stored in the configuration. Step 5 proves with traffic that the ASIC uses it. |
   | `redis-cli -n 1 KEYS 'ASIC_STATE:SAI_OBJECT_TYPE_QOS_MAP:*'` | Lists the QoS map objects that orchagent created in ASIC_DB (database 1). | The map object still exists, so the map was edited in place. |

   **Why F1 leaves queue 2 and is counted on queue 6 (the packets are not lost).** The DUT decides the queue in two lookups. **Only lookup 4 is changed by this step; lookup 2 is not changed at all.**

   ```text
   1. A packet of F1 (DSCP 5) enters the DUT on Ethernet8.
   2. Ingress classification  <-- NOT CHANGED (DSCP_TO_TC_MAP|AZURE keeps DSCP 5 -> TC 2)
          before and after the change:  DSCP 5 -> TC 2
   3. The packet is routed to the egress port Ethernet0.
   4. Egress queue selection  <-- CHANGED BY THIS STEP (the HSET on TC_TO_QUEUE_MAP|AZURE entry 2)
      The DUT looks up the TC in the map bound to the egress port
      (PORT_QOS_MAP|Ethernet0 tc_to_queue_map = AZURE) and puts the packet into that queue.
          before the change:  TC 2 -> queue 2   (counted on row UC2)
          after  the change:  TC 2 -> queue 6   (counted on row UC6)
   5. The scheduler of that queue (scheduler.0, DWRR weight 14, same for queues 2 and 6) sends the packet out of Ethernet0.
   ```

   F2 (DSCP 8) arrives at lookup 4 with TC 0; entry `0` is not changed, so F2 stays on queue 0. That is why F2 is the control flow. `Drop/pkts` stays `0` on every row.

   **Why the old chain `TC 2 -> queue 2` is not deleted in this step:**

   | Link of the old chain | What the step does to it | Why |
   |---|---|---|
   | `TC 2 -> queue 2` | Overwritten by `HSET ... 2 6`. | Entry `2` is one hash field and holds one value, so writing `6` replaces `2`. An `HDEL` would leave TC 2 with no queue entry, and what the DUT does then is not defined by this test. |
   | `DSCP 5 -> TC 2` | Not touched. | It is entry `5` of `DSCP_TO_TC_MAP|AZURE`, a different table. Changing it is test case 1. |

   **Side effect to keep in mind:** the map is bound to the egress port, and TC 6 (DSCP 48, which includes some control traffic) already uses queue 6. After the change queue 6 carries TC 2 and TC 6 together. This does not affect the pass criteria (F1 only adds about 10000 packets to `UC6`), but `UC6` after the change is not purely F1 if other DSCP 48 traffic is present.

   **How the single `HSET` reaches the ASIC:** CONFIG_DB `TC_TO_QUEUE_MAP|AZURE` field `2` changes, orchagent (QosOrch) sees it and updates the QoS map object in ASIC_DB, and syncd applies it to the ASIC. The port is bound to the map object, so editing its content applies at once to every port bound to `AZURE`.

   **Optional deep check that ASIC_DB holds the new value** (run on the DUT after the `HSET`; the oids in the examples are illustrative, use what your DUT prints):

   ```text
   redis-cli -n 2 HGET COUNTERS_PORT_NAME_MAP Ethernet0                                                   # port oid, for example oid:0x1000000000002
   redis-cli -n 1 HGET "ASIC_STATE:SAI_OBJECT_TYPE_PORT:oid:0x1000000000002" SAI_PORT_ATTR_QOS_TC_TO_QUEUE_MAP   # map oid, for example oid:0x14000000000d2b
   redis-cli -n 1 HGET "ASIC_STATE:SAI_OBJECT_TYPE_QOS_MAP:oid:0x14000000000d2b" SAI_QOS_MAP_ATTR_MAP_TO_VALUE_LIST
   ```

   The last command prints a JSON list of 8 pairs. The pair whose `key` has `"tc":"2"` must now have a `value` with `"queue":"6"` (before the change: `"queue":"2"`).

   **If the ASIC does not apply the change:** when `CONFIG_DB` shows `6` but step 5 still counts F1 on queue 2, the platform does not apply a runtime edit of the map. This is a platform behaviour, not a test error; see step 5.

5. **Verify F1 moved to queue 6 and F2 stayed on queue 0 (run on the DUT)**

   Clear the counters again so the numbers start at 0 for the new mapping, wait for the measurement window, and read them:

   ```text
   sonic-clear queuecounters
   sleep 10
   show queue counters Ethernet0 | grep -E "Port|UC(0|2|6) "
   ```

   **Expected output** (illustrative):

   ```text
        Port    TxQ    Counter/pkts    Counter/bytes    Drop/pkts    Drop/bytes
   Ethernet0    UC0          10002          640128            0             0
   Ethernet0    UC2              1              64            0             0
   Ethernet0    UC6           9998          639872            0             0
   ```

   **Pass criteria (read `Counter/pkts`):**

   | Row | Must be | Meaning |
   |---|---|---|
   | `UC6` | above 3000 | F1 is now counted on queue 6 (DSCP 5 -> TC 2 -> queue 6). |
   | `UC2` | 50 or less | F1 no longer uses queue 2. |
   | `UC0` | above 3000 | F2 is unaffected and still on queue 0. |

   Every `Drop/pkts` must stay `0` (F1 was moved, not dropped), and `show pfc counters` must not increase (both flows are lossy, queue 6 is not a PFC queue).

   If `UC2` is still about 10000 and `UC6` about 0, the runtime edit was not applied by the ASIC. Check whether `sudo config qos reload` or a port flap is needed; if so, record the platform as gated and stop.

6. **Stop the flows (on the PTF) and restore the entry (on the DUT)**

   ```text
   pkill -f send_flow.py                                        # PTF

   sonic-db-cli CONFIG_DB HSET "TC_TO_QUEUE_MAP|AZURE" 2 2     # DUT
   sonic-db-cli CONFIG_DB HGET "TC_TO_QUEUE_MAP|AZURE" 2       # must print 2
   ```

7. **Verify the restore: send F1 for 10 seconds (PTF), then read the counters (DUT)**

   ```text
   sonic-clear queuecounters                                    # DUT
   python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 5 --pps 1000 --duration 10     # PTF, runs 10 s in the foreground
   sleep 3                                                      # DUT, let the 1 s counter poll catch up
   show queue counters Ethernet0 | grep -E "Port|UC(0|2|6) "    # DUT
   ```

   **Expected output** (illustrative):

   ```text
        Port    TxQ    Counter/pkts    Counter/bytes    Drop/pkts    Drop/bytes
   Ethernet0    UC0              3             192            0             0
   Ethernet0    UC2          10000          640000            0             0
   Ethernet0    UC6              1              64            0             0
   ```

   **Pass criteria:** `UC2` is 9900 or more (F1 is back on queue 2; it sent 10 s x 1000 packets per second), and `UC0` and `UC6` are 50 or less.

   **Automation note.** Some images print thousands separators (`10,000`). A script reads one value with `show queue counters Ethernet0 | awk '$2=="UC2" {gsub(",","",$3); print $3}'` and compares it with the thresholds above.

**Expected result:**

| Step | Queue 0 (`UC0`) | Queue 2 (`UC2`) | Queue 6 (`UC6`) |
|---|---|---|---|
| 3 (before change) | F2 counted (above 3000) | F1 counted (above 3000) | 50 or less |
| 5 (after change) | F2 counted (above 3000) | 50 or less | F1 counted (above 3000) |
| 7 (after restore, F1 only) | 50 or less | F1 counted (9900 or more) | 50 or less |

If the platform needs `config qos reload` or a port flap for the change to apply, record it and mark the case platform gated.

**Cleanup:**

```text
sonic-db-cli CONFIG_DB HSET "TC_TO_QUEUE_MAP|AZURE" 2 2
sudo counterpoll queue interval 10000          # the value noted in "Setup of DUT switch" step 6
```

If `sonic-cfggen -d --var-json TC_TO_QUEUE_MAP` differs from `/tmp/bak_tc_q.json`, run `sudo config qos reload`.

### Test case # 3 - Per-Port DSCP-to-TC Mapping Override and Queue Selection

**Topology:** T0 and T1  
**Purpose:** Verify that rebinding `PORT_QOS_MAP|<port> dscp_to_tc_map` of one ingress port to another map changes the queue only for the traffic that enters that port, that the same DSCP entering a different port keeps using the old map, and that rebinding the original map restores the queue. Case 1 edits an entry inside a map; this case changes which map a port uses.

#### Prerequisites

- "Setup of DUT switch" and "Setup of PTF host" are done; the DUT is on its default QoS configuration; no other test traffic is running.
- The PTF sends 1000 packets per second per flow, so no line-rate traffic is needed; every check reads packet counters.

#### Interfaces and datapath of this case

| Item | T0 (`TOPO=t0`) | T1 (`TOPO=t1`) |
|---|---|---|
| PTF interface that sends F1 | `eth2` -> DUT `Ethernet8` (untagged VLAN 1000 member) | `eth16` -> DUT `Ethernet64` (routed 10.0.0.32/31) |
| IP source of F1 | `192.168.0.100` | `10.0.0.33` |
| PTF interface that sends F2 (control) | `eth4` -> DUT `Ethernet16` (untagged VLAN 1000 member) | `eth17` -> DUT `Ethernet68` (routed 10.0.0.34/31) |
| IP source of F2 | `192.168.0.101` | `10.0.0.35` |
| Ethernet destination | `00:11:22:33:44:55` (DUT MAC) | same |
| IP destination | `198.51.100.10` | `198.51.100.10` |
| Test route (setup step 3) | `198.51.100.10/32` via `10.0.0.57` | `198.51.100.10/32` via `10.0.0.1` |
| DUT egress port | `Ethernet0` (member of `PortChannel101`) | `Ethernet0` (routed 10.0.0.0/31) |
| Peer that receives the packets | ARISTA01T1 `10.0.0.57` | ARISTA01T2 `10.0.0.1` |

```text
T0: PTF eth2 -> DUT Ethernet8  -> Vlan1000 -> route 198.51.100.10/32 via 10.0.0.57 -> PortChannel101 -> DUT Ethernet0 -> ARISTA01T1
T0: PTF eth4 -> DUT Ethernet16 -> Vlan1000 -> same route and egress as above
T1: PTF eth16 -> DUT Ethernet64 -> route 198.51.100.10/32 via 10.0.0.1 -> DUT Ethernet0 -> ARISTA01T2
T1: PTF eth17 -> DUT Ethernet68 -> same route and egress as above
```

#### Configuration in force (what is on the DUT when the case starts, and what this case changes)

1. Port bindings:

   ```text
   BEFORE (default)                                          AFTER (this case)
   PORT_QOS_MAP|Ethernet8   dscp_to_tc_map = AZURE           PORT_QOS_MAP|Ethernet8   dscp_to_tc_map = qos_test_map   <- changed (T1: Ethernet64)
   PORT_QOS_MAP|Ethernet16  dscp_to_tc_map = AZURE           PORT_QOS_MAP|Ethernet16  dscp_to_tc_map = AZURE          (unchanged control, T1: Ethernet68)
   PORT_QOS_MAP|Ethernet0   dscp_to_tc_map = AZURE, tc_to_queue_map = AZURE, pfc_enable = 3,4   (unchanged, queue selection)
   ```

   Use the same value format that `sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT" dscp_to_tc_map` prints on the image (`AZURE` or `[DSCP_TO_TC_MAP|AZURE]`).

2. New map `DSCP_TO_TC_MAP|qos_test_map`: a copy of all 64 entries of `DSCP_TO_TC_MAP|AZURE` with one entry changed, DSCP 18 -> TC 5 (AZURE has DSCP 18 -> TC 1).

3. `TC_TO_QUEUE_MAP|AZURE` (not changed): TC 1 -> queue 1, TC 5 -> queue 5. Queues 1 and 5 of `Ethernet0` use `scheduler.0` (DWRR weight 14, no `pir`), and TC 1 and TC 5 both use priority group 0 (lossy), so no pause frames are expected.

4. Chain of each flow (T0 names shown; the T1 names are in the table at the top of the case). Both flows carry the same DSCP 18, so only the map bound to the ingress port can make them differ:

   | Flow | Enters | Map of that port | DSCP | TC before -> after | Queue on `Ethernet0` before -> after | Counter row on `Ethernet0` |
   |---|---|---|---|---|---|---|
   | F1 | `Ethernet8` | `AZURE` -> `qos_test_map` | 18 (TOS `0x48`) | 1 -> 5 | 1 -> 5 | `UC1` -> `UC5` |
   | F2 (control) | `Ethernet16` | `AZURE` (never changed) | 18 (TOS `0x48`) | 1 -> 1 | 1 -> 1 | `UC1` -> `UC1` |

#### DUT configuration (the commands of this case)

```text
# record the original binding of the port that is changed
sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT" dscp_to_tc_map

# create qos_test_map as a copy of AZURE
for d in $(seq 0 63); do
  tc=$(sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|AZURE" $d)
  sonic-db-cli CONFIG_DB HSET "DSCP_TO_TC_MAP|qos_test_map" $d $tc
done
sonic-db-cli CONFIG_DB HSET "DSCP_TO_TC_MAP|qos_test_map" 18 5

# bind it to the ingress port of F1 only (step 4 of the procedure)
sonic-db-cli CONFIG_DB HSET "PORT_QOS_MAP|$IN_PORT" dscp_to_tc_map qos_test_map
```

The same configuration as a `config_db.json` snippet. `qos_test_map` is a new map that equals `AZURE` except entry `18`; `Ethernet8` is bound to it, `Ethernet16` stays on `AZURE` (T1: `Ethernet64` and `Ethernet68`):

```json
"DSCP_TO_TC_MAP": {
    "AZURE": {
        "8": "0",
        "18": "1",
        "...": "unchanged"
    },
    "qos_test_map": {
        "8": "0",
        "18": "5",
        "...": "the other 62 entries are copied from AZURE"
    }
},
"PORT_QOS_MAP": {
    "Ethernet8": {
        "dscp_to_tc_map": "[DSCP_TO_TC_MAP|qos_test_map]"
    },
    "Ethernet16": {
        "dscp_to_tc_map": "[DSCP_TO_TC_MAP|AZURE]"
    }
}
```

Only the `dscp_to_tc_map` field of `PORT_QOS_MAP|Ethernet8` is written by this case; its other fields (`tc_to_queue_map`, `pfc_enable`, ...) keep their values. `"..."` lines are reading aids and are not written to the DB.

#### PTF traffic

Both flows are sent with `/tmp/send_flow.py` created in "Setup of PTF host".

| Flow | PTF iface | Source IP | Destination IP | DSCP (TOS) | Rate | Duration | Queue before | Queue after |
|---|---|---|---|---|---|---|---|---|
| F1 | `eth2` | `192.168.0.100` | `198.51.100.10` | 18 (`0x48`) | 1000 pps | 120 s (background) | 1 | 5 |
| F2 (control) | `eth4` | `192.168.0.101` | `198.51.100.10` | 18 (`0x48`) | 1000 pps | 120 s (background) | 1 | 1 |

#### Test procedure

1. **Reset the queue counters (run on the DUT, before any traffic)**

   ```text
   sonic-clear queuecounters
   show queue counters Ethernet0
   ```

   **Expected result:** `Cleared counters`, and every `UC` row of `Ethernet0` at `0` (or a few control packets). Rows read in this case: `UC1` (queue 1) and `UC5` (queue 5). Run `sonic-clear` and `show` as the same Linux user; if no `UC` rows are printed, run `sudo counterpoll queue enable` (Setup of DUT switch, step 6).

2. **Start the two flows (run on the PTF, both in the background)**

   ```text
   python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 18 --pps 1000 --duration 120 &
   python3 /tmp/send_flow.py --iface $PTF_IF2 --dst-mac 00:11:22:33:44:55 --src-ip $SRC2 --dst-ip 198.51.100.10 --dscp 18 --pps 1000 --duration 120 &
   pgrep -fa send_flow.py       # two lines, one with --iface eth2 and one with --iface eth4
   ```

   The two flows differ only in the PTF port they enter (T1: `eth16` with `--src-ip 10.0.0.33` and `eth17` with `--src-ip 10.0.0.35`).

3. **Verify the baseline, before the change (run on the DUT)**

   ```text
   sleep 10
   show queue counters Ethernet0 | grep -E "Port|UC(1|5) "
   ```

   **Expected output** (about 10 s after the start; both flows are on queue 1):

   ```text
        Port    TxQ    Counter/pkts    Counter/bytes    Drop/pkts    Drop/bytes
   Ethernet0    UC1          20003         1280192            0             0
   Ethernet0    UC5              2             128            0             0
   ```

   **Pass criteria (read `Counter/pkts`):** `UC1` above 6000 (F1 and F2 together, about 20000), `UC5` 50 or less. If `UC1` is about 0, check the route of setup step 3, `pgrep -fa send_flow.py` on the PTF and `sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|AZURE" 18` (must print `1`). If `UC5` is about 20000, the starting configuration is not the default; stop the case.

4. **Create the custom map and rebind the port of F1 (run on the DUT)**

   Run the commands of "DUT configuration" and read them back:

   ```text
   sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|qos_test_map" 18      # must print 5
   sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|qos_test_map" 8       # must print the same value as AZURE (0)
   sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT" dscp_to_tc_map     # must print qos_test_map
   sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT2" dscp_to_tc_map    # must print AZURE (unchanged)
   redis-cli -n 1 KEYS 'ASIC_STATE:SAI_OBJECT_TYPE_QOS_MAP:*'              # one more map object than before
   ```

   **Why the queue changes for F1 only.** The DUT classifies a packet with the DSCP map bound to the port it enters. F1 enters `Ethernet8`, now bound to `qos_test_map`, so DSCP 18 -> TC 5, and the egress map `TC_TO_QUEUE_MAP|AZURE` of `Ethernet0` puts TC 5 in queue 5. F2 enters `Ethernet16`, still bound to `AZURE`, so DSCP 18 -> TC 1 -> queue 1. Nothing of `AZURE` is edited, so no other port changes.

5. **Verify F1 moved to queue 5 and F2 stayed on queue 1 (run on the DUT)**

   ```text
   sonic-clear queuecounters
   sleep 10
   show queue counters Ethernet0 | grep -E "Port|UC(1|5) "
   show pfc counters
   ```

   **Expected output** (illustrative):

   ```text
        Port    TxQ    Counter/pkts    Counter/bytes    Drop/pkts    Drop/bytes
   Ethernet0    UC1           9999          639936            0             0
   Ethernet0    UC5          10001          640064            0             0
   ```

   **Pass criteria:** `UC5` above 3000 (F1, about 10000), `UC1` above 3000 (F2, about 10000), every `Drop/pkts` is `0`, and `show pfc counters` does not increase (both TCs are lossy). If `UC1` is still about 20000 and `UC5` about 0, the platform did not apply the runtime port rebinding; record the platform as gated, run the cleanup and stop.

6. **Rebind the original map to the port (run on the DUT)**

   ```text
   sonic-db-cli CONFIG_DB HSET "PORT_QOS_MAP|$IN_PORT" dscp_to_tc_map AZURE      # the value recorded in the configuration step
   sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT" dscp_to_tc_map            # must print AZURE
   sonic-clear queuecounters
   sleep 10
   show queue counters Ethernet0 | grep -E "Port|UC(1|5) "
   ```

   **Pass criteria:** `UC1` above 6000 (F1 and F2 are both back on queue 1, about 20000), `UC5` 50 or less, `Drop/pkts` stays `0`.

7. **Stop the flows (PTF) and remove the custom map (DUT)**

   ```text
   pkill -f send_flow.py                                          # PTF

   sonic-db-cli CONFIG_DB DEL "DSCP_TO_TC_MAP|qos_test_map"       # DUT, the port is no longer bound to it
   sonic-db-cli CONFIG_DB EXISTS "DSCP_TO_TC_MAP|qos_test_map"    # must print 0
   redis-cli -n 1 KEYS 'ASIC_STATE:SAI_OBJECT_TYPE_QOS_MAP:*'     # back to the number of objects of step 4 before the map was created
   sudo grep -E "ERR|WARN|exception" /var/log/syslog | grep -E "orchagent|syncd" | grep qos_test_map     # must print nothing
   ```

**Expected result:**

| Step | `UC1` (queue 1) | `UC5` (queue 5) |
|---|---|---|
| 3 (baseline, F1 and F2 on `AZURE`) | above 6000 | 50 or less |
| 5 (`Ethernet8` bound to `qos_test_map`) | F2 only, above 3000 | F1 only, above 3000 |
| 6 (`Ethernet8` back on `AZURE`) | above 6000 | 50 or less |

No drops, no pause frames, no new `orchagent`/`syncd` errors, and the custom map is gone from CONFIG_DB and ASIC_DB at the end.

**Cleanup:**

```text
sonic-db-cli CONFIG_DB HSET "PORT_QOS_MAP|$IN_PORT" dscp_to_tc_map AZURE      # the value recorded in the configuration step
sonic-db-cli CONFIG_DB DEL "DSCP_TO_TC_MAP|qos_test_map"
sudo counterpoll queue interval 10000          # the value noted in "Setup of DUT switch" step 6
```

If `sonic-cfggen -d --var-json PORT_QOS_MAP` differs from the backup taken in "Setup of DUT switch", run `sudo config qos reload`.

### Test case # 4 - Strict and DWRR scheduler programming on two queues

**Topology:** T0 and T1  
**Purpose:** Verify that a `STRICT` scheduler bound to queue 2 and a `DWRR` scheduler bound to queue 0 are programmed into the ASIC (ASIC_DB `SAI_SCHEDULER_ATTR_SCHEDULING_TYPE` and `SAI_SCHEDULER_ATTR_SCHEDULING_WEIGHT`), and that traffic of both queues is still forwarded completely with no drop. The PTF cannot oversubscribe a 10G port, so who is served first under congestion is **not** measured here (see the limit below).

**Limit of a PTF-only case.** Strict-priority and DWRR arbitration only show when the egress port is congested, which needs more than the port rate. A scapy sender on the PTF reaches tens of Mbps, and the plan does not slow the egress port (changing the port speed would break the link to the ARISTA peer). The queue-level check is therefore: the scheduler types and weights are programmed, and the two queues forward their full packet count. Congestion arbitration needs a rate-capable generator and is outside this plan.

#### Prerequisites

- "Setup of DUT switch" and "Setup of PTF host" are done; queues 0 and 2 have their own `QUEUE|Ethernet0|0` and `QUEUE|Ethernet0|2` keys.
- The helper functions of "Shell helpers on the DUT" are defined in the DUT shell.
- The PTF sends 1000 packets per second per flow; every check reads packet counters.

#### Interfaces and datapath of this case

| Item | T0 (`TOPO=t0`) | T1 (`TOPO=t1`) |
|---|---|---|
| PTF interface / ingress port of flow HIGH | `eth2` -> DUT `Ethernet8` (untagged VLAN 1000 member) | `eth16` -> DUT `Ethernet64` (routed 10.0.0.32/31) |
| IP source of flow HIGH | `192.168.0.100` | `10.0.0.33` |
| PTF interface / ingress port of flow LOW | `eth4` -> DUT `Ethernet16` (untagged VLAN 1000 member) | `eth17` -> DUT `Ethernet68` (routed 10.0.0.34/31) |
| IP source of flow LOW | `192.168.0.101` | `10.0.0.35` |
| Ethernet destination | `00:11:22:33:44:55` (DUT MAC) | same |
| IP destination | `198.51.100.10` | `198.51.100.10` |
| Test route (setup step 3) | `198.51.100.10/32` via `10.0.0.57` | `198.51.100.10/32` via `10.0.0.1` |
| DUT egress port | `Ethernet0` (member of `PortChannel101`) | `Ethernet0` (routed 10.0.0.0/31) |
| Peer that receives the packets | ARISTA01T1 `10.0.0.57` | ARISTA01T2 `10.0.0.1` |

```text
T0: PTF eth2 -> DUT Ethernet8 -> Vlan1000 -> route 198.51.100.10/32 via 10.0.0.57 -> PortChannel101 -> DUT Ethernet0 -> ARISTA01T1
T1: PTF eth16 -> DUT Ethernet64 -> route 198.51.100.10/32 via 10.0.0.1 -> DUT Ethernet0 -> ARISTA01T2
(flow LOW: T0 PTF eth4 -> DUT Ethernet16 ; T1 PTF eth17 -> DUT Ethernet68 ; then the same path to Ethernet0)
```

#### Configuration in force (what is on the DUT when the case starts, and what this case changes)

**Port bindings (not changed in this case):**

```text
PORT_QOS_MAP|Ethernet8    dscp_to_tc_map = AZURE      (T1: Ethernet64; flow HIGH is classified here)
PORT_QOS_MAP|Ethernet16   dscp_to_tc_map = AZURE      (T1: Ethernet68; flow LOW is classified here)
PORT_QOS_MAP|Ethernet0    dscp_to_tc_map = AZURE, tc_to_queue_map = AZURE, pfc_enable = 3,4
```

`DSCP_TO_TC_MAP|AZURE` and `TC_TO_QUEUE_MAP|AZURE` keep their defaults (all 64 DSCP entries and all 8 TC entries as listed in "Complete default QoS configuration on the packet path"); the entries used here are in the chain table below.

**Scheduler configuration of `Ethernet0`:**

```text
BEFORE (default)                              AFTER (this case)
QUEUE|Ethernet0|2  scheduler = scheduler.0    QUEUE|Ethernet0|2  scheduler = qos_test_strict   (type STRICT)
QUEUE|Ethernet0|0  scheduler = scheduler.0    QUEUE|Ethernet0|0  scheduler = qos_test_dwrr     (type DWRR, weight 10)
SCHEDULER|scheduler.0  DWRR weight 14
```

**Chain of each flow (T0 names shown; the T1 names are in the table at the top of the case):**

| Flow | Enters | DSCP | TC | Egress | Queue | Scheduler | Counter row on `Ethernet0` |
|---|---|---|---|---|---|---|---|
| HIGH | `Ethernet8` | 5 (TOS `0x14`) | 2 | `Ethernet0` | 2 | `qos_test_strict` | `UC2` |
| LOW | `Ethernet16` | 8 (TOS `0x20`) | 0 | `Ethernet0` | 0 | `qos_test_dwrr` | `UC0` |

#### DUT configuration

Queue 2 (DSCP 5) gets a `STRICT` scheduler; queue 0 (DSCP 8) gets a `DWRR` scheduler.

```text
sonic-db-cli CONFIG_DB HGETALL "QUEUE|Ethernet0|2"                # record the original scheduler (default scheduler.0)
sonic-db-cli CONFIG_DB HGETALL "QUEUE|Ethernet0|0"

sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_strict" type STRICT
sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_dwrr" type DWRR weight 10
sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|2" scheduler qos_test_strict
sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|0" scheduler qos_test_dwrr
```

Resulting CONFIG_DB entries:

```text
SCHEDULER|qos_test_strict
  "type": "STRICT"
SCHEDULER|qos_test_dwrr
  "type": "DWRR"
  "weight": "10"
QUEUE|Ethernet0|2
  "scheduler": "qos_test_strict"
QUEUE|Ethernet0|0
  "scheduler": "qos_test_dwrr"
```

The same configuration as a `config_db.json` snippet:

```json
"SCHEDULER": {
    "qos_test_strict": {
        "type": "STRICT"
    },
    "qos_test_dwrr": {
        "type": "DWRR",
        "weight": "10"
    }
},
"QUEUE": {
    "Ethernet0|2": {
        "scheduler": "[SCHEDULER|qos_test_strict]"
    },
    "Ethernet0|0": {
        "scheduler": "[SCHEDULER|qos_test_dwrr]"
    }
}
```

Neither scheduler sets `meter_type` or `pir`, so no shaping is configured; this case checks only the scheduling type and weight.

#### PTF traffic

Both flows are sent with `/tmp/send_flow.py` created in "Setup of PTF host".

| Flow | PTF iface | Source IP | Destination IP | DSCP (TOS) | Rate | Duration | Queue |
|---|---|---|---|---|---|---|---|
| HIGH | `eth2` | `192.168.0.100` | `198.51.100.10` | 5 (`0x14`) | 1000 pps | 20 s | 2 (strict) |
| LOW | `eth4` | `192.168.0.101` | `198.51.100.10` | 8 (`0x20`) | 1000 pps | 20 s | 0 (DWRR) |

#### Test procedure

1. **Apply the DUT configuration** above and read it back (DUT):

   ```text
   sonic-db-cli CONFIG_DB HGETALL "QUEUE|Ethernet0|2"          # scheduler = qos_test_strict
   sonic-db-cli CONFIG_DB HGETALL "QUEUE|Ethernet0|0"          # scheduler = qos_test_dwrr
   ```

2. **Verify the SAI programming (DUT)**

   ```text
   wait_until 30 2 'for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_SCHEDULING_TYPE; done | grep -q STRICT'
   wait_until 30 2 'for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_SCHEDULING_WEIGHT; done | grep -qx 10'
   ```

   **Pass criteria:** both conditions are reached within 30 s: a scheduler object of type `SAI_SCHEDULING_TYPE_STRICT` and one with weight `10` exist in ASIC_DB.

3. **Mark the counters (DUT) and send both flows (PTF)**

   ```text
   # DUT
   q_mark Ethernet0 2
   q_mark Ethernet0 0
   D2=$(q_drops Ethernet0 2); D0=$(q_drops Ethernet0 0); echo "$D2 $D0"

   # PTF (two commands, the second one in the foreground waits 20 s; T1: eth16 / 10.0.0.33 and eth17 / 10.0.0.35)
   python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 5 --pps 1000 --duration 20 &
   python3 /tmp/send_flow.py --iface $PTF_IF2 --dst-mac 00:11:22:33:44:55 --src-ip $SRC2 --dst-ip 198.51.100.10 --dscp 8 --pps 1000 --duration 20
   ```

4. **Read the queue results (DUT, after the PTF finished)**

   ```text
   wait_until 20 2 '[ "$(q_delta Ethernet0 2)" -ge 19000 ]'
   q_delta Ethernet0 2                                  # HIGH, DSCP 5 -> queue 2, about 20000
   q_delta Ethernet0 0                                  # LOW, DSCP 8 -> queue 0, about 20000
   echo "HIGH drops=$(( $(q_drops Ethernet0 2) - D2 ))  LOW drops=$(( $(q_drops Ethernet0 0) - D0 ))"
   show queue counters Ethernet0 | grep -E "Port|UC(0|2) "
   ```

   **Pass criteria:** `q_delta` of queue 2 is at least 19000 and at most 20500, `q_delta` of queue 0 is at least 19000 and at most 20500, and both drop differences are `0`. Packets of the two flows are counted in their own queue, so the scheduler change did not move or stall either queue.

**Expected result:**

| Queue | Scheduler | SAI | Sent | Counted on the queue | Drops |
|---|---|---|---|---|---|
| 2 | `qos_test_strict` (STRICT) | `SAI_SCHEDULING_TYPE_STRICT` | 20000 | 19000 to 20500 | 0 |
| 0 | `qos_test_dwrr` (DWRR, weight 10) | weight `10` | 20000 | 19000 to 20500 | 0 |

No new `orchagent`/`syncd` errors.

**Cleanup:**

```text
sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|2" scheduler scheduler.0     # the value recorded in the configuration step
sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|0" scheduler scheduler.0
sonic-db-cli CONFIG_DB DEL "SCHEDULER|qos_test_strict" "SCHEDULER|qos_test_dwrr"
```

Compare `sonic-cfggen -d --var-json QUEUE` with `/tmp/bak_queue.json`; run `sudo config qos reload` if they differ.

### Test case # 5 - Add and remove a queue scheduler binding under traffic

**Topology:** T0 and T1  
**Purpose:** Verify that binding a scheduler to a running queue, changing its weight, and removing the binding are each applied to the queue in the ASIC (`SAI_QUEUE_ATTR_SCHEDULER_PROFILE_ID` in ASIC_DB), while the traffic of both queues keeps flowing with no loss and no stop.

**Limit of a PTF-only case.** The effect of a binding on the bandwidth share only shows under congestion, which the PTF cannot create. The binding is therefore verified where it is programmed (the queue object in ASIC_DB points to the scheduler object, which carries the configured weight) and by the continuity of the traffic.

#### Prerequisites

- "Setup of DUT switch" and "Setup of PTF host" are done; queues 0 and 2 have their own `QUEUE|Ethernet0|0` and `QUEUE|Ethernet0|2` keys.
- The helper functions of "Shell helpers on the DUT" are defined in the DUT shell.
- The PTF sends 1000 packets per second per flow; every check reads packet counters or ASIC_DB.

#### Interfaces and datapath of this case

| Item | T0 (`TOPO=t0`) | T1 (`TOPO=t1`) |
|---|---|---|
| PTF interface / ingress port of both flows | `eth2` -> DUT `Ethernet8` (untagged VLAN 1000 member) | `eth16` -> DUT `Ethernet64` (routed 10.0.0.32/31) |
| IP source of the flows | `192.168.0.100` | `10.0.0.33` |
| Ethernet destination | `00:11:22:33:44:55` (DUT MAC) | same |
| IP destination | `198.51.100.10` | `198.51.100.10` |
| Test route (setup step 3) | `198.51.100.10/32` via `10.0.0.57` | `198.51.100.10/32` via `10.0.0.1` |
| DUT egress port | `Ethernet0` (member of `PortChannel101`) | `Ethernet0` (routed 10.0.0.0/31) |
| Peer that receives the packets | ARISTA01T1 `10.0.0.57` | ARISTA01T2 `10.0.0.1` |

```text
T0: PTF eth2 -> DUT Ethernet8 -> Vlan1000 -> route 198.51.100.10/32 via 10.0.0.57 -> PortChannel101 -> DUT Ethernet0 -> ARISTA01T1
T1: PTF eth16 -> DUT Ethernet64 -> route 198.51.100.10/32 via 10.0.0.1 -> DUT Ethernet0 -> ARISTA01T2
```

#### Configuration in force (what is on the DUT when the case starts, and what this case changes)

**Port bindings (not changed in this case):**

```text
PORT_QOS_MAP|Ethernet8    dscp_to_tc_map = AZURE      (T1: Ethernet64; both flows are classified here)
PORT_QOS_MAP|Ethernet0    dscp_to_tc_map = AZURE, tc_to_queue_map = AZURE, pfc_enable = 3,4
```

**Scheduler configuration of `Ethernet0` over the steps of the procedure:**

```text
BEFORE (default)                              step 3 (add)                                     step 4 (modify)                step 5 (remove queue 0)
QUEUE|Ethernet0|0  scheduler = scheduler.0    QUEUE|Ethernet0|0  scheduler = qos_test_a        qos_test_a weight 33 -> 55     QUEUE|Ethernet0|0  no scheduler field
QUEUE|Ethernet0|2  scheduler = scheduler.0    QUEUE|Ethernet0|2  scheduler = qos_test_b        (unchanged)                    QUEUE|Ethernet0|2  scheduler = qos_test_b
SCHEDULER|scheduler.0  DWRR weight 14         SCHEDULER|qos_test_a  DWRR weight 33             SCHEDULER|qos_test_a  weight 55 SCHEDULER|qos_test_a deleted
                                              SCHEDULER|qos_test_b  DWRR weight 44
```

The weights 33, 44 and 55 are used by no default scheduler, so each one identifies its own SAI scheduler object.

The same configuration as `config_db.json` snippets, one per step:

```json
// step 3 (add): both queues get their own scheduler
"SCHEDULER": {
    "qos_test_a": { "type": "DWRR", "weight": "33" },
    "qos_test_b": { "type": "DWRR", "weight": "44" }
},
"QUEUE": {
    "Ethernet0|0": { "scheduler": "[SCHEDULER|qos_test_a]" },
    "Ethernet0|2": { "scheduler": "[SCHEDULER|qos_test_b]" }
}

// step 4 (modify): only the weight of qos_test_a changes
"SCHEDULER": {
    "qos_test_a": { "type": "DWRR", "weight": "55" },
    "qos_test_b": { "type": "DWRR", "weight": "44" }
}

// step 5 (remove): the scheduler field of queue 0 is deleted, then qos_test_a is deleted
"SCHEDULER": {
    "qos_test_b": { "type": "DWRR", "weight": "44" }
},
"QUEUE": {
    "Ethernet0|0": { },
    "Ethernet0|2": { "scheduler": "[SCHEDULER|qos_test_b]" }
}
```

The `//` lines are reading aids; real JSON has no comments. `"Ethernet0|0": { }` means the entry has no `scheduler` field after `HDEL`.

**Chain of each flow (both enter `Ethernet8`; T1 replaces it by `Ethernet64`):**

| Flow | DSCP | TC | Queue | Counter row on `Ethernet0` |
|---|---|---|---|---|
| F0 | 8 (TOS `0x20`) | 0 | 0 | `UC0` |
| F2 | 5 (TOS `0x14`) | 2 | 2 | `UC2` |

#### PTF traffic

Both flows are sent with `/tmp/send_flow.py` from `eth2` and run through all steps.

| Flow | PTF iface | Source IP | Destination IP | DSCP (TOS) | Rate | Duration | Queue |
|---|---|---|---|---|---|---|---|
| F0 | `eth2` | `192.168.0.100` | `198.51.100.10` | 8 (`0x20`) | 1000 pps | 300 s (background) | 0 |
| F2 | `eth2` | `192.168.0.100` | `198.51.100.10` | 5 (`0x14`) | 1000 pps | 300 s (background) | 2 |

#### Test procedure

1. **Record the original state, the queue objects and a SAI lookup helper (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HGET "QUEUE|Ethernet0|0" scheduler > /tmp/orig_sched_Ethernet0_0
   sonic-db-cli CONFIG_DB HGET "QUEUE|Ethernet0|2" scheduler > /tmp/orig_sched_Ethernet0_2
   cat /tmp/orig_sched_Ethernet0_0 /tmp/orig_sched_Ethernet0_2        # normally scheduler.0 (printed exactly as stored)

   Q0=$(redis-cli -n 2 HGET COUNTERS_QUEUE_NAME_MAP "Ethernet0:0")    # oid:0x15...
   Q2=$(redis-cli -n 2 HGET COUNTERS_QUEUE_NAME_MAP "Ethernet0:2")
   echo "queue0=$Q0 queue2=$Q2"

   # prints the SAI object id of the scheduler that has the given weight
   sched_oid_by_weight() { for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do [ "$(redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_SCHEDULING_WEIGHT)" = "$1" ] && echo "${k#ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:}"; done; }
   # prints the scheduler object id that a queue uses
   queue_sched() { redis-cli -n 1 HGET "ASIC_STATE:SAI_OBJECT_TYPE_QUEUE:$1" SAI_QUEUE_ATTR_SCHEDULER_PROFILE_ID; }
   export Q0 Q2; export -f sched_oid_by_weight queue_sched            # needed because wait_until runs its condition in a new shell
   queue_sched $Q0; queue_sched $Q2                                   # the default scheduler object, record both
   ```

2. **Start the two flows (PTF) and record the baseline (DUT)**

   ```text
   # PTF
   python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 8 --pps 1000 --duration 300 &
   python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 5 --pps 1000 --duration 300 &

   # DUT
   q_mark Ethernet0 0; q_mark Ethernet0 2; D0=$(q_drops Ethernet0 0); D2=$(q_drops Ethernet0 2)
   sleep 10
   q_delta Ethernet0 0; q_delta Ethernet0 2
   ```

   **Pass criteria:** both `q_delta` values are at least 9000 (about 10000 each); if one is about 0, check the route of setup step 3 and `pgrep -fa send_flow.py` on the PTF.

3. **Add the bindings under traffic (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_a" type DWRR weight 33
   sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_b" type DWRR weight 44
   sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|0" scheduler qos_test_a
   sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|2" scheduler qos_test_b

   wait_until 30 2 '[ -n "$(sched_oid_by_weight 33)" ] && [ "$(queue_sched $Q0)" = "$(sched_oid_by_weight 33)" ]'
   wait_until 30 2 '[ -n "$(sched_oid_by_weight 44)" ] && [ "$(queue_sched $Q2)" = "$(sched_oid_by_weight 44)" ]'
   echo "queue0 -> $(queue_sched $Q0) (weight 33)   queue2 -> $(queue_sched $Q2) (weight 44)"

   q_mark Ethernet0 0; q_mark Ethernet0 2; D0=$(q_drops Ethernet0 0); D2=$(q_drops Ethernet0 2)
   sleep 10
   echo "queue0 +$(q_delta Ethernet0 0)  queue2 +$(q_delta Ethernet0 2)  drops $(( $(q_drops Ethernet0 0) - D0 )) $(( $(q_drops Ethernet0 2) - D2 ))"
   ```

   **Pass criteria:** the two `wait_until` conditions are reached (queue 0 uses the scheduler of weight 33, queue 2 the scheduler of weight 44, and the two object ids differ from the default ones of step 1); during the 10 s window both queues gained at least 9000 packets with `0` drops.

4. **Modify the weight of the bound scheduler under traffic (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_a" weight 55
   wait_until 30 2 '[ -n "$(sched_oid_by_weight 55)" ] && [ "$(queue_sched $Q0)" = "$(sched_oid_by_weight 55)" ]'
   [ -z "$(sched_oid_by_weight 33)" ] && echo "old weight 33 gone"
   q_mark Ethernet0 0; q_mark Ethernet0 2; D0=$(q_drops Ethernet0 0); D2=$(q_drops Ethernet0 2)
   sleep 10
   echo "queue0 +$(q_delta Ethernet0 0)  queue2 +$(q_delta Ethernet0 2)  drops $(( $(q_drops Ethernet0 0) - D0 )) $(( $(q_drops Ethernet0 2) - D2 ))"
   ```

   **Pass criteria:** queue 0 now uses a scheduler object of weight 55 and no object of weight 33 is left; queue 2 is still bound to the object of weight 44; both queues gained at least 9000 packets with `0` drops.

5. **Remove the binding of queue 0 under traffic (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HDEL "QUEUE|Ethernet0|0" scheduler
   sonic-db-cli CONFIG_DB DEL "SCHEDULER|qos_test_a"
   wait_until 30 2 '[ "$(queue_sched $Q0)" != "$(sched_oid_by_weight 55)" ] && [ -z "$(sched_oid_by_weight 55)" ]'
   echo "queue0 -> $(queue_sched $Q0)"                      # the image prints oid:0x0 or its own default object; it must not be the weight 55 object
   [ "$(queue_sched $Q2)" = "$(sched_oid_by_weight 44)" ] && echo "queue 2 binding intact"
   q_mark Ethernet0 0; q_mark Ethernet0 2; D0=$(q_drops Ethernet0 0); D2=$(q_drops Ethernet0 2)
   sleep 10
   echo "queue0 +$(q_delta Ethernet0 0)  queue2 +$(q_delta Ethernet0 2)  drops $(( $(q_drops Ethernet0 0) - D0 )) $(( $(q_drops Ethernet0 2) - D2 ))"
   ```

   **Pass criteria:** queue 0 no longer points to the weight 55 scheduler, which is removed from ASIC_DB; `queue 2 binding intact` is printed; both queues gained at least 9000 packets with `0` drops (queue 0 is still forwarded without any scheduler binding).

6. **Stop the flows (PTF) and restore (DUT)**

   ```text
   pkill -f send_flow.py                                     # PTF
   ```

   Run the cleanup below.

**Expected result:**

| Step | Queue 0 scheduler in ASIC_DB | Queue 2 scheduler in ASIC_DB | Packets gained in 10 s (each queue) | Drops |
|---|---|---|---|---|
| 2 (default) | default object | default object | 9000 or more | 0 |
| 3 (add) | weight 33 | weight 44 | 9000 or more | 0 |
| 4 (modify) | weight 55 | weight 44 | 9000 or more | 0 |
| 5 (remove queue 0) | not weight 55 (`oid:0x0` or default) | weight 44 | 9000 or more | 0 |

Traffic of both queues never stops, and there are no new `orchagent`/`syncd` errors.

**Cleanup:**

```text
for q in 0 2; do
  ORIG=$(cat /tmp/orig_sched_Ethernet0_$q)
  if [ -n "$ORIG" ]; then sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|$q" scheduler "$ORIG"; else sonic-db-cli CONFIG_DB HDEL "QUEUE|Ethernet0|$q" scheduler; fi
done
sonic-db-cli CONFIG_DB DEL "SCHEDULER|qos_test_a" "SCHEDULER|qos_test_b"
sonic-db-cli CONFIG_DB HGETALL "QUEUE|Ethernet0|0"                        # same as recorded in step 1
sonic-db-cli CONFIG_DB HGETALL "QUEUE|Ethernet0|2"
```

Compare `sonic-cfggen -d --var-json QUEUE` with `/tmp/bak_queue.json`; run `sudo config qos reload` if they differ.

### Test case # 6 - Egress shaper (pir) on a queue

**Topology:** T0 and T1 (platforms with queue shaping)  
**Purpose:** Verify that a `pir` shaper on a queue limits that queue to the configured rate, that another queue is not affected, that a second shaper with a different `pir` gives a different limit, and that the SAI object carries the configured rate. The unit of `pir` is fixed by setting `meter_type bytes` explicitly, so `pir` is bytes per second.

**PTF-only rates.** The rates are chosen so that the PTF can offer clearly more than the shaper allows: the shapers are 10 Mbps (`pir 1250000`) and 20 Mbps (`pir 2500000`), the PTF offers 40 Mbps per shaped flow (5000 packets per second of 1000-byte frames). No line-rate generator is needed. The shaper is a rate limit of the queue, independent of the port speed.

#### Prerequisites

- "Setup of DUT switch" and "Setup of PTF host" are done; queues 0, 1 and 2 have their own `QUEUE|Ethernet0|<queue>` keys.
- Platform supports queue shaping (see Note); the helper functions of "Shell helpers on the DUT" are defined in the DUT shell, including `rate_stable`.
- `/tmp/send_flow.py` of "Setup of PTF host" with its `--payload` argument; a frame is `42 + payload` bytes, so `--payload 958` gives 1000-byte frames.

#### Interfaces and datapath of this case

| Item | T0 (`TOPO=t0`) | T1 (`TOPO=t1`) |
|---|---|---|
| PTF interface / ingress port of all flows | `eth2` -> DUT `Ethernet8` (untagged VLAN 1000 member) | `eth16` -> DUT `Ethernet64` (routed 10.0.0.32/31) |
| IP source of the flows | `192.168.0.100` | `10.0.0.33` |
| Ethernet destination | `00:11:22:33:44:55` (DUT MAC) | same |
| IP destination | `198.51.100.10` | `198.51.100.10` |
| Test route (setup step 3) | `198.51.100.10/32` via `10.0.0.57` | `198.51.100.10/32` via `10.0.0.1` |
| DUT egress port | `Ethernet0` (member of `PortChannel101`) | `Ethernet0` (routed 10.0.0.0/31) |
| Peer that receives the packets | ARISTA01T1 `10.0.0.57` | ARISTA01T2 `10.0.0.1` |

```text
T0: PTF eth2 -> DUT Ethernet8 -> Vlan1000 -> route 198.51.100.10/32 via 10.0.0.57 -> PortChannel101 -> DUT Ethernet0 -> ARISTA01T1
T1: PTF eth16 -> DUT Ethernet64 -> route 198.51.100.10/32 via 10.0.0.1 -> DUT Ethernet0 -> ARISTA01T2
```

#### Configuration in force (what is on the DUT when the case starts, and what this case changes)

**Port bindings (not changed in this case; the mapping is read in step 1, not assumed):**

```text
PORT_QOS_MAP|<IN_PORT>    dscp_to_tc_map = AZURE      (flows are classified here)
PORT_QOS_MAP|Ethernet0    dscp_to_tc_map = AZURE, tc_to_queue_map = AZURE, pfc_enable = 3,4
```

**Scheduler configuration of `Ethernet0`:**

```text
BEFORE (default)                              step 3                                         step 5
QUEUE|Ethernet0|1  scheduler = <original>     QUEUE|Ethernet0|1  scheduler = qos_test_shape  (unchanged)
QUEUE|Ethernet0|2  scheduler = <original>     (unchanged)                                    QUEUE|Ethernet0|2  scheduler = qos_test_shape2
QUEUE|Ethernet0|0  scheduler = <original>     (never changed, unshaped control)
(normally scheduler.0, saved in step 1)       SCHEDULER|qos_test_shape  DWRR weight 10, meter_type bytes, pir 1250000 (10 Mbps)
                                                                                              SCHEDULER|qos_test_shape2 DWRR weight 10, meter_type bytes, pir 2500000 (20 Mbps)
```

**Chain of each flow (read and confirmed in step 1):**

| Flow | DSCP | TC | Queue | Scheduler | Offered | Counter row on `Ethernet0` |
|---|---|---|---|---|---|---|
| FS | 18 (TOS `0x48`) | 1 (confirmed from `DSCP_TO_TC_MAP`) | 1 (confirmed from `TC_TO_QUEUE_MAP`) | `qos_test_shape` (shaped from step 3) | 40 Mbps | `UC1` |
| FS2 | 5 (TOS `0x14`) | 2 | 2 | `qos_test_shape2` (shaped from step 5) | 40 Mbps | `UC2` |
| FU (control) | 8 (TOS `0x20`) | 0 | 0 | original (never shaped) | 8 Mbps | `UC0` |

#### DUT configuration

`meter_type bytes` makes `pir` bytes per second. The commands are identical on T0 and T1 (the shaped queues are on `Ethernet0` on both):

```text
# step 3
sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_shape" type DWRR weight 10 meter_type bytes pir 1250000
sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|1" scheduler qos_test_shape

# step 5
sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_shape2" type DWRR weight 10 meter_type bytes pir 2500000
sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|2" scheduler qos_test_shape2
```

| Shaper | `pir` (bytes/sec) | Rate | Accepted range (3 consecutive 30 s windows) |
|---|---|---|---|
| `qos_test_shape` on queue 1 | `1250000` | 10 Mbps | 9 to 11 Mbps |
| `qos_test_shape2` on queue 2 | `2500000` | 20 Mbps | 18 to 22 Mbps |

#### PTF traffic (kept running through steps 2 to 6)

| Flow | PTF iface | Source IP | Destination IP | DSCP (TOS) | Frame size | Rate | Offered | Queue |
|---|---|---|---|---|---|---|---|---|
| FS | `eth2` | `192.168.0.100` | `198.51.100.10` | 18 (`0x48`) | 1000 bytes | 5000 pps | 40 Mbps | 1 |
| FS2 | `eth2` | `192.168.0.100` | `198.51.100.10` | 5 (`0x14`) | 1000 bytes | 5000 pps | 40 Mbps | 2 |
| FU (control) | `eth2` | `192.168.0.100` | `198.51.100.10` | 8 (`0x20`) | 1000 bytes | 1000 pps | 8 Mbps | 0 |

`--iface` and `--src-ip` take `$PTF_IF1` and `$SRC1` from `/tmp/qos_env.sh`, so the commands are the same on T1.

#### Test procedure

1. **Save the original state and verify the mapping (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HGETALL "QUEUE|Ethernet0|1"
   sonic-db-cli CONFIG_DB HGET "QUEUE|Ethernet0|1" scheduler > /tmp/orig_sched_Ethernet0_1
   sonic-db-cli CONFIG_DB HGET "QUEUE|Ethernet0|2" scheduler > /tmp/orig_sched_Ethernet0_2
   cat /tmp/orig_sched_Ethernet0_1 /tmp/orig_sched_Ethernet0_2              # normally scheduler.0 (printed exactly as stored)

   . /tmp/qos_env.sh                                 # sets TOPO, IN_PORT, IN_PORT2, NEXTHOP, PTF_IF1, PTF_IF2, SRC1, SRC2
   DSCP_MAP=$(sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT" dscp_to_tc_map | sed -e 's/^\[DSCP_TO_TC_MAP|//' -e 's/\]$//')
   Q_MAP=$(sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|Ethernet0" tc_to_queue_map | sed -e 's/^\[TC_TO_QUEUE_MAP|//' -e 's/\]$//')
   for d in 18 5 8; do
     TC=$(sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|$DSCP_MAP" $d)
     QUEUE=$(sonic-db-cli CONFIG_DB HGET "TC_TO_QUEUE_MAP|$Q_MAP" "$TC")
     echo "DSCP $d -> TC $TC -> queue $QUEUE"
   done                                           # must print: DSCP 18 -> TC 1 -> queue 1 ; DSCP 5 -> TC 2 -> queue 2 ; DSCP 8 -> TC 0 -> queue 0
   show ip route 198.51.100.10                  # T0: via 10.0.0.57 on PortChannel101 ; T1: via 10.0.0.1 on Ethernet0
   ```

   If a mapping differs, stop and record the real values.

2. **Start the three unshaped flows (PTF) and record the baseline (DUT)**

   ```text
   # PTF
   python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 18 --pps 5000 --payload 958 --duration 1500 &
   python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 5  --pps 5000 --payload 958 --duration 1500 &
   python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 8  --pps 1000 --payload 958 --duration 1500 &
   pgrep -fa send_flow.py                                          # three lines

   # DUT
   wait_until 120 5 'rate_between Ethernet0 1 36 44 10'            # FS unshaped, about 40 Mbps
   wait_until 120 5 'rate_between Ethernet0 2 36 44 10'            # FS2 unshaped, about 40 Mbps
   wait_until 120 5 'rate_between Ethernet0 0 7.2 8.8 10'          # FU, about 8 Mbps
   ```

   **Pass criteria:** the three rates are inside the ranges. If queue 1 stays at 0 on T0, the flow hashed to the other `PortChannel101` member: change the PTF UDP source port (`sport` in `send_flow.py`) until `Ethernet0` counts it. If a rate is below its range, the PTF cannot send the offered rate: start a second `send_flow.py` for the same DSCP and halve `--pps` on both.

3. **Apply the shaper to queue 1, 10 Mbps (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_shape" type DWRR weight 10 meter_type bytes pir 1250000
   sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|1" scheduler qos_test_shape
   wait_until 60 2 'for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE; done | grep -qx 1250000'
   D1=$(q_drops Ethernet0 1)
   wait_until 180 5 'rate_between Ethernet0 1 9 11 10'
   rate_stable Ethernet0 1 9 11                                    # three 30 s windows
   echo "queue 1 drops since the shaper: $(( $(q_drops Ethernet0 1) - D1 ))"
   rate_between Ethernet0 0 7.2 8.8 30                             # the unshaped control queue is not affected
   rate_between Ethernet0 2 36 44 30                               # the other lossy queue is not affected
   ```

   **Pass criteria:** the SAI maximum rate `1250000` is seen; queue 1 stays in 9 to 11 Mbps in all three windows (offered 40, so about 75% is dropped by the shaper); queue 0 stays in 7.2 to 8.8 Mbps and queue 2 in 36 to 44 Mbps. The drop number of queue 1 is recorded; it is expected to grow (a platform that does not count shaper drops in `SAI_QUEUE_STAT_DROPPED_PACKETS` is not failed for this).

4. **Verify the SAI scheduler object (DUT)**

   ```text
   for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HMGET "$k" SAI_SCHEDULER_ATTR_METER_TYPE SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE; done
   ```

   **Pass criteria:** one object prints `SAI_METER_TYPE_BYTES` and `1250000`.

5. **Apply a second shaper to queue 2, 20 Mbps (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_shape2" type DWRR weight 10 meter_type bytes pir 2500000
   sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|2" scheduler qos_test_shape2
   wait_until 60 2 'for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE; done | grep -qx 2500000'
   wait_until 180 5 'rate_between Ethernet0 2 18 22 10'
   rate_stable Ethernet0 2 18 22
   rate_stable Ethernet0 1 9 11                                    # queue 1 keeps its own limit
   rate_between Ethernet0 0 7.2 8.8 30
   ```

   **Pass criteria:** queue 2 stays in 18 to 22 Mbps in three windows, queue 1 stays in 9 to 11 Mbps, queue 0 in 7.2 to 8.8 Mbps. Two queues with two different `pir` values give two different limits.

6. **Stop the flows (PTF) and restore (DUT)**

   ```text
   pkill -f send_flow.py                                           # PTF
   ```

   Run the cleanup below.

**Expected result:**

| Step | Queue 1 (DSCP 18) | Queue 2 (DSCP 5) | Queue 0 (DSCP 8, control) | SAI maximum rate |
|---|---|---|---|---|
| 2 (no shaper) | 36 to 44 Mbps | 36 to 44 Mbps | 7.2 to 8.8 Mbps | not applicable |
| 3 (`qos_test_shape`, `pir` 1250000) | 9 to 11 Mbps | 36 to 44 Mbps | 7.2 to 8.8 Mbps | `1250000` |
| 5 (`qos_test_shape2`, `pir` 2500000) | 9 to 11 Mbps | 18 to 22 Mbps | 7.2 to 8.8 Mbps | `1250000` and `2500000` |

The SAI meter type is `SAI_METER_TYPE_BYTES`, the rate of a shaped queue is held in three consecutive 30 s windows, the unshaped queue is not affected, and there are no new `orchagent`/`syncd` errors. The first window after each change is not counted.

**Cleanup:**

```text
for q in 1 2; do
  ORIG=$(cat /tmp/orig_sched_Ethernet0_$q)
  if [ -n "$ORIG" ]; then sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|$q" scheduler "$ORIG"; else sonic-db-cli CONFIG_DB HDEL "QUEUE|Ethernet0|$q" scheduler; fi
done
sonic-db-cli CONFIG_DB DEL "SCHEDULER|qos_test_shape" "SCHEDULER|qos_test_shape2"
sonic-db-cli CONFIG_DB HGETALL "QUEUE|Ethernet0|1"                        # same as recorded in step 1
sonic-db-cli CONFIG_DB HGETALL "QUEUE|Ethernet0|2"
```

### Test case # 7 - Shaper above the offered rate and shaper removal

**Topology:** T0 and T1 (platforms with queue shaping)  
**Purpose:** Verify that a `pir` above the offered rate does not limit or drop anything, that lowering `pir` below the offered rate limits the queue, and that removing the shaper (queue binding and scheduler object) restores the full offered rate and removes the object from ASIC_DB.

#### Prerequisites

- "Setup of DUT switch" and "Setup of PTF host" are done; queue 1 has its own `QUEUE|Ethernet0|1` key.
- Platform supports queue shaping (see Note); the helper functions of "Shell helpers on the DUT" are defined in the DUT shell, including `rate_stable`.
- The PTF offers 16 Mbps (2000 packets per second of 1000-byte frames), so a `pir` of 100 Mbps is above it and a `pir` of 8 Mbps is below it.

#### Interfaces and datapath of this case

| Item | T0 (`TOPO=t0`) | T1 (`TOPO=t1`) |
|---|---|---|
| PTF interface / ingress port of flow F1 | `eth2` -> DUT `Ethernet8` (untagged VLAN 1000 member) | `eth16` -> DUT `Ethernet64` (routed 10.0.0.32/31) |
| IP source of F1 | `192.168.0.100` | `10.0.0.33` |
| Ethernet destination | `00:11:22:33:44:55` (DUT MAC) | same |
| IP destination | `198.51.100.10` | `198.51.100.10` |
| Test route (setup step 3) | `198.51.100.10/32` via `10.0.0.57` | `198.51.100.10/32` via `10.0.0.1` |
| DUT egress port | `Ethernet0` (member of `PortChannel101`) | `Ethernet0` (routed 10.0.0.0/31) |
| Peer that receives the packets | ARISTA01T1 `10.0.0.57` | ARISTA01T2 `10.0.0.1` |

```text
T0: PTF eth2 -> DUT Ethernet8 -> Vlan1000 -> route 198.51.100.10/32 via 10.0.0.57 -> PortChannel101 -> DUT Ethernet0 -> ARISTA01T1
T1: PTF eth16 -> DUT Ethernet64 -> route 198.51.100.10/32 via 10.0.0.1 -> DUT Ethernet0 -> ARISTA01T2
```

#### Configuration in force (what is on the DUT when the case starts, and what this case changes)

**Port bindings (not changed in this case; the mapping is read in step 1, not assumed):**

```text
PORT_QOS_MAP|<IN_PORT>    dscp_to_tc_map = AZURE      (flow F1 is classified here)
PORT_QOS_MAP|Ethernet0    dscp_to_tc_map = AZURE, tc_to_queue_map = AZURE, pfc_enable = 3,4
```

**Scheduler configuration of `Ethernet0` queue 1 over the steps (one scheduler, `pir` changed, then removed):**

```text
BEFORE (default)                             step 3                           step 4                           step 5
QUEUE|Ethernet0|1  scheduler = <original>    scheduler = qos_test_shape       scheduler = qos_test_shape       scheduler = <original>
(normally scheduler.0, saved in step 1)      pir 12500000 (100 Mbps)          pir 1000000 (8 Mbps)             SCHEDULER|qos_test_shape deleted
                                             SCHEDULER|qos_test_shape  type DWRR, weight 10, meter_type bytes
```

**Chain of the flow (read and confirmed in step 1):**

| Flow | Enters | DSCP | TC | Egress | Queue | Offered | Counter row on `Ethernet0` |
|---|---|---|---|---|---|---|---|
| F1 | `<IN_PORT>` | 18 (TOS `0x48`) | 1 (confirmed from `DSCP_TO_TC_MAP`) | `Ethernet0` | 1 (confirmed from `TC_TO_QUEUE_MAP`) | 16 Mbps | `UC1` |

#### DUT configuration

| Step | `pir` (bytes/sec) | Rate | Compared to the offered 16 Mbps | Accepted range (3 consecutive 30 s windows) | Drops of queue 1 |
|---|---|---|---|---|---|
| 2 (no shaper) | none | none | - | 14.4 to 17.6 Mbps | not asserted |
| 3 | `12500000` | 100 Mbps | above | 14.4 to 17.6 Mbps | `0` new drops |
| 4 | `1000000` | 8 Mbps | below | 7.2 to 8.8 Mbps | recorded |
| 5 (shaper removed) | none | none | - | 14.4 to 17.6 Mbps | `0` new drops |

#### PTF traffic (kept running through steps 2 to 6)

| Flow | PTF iface | Source IP | Destination IP | DSCP (TOS) | Frame size | Rate | Offered | Queue |
|---|---|---|---|---|---|---|---|---|
| F1 | `eth2` | `192.168.0.100` | `198.51.100.10` | 18 (`0x48`) | 1000 bytes | 2000 pps | 16 Mbps | 1 |

`--iface` and `--src-ip` take `$PTF_IF1` and `$SRC1` from `/tmp/qos_env.sh`, so the commands are the same on T1.

#### Test procedure

1. **Save the original state and verify the mapping (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HGETALL "QUEUE|Ethernet0|1"
   sonic-db-cli CONFIG_DB HGET "QUEUE|Ethernet0|1" scheduler > /tmp/orig_sched_Ethernet0_1
   cat /tmp/orig_sched_Ethernet0_1                                          # normally scheduler.0 (printed exactly as stored)

   . /tmp/qos_env.sh                                 # sets TOPO, IN_PORT, IN_PORT2, NEXTHOP, PTF_IF1, PTF_IF2, SRC1, SRC2
   DSCP_MAP=$(sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT" dscp_to_tc_map | sed -e 's/^\[DSCP_TO_TC_MAP|//' -e 's/\]$//')
   TC=$(sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|$DSCP_MAP" 18)
   Q_MAP=$(sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|Ethernet0" tc_to_queue_map | sed -e 's/^\[TC_TO_QUEUE_MAP|//' -e 's/\]$//')
   QUEUE=$(sonic-db-cli CONFIG_DB HGET "TC_TO_QUEUE_MAP|$Q_MAP" "$TC")
   echo "dscp_map=$DSCP_MAP DSCP18->TC$TC ; queue_map=$Q_MAP TC$TC->queue$QUEUE"
   [ "$TC" = 1 ] && [ "$QUEUE" = 1 ]            # must succeed; otherwise stop and record the real values
   show ip route 198.51.100.10                  # T0: via 10.0.0.57 on PortChannel101 ; T1: via 10.0.0.1 on Ethernet0
   ```

2. **Start the flow (PTF) and record the unshaped rate (DUT)**

   ```text
   # PTF
   python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 18 --pps 2000 --payload 958 --duration 1200 &

   # DUT
   wait_until 120 5 'rate_between Ethernet0 1 14.4 17.6 10'
   rate_stable Ethernet0 1 14.4 17.6
   ```

   If queue 1 stays at 0 on T0, the flow hashed to the other `PortChannel101` member: change the PTF UDP source port (`sport` in `send_flow.py`) until `Ethernet0` counts it.

3. **Apply a shaper above the offered rate, 100 Mbps (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_shape" type DWRR weight 10 meter_type bytes pir 12500000
   sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|1" scheduler qos_test_shape
   wait_until 60 2 'for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE; done | grep -qx 12500000'
   D1=$(q_drops Ethernet0 1)
   wait_until 180 5 'rate_between Ethernet0 1 14.4 17.6 10'
   rate_stable Ethernet0 1 14.4 17.6
   echo "new drops: $(( $(q_drops Ethernet0 1) - D1 ))"
   ```

   **Pass criteria:** the SAI maximum rate `12500000` is seen, the queue still carries the offered 14.4 to 17.6 Mbps in all three windows, and the number of new drops is `0` (a `pir` above the offered rate limits nothing).

4. **Lower `pir` below the offered rate, 8 Mbps (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_shape" pir 1000000
   wait_until 60 2 'for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE; done | grep -qx 1000000'
   D1=$(q_drops Ethernet0 1)
   wait_until 180 5 'rate_between Ethernet0 1 7.2 8.8 10'
   rate_stable Ethernet0 1 7.2 8.8
   echo "new drops: $(( $(q_drops Ethernet0 1) - D1 ))"
   ```

   **Pass criteria:** the SAI maximum rate `1000000` is seen and the queue stays in 7.2 to 8.8 Mbps in all three windows. The drop number is recorded; it is expected to grow (a platform that does not count shaper drops is not failed for this).

5. **Remove the shaper (DUT)**

   ```text
   ORIG=$(cat /tmp/orig_sched_Ethernet0_1)
   if [ -n "$ORIG" ]; then sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|1" scheduler "$ORIG"; else sonic-db-cli CONFIG_DB HDEL "QUEUE|Ethernet0|1" scheduler; fi
   sonic-db-cli CONFIG_DB DEL "SCHEDULER|qos_test_shape"
   wait_until 60 2 '! (for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE; done | grep -qx -e 1000000 -e 12500000)'
   D1=$(q_drops Ethernet0 1)
   wait_until 180 5 'rate_between Ethernet0 1 14.4 17.6 10'
   rate_stable Ethernet0 1 14.4 17.6
   echo "new drops: $(( $(q_drops Ethernet0 1) - D1 ))"
   ```

   **Pass criteria:** no scheduler object with `1000000` or `12500000` is left in ASIC_DB, the queue is back to 14.4 to 17.6 Mbps in all three windows, and the number of new drops is `0`.

6. **Stop the flow (PTF)**

   ```text
   pkill -f send_flow.py                                           # PTF
   ```

**Expected result:**

| Step | Queue 1 rate (3 consecutive 30 s windows) | SAI maximum rate | New drops of queue 1 |
|---|---|---|---|
| 2 (no shaper) | 14.4 to 17.6 Mbps | not applicable | not asserted |
| 3 (`pir` 12500000, above offered) | 14.4 to 17.6 Mbps | `12500000` | 0 |
| 4 (`pir` 1000000, below offered) | 7.2 to 8.8 Mbps | `1000000` | recorded |
| 5 (shaper removed) | 14.4 to 17.6 Mbps | no object with these rates | 0 |

Traffic never stops, and there are no new `orchagent`/`syncd` errors. The first window after each change is not counted.

**Cleanup:**

```text
ORIG=$(cat /tmp/orig_sched_Ethernet0_1)
if [ -n "$ORIG" ]; then sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|1" scheduler "$ORIG"; else sonic-db-cli CONFIG_DB HDEL "QUEUE|Ethernet0|1" scheduler; fi
sonic-db-cli CONFIG_DB DEL "SCHEDULER|qos_test_shape"
sonic-db-cli CONFIG_DB HGETALL "QUEUE|Ethernet0|1"                        # same as recorded in step 1
```

### Test case # 8 - Apply and modify a shaper under traffic

**Topology:** T0 and T1 (platforms with queue shaping)  
**Purpose:** Verify that a shaper applied to a running queue, and then modified twice, is followed by the measured rate each time without stopping traffic, and that the SAI object follows each change. The unit of `pir` is fixed by setting `meter_type bytes` explicitly.

#### Prerequisites

- "Setup of DUT switch" and "Setup of PTF host" are done; queue 1 has its own `QUEUE|Ethernet0|1` key.
- Platform supports queue shaping (see Note); the helper functions of "Shell helpers on the DUT" are defined in the DUT shell, including `rate_stable`.
- The PTF offers 40 Mbps (5000 packets per second of 1000-byte frames), more than every `pir` of this case.

#### Interfaces and datapath of this case

| Item | T0 (`TOPO=t0`) | T1 (`TOPO=t1`) |
|---|---|---|
| PTF interface / ingress port of flow F1 | `eth2` -> DUT `Ethernet8` (untagged VLAN 1000 member) | `eth16` -> DUT `Ethernet64` (routed 10.0.0.32/31) |
| IP source of F1 | `192.168.0.100` | `10.0.0.33` |
| Ethernet destination | `00:11:22:33:44:55` (DUT MAC) | same |
| IP destination | `198.51.100.10` | `198.51.100.10` |
| Test route (setup step 3) | `198.51.100.10/32` via `10.0.0.57` | `198.51.100.10/32` via `10.0.0.1` |
| DUT egress port | `Ethernet0` (member of `PortChannel101`) | `Ethernet0` (routed 10.0.0.0/31) |
| Peer that receives the packets | ARISTA01T1 `10.0.0.57` | ARISTA01T2 `10.0.0.1` |

```text
T0: PTF eth2 -> DUT Ethernet8 -> Vlan1000 -> route 198.51.100.10/32 via 10.0.0.57 -> PortChannel101 -> DUT Ethernet0 -> ARISTA01T1
T1: PTF eth16 -> DUT Ethernet64 -> route 198.51.100.10/32 via 10.0.0.1 -> DUT Ethernet0 -> ARISTA01T2
```

#### Configuration in force (what is on the DUT when the case starts, and what this case changes)

**Port bindings (not changed in this case; the mapping is read in step 1, not assumed):**

```text
PORT_QOS_MAP|<IN_PORT>    dscp_to_tc_map = AZURE      (flow F1 is classified here)
PORT_QOS_MAP|Ethernet0    dscp_to_tc_map = AZURE, tc_to_queue_map = AZURE, pfc_enable = 3,4
```

**Scheduler configuration of `Ethernet0` queue 1 (the only change of this case):**

```text
BEFORE (default)                             DURING the case (one scheduler, `pir` changed three times)
QUEUE|Ethernet0|1  scheduler = <original>    QUEUE|Ethernet0|1  scheduler = qos_test_shape
(normally scheduler.0, saved in step 1)      SCHEDULER|qos_test_shape  type DWRR, weight 10, meter_type bytes, pir 1250000 -> 625000 -> 2500000
                                             (10 Mbps -> 5 Mbps -> 20 Mbps, set in procedure steps 3, 4, 5)
```

**Chain of the flow (read and confirmed in step 1):**

| Flow | Enters | DSCP | TC | Egress | Queue | Scheduler | Counter row on `Ethernet0` |
|---|---|---|---|---|---|---|---|
| F1 | `<IN_PORT>` | 18 (TOS `0x48`) | 1 (confirmed from `DSCP_TO_TC_MAP`) | `Ethernet0` | 1 (confirmed from `TC_TO_QUEUE_MAP`) | `qos_test_shape` (shaped) | `UC1` |

#### DUT configuration

One scheduler, changed three times. `meter_type bytes` makes `pir` bytes per second:

| Step | `pir` (bytes/sec) | Rate | Accepted range (3 consecutive 30 s windows) |
|---|---|---|---|
| apply | `1250000` | 10 Mbps | 9 to 11 Mbps |
| modify 1 | `625000` | 5 Mbps | 4.5 to 5.5 Mbps |
| modify 2 | `2500000` | 20 Mbps | 18 to 22 Mbps |

The commands are identical on T0 and T1 (the shaped queue is on `Ethernet0` on both):

```text
sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_shape" type DWRR weight 10 meter_type bytes pir 1250000
sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|1" scheduler qos_test_shape
```

#### PTF traffic (kept running through steps 2 to 6)

| Flow | PTF iface | Source IP | Destination IP | DSCP (TOS) | Frame size | Rate | Offered | Queue |
|---|---|---|---|---|---|---|---|---|
| F1 | `eth2` | `192.168.0.100` | `198.51.100.10` | 18 (`0x48`) | 1000 bytes | 5000 pps | 40 Mbps | 1 |

`--iface` and `--src-ip` take `$PTF_IF1` and `$SRC1` from `/tmp/qos_env.sh`, so the commands are the same on T1.

#### Test procedure

1. **Save the original state and verify the mapping (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HGETALL "QUEUE|Ethernet0|1"
   sonic-db-cli CONFIG_DB HGET "QUEUE|Ethernet0|1" scheduler > /tmp/orig_sched_Ethernet0_1
   cat /tmp/orig_sched_Ethernet0_1                                          # normally scheduler.0 (printed exactly as stored)

   . /tmp/qos_env.sh                                 # sets TOPO, IN_PORT, IN_PORT2, NEXTHOP, PTF_IF1, PTF_IF2, SRC1, SRC2
   DSCP_MAP=$(sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT" dscp_to_tc_map | sed -e 's/^\[DSCP_TO_TC_MAP|//' -e 's/\]$//')
   TC=$(sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|$DSCP_MAP" 18)
   Q_MAP=$(sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|Ethernet0" tc_to_queue_map | sed -e 's/^\[TC_TO_QUEUE_MAP|//' -e 's/\]$//')
   QUEUE=$(sonic-db-cli CONFIG_DB HGET "TC_TO_QUEUE_MAP|$Q_MAP" "$TC")
   echo "dscp_map=$DSCP_MAP DSCP18->TC$TC ; queue_map=$Q_MAP TC$TC->queue$QUEUE"
   [ "$TC" = 1 ] && [ "$QUEUE" = 1 ]            # must succeed; otherwise stop and record the real values
   show ip route 198.51.100.10                  # T0: via 10.0.0.57 on PortChannel101 ; T1: via 10.0.0.1 on Ethernet0
   ```

2. **Start the unshaped flow (PTF) and record the rate (DUT)**

   ```text
   # PTF
   python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 18 --pps 5000 --payload 958 --duration 1500 &

   # DUT
   wait_until 120 5 'rate_between Ethernet0 1 36 44 10'            # unshaped, about 40 Mbps
   rate_stable Ethernet0 1 36 44
   ```

   If queue 1 stays at 0 on T0, the flow hashed to the other `PortChannel101` member: change the PTF UDP source port (`sport` in `send_flow.py`) until `Ethernet0` counts it.

3. **Apply the shaper, 10 Mbps (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_shape" type DWRR weight 10 meter_type bytes pir 1250000
   sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|1" scheduler qos_test_shape
   wait_until 60 2 'for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE; done | grep -qx 1250000'
   wait_until 180 5 'rate_between Ethernet0 1 9 11 10'
   rate_stable Ethernet0 1 9 11
   ```

4. **Modify the shaper to 5 Mbps (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_shape" pir 625000
   wait_until 60 2 'for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE; done | grep -qx 625000'
   wait_until 180 5 'rate_between Ethernet0 1 4.5 5.5 10'
   rate_stable Ethernet0 1 4.5 5.5
   ```

5. **Modify the shaper to 20 Mbps (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_shape" pir 2500000
   wait_until 60 2 'for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE; done | grep -qx 2500000'
   wait_until 180 5 'rate_between Ethernet0 1 18 22 10'
   rate_stable Ethernet0 1 18 22
   ```

6. **Verify the SAI meter type and that the flow never stopped (DUT, PTF)**

   ```text
   for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HMGET "$k" SAI_SCHEDULER_ATTR_METER_TYPE SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE; done     # includes SAI_METER_TYPE_BYTES and 2500000
   pgrep -fa send_flow.py                                          # PTF: the flow is still running; then stop it
   pkill -f send_flow.py
   ```

**Expected result:**

| Step | Queue 1 rate (3 consecutive 30 s windows) | SAI maximum rate |
|---|---|---|
| 2 (no shaper) | 36 to 44 Mbps (about 40) | not applicable |
| 3 (`pir` 1250000) | 9 to 11 Mbps | `1250000` |
| 4 (`pir` 625000) | 4.5 to 5.5 Mbps | `625000` |
| 5 (`pir` 2500000) | 18 to 22 Mbps | `2500000` |

Traffic never stops, the SAI meter type is `SAI_METER_TYPE_BYTES`, and the ASIC_DB maximum bandwidth value follows each change before the rate is judged. The first window after each change is not counted.

**Cleanup:**

```text
ORIG=$(cat /tmp/orig_sched_Ethernet0_1)
if [ -n "$ORIG" ]; then sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|1" scheduler "$ORIG"; else sonic-db-cli CONFIG_DB HDEL "QUEUE|Ethernet0|1" scheduler; fi
sonic-db-cli CONFIG_DB DEL "SCHEDULER|qos_test_shape"
sonic-db-cli CONFIG_DB HGETALL "QUEUE|Ethernet0|1"                        # same as recorded in step 1
```

### Test case # 9 - Scheduler configuration validation through Generic Config Updater and orchagent robustness

**Topology:** T0 and T1  
**Purpose:** Verify that valid scheduler configuration is applied and read back, invalid configuration is rejected by the validated path, a bad direct write does not crash orchagent, and the behaviour when deleting a scheduler that a queue still references is recorded.

#### Prerequisites

- "Setup of DUT switch" and "Setup of PTF host" are done; queue 2 has its own `QUEUE|Ethernet0|2` key.
- Generic Config Updater (`config apply-patch`) is available on the image.
- LogAnalyzer runs with the policy above; the only allowed exceptions are log lines containing `qos_test_bad`, `qos_test_bad2` or `qos_test_ref`.

#### Interfaces and datapath of this case

| Item | T0 (`TOPO=t0`) | T1 (`TOPO=t1`) |
|---|---|---|
| PTF interface / ingress port of flow 1 | `eth2` -> DUT `Ethernet8` (untagged VLAN 1000 member) | `eth16` -> DUT `Ethernet64` (routed 10.0.0.32/31) |
| IP source of flow 1 | `192.168.0.100` | `10.0.0.33` |
| Ethernet destination | `00:11:22:33:44:55` (DUT MAC) | same |
| IP destination | `198.51.100.10` | `198.51.100.10` |
| Test route (setup step 3) | `198.51.100.10/32` via `10.0.0.57` | `198.51.100.10/32` via `10.0.0.1` |
| DUT egress port | `Ethernet0` (member of `PortChannel101`) | `Ethernet0` (routed 10.0.0.0/31) |
| Peer that receives the packets | ARISTA01T1 `10.0.0.57` | ARISTA01T2 `10.0.0.1` |

```text
T0: PTF eth2 -> DUT Ethernet8 -> Vlan1000 -> route 198.51.100.10/32 via 10.0.0.57 -> PortChannel101 -> DUT Ethernet0 -> ARISTA01T1
T1: PTF eth16 -> DUT Ethernet64 -> route 198.51.100.10/32 via 10.0.0.1 -> DUT Ethernet0 -> ARISTA01T2
```

#### Configuration in force (what is on the DUT when the case starts, and what this case changes)

**Port bindings (not changed in this case):**

```text
PORT_QOS_MAP|Ethernet8    dscp_to_tc_map = AZURE      (T1: Ethernet64; flow 1 is classified here)
PORT_QOS_MAP|Ethernet16   dscp_to_tc_map = AZURE      (T1: Ethernet68; flow 2 is classified here)
PORT_QOS_MAP|Ethernet0    dscp_to_tc_map = AZURE, tc_to_queue_map = AZURE, pfc_enable = 3,4
```

`DSCP_TO_TC_MAP|AZURE` and `TC_TO_QUEUE_MAP|AZURE` keep their defaults (all 64 DSCP entries and all 8 TC entries as listed in "Complete default QoS configuration on the packet path"); the entries used here are in the chain table below.

**Scheduler configuration of `Ethernet0` queue 2:**

```text
BEFORE (default)                              DURING the parts of the procedure
QUEUE|Ethernet0|2  scheduler = scheduler.0    Part A: SCHEDULER|qos_test_ok (type DWRR, weight 10) is added by the patch and rolled back
SCHEDULER|scheduler.0  DWRR weight 14         Part B: SCHEDULER|qos_test_bad2 (type FOO, weight abc) is written directly and deleted
                                              Part C: QUEUE|Ethernet0|2 is bound to SCHEDULER|qos_test_ref, which is then deleted while referenced
AFTER cleanup: QUEUE|Ethernet0|2 scheduler = scheduler.0, none of the qos_test_* schedulers exists
```

**Chain of the sanity flow (T0 names shown; the T1 names are in the table at the top of the case):**

| Flow | Enters | DSCP | TC | Egress | Queue | Scheduler (after cleanup) | Counter row on `Ethernet0` |
|---|---|---|---|---|---|---|---|
| F1 | `Ethernet8` | 5 (TOS `0x14`) | 2 | `Ethernet0` | 2 | `scheduler.0` | `UC2` |

#### DUT configuration

Each part applies the configuration shown in its step. Valid entry: `SCHEDULER|qos_test_ok` with `type DWRR`, `weight 10`. Invalid entries: `type FOO` with `weight abc`; `weight 0`; `weight 99999999`; `pir` that is not a number (`pir abc` with `meter_type bytes`).

#### PTF traffic (data path sanity, after parts B and C)

| Flow | PTF iface | Source IP | Destination IP | DSCP (TOS) | Rate | Duration | Expected |
|---|---|---|---|---|---|---|---|
| F1 | `eth2` | `192.168.0.100` | `198.51.100.10` | 5 (`0x14`) | 1000 pps | 10 s | 10000 packets counted on queue 2, no drops |

```text
python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 5 --pps 1000 --duration 10
```

#### Test procedure

1. **Part A - validated path: take a checkpoint and apply a valid patch (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HGETALL "QUEUE|Ethernet0|2"          # record the original scheduler (default scheduler.0)
   sudo config checkpoint qos_t9

   cat > /tmp/sched_ok.json <<'EOF'
   [{"op":"add","path":"/SCHEDULER/qos_test_ok","value":{"type":"DWRR","weight":"10"}}]
   EOF
   sudo config apply-patch /tmp/sched_ok.json ; echo "rc=$?"                     # expected 0
   sonic-db-cli CONFIG_DB HGETALL "SCHEDULER|qos_test_ok"                       # type=DWRR weight=10
   ```

2. **Part A - apply invalid patches (DUT)**

   ```text
   cat > /tmp/sched_bad.json <<'EOF'
   [{"op":"add","path":"/SCHEDULER/qos_test_bad","value":{"type":"FOO","weight":"abc"}}]
   EOF
   sudo config apply-patch /tmp/sched_bad.json ; echo "rc=$?"                    # expected non-zero
   sonic-db-cli CONFIG_DB EXISTS "SCHEDULER|qos_test_bad"                       # expected 0
   ```

   Repeat with the three further patches (each must be rejected, or, when accepted, must read back identical and be recorded as the platform behaviour):

   ```text
   [{"op":"add","path":"/SCHEDULER/qos_test_bad","value":{"type":"DWRR","weight":"0"}}]
   [{"op":"add","path":"/SCHEDULER/qos_test_bad","value":{"type":"DWRR","weight":"99999999"}}]
   [{"op":"add","path":"/SCHEDULER/qos_test_bad","value":{"type":"DWRR","weight":"10","meter_type":"bytes","pir":"abc"}}]
   ```

3. **Part A - roll back (DUT)**

   ```text
   sudo config rollback qos_t9 ; echo "rc=$?"
   sonic-db-cli CONFIG_DB EXISTS "SCHEDULER|qos_test_ok"                        # expected 0 (rolled back)
   sudo config delete-checkpoint qos_t9
   ```

4. **Part B - orchagent robustness with a bad direct write, which bypasses YANG (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_bad2" type FOO weight abc
   wait_until 30 2 'grep -q qos_test_bad2 /var/log/syslog'                      # orchagent processed (and logged) the entry
   docker exec swss supervisorctl status orchagent                              # expected RUNNING
   grep -iE 'orchagent.*(ERR|error)' /var/log/syslog | tail -5                  # only lines for qos_test_bad2
   sonic-db-cli CONFIG_DB DEL "SCHEDULER|qos_test_bad2"
   ```

   Send F1 from the PTF (traffic table above) and verify the data path is alive:

   ```text
   q_mark Ethernet0 2                                                           # DUT, before sending
   # PTF: python3 /tmp/send_flow.py ... --dscp 5 --pps 1000 --duration 10
   wait_until 30 2 '[ "$(q_delta Ethernet0 2)" -ge 9900 ]'
   ```

5. **Part C - delete a scheduler that a queue still references (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_ref" type DWRR weight 10
   sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|2" scheduler qos_test_ref
   sonic-db-cli CONFIG_DB DEL "SCHEDULER|qos_test_ref"                          # delete while the queue references it
   wait_until 30 2 'grep -q qos_test_ref /var/log/syslog'
   docker exec swss supervisorctl status orchagent                              # expected RUNNING
   grep -i orchagent /var/log/syslog | grep qos_test_ref | tail -10             # record: error log, ignored, or SAI error
   sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|2" scheduler scheduler.0        # restore the original value
   ```

   Send F1 again (PTF) and verify the data path as in part B.

**Expected result:**

| Part | Expected |
|---|---|
| A | valid patch applies (rc 0) and reads back `type=DWRR weight=10`; the invalid patches are rejected (non-zero rc, entry not created); rollback removes `qos_test_ok` |
| B | `orchagent` stays `RUNNING`; any error lines refer only to `qos_test_bad2`; F1 is counted on queue 2 (about 10000 packets) |
| C | `orchagent` stays `RUNNING`; the exact behaviour (error log, silently ignored, or SAI error) is not specified by SONiC, so record it on the platform first and pin it as the expectation only after it has been confirmed; F1 is counted on queue 2 |

**Cleanup:**

```text
sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|2" scheduler scheduler.0
sonic-db-cli CONFIG_DB DEL "SCHEDULER|qos_test_ok" "SCHEDULER|qos_test_bad" "SCHEDULER|qos_test_bad2" "SCHEDULER|qos_test_ref"
sudo config delete-checkpoint qos_t9 2>/dev/null
```

Compare `sonic-cfggen -d --var-json SCHEDULER` and `QUEUE` with `/tmp/bak_sched.json` and `/tmp/bak_queue.json`; run `sudo config qos reload` if they differ.

### Test case # 10 - Persistence of runtime QoS configuration across config save, config reload and swss restart

**Topology:** T0 and T1 (platforms with queue shaping)  
**Purpose:** Verify that a shaper (`SCHEDULER` with `pir` bound to a queue), a custom `DSCP_TO_TC_MAP` and its per-port binding, once written to CONFIG_DB, survive `config save` + `config reload` and an `swss` restart: the CONFIG_DB content is identical afterwards, ASIC_DB is programmed again, and the queue is still limited to the `pir`. The existing `tests/qos` tests only read the default map after a reload; none of them checks that an edited map or a shaper is re-applied.

#### Prerequisites

- "Setup of DUT switch" and "Setup of PTF host" are done; queue 1 has its own `QUEUE|Ethernet0|1` key; the helper functions of "Shell helpers on the DUT" are defined in the DUT shell.
- The DUT may be reloaded: `config reload` and the `swss` restart interrupt the BGP sessions for several minutes. Run this case last in a session, or on a testbed where that is accepted. The saved `/etc/sonic/config_db.json` is backed up in step 1 and put back in the cleanup.
- The test route of setup step 3 was added with `sudo config route add` (STATIC_ROUTE in CONFIG_DB), so it is saved and re-applied by the reload together with the QoS objects.
- The PTF offers 16 Mbps (2000 packets per second of 1000-byte frames) on DSCP 18; the shaper is 8 Mbps (`pir 1000000`).

#### Interfaces and datapath of this case

| Item | T0 (`TOPO=t0`) | T1 (`TOPO=t1`) |
|---|---|---|
| PTF interface / ingress port of flow F1 | `eth2` -> DUT `Ethernet8` | `eth16` -> DUT `Ethernet64` |
| IP source of F1 | `192.168.0.100` | `10.0.0.33` |
| Ingress port 2 (gets the custom map, carries no traffic) | `Ethernet16` | `Ethernet68` |
| IP destination / Ethernet destination | `198.51.100.10` / `00:11:22:33:44:55` | same |
| DUT egress port / peer | `Ethernet0` (`PortChannel101`) / ARISTA01T1 `10.0.0.57` | `Ethernet0` / ARISTA01T2 `10.0.0.1` |

```text
T0: PTF eth2 -> DUT Ethernet8 -> Vlan1000 -> route 198.51.100.10/32 via 10.0.0.57 -> PortChannel101 -> DUT Ethernet0 -> ARISTA01T1
T1: PTF eth16 -> DUT Ethernet64 -> route 198.51.100.10/32 via 10.0.0.1 -> DUT Ethernet0 -> ARISTA01T2
```

#### Configuration in force (what is on the DUT when the case starts, and what this case changes)

```text
BEFORE (default)                                          AFTER step 2 (this case; must survive step 5 and step 6)
QUEUE|Ethernet0|1       scheduler = <original>            scheduler = qos_test_shape
                        (normally scheduler.0)            SCHEDULER|qos_test_shape  type DWRR, weight 10, meter_type bytes, pir 1000000 (8 Mbps)
PORT_QOS_MAP|Ethernet16 dscp_to_tc_map = AZURE            dscp_to_tc_map = qos_test_pmap   (T1: Ethernet68)
                                                          DSCP_TO_TC_MAP|qos_test_pmap = copy of the active map with DSCP 18 -> TC 5
```

Flow F1 enters ingress port 1, which keeps its original map, so it is DSCP 18 -> TC 1 -> queue 1 (confirmed in step 1) and is shaped to 8 Mbps. The custom map sits on ingress port 2 only to prove that it is persisted; no traffic uses it.

#### DUT configuration

| Step | Configuration |
|---|---|
| 2 | `SCHEDULER\|qos_test_shape` (`pir 1000000`) bound to `QUEUE\|Ethernet0\|1`; `DSCP_TO_TC_MAP\|qos_test_pmap` bound to ingress port 2 |
| 4 | `sudo config save -y` |
| 5 | `sudo config reload -y` |
| 6 | `sudo systemctl restart swss` |

#### PTF traffic (started in step 3, stopped before every reload or restart, started again after it)

| Flow | PTF iface | Source IP | Destination IP | DSCP (TOS) | Frame size | Rate | Offered | Queue |
|---|---|---|---|---|---|---|---|---|
| F1 | `eth2` | `192.168.0.100` | `198.51.100.10` | 18 (`0x48`) | 1000 bytes | 2000 pps | 16 Mbps | 1 |

`--iface` and `--src-ip` take `$PTF_IF1` and `$SRC1` from `/tmp/qos_env.sh`, so the commands are the same on T1.

#### Test procedure

1. **Back up and verify the mapping (DUT)**

   ```text
   . /tmp/qos_env.sh                                 # sets TOPO, IN_PORT, IN_PORT2, NEXTHOP, PTF_IF1, PTF_IF2, SRC1, SRC2
   sudo cp /etc/sonic/config_db.json /tmp/config_db_t10_orig.json
   sonic-db-cli CONFIG_DB HGET "QUEUE|Ethernet0|1" scheduler > /tmp/orig_sched_Ethernet0_1
   sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT2" dscp_to_tc_map > /tmp/orig_map_port2
   DSCP_MAP=$(sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT" dscp_to_tc_map | sed -e 's/^\[DSCP_TO_TC_MAP|//' -e 's/\]$//')
   TC=$(sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|$DSCP_MAP" 18)
   Q_MAP=$(sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|Ethernet0" tc_to_queue_map | sed -e 's/^\[TC_TO_QUEUE_MAP|//' -e 's/\]$//')
   QUEUE=$(sonic-db-cli CONFIG_DB HGET "TC_TO_QUEUE_MAP|$Q_MAP" "$TC")
   [ "$TC" = 1 ] && [ "$QUEUE" = 1 ]                # must succeed; otherwise stop and record the real values

   # one sorted text snapshot of the four tables this case changes
   snap() { for t in SCHEDULER QUEUE DSCP_TO_TC_MAP PORT_QOS_MAP; do echo "== $t"; sonic-cfggen -d --var-json $t | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin), sort_keys=True, indent=1))'; done; }
   ```

2. **Apply the shaper, the custom map and its binding (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_shape" type DWRR weight 10 meter_type bytes pir 1000000
   sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|1" scheduler qos_test_shape
   for d in $(seq 0 63); do
     tc=$(sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|$DSCP_MAP" $d)
     sonic-db-cli CONFIG_DB HSET "DSCP_TO_TC_MAP|qos_test_pmap" $d $tc
   done
   sonic-db-cli CONFIG_DB HSET "DSCP_TO_TC_MAP|qos_test_pmap" 18 5
   sonic-db-cli CONFIG_DB HSET "PORT_QOS_MAP|$IN_PORT2" dscp_to_tc_map qos_test_pmap
   wait_until 60 2 'for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE; done | grep -qx 1000000'
   snap > /tmp/t10_before.txt
   ```

3. **Start the flow and record the shaped rate before the save (PTF, DUT)**

   ```text
   # PTF
   python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 18 --pps 2000 --payload 958 --duration 1200 &

   # DUT
   wait_until 180 5 'rate_between Ethernet0 1 7.2 8.8 10'
   rate_stable Ethernet0 1 7.2 8.8
   ```

4. **Save the running configuration (DUT)**

   ```text
   sudo config save -y
   sonic-cfggen -j /etc/sonic/config_db.json --var-json SCHEDULER | grep -c qos_test_shape     # expected 1 or more
   sonic-cfggen -j /etc/sonic/config_db.json --var-json DSCP_TO_TC_MAP | grep -c qos_test_pmap  # expected 1 or more
   ```

5. **Part A - `config reload` (PTF, DUT)**

   ```text
   pkill -f send_flow.py                                                       # PTF: stop the flow before the reload

   # DUT
   sudo config reload -y
   wait_until 600 10 "ping -c1 -W1 $NEXTHOP >/dev/null"                         # link and ARP of the peer are back
   wait_until 300 5 '[ -n "$(redis-cli -n 2 HGET COUNTERS_QUEUE_NAME_MAP Ethernet0:1)" ]'
   sudo counterpoll queue interval 1000 ; sudo counterpoll queue enable
   snap > /tmp/t10_after_reload.txt ; diff /tmp/t10_before.txt /tmp/t10_after_reload.txt ; echo "diff rc=$?"     # expected 0
   wait_until 120 2 'for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE; done | grep -qx 1000000'

   # PTF: start the flow again (same command as step 3), then DUT:
   wait_until 180 5 'rate_between Ethernet0 1 7.2 8.8 10'
   rate_stable Ethernet0 1 7.2 8.8
   ```

   **Pass criteria:** the snapshot diff is empty, the SAI maximum rate `1000000` is programmed again, and queue 1 is in 7.2 to 8.8 Mbps in all three windows (the shaper is active after the reload, not only stored).

6. **Part B - `swss` restart (PTF, DUT)**

   ```text
   pkill -f send_flow.py                                                       # PTF

   # DUT
   sudo systemctl restart swss
   wait_until 600 10 'docker exec swss supervisorctl status orchagent | grep -q RUNNING'
   wait_until 600 10 "ping -c1 -W1 $NEXTHOP >/dev/null"
   wait_until 300 5 '[ -n "$(redis-cli -n 2 HGET COUNTERS_QUEUE_NAME_MAP Ethernet0:1)" ]'
   snap > /tmp/t10_after_swss.txt ; diff /tmp/t10_before.txt /tmp/t10_after_swss.txt ; echo "diff rc=$?"      # expected 0
   wait_until 120 2 'for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE; done | grep -qx 1000000'

   # PTF: start the flow again (same command as step 3), then DUT:
   wait_until 180 5 'rate_between Ethernet0 1 7.2 8.8 10'
   rate_stable Ethernet0 1 7.2 8.8
   ```

   **Pass criteria:** same as part A.

7. **Stop the flow and clean up (PTF, DUT)**

   ```text
   pkill -f send_flow.py                                                       # PTF
   ```

**Expected result:**

| Step | CONFIG_DB snapshot | SAI maximum rate | Queue 1 rate (3 consecutive 30 s windows) |
|---|---|---|---|
| 3 (before the save) | recorded as `/tmp/t10_before.txt` | `1000000` | 7.2 to 8.8 Mbps |
| 5 (after `config reload`) | identical to the recorded snapshot | `1000000` | 7.2 to 8.8 Mbps |
| 6 (after `swss` restart) | identical to the recorded snapshot | `1000000` | 7.2 to 8.8 Mbps |

**LogAnalyzer for this case:** `config reload` and the `swss` restart write normal start-up errors (services stopping, SAI objects being removed and created). The LogAnalyzer window therefore starts after each readiness wait (the `wait_until ... COUNTERS_QUEUE_NAME_MAP` line) and ends at the cleanup. No exceptions are allowed inside that window.

**Cleanup:**

```text
pkill -f send_flow.py                                                          # PTF
# DUT: remove the test objects from the running configuration, then put the original saved file back
ORIG=$(cat /tmp/orig_sched_Ethernet0_1)
if [ -n "$ORIG" ]; then sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|1" scheduler "$ORIG"; else sonic-db-cli CONFIG_DB HDEL "QUEUE|Ethernet0|1" scheduler; fi
sonic-db-cli CONFIG_DB HSET "PORT_QOS_MAP|$IN_PORT2" dscp_to_tc_map "$(cat /tmp/orig_map_port2)"
sonic-db-cli CONFIG_DB DEL "SCHEDULER|qos_test_shape" "DSCP_TO_TC_MAP|qos_test_pmap"
sudo cp /tmp/config_db_t10_orig.json /etc/sonic/config_db.json
snap | grep -c qos_test_                                                       # expected 0
```

Compare `sonic-cfggen -d --var-json SCHEDULER`, `QUEUE`, `DSCP_TO_TC_MAP` with `/tmp/bak_sched.json`, `/tmp/bak_queue.json`, `/tmp/bak_dscp_tc.json`; run `sudo config qos reload` if they differ.

### Test case # 11 - Shaper rate is metered in bytes and does not depend on the frame size

**Topology:** T0 and T1 (platforms with queue shaping)  
**Purpose:** Verify that a `SCHEDULER` with `meter_type bytes` and a `pir` limits the queue to the same bit rate whatever the frame size is. The same `pir` is applied to a flow of 256-byte frames and to a flow of 1400-byte frames that both offer 8 Mbps (3906 and 714 packets per second); a packet-metered shaper would give very different rates for the two. The other shaper cases (6 to 8) use only 1000-byte frames, so a frame-size dependency would not be seen there.

#### Prerequisites

- "Setup of DUT switch" and "Setup of PTF host" are done; queue 1 has its own `QUEUE|Ethernet0|1` key; the helper functions of "Shell helpers on the DUT" are defined in the DUT shell.
- Platform supports queue shaping (see Note).
- The PTF sends at most 3906 packets per second in this case. If the DUT counts less than the offered rate in step 2, the sender is CPU bound and the case is invalid: lower both flows to 4 Mbps (halve `--pps`) and halve the ranges below.

#### Interfaces and datapath of this case

| Item | T0 (`TOPO=t0`) | T1 (`TOPO=t1`) |
|---|---|---|
| PTF interface / ingress port of flow F1 | `eth2` -> DUT `Ethernet8` (untagged VLAN 1000 member) | `eth16` -> DUT `Ethernet64` (routed 10.0.0.32/31) |
| IP source of F1 | `192.168.0.100` | `10.0.0.33` |
| IP destination / Ethernet destination | `198.51.100.10` / `00:11:22:33:44:55` | same |
| Test route (setup step 3) | `198.51.100.10/32` via `10.0.0.57` | `198.51.100.10/32` via `10.0.0.1` |
| DUT egress port / peer | `Ethernet0` (`PortChannel101`) / ARISTA01T1 | `Ethernet0` / ARISTA01T2 |

```text
T0: PTF eth2 -> DUT Ethernet8 -> Vlan1000 -> route 198.51.100.10/32 via 10.0.0.57 -> PortChannel101 -> DUT Ethernet0 -> ARISTA01T1
T1: PTF eth16 -> DUT Ethernet64 -> route 198.51.100.10/32 via 10.0.0.1 -> DUT Ethernet0 -> ARISTA01T2
```

#### Configuration in force (what is on the DUT when the case starts, and what this case changes)

```text
BEFORE (default)                             step 3 (this case)
QUEUE|Ethernet0|1  scheduler = <original>    scheduler = qos_test_shape
(normally scheduler.0, saved in step 1)       SCHEDULER|qos_test_shape  type DWRR, weight 10, meter_type bytes, pir 625000 (5 Mbps)
```

| Flow | Enters | DSCP | TC | Egress | Queue | Frame size | Rate | Offered | Counter row |
|---|---|---|---|---|---|---|---|---|---|
| F1-small | `<IN_PORT>` | 18 (TOS `0x48`) | 1 (confirmed in step 1) | `Ethernet0` | 1 (confirmed in step 1) | 256 bytes (payload 214) | 3906 pps | 8.0 Mbps | `UC1` |
| F1-large | `<IN_PORT>` | 18 (TOS `0x48`) | 1 | `Ethernet0` | 1 | 1400 bytes (payload 1358) | 714 pps | 8.0 Mbps | `UC1` |

The two flows are sent one after the other, never together.

#### DUT configuration

| Step | `pir` (bytes/sec) | Rate | F1-small accepted range | F1-large accepted range |
|---|---|---|---|---|
| 2 (no shaper) | none | none | 7.2 to 8.8 Mbps | 7.2 to 8.8 Mbps |
| 3 | `625000` | 5 Mbps | 4.5 to 5.5 Mbps | 4.5 to 5.5 Mbps |
| 4 (shaper removed) | none | none | 7.2 to 8.8 Mbps | 7.2 to 8.8 Mbps |

The 5 Mbps window of 4.5 to 5.5 also holds when a platform adds the 20 bytes of preamble and inter-frame gap to every metered packet (the 256-byte flow would then read about 4.64 Mbps in frame bytes, the 1400-byte flow about 4.93 Mbps).

#### PTF traffic

```text
# F1-small: 256-byte frames, 3906 pps = 8.0 Mbps
python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 18 --pps 3906 --payload 214 --duration 1200 &
# F1-large: 1400-byte frames, 714 pps = 8.0 Mbps
python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 18 --pps 714 --payload 1358 --duration 1200 &
```

#### Test procedure

1. **Save the original state and verify the mapping (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HGET "QUEUE|Ethernet0|1" scheduler > /tmp/orig_sched_Ethernet0_1
   . /tmp/qos_env.sh                                 # sets TOPO, IN_PORT, IN_PORT2, NEXTHOP, PTF_IF1, PTF_IF2, SRC1, SRC2
   DSCP_MAP=$(sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT" dscp_to_tc_map | sed -e 's/^\[DSCP_TO_TC_MAP|//' -e 's/\]$//')
   TC=$(sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|$DSCP_MAP" 18)
   Q_MAP=$(sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|Ethernet0" tc_to_queue_map | sed -e 's/^\[TC_TO_QUEUE_MAP|//' -e 's/\]$//')
   QUEUE=$(sonic-db-cli CONFIG_DB HGET "TC_TO_QUEUE_MAP|$Q_MAP" "$TC")
   [ "$TC" = 1 ] && [ "$QUEUE" = 1 ]            # must succeed; otherwise stop and record the real values
   ```

2. **Unshaped rate of each frame size (PTF, DUT)**

   ```text
   # PTF: start F1-small (command above), DUT:
   wait_until 120 5 'rate_between Ethernet0 1 7.2 8.8 10'
   rate_stable Ethernet0 1 7.2 8.8
   # PTF: pkill -f send_flow.py ; start F1-large, DUT:
   wait_until 120 5 'rate_between Ethernet0 1 7.2 8.8 10'
   rate_stable Ethernet0 1 7.2 8.8
   # PTF: pkill -f send_flow.py
   ```

   **Pass criteria:** both frame sizes reach 7.2 to 8.8 Mbps without a shaper; this proves the sender delivers the offered rate for each size.

3. **Apply the shaper and measure both frame sizes (DUT, PTF)**

   ```text
   sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_shape" type DWRR weight 10 meter_type bytes pir 625000
   sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|1" scheduler qos_test_shape
   wait_until 60 2 'for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE; done | grep -qx 625000'

   # PTF: start F1-small, DUT:
   wait_until 180 5 'rate_between Ethernet0 1 4.5 5.5 10'
   rate_stable Ethernet0 1 4.5 5.5
   # PTF: pkill -f send_flow.py ; start F1-large, DUT:
   wait_until 180 5 'rate_between Ethernet0 1 4.5 5.5 10'
   rate_stable Ethernet0 1 4.5 5.5
   # PTF: pkill -f send_flow.py
   ```

   **Pass criteria:** the SAI maximum rate `625000` is seen and the queue stays in 4.5 to 5.5 Mbps in all three windows for **both** frame sizes. A queue that is limited to a different rate for 256-byte frames than for 1400-byte frames fails the case and is recorded as packet-based metering on that platform.

4. **Remove the shaper and confirm (DUT, PTF)**

   ```text
   ORIG=$(cat /tmp/orig_sched_Ethernet0_1)
   if [ -n "$ORIG" ]; then sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|1" scheduler "$ORIG"; else sonic-db-cli CONFIG_DB HDEL "QUEUE|Ethernet0|1" scheduler; fi
   sonic-db-cli CONFIG_DB DEL "SCHEDULER|qos_test_shape"
   wait_until 60 2 '! (for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE; done | grep -qx 625000)'
   # PTF: start F1-large, DUT:
   wait_until 180 5 'rate_between Ethernet0 1 7.2 8.8 10'
   rate_stable Ethernet0 1 7.2 8.8
   # PTF: pkill -f send_flow.py
   ```

   **Pass criteria:** no scheduler object with `625000` is left in ASIC_DB and the queue is back to 7.2 to 8.8 Mbps in all three windows.

**Expected result:**

| Step | F1-small (256 B) rate | F1-large (1400 B) rate | SAI maximum rate |
|---|---|---|---|
| 2 (no shaper) | 7.2 to 8.8 Mbps | 7.2 to 8.8 Mbps | not applicable |
| 3 (`pir` 625000) | 4.5 to 5.5 Mbps | 4.5 to 5.5 Mbps | `625000` |
| 4 (shaper removed) | not measured | 7.2 to 8.8 Mbps | no object with this rate |

Each rate is judged over three consecutive 30 s windows after the first settled 10 s window. There are no new `orchagent`/`syncd` errors.

A shaper in packets per second (`meter_type packets`) is not covered: it is platform specific and not supported on all SAI implementations, so it is only tried by hand where the platform documents it.

**Cleanup:**

```text
pkill -f send_flow.py                                                          # PTF
ORIG=$(cat /tmp/orig_sched_Ethernet0_1)
if [ -n "$ORIG" ]; then sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|1" scheduler "$ORIG"; else sonic-db-cli CONFIG_DB HDEL "QUEUE|Ethernet0|1" scheduler; fi
sonic-db-cli CONFIG_DB DEL "SCHEDULER|qos_test_shape"
sonic-db-cli CONFIG_DB HGETALL "QUEUE|Ethernet0|1"                             # same as recorded in step 1
```

### Test case # 12 - One shared scheduler profile on two queues shapes each queue separately

**Topology:** T0 and T1 (platforms with queue shaping)  
**Purpose:** Verify that a single `SCHEDULER` object bound to two queues of one port limits every queue to its own `pir` (not the two together), that changing the shared `pir` changes both queues, and that unbinding one queue leaves the other one shaped. Case 6 uses a separate scheduler per queue; none of the community tests binds one profile to several queues.

#### Prerequisites

- "Setup of DUT switch" and "Setup of PTF host" are done; queues 1 and 2 have their own keys `QUEUE|Ethernet0|1` and `QUEUE|Ethernet0|2`; the helper functions of "Shell helpers on the DUT" are defined in the DUT shell.
- Platform supports queue shaping (see Note).
- The PTF offers 20 Mbps on each of two DSCPs (2500 packets per second of 1000-byte frames each, 40 Mbps together, which scapy sends reliably). With a shared `pir` of 10 Mbps each queue must read about 10 Mbps. If the profile were aggregated over both queues each queue would read about 5 Mbps; the two outcomes are far apart.

#### Interfaces and datapath of this case

| Item | T0 (`TOPO=t0`) | T1 (`TOPO=t1`) |
|---|---|---|
| PTF interface / ingress port of F1 and F2 | `eth2` -> DUT `Ethernet8` (untagged VLAN 1000 member) | `eth16` -> DUT `Ethernet64` (routed 10.0.0.32/31) |
| IP source of F1 and F2 | `192.168.0.100` | `10.0.0.33` |
| IP destination / Ethernet destination | `198.51.100.10` / `00:11:22:33:44:55` | same |
| Test route (setup step 3) | `198.51.100.10/32` via `10.0.0.57` | `198.51.100.10/32` via `10.0.0.1` |
| DUT egress port / peer | `Ethernet0` (`PortChannel101`) / ARISTA01T1 | `Ethernet0` / ARISTA01T2 |

```text
T0: PTF eth2 -> DUT Ethernet8 -> Vlan1000 -> route 198.51.100.10/32 via 10.0.0.57 -> PortChannel101 -> DUT Ethernet0 -> ARISTA01T1
T1: PTF eth16 -> DUT Ethernet64 -> route 198.51.100.10/32 via 10.0.0.1 -> DUT Ethernet0 -> ARISTA01T2
```

#### Configuration in force (what is on the DUT when the case starts, and what this case changes)

```text
BEFORE (default)                              step 3                         step 4                       step 5
QUEUE|Ethernet0|1 scheduler = <orig 1>        scheduler = qos_test_shared    qos_test_shared              qos_test_shared
QUEUE|Ethernet0|2 scheduler = <orig 2>        scheduler = qos_test_shared    qos_test_shared              scheduler = <orig 2>
(normally scheduler.0, saved in step 1)       SCHEDULER|qos_test_shared  type DWRR, weight 10, meter_type bytes
                                              pir 1250000 (10 Mbps)          pir 625000 (5 Mbps)          pir 625000 (5 Mbps)
```

| Flow | Enters | DSCP | TC | Egress | Queue | Offered | Counter row on `Ethernet0` |
|---|---|---|---|---|---|---|---|
| F1 | `<IN_PORT>` | 18 (TOS `0x48`) | 1 (confirmed in step 1) | `Ethernet0` | 1 (confirmed in step 1) | 20 Mbps | `UC1` |
| F2 | `<IN_PORT>` | 5 (TOS `0x14`) | 2 (confirmed in step 1) | `Ethernet0` | 2 (confirmed in step 1) | 20 Mbps | `UC2` |

#### DUT configuration

| Step | Shared `pir` (bytes/sec) | Queue 1 (F1) accepted range | Queue 2 (F2) accepted range |
|---|---|---|---|
| 2 (no shaper) | none | 18.0 to 22.0 Mbps | 18.0 to 22.0 Mbps |
| 3 | `1250000` (10 Mbps) | 9.0 to 11.0 Mbps | 9.0 to 11.0 Mbps |
| 4 | `625000` (5 Mbps) | 4.5 to 5.5 Mbps | 4.5 to 5.5 Mbps |
| 5 (queue 2 unbound) | `625000` on queue 1 only | 4.5 to 5.5 Mbps | 18.0 to 22.0 Mbps |
| 6 (all removed) | none | 18.0 to 22.0 Mbps | 18.0 to 22.0 Mbps |

#### PTF traffic (kept running through steps 2 to 6)

| Flow | PTF iface | Source IP | Destination IP | DSCP (TOS) | Frame size | Rate | Offered | Queue |
|---|---|---|---|---|---|---|---|---|
| F1 | `eth2` | `192.168.0.100` | `198.51.100.10` | 18 (`0x48`) | 1000 bytes | 2500 pps | 20 Mbps | 1 |
| F2 | `eth2` | `192.168.0.100` | `198.51.100.10` | 5 (`0x14`) | 1000 bytes | 2500 pps | 20 Mbps | 2 |

`--iface` and `--src-ip` take `$PTF_IF1` and `$SRC1` from `/tmp/qos_env.sh`, so the commands are the same on T1.

#### Test procedure

1. **Save the original state and verify the mapping (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HGET "QUEUE|Ethernet0|1" scheduler > /tmp/orig_sched_Ethernet0_1
   sonic-db-cli CONFIG_DB HGET "QUEUE|Ethernet0|2" scheduler > /tmp/orig_sched_Ethernet0_2
   . /tmp/qos_env.sh                                 # sets TOPO, IN_PORT, IN_PORT2, NEXTHOP, PTF_IF1, PTF_IF2, SRC1, SRC2
   DSCP_MAP=$(sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT" dscp_to_tc_map | sed -e 's/^\[DSCP_TO_TC_MAP|//' -e 's/\]$//')
   Q_MAP=$(sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|Ethernet0" tc_to_queue_map | sed -e 's/^\[TC_TO_QUEUE_MAP|//' -e 's/\]$//')
   TC1=$(sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|$DSCP_MAP" 18) ; TC2=$(sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|$DSCP_MAP" 5)
   QA=$(sonic-db-cli CONFIG_DB HGET "TC_TO_QUEUE_MAP|$Q_MAP" "$TC1") ; QB=$(sonic-db-cli CONFIG_DB HGET "TC_TO_QUEUE_MAP|$Q_MAP" "$TC2")
   echo "DSCP18->TC$TC1->queue$QA ; DSCP5->TC$TC2->queue$QB"
   [ "$QA" = 1 ] && [ "$QB" = 2 ]               # must succeed; otherwise stop and record the real values
   ```

2. **Start both flows and record the unshaped rates (PTF, DUT)**

   ```text
   # PTF
   python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 18 --pps 2500 --payload 958 --duration 1800 &
   python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 5 --pps 2500 --payload 958 --duration 1800 &

   # DUT
   wait_until 120 5 'rate_between Ethernet0 1 18.0 22.0 10 && rate_between Ethernet0 2 18.0 22.0 10'
   rate_stable Ethernet0 1 18.0 22.0 ; rate_stable Ethernet0 2 18.0 22.0
   ```

   If queue 1 or 2 stays at 0 on T0, the flows hashed to the other `PortChannel101` member: change the PTF UDP source port (`sport` in `send_flow.py`) until `Ethernet0` counts them.

3. **Bind one scheduler to both queues, 10 Mbps (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_shared" type DWRR weight 10 meter_type bytes pir 1250000
   sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|1" scheduler qos_test_shared
   sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|2" scheduler qos_test_shared
   wait_until 60 2 'for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE; done | grep -qx 1250000'
   wait_until 180 5 'rate_between Ethernet0 1 9.0 11.0 10 && rate_between Ethernet0 2 9.0 11.0 10'
   rate_stable Ethernet0 1 9.0 11.0 ; rate_stable Ethernet0 2 9.0 11.0
   ```

   **Pass criteria:** each queue carries 9.0 to 11.0 Mbps in all three windows. About 5 Mbps each would mean the profile is shared as one aggregate and fails the case.

4. **Change the shared `pir`, 5 Mbps (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HSET "SCHEDULER|qos_test_shared" pir 625000
   wait_until 60 2 'for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE; done | grep -qx 625000'
   wait_until 180 5 'rate_between Ethernet0 1 4.5 5.5 10 && rate_between Ethernet0 2 4.5 5.5 10'
   rate_stable Ethernet0 1 4.5 5.5 ; rate_stable Ethernet0 2 4.5 5.5
   ```

   **Pass criteria:** one edit of the shared scheduler moves both queues to 4.5 to 5.5 Mbps.

5. **Unbind queue 2 only (DUT)**

   ```text
   ORIG2=$(cat /tmp/orig_sched_Ethernet0_2)
   if [ -n "$ORIG2" ]; then sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|2" scheduler "$ORIG2"; else sonic-db-cli CONFIG_DB HDEL "QUEUE|Ethernet0|2" scheduler; fi
   wait_until 180 5 'rate_between Ethernet0 2 18.0 22.0 10'
   rate_stable Ethernet0 2 18.0 22.0 ; rate_stable Ethernet0 1 4.5 5.5
   ```

   **Pass criteria:** queue 2 returns to 18.0 to 22.0 Mbps while queue 1 stays in 4.5 to 5.5 Mbps (the shared scheduler is still used by queue 1).

6. **Remove everything (DUT)**

   ```text
   ORIG1=$(cat /tmp/orig_sched_Ethernet0_1)
   if [ -n "$ORIG1" ]; then sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|1" scheduler "$ORIG1"; else sonic-db-cli CONFIG_DB HDEL "QUEUE|Ethernet0|1" scheduler; fi
   sonic-db-cli CONFIG_DB DEL "SCHEDULER|qos_test_shared"
   wait_until 60 2 '! (for k in $(redis-cli -n 1 KEYS "ASIC_STATE:SAI_OBJECT_TYPE_SCHEDULER:*"); do redis-cli -n 1 HGET "$k" SAI_SCHEDULER_ATTR_MAX_BANDWIDTH_RATE; done | grep -qx -e 625000 -e 1250000)'
   wait_until 180 5 'rate_between Ethernet0 1 18.0 22.0 10 && rate_between Ethernet0 2 18.0 22.0 10'
   rate_stable Ethernet0 1 18.0 22.0 ; rate_stable Ethernet0 2 18.0 22.0
   ```

7. **Stop the flows (PTF)**

   ```text
   pkill -f send_flow.py                                                       # PTF
   ```

**Expected result:**

| Step | Queue 1 rate | Queue 2 rate | SAI maximum rate |
|---|---|---|---|
| 2 (no shaper) | 18.0 to 22.0 Mbps | 18.0 to 22.0 Mbps | not applicable |
| 3 (shared, 10 Mbps) | 9.0 to 11.0 Mbps | 9.0 to 11.0 Mbps | `1250000` |
| 4 (shared, 5 Mbps) | 4.5 to 5.5 Mbps | 4.5 to 5.5 Mbps | `625000` |
| 5 (queue 2 unbound) | 4.5 to 5.5 Mbps | 18.0 to 22.0 Mbps | `625000` |
| 6 (all removed) | 18.0 to 22.0 Mbps | 18.0 to 22.0 Mbps | no object with these rates |

Each rate is judged over three consecutive 30 s windows after the first settled 10 s window. Traffic never stops and there are no new `orchagent`/`syncd` errors.

**Cleanup:**

```text
pkill -f send_flow.py                                                          # PTF
for q in 1 2; do
  ORIG=$(cat /tmp/orig_sched_Ethernet0_$q)
  if [ -n "$ORIG" ]; then sonic-db-cli CONFIG_DB HSET "QUEUE|Ethernet0|$q" scheduler "$ORIG"; else sonic-db-cli CONFIG_DB HDEL "QUEUE|Ethernet0|$q" scheduler; fi
done
sonic-db-cli CONFIG_DB DEL "SCHEDULER|qos_test_shared"
sonic-db-cli CONFIG_DB HGETALL "QUEUE|Ethernet0|1" ; sonic-db-cli CONFIG_DB HGETALL "QUEUE|Ethernet0|2"   # same as recorded in step 1
```

### Test case # 13 - DSCP entry removed from the active DSCP_TO_TC_MAP

**Topology:** T0 and T1  
**Purpose:** Verify that deleting one DSCP entry from the `DSCP_TO_TC_MAP` that classifies the ingress port does not crash `orchagent` or stop forwarding: the packets of that DSCP are still forwarded out of `Ethernet0` (on whichever queue the platform uses for an unmapped DSCP, which is recorded), and writing the entry back returns the DSCP to its original queue. Case 1 changes an entry to another value; none of the community tests deletes one.

#### Prerequisites

- "Setup of DUT switch" and "Setup of PTF host" are done; the DUT is on its default QoS configuration; no other test traffic is running.
- The queue the platform uses for an unmapped DSCP is not specified by SONiC (most SAI implementations use traffic class 0), so the pass criteria only require that the packets are forwarded and that the queue is read and recorded.

#### Interfaces and datapath of this case

| Item | T0 (`TOPO=t0`) | T1 (`TOPO=t1`) |
|---|---|---|
| PTF interface / ingress port of F1 | `eth2` -> DUT `Ethernet8` (untagged VLAN 1000 member) | `eth16` -> DUT `Ethernet64` (routed 10.0.0.32/31) |
| IP source of F1 | `192.168.0.100` | `10.0.0.33` |
| IP destination / Ethernet destination | `198.51.100.10` / `00:11:22:33:44:55` | same |
| Test route (setup step 3) | `198.51.100.10/32` via `10.0.0.57` | `198.51.100.10/32` via `10.0.0.1` |
| DUT egress port / peer | `Ethernet0` (`PortChannel101`) / ARISTA01T1 | `Ethernet0` / ARISTA01T2 |

```text
T0: PTF eth2 -> DUT Ethernet8 -> Vlan1000 -> route 198.51.100.10/32 via 10.0.0.57 -> PortChannel101 -> DUT Ethernet0 -> ARISTA01T1
T1: PTF eth16 -> DUT Ethernet64 -> route 198.51.100.10/32 via 10.0.0.1 -> DUT Ethernet0 -> ARISTA01T2
```

#### Configuration in force (what is on the DUT when the case starts, and what this case changes)

```text
BEFORE (default)                                  step 3                                 step 5
PORT_QOS_MAP|<IN_PORT> dscp_to_tc_map = AZURE     unchanged                              unchanged
DSCP_TO_TC_MAP|AZURE   18 = 1                     field 18 deleted (HDEL)                field 18 = 1 written back
TC_TO_QUEUE_MAP|AZURE  1 = 1                      unchanged                              unchanged
```

| Flow | Enters | DSCP | TC before -> step 3 | Egress | Queue before -> step 3 | Offered |
|---|---|---|---|---|---|---|
| F1 | `<IN_PORT>` | 18 (TOS `0x48`) | 1 -> unmapped | `Ethernet0` | 1 -> recorded (platform default, expected 0) | 10000 packets (1000 pps for 10 s) |

#### DUT configuration

| Step | Change |
|---|---|
| 3 | `sonic-db-cli CONFIG_DB HDEL "DSCP_TO_TC_MAP|<DSCP_MAP>" 18` |
| 5 | `sonic-db-cli CONFIG_DB HSET "DSCP_TO_TC_MAP|<DSCP_MAP>" 18 <saved TC>` |

#### PTF traffic (10 seconds per round)

| Flow | PTF iface | Source IP | Destination IP | DSCP (TOS) | Frame size | Rate | Duration | Expected |
|---|---|---|---|---|---|---|---|---|
| F1 | `eth2` | `192.168.0.100` | `198.51.100.10` | 18 (`0x48`) | 1000 bytes | 1000 pps | 10 s | 10000 packets counted on one queue of `Ethernet0` |

```text
python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 18 --pps 1000 --payload 958 --duration 10     
```

#### Test procedure

1. **Save the entry and verify the mapping (DUT)**

   ```text
   . /tmp/qos_env.sh                                 # sets TOPO, IN_PORT, IN_PORT2, NEXTHOP, PTF_IF1, PTF_IF2, SRC1, SRC2
   DSCP_MAP=$(sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT" dscp_to_tc_map | sed -e 's/^\[DSCP_TO_TC_MAP|//' -e 's/\]$//')
   TC=$(sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|$DSCP_MAP" 18)
   echo "$TC" > /tmp/orig_dscp18_tc
   Q_MAP=$(sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|Ethernet0" tc_to_queue_map | sed -e 's/^\[TC_TO_QUEUE_MAP|//' -e 's/\]$//')
   QUEUE=$(sonic-db-cli CONFIG_DB HGET "TC_TO_QUEUE_MAP|$Q_MAP" "$TC")
   [ "$TC" = 1 ] && [ "$QUEUE" = 1 ]            # must succeed; otherwise stop and record the real values

   # helper for this case: marks all 8 queues, then prints what each queue gained
   mark_all()  { for q in 0 1 2 3 4 5 6 7; do q_mark Ethernet0 $q; done; }
   delta_all() { for q in 0 1 2 3 4 5 6 7; do echo "queue $q: $(q_delta Ethernet0 $q)"; done; }
   ```

2. **Baseline: DSCP 18 on its queue (DUT, PTF)**

   ```text
   mark_all                                                                     # DUT
   # PTF: python3 /tmp/send_flow.py ... --dscp 18 --pps 1000 --payload 958 --duration 10
   wait_until 30 2 '[ "$(q_delta Ethernet0 1)" -ge 9900 ]'
   delta_all                                                                    # queue 1 about 10000, the others only stray packets
   ```

3. **Delete the entry (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HDEL "DSCP_TO_TC_MAP|$DSCP_MAP" 18
   sonic-db-cli CONFIG_DB HEXISTS "DSCP_TO_TC_MAP|$DSCP_MAP" 18                 # expected 0
   sleep 10                                                                     # settling time of orchagent and the ASIC, not a pass condition
   docker exec swss supervisorctl status orchagent                              # expected RUNNING
   ```

4. **Send DSCP 18 again and record where it goes (DUT, PTF)**

   ```text
   mark_all                                                                     # DUT
   # PTF: python3 /tmp/send_flow.py ... --dscp 18 --pps 1000 --payload 958 --duration 10
   sleep 3 ; delta_all                                                          # DUT: record which queue shows about 10000
   ```

   **Pass criteria:** exactly one queue of `Ethernet0` gained at least 9900 packets (the packets are forwarded, not dropped), `orchagent` is `RUNNING`, and there are no new `orchagent`/`syncd` errors. The queue number is recorded as the platform behaviour for an unmapped DSCP (expected 0); it is only pinned as the expectation after it has been confirmed on the platform.

5. **Write the entry back (DUT, PTF)**

   ```text
   sonic-db-cli CONFIG_DB HSET "DSCP_TO_TC_MAP|$DSCP_MAP" 18 "$(cat /tmp/orig_dscp18_tc)"
   sleep 10
   mark_all                                                                     # DUT
   # PTF: python3 /tmp/send_flow.py ... --dscp 18 --pps 1000 --payload 958 --duration 10
   wait_until 30 2 '[ "$(q_delta Ethernet0 1)" -ge 9900 ]'
   delta_all
   ```

   **Pass criteria:** queue 1 gained at least 9900 packets again.

**Expected result:**

| Step | Where DSCP 18 is counted on `Ethernet0` |
|---|---|
| 2 (original map) | queue 1, about 10000 packets |
| 4 (entry deleted) | one queue with at least 9900 packets, queue number recorded (expected 0); `orchagent` `RUNNING` |
| 5 (entry written back) | queue 1, about 10000 packets |

**Cleanup:**

```text
sonic-db-cli CONFIG_DB HSET "DSCP_TO_TC_MAP|$DSCP_MAP" 18 "$(cat /tmp/orig_dscp18_tc)"
sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|$DSCP_MAP" 18                      # same as recorded in step 1
sonic-cfggen -d --var-json DSCP_TO_TC_MAP                                       # compare with /tmp/bak_dscp_tc.json; run sudo config qos reload if different
```

### Test case # 14 - DSCP_TO_TC_MAP, TC_TO_QUEUE_MAP and PORT_QOS_MAP validation through Generic Config Updater

**Topology:** T0 and T1 (any topology; no traffic is needed to judge the patches)  
**Purpose:** Verify that Generic Config Updater (GCU) accepts a valid patch for the QoS map tables and applies it, rejects patches with invalid values or a binding to a map that does not exist, and rolls back to a checkpoint. Case 9 does this for `SCHEDULER`; no existing GCU test covers `DSCP_TO_TC_MAP`, `TC_TO_QUEUE_MAP` or the `dscp_to_tc_map`/`tc_to_queue_map` fields of `PORT_QOS_MAP`.

#### Prerequisites

- "Setup of DUT switch" and "Setup of PTF host" are done; the DUT is on its default QoS configuration.
- The image has GCU (`config checkpoint`, `config apply-patch`, `config rollback`). Whether the YANG models of these three tables accept the patches below is **not confirmed**: if a valid patch is rejected, or an invalid one accepted, record it as the platform behaviour (the invalid-patch checks follow the case 9 rule: rejected, or accepted and then read back identical).
- Ingress port 2 (`Ethernet16`, T1 `Ethernet68`) is used for the binding patch; it carries no traffic here.

#### Interfaces and datapath of this case

| Item | T0 (`TOPO=t0`) | T1 (`TOPO=t1`) |
|---|---|---|
| Port whose binding is patched | `Ethernet16` (ingress port 2) | `Ethernet68` |
| PTF interface / ingress port of flow F1 (data path sanity, step 6) | `eth2` -> DUT `Ethernet8` | `eth16` -> DUT `Ethernet64` |
| IP source of F1 | `192.168.0.100` | `10.0.0.33` |
| IP destination / Ethernet destination | `198.51.100.10` / `00:11:22:33:44:55` | same |
| DUT egress port | `Ethernet0` | `Ethernet0` |

```text
T0: PTF eth2 -> DUT Ethernet8 -> Vlan1000 -> route 198.51.100.10/32 via 10.0.0.57 -> PortChannel101 -> DUT Ethernet0 -> ARISTA01T1
T1: PTF eth16 -> DUT Ethernet64 -> route 198.51.100.10/32 via 10.0.0.1 -> DUT Ethernet0 -> ARISTA01T2
```

#### Configuration in force (what is on the DUT when the case starts, and what this case changes)

```text
BEFORE (default)                                          Patches of this case (all rolled back in step 5)
PORT_QOS_MAP|Ethernet16  dscp_to_tc_map = AZURE           replace dscp_to_tc_map -> qos_test_gmap   (valid), -> no_such_map (invalid)
DSCP_TO_TC_MAP|AZURE     (default, unchanged)             add DSCP_TO_TC_MAP|qos_test_gmap = {18: 3, 5: 2}   (valid)
TC_TO_QUEUE_MAP|AZURE    (default, unchanged)             add TC_TO_QUEUE_MAP|qos_test_gq = {1: 1}   (valid)
                                                          invalid values: DSCP 64, TC "abc", queue "x"
```

Use the same reference format as the existing binding: `sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT2" dscp_to_tc_map` prints `AZURE` or `[DSCP_TO_TC_MAP|AZURE]`; write `qos_test_gmap` in the same form.

#### DUT configuration

| Step | Patch | Expected |
|---|---|---|
| 2 | add `DSCP_TO_TC_MAP\|qos_test_gmap` `{18:3, 5:2}`; add `TC_TO_QUEUE_MAP\|qos_test_gq` `{1:1}` | rc 0, entries read back |
| 3 | replace one entry (DSCP 18 -> `4`); replace the binding of `Ethernet16` to `qos_test_gmap` | rc 0, read back |
| 4 | invalid: DSCP key `64`; TC value `abc`; queue value `x`; binding to `no_such_map` | rc non-zero, nothing created or changed |
| 5 | `config rollback` | all test entries gone, binding back to the original |

#### PTF traffic (data path sanity after the rollback)

| Flow | PTF iface | Source IP | Destination IP | DSCP (TOS) | Rate | Duration | Expected |
|---|---|---|---|---|---|---|---|
| F1 | `eth2` | `192.168.0.100` | `198.51.100.10` | 18 (`0x48`) | 1000 pps | 10 s | 10000 packets counted on queue 1 |

#### Test procedure

1. **Checkpoint and originals (DUT)**

   ```text
   sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT2" dscp_to_tc_map          # record: AZURE or [DSCP_TO_TC_MAP|AZURE]; T1 Ethernet68
   sonic-cfggen -d --var-json DSCP_TO_TC_MAP  > /tmp/t14_dscp_before.json
   sonic-cfggen -d --var-json TC_TO_QUEUE_MAP > /tmp/t14_tcq_before.json
   sonic-cfggen -d --var-json PORT_QOS_MAP    > /tmp/t14_port_before.json
   sudo config checkpoint qos_t14
   ```

2. **Valid patch: add two maps (DUT)**

   ```text
   cat > /tmp/gmap_add.json <<'EOF'
   [{"op":"add","path":"/DSCP_TO_TC_MAP/qos_test_gmap","value":{"18":"3","5":"2"}},
    {"op":"add","path":"/TC_TO_QUEUE_MAP/qos_test_gq","value":{"1":"1"}}]
   EOF
   sudo config apply-patch /tmp/gmap_add.json ; echo "rc=$?"                        # expected 0
   sonic-db-cli CONFIG_DB HGETALL "DSCP_TO_TC_MAP|qos_test_gmap"                   # 18=3 and 5=2
   sonic-db-cli CONFIG_DB HGETALL "TC_TO_QUEUE_MAP|qos_test_gq"                    # 1=1
   ```

3. **Valid patch: replace an entry and rebind the port (DUT)**

   ```text
   cat > /tmp/gmap_replace.json <<EOF
   [{"op":"replace","path":"/DSCP_TO_TC_MAP/qos_test_gmap/18","value":"4"},
    {"op":"replace","path":"/PORT_QOS_MAP/$IN_PORT2/dscp_to_tc_map","value":"qos_test_gmap"}]
   EOF
   sudo config apply-patch /tmp/gmap_replace.json ; echo "rc=$?"                    # expected 0
   sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|qos_test_gmap" 18                   # 4
   sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT2" dscp_to_tc_map            # qos_test_gmap (same reference form as the original)
   ```

   On an image where the stored value is `[DSCP_TO_TC_MAP|AZURE]`, write `"[DSCP_TO_TC_MAP|qos_test_gmap]"` as the value.

4. **Invalid patches (DUT)**

   ```text
   cat > /tmp/gmap_bad1.json <<'EOF'
   [{"op":"add","path":"/DSCP_TO_TC_MAP/qos_test_gmap/64","value":"1"}]
   EOF
   sudo config apply-patch /tmp/gmap_bad1.json ; echo "rc=$?"                       # expected non-zero (DSCP above 63)
   sonic-db-cli CONFIG_DB HEXISTS "DSCP_TO_TC_MAP|qos_test_gmap" 64                # expected 0
   ```

   Repeat with the three further patches, each written to its own file with an unquoted heredoc (`<<EOF`) so that `$IN_PORT2` expands to the port name; each must be rejected (non-zero rc, nothing written) or, when accepted, read back identical and be recorded as the platform behaviour:

   ```text
   [{"op":"add","path":"/DSCP_TO_TC_MAP/qos_test_gmap/20","value":"abc"}]
   [{"op":"add","path":"/TC_TO_QUEUE_MAP/qos_test_gq/2","value":"x"}]
   [{"op":"replace","path":"/PORT_QOS_MAP/$IN_PORT2/dscp_to_tc_map","value":"no_such_map"}]
   ```

   After the last one, `sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT2" dscp_to_tc_map` must still print the value of step 3.

5. **Roll back (DUT)**

   ```text
   sudo config rollback qos_t14 ; echo "rc=$?"                                      # expected 0
   sonic-db-cli CONFIG_DB EXISTS "DSCP_TO_TC_MAP|qos_test_gmap" "TC_TO_QUEUE_MAP|qos_test_gq"      # expected 0
   sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT2" dscp_to_tc_map            # back to the original of step 1
   sudo config delete-checkpoint qos_t14
   ```

6. **Data path sanity (DUT, PTF)**

   ```text
   q_mark Ethernet0 1                                                             # DUT
   # PTF: python3 /tmp/send_flow.py --iface $PTF_IF1 --dst-mac 00:11:22:33:44:55 --src-ip $SRC1 --dst-ip 198.51.100.10 --dscp 18 --pps 1000 --payload 958 --duration 10
   wait_until 30 2 '[ "$(q_delta Ethernet0 1)" -ge 9900 ]'
   ```

**Expected result:**

| Step | Expected |
|---|---|
| 2, 3 | patches apply (rc 0) and read back exactly; `Ethernet16` is bound to `qos_test_gmap` after step 3 |
| 4 | the four invalid patches are rejected (non-zero rc, nothing written); the binding of step 3 is unchanged |
| 5 | rollback removes both test maps and restores the original binding |
| 6 | F1 is counted on queue 1 (about 10000 packets); no new `orchagent`/`syncd` errors |

LogAnalyzer for this case: no exceptions. The invalid patches are rejected by the YANG validation before they reach CONFIG_DB, so any `orchagent` error is a failure.

**Cleanup:**

```text
sudo config rollback qos_t14 2>/dev/null ; sudo config delete-checkpoint qos_t14 2>/dev/null
sonic-db-cli CONFIG_DB DEL "DSCP_TO_TC_MAP|qos_test_gmap" "TC_TO_QUEUE_MAP|qos_test_gq"
sonic-cfggen -d --var-json DSCP_TO_TC_MAP | diff - /tmp/t14_dscp_before.json    # no difference; run sudo config qos reload if there is
```

### Test case # 15 - Delete a DSCP_TO_TC_MAP that is still bound to a port

**Topology:** T0 and T1  
**Purpose:** Verify that deleting a `DSCP_TO_TC_MAP` while `PORT_QOS_MAP|<port>` still refers to it does not crash `orchagent`, does not stop forwarding, and that binding the original map again restores the classification of that port. Case 9 does the same for a scheduler that a queue still references; no existing test does it for a map.

#### Prerequisites

- "Setup of DUT switch" and "Setup of PTF host" are done; the DUT is on its default QoS configuration; no other test traffic is running.
- The map is bound to ingress port 2, so flow F2 (sent from ingress port 2) shows what the port does with a deleted map. Flow F2 uses DSCP 18 (default TC 1, queue 1).
- The exact reaction of `orchagent` (error log and keep the old map, or remove the SAI map object) is not specified by SONiC. Record it first and pin it as the expectation only after it has been confirmed on the platform.

#### Interfaces and datapath of this case

| Item | T0 (`TOPO=t0`) | T1 (`TOPO=t1`) |
|---|---|---|
| PTF interface / ingress port of flow F2 | `eth4` -> DUT `Ethernet16` (untagged VLAN 1000 member) | `eth17` -> DUT `Ethernet68` (routed 10.0.0.34/31) |
| IP source of F2 | `192.168.0.101` | `10.0.0.35` |
| IP destination / Ethernet destination | `198.51.100.10` / `00:11:22:33:44:55` | same |
| Test route (setup step 3) | `198.51.100.10/32` via `10.0.0.57` | `198.51.100.10/32` via `10.0.0.1` |
| DUT egress port / peer | `Ethernet0` (`PortChannel101`) / ARISTA01T1 | `Ethernet0` / ARISTA01T2 |

```text
T0: PTF eth4 -> DUT Ethernet16 -> Vlan1000 -> route 198.51.100.10/32 via 10.0.0.57 -> PortChannel101 -> DUT Ethernet0 -> ARISTA01T1
T1: PTF eth17 -> DUT Ethernet68 -> route 198.51.100.10/32 via 10.0.0.1 -> DUT Ethernet0 -> ARISTA01T2
```

#### Configuration in force (what is on the DUT when the case starts, and what this case changes)

```text
BEFORE (default)                                          step 2                                 step 3                       step 5
PORT_QOS_MAP|Ethernet16 dscp_to_tc_map = AZURE            = qos_test_gone                        = qos_test_gone              = AZURE (original)
                                                          DSCP_TO_TC_MAP|qos_test_gone           DSCP_TO_TC_MAP|qos_test_gone  (deleted again if still present)
                                                          = copy of AZURE (DSCP 18 -> TC 1)      deleted while still bound
```

| Flow | Enters | DSCP | TC | Egress | Queue | Offered | Counter row on `Ethernet0` |
|---|---|---|---|---|---|---|---|
| F2 | `<IN_PORT2>` | 18 (TOS `0x48`) | 1 (copy of the original map) | `Ethernet0` | 1 | 10000 packets (1000 pps for 10 s) | `UC1` |

The copy has the same entries as `AZURE`, so F2 is counted on queue 1 before the deletion; the case judges forwarding and the restore, not a different queue.

#### DUT configuration

| Step | Change |
|---|---|
| 2 | create `DSCP_TO_TC_MAP\|qos_test_gone` (copy of the active map) and bind it to `Ethernet16` |
| 3 | `sonic-db-cli CONFIG_DB DEL "DSCP_TO_TC_MAP\|qos_test_gone"` while the port still refers to it |
| 5 | bind the original map to `Ethernet16` again and delete `qos_test_gone` |

#### PTF traffic (10 seconds per round)

| Flow | PTF iface | Source IP | Destination IP | DSCP (TOS) | Frame size | Rate | Duration | Expected |
|---|---|---|---|---|---|---|---|---|
| F2 | `eth4` | `192.168.0.101` | `198.51.100.10` | 18 (`0x48`) | 1000 bytes | 1000 pps | 10 s | about 10000 packets counted on queue 1 |

```text
python3 /tmp/send_flow.py --iface $PTF_IF2 --dst-mac 00:11:22:33:44:55 --src-ip $SRC2 --dst-ip 198.51.100.10 --dscp 18 --pps 1000 --payload 958 --duration 10     
```

#### Test procedure

1. **Save the original state and verify the mapping (DUT)**

   ```text
   . /tmp/qos_env.sh                                 # sets TOPO, IN_PORT, IN_PORT2, NEXTHOP, PTF_IF1, PTF_IF2, SRC1, SRC2
   sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT2" dscp_to_tc_map > /tmp/orig_map_port2
   DSCP_MAP=$(sed -e 's/^\[DSCP_TO_TC_MAP|//' -e 's/\]$//' /tmp/orig_map_port2)
   TC=$(sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|$DSCP_MAP" 18)
   Q_MAP=$(sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|Ethernet0" tc_to_queue_map | sed -e 's/^\[TC_TO_QUEUE_MAP|//' -e 's/\]$//')
   QUEUE=$(sonic-db-cli CONFIG_DB HGET "TC_TO_QUEUE_MAP|$Q_MAP" "$TC")
   [ "$TC" = 1 ] && [ "$QUEUE" = 1 ]            # must succeed; otherwise stop and record the real values
   ```

2. **Create the map and bind it to ingress port 2 (DUT, PTF)**

   ```text
   for d in $(seq 0 63); do
     tc=$(sonic-db-cli CONFIG_DB HGET "DSCP_TO_TC_MAP|$DSCP_MAP" $d)
     sonic-db-cli CONFIG_DB HSET "DSCP_TO_TC_MAP|qos_test_gone" $d $tc
   done
   sonic-db-cli CONFIG_DB HSET "PORT_QOS_MAP|$IN_PORT2" dscp_to_tc_map qos_test_gone     # on images with the bracket form write [DSCP_TO_TC_MAP|qos_test_gone]
   sleep 5                                                                               # settling time of orchagent, not a pass condition
   q_mark Ethernet0 1                                                                    # DUT
   # PTF: python3 /tmp/send_flow.py --iface $PTF_IF2 ... --dscp 18 --pps 1000 --payload 958 --duration 10
   wait_until 30 2 '[ "$(q_delta Ethernet0 1)" -ge 9900 ]'
   ```

3. **Delete the map while the port still refers to it (DUT)**

   ```text
   sonic-db-cli CONFIG_DB DEL "DSCP_TO_TC_MAP|qos_test_gone"
   wait_until 30 2 'grep -q qos_test_gone /var/log/syslog'                              # orchagent processed (and logged) the delete
   docker exec swss supervisorctl status orchagent                                      # expected RUNNING
   grep -i orchagent /var/log/syslog | grep qos_test_gone | tail -10                    # record: error log, ignored, or SAI error
   sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT2" dscp_to_tc_map                  # record: still qos_test_gone
   ```

4. **Data path with the deleted map (DUT, PTF)**

   ```text
   for q in 0 1 2 3 4 5 6 7; do q_mark Ethernet0 $q; done                               # DUT
   # PTF: python3 /tmp/send_flow.py --iface $PTF_IF2 ... --dscp 18 --pps 1000 --payload 958 --duration 10
   sleep 3
   for q in 0 1 2 3 4 5 6 7; do echo "queue $q: $(q_delta Ethernet0 $q)"; done          # record where F2 is counted
   ```

   **Pass criteria:** `orchagent` is `RUNNING`, one queue gained at least 9900 packets (F2 is still forwarded; it stays on queue 1 when `orchagent` keeps the old map), and there are no new `orchagent`/`syncd` errors except the lines that contain `qos_test_gone`. The queue number is recorded.

5. **Bind the original map again (DUT, PTF)**

   ```text
   sonic-db-cli CONFIG_DB HSET "PORT_QOS_MAP|$IN_PORT2" dscp_to_tc_map "$(cat /tmp/orig_map_port2)"
   sonic-db-cli CONFIG_DB DEL "DSCP_TO_TC_MAP|qos_test_gone"
   sleep 5
   q_mark Ethernet0 1                                                                    # DUT
   # PTF: python3 /tmp/send_flow.py --iface $PTF_IF2 ... --dscp 18 --pps 1000 --payload 958 --duration 10
   wait_until 30 2 '[ "$(q_delta Ethernet0 1)" -ge 9900 ]'
   docker exec swss supervisorctl status orchagent                                      # expected RUNNING
   ```

   **Pass criteria:** F2 is counted on queue 1 again (at least 9900 packets) and `orchagent` is `RUNNING`.

**Expected result:**

| Step | Expected |
|---|---|
| 2 | F2 on queue 1 (copy of the original map), at least 9900 packets |
| 3 | `orchagent` stays `RUNNING`; the log lines that name `qos_test_gone` are recorded; the binding value is recorded |
| 4 | one queue with at least 9900 packets (F2 not dropped), queue recorded; no errors other than lines with `qos_test_gone` |
| 5 | F2 on queue 1 with the original map, at least 9900 packets; `orchagent` `RUNNING` |

**LogAnalyzer exceptions for this case:** the only allowed `orchagent` error lines are those that contain `qos_test_gone`. Any other `orchagent`/`syncd` error, crash or exception fails the case.

**Cleanup:**

```text
sonic-db-cli CONFIG_DB HSET "PORT_QOS_MAP|$IN_PORT2" dscp_to_tc_map "$(cat /tmp/orig_map_port2)"
sonic-db-cli CONFIG_DB DEL "DSCP_TO_TC_MAP|qos_test_gone"
sonic-db-cli CONFIG_DB HGET "PORT_QOS_MAP|$IN_PORT2" dscp_to_tc_map                      # same as recorded in step 1
```

Compare `sonic-cfggen -d --var-json DSCP_TO_TC_MAP` with `/tmp/bak_dscp_tc.json`; run `sudo config qos reload` if they differ.

