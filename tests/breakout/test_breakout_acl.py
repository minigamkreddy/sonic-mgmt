from .helper import *
from tests.platform_tests.link_flap.link_flap_utils import build_test_candidates

def test_breakout_acl_portchannel_uplink_to_downlink(duthosts, fanouthosts, ptfadapter,
                                               tbinfo, rand_one_dut_hostname,
                                               enum_frontend_asic_index, conn_graph_facts):
    """T0: Ingress ACL on a channelized Portchannel (uplink) port, traffic uplink-to-downlink."""
    duthost = duthosts[rand_one_dut_hostname]
    topo_type = str(tbinfo["topo"]["type"]).lower()
    if topo_type != "t0":
        pytest.skip("Breakout ACL PortChannel test is implemented for T0 only")

    duthost = duthosts[rand_one_dut_hostname]

    logger.info("SNMP agent addresses are configured dynamically before channelization/breakout")

    ### Detect port density for DUT (QD vs OD)
    global dut_density
    global fanout_density

    asichost = duthost.asic_instance(enum_frontend_asic_index)
    port_channels_data = asichost.get_portchannels_and_members_in_ns(tbinfo)


    topo_type = tbinfo["topo"]["type"]
    if topo_type == "t0":
        pass

    ### verify the ports are up and get the supported channels
    up_ports = get_up_mgmt_interfaces(duthost)
    logger.info("Up management interfaces: %s", up_ports[0])
    pc_info = get_portchannel_info(duthost)
    up_ports = [p for p in up_ports if p in pc_info]
    selected_ports = support_channels_per_interface(duthost, up_ports)
    logger.info("get_running_config_facts selected_ports : %s", selected_ports)

    ## fetch the ip address
    ipv4_local_addrs, ipv4_neigbor, ipv6_local_addrs, ipv6_neigbor = get_ip_address(duthost, selected_ports, up_ports)
    logger.info("get_running_config_facts ipv4_local_addrs : %s", ipv4_local_addrs)
    logger.info("get_running_config_facts ipv6_local_addrs.append : %s", ipv6_local_addrs)
    logger.info("get_running_config_facts ipv4_neigbor.append : %s", ipv4_neigbor)

    ### get the vlan id's from fanout
    fanout_interface = conn_graph_facts.get('device_port_vlans', {})
    logger.info("supported iface: %s",fanout_interface)

    fanout_data = list(fanout_interface.values())[0]
    selected_vlan_map = {
                port: fanout_data[port]['vlanids']
                for port in selected_ports
                if port in fanout_data
    }
    selected_vlan_map = list(selected_vlan_map.values())
    logger.info("supported vlan_ids: %s",selected_vlan_map)

    ### get the fanout instance
    candidates = build_test_candidates(duthost, fanouthosts, 'all_ports')
    logger.info("supported candidates: %s", candidates)

    asichost = duthost.asic_instance(enum_frontend_asic_index)
    ### Apply and verify channelization using the shared T0/T1 method

    ### Apply and verify channelization using the shared T0/T1 method
    run_channelization_test(
            duthost=duthost,
            asichost=asichost,
            selected_ports=selected_ports,
            pc_info=pc_info,
            candidates=candidates,
            selected_vlan_map=selected_vlan_map,
            ipv4_neigbor=ipv4_neigbor,
            ipv4_local_addrs=ipv4_local_addrs,
            ipv6_neigbor=ipv6_neigbor,
            ipv6_local_addrs=ipv6_local_addrs,
            topo_type=topo_type,
            breakout_count=2,
            acl=True,
            ptfadapter=ptfadapter,
            tbinfo=tbinfo,
    )

def test_breakout_acl_vlan_downlink_to_uplink(duthosts, fanouthosts, ptfadapter,
                                               tbinfo, rand_one_dut_hostname,
                                               enum_frontend_asic_index, conn_graph_facts):
    """T0: Ingress ACL on a channelized VLAN trunk (downlink) port, traffic downlink-to-uplink."""

    duthost = duthosts[rand_one_dut_hostname]
    topo_type = str(tbinfo["topo"]["type"]).lower()
    if topo_type != "t0":
        pytest.skip("Breakout ACL PortChannel test is implemented for T0 only")

    duthost = duthosts[rand_one_dut_hostname]

    logger.info("SNMP agent addresses are configured dynamically before channelization/breakout")

    ### Detect port density for DUT (QD vs OD)
    global dut_density
    global fanout_density


    topo_type = tbinfo["topo"]["type"]
    if topo_type == "t0":
        pass

    ### verify the ports are up and get the supported channels
    up_ports = get_up_mgmt_interfaces(duthost)
    logger.info("Up management interfaces: %s", up_ports[0])
    vlan_ports = {port: member for port, member in get_vlan_member_info(duthost).items()
                    if port in up_ports}
    pytest_assert(vlan_ports, "No admin-up non-PortChannel VLAN member port found on the DUT")

    selected_ports = support_channels_per_interface(duthost, up_ports)
    logger.info("get_running_config_facts selected_ports : %s", selected_ports)

    ## fetch the ip address
    ipv4_local_addrs, ipv4_neigbor, ipv6_local_addrs, ipv6_neigbor = get_ip_address(duthost, selected_ports, up_ports)
    logger.info("get_running_config_facts ipv4_local_addrs : %s", ipv4_local_addrs)
    logger.info("get_running_config_facts ipv6_local_addrs.append : %s", ipv6_local_addrs)
    logger.info("get_running_config_facts ipv4_neigbor.append : %s", ipv4_neigbor)

    ### get the vlan id's from fanout
    fanout_interface = conn_graph_facts.get('device_port_vlans', {})
    logger.info("supported iface: %s",fanout_interface)

    fanout_data = list(fanout_interface.values())[0]
    selected_vlan_map = {
                port: fanout_data[port]['vlanids']
                for port in selected_ports
                if port in fanout_data
    }
    selected_vlan_map = list(selected_vlan_map.values())
    logger.info("supported vlan_ids: %s",selected_vlan_map)

    ### get the fanout instance
    candidates = build_test_candidates(duthost, fanouthosts, 'all_ports')
    logger.info("supported candidates: %s", candidates)

    asichost = duthost.asic_instance(enum_frontend_asic_index)
    ### Apply and verify channelization using the shared T0/T1 method

    run_channelization_test(
            duthost=duthost,
            asichost=asichost,
            selected_ports=selected_ports,
            pc_info=pc_info,
            candidates=candidates,
            selected_vlan_map=selected_vlan_map,
            ipv4_neigbor=ipv4_neigbor,
            ipv4_local_addrs=ipv4_local_addrs,
            ipv6_neigbor=ipv6_neigbor,
            ipv6_local_addrs=ipv6_local_addrs,
            topo_type=topo_type,
            breakout_count=2,
            vlan_acl=True,
            ptfadapter=ptfadapter,
            tbinfo=tbinfo,
    )
