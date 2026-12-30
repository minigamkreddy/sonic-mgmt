import pytest
from helper import restore_acl_config, restore_portchannel_config

def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "sonic_fanout: mark test to run only when fanout device is SONiC",
    )


@pytest.fixture(autouse=True)
def skip_if_not_sonic_fanout(request, fanouthosts):
    """Skip tests marked with sonic_fanout when no SONiC fanout is present."""
    marker = request.node.get_closest_marker("sonic_fanout")
    if marker is None:
        return
    for fanout in fanouthosts.values():
        if getattr(fanout, 'os', None) == 'sonic':
            return
    pytest.skip("No SONiC fanout device found — skipping sonic_fanout test")


@pytest.fixture(scope="module", autouse=True)
def reload_dut_and_fanout_config(duthosts, enum_rand_one_per_hwsku_hostname, fanouthosts):
    """Reload the DUT and SONiC fanouts after module teardown."""
    yield

    duthost = duthosts[enum_rand_one_per_hwsku_hostname]

    duthost.shell("sudo config save -y", module_ignore_errors=True)
    dut_reload = duthost.shell("sudo config reload -y", module_ignore_errors=True)
    logger.info("Module teardown DUT config reload: rc=%s stdout=%s stderr=%s",
                dut_reload.get("rc", 1),
                dut_reload.get("stdout", ""),
                dut_reload.get("stderr", ""))

    for fanout in fanouthosts.values():
        if getattr(fanout, "os", None) != "sonic":
            continue

        fanout.shell("sudo config save -y", module_ignore_errors=True)
        fanout_reload = fanout.shell("sudo config reload -y", module_ignore_errors=True)
        logger.info("Module teardown fanout %s config reload: rc=%s stdout=%s stderr=%s",
                    getattr(fanout, "hostname", str(fanout)),
                    fanout_reload.get("rc", 1),
                    fanout_reload.get("stdout", ""),
                    fanout_reload.get("stderr", ""))

@pytest.fixture(scope="function", autouse=True)
def teardown_module(duthosts, enum_rand_one_per_hwsku_hostname):
    yield
    duthost = duthosts[enum_rand_one_per_hwsku_hostname]

    # Restore every DUT/fanout pair tested by the module, not only the last globals.
    for pair in tested_port_pairs:
        tested_dut_port, tested_fanout, tested_fanout_port, tested_vlan_id, dut_default_mode, fanout_default_mode = pair


        if dut_default_mode:
            dut_result = duthost.shell(
                f"sudo config interface breakout {tested_dut_port} {dut_default_mode} -f -y",
                module_ignore_errors=True,
            )
            logger.info("Teardown DUT port %s restored to default %s: %s",
                        tested_dut_port, dut_default_mode, dut_result)
            duthost.shell(f"sudo config interface startup {tested_dut_port}", module_ignore_errors=True)

            cable_length = cable_length_restore.get(tested_dut_port, {}).get("cable_length")

            if cable_length:
                duthost.shell(
                    f'sudo sonic-db-cli CONFIG_DB HSET "CABLE_LENGTH|AZURE" {tested_dut_port} {cable_length}',
                    module_ignore_errors=True,
                )
                logger.info("Restored cable length %s on DUT port %s",
                            cable_length, tested_dut_port)

        if tested_fanout.os == 'sonic' and fanout_default_mode:
            fanout_result = tested_fanout.shell(
                f"sudo config interface breakout {tested_fanout_port} {fanout_default_mode} -f -y",
                module_ignore_errors=True,
            )
            logger.info("Teardown fanout port %s restored to default %s: %s",
                        tested_fanout_port, fanout_default_mode, fanout_result)
            tested_fanout.shell(f"sudo config interface startup {tested_fanout_port}", module_ignore_errors=True)

            tested_fanout.add_member_to_vlan(tested_vlan_id, tested_fanout_port, False)

    # Put the VLAN members removed for the breakout back on the DUT (parent port, default breakout mode).
    for vlan_member in vlan_member_restore:
        duthost.shell(
                "sudo config vlan member add {}{} {}".format(
                    "" if vlan_member["tagging_mode"] == "tagged" else "-u ",
                    vlan_member["vlan_id"], vlan_member["port"]),
                module_ignore_errors=True,
        )
        logger.info("Restored VLAN member %s to %s (%s)", vlan_member["port"],
                    vlan_member["vlan"], vlan_member["tagging_mode"])
    vlan_member_restore.clear()

    restore_acl_config(duthost)

    if pc_restore:
        restore_portchannel_config()

    tested_port_pairs.clear()
    cable_length_restore.clear()

@pytest.fixture(autouse=True)
def setup_vars(duthosts, ansible_adhoc, conn_graph_facts):
    pass

@pytest.fixture(scope="module", autouse=True)
def configure_snmp_agent_addresses(duthosts, enum_rand_one_per_hwsku_hostname):
    """
    Preserve existing SNMP_AGENT_ADDRESS_CONFIG entries, add the management
    VRF entries required by this test, and restore only entries newly added
    by this fixture during teardown.
    """
    duthost = duthosts[enum_rand_one_per_hwsku_hostname]

    list_result = duthost.shell(
        f"sudo sonic-db-cli CONFIG_DB KEYS '{SNMP_AGENT_ADDRESS_TABLE}*'",
        module_ignore_errors=True,
    )
    existing_keys = set(list_result.get("stdout_lines", []))

    logger.info("Existing SNMP_AGENT_ADDRESS_CONFIG entries: %s", sorted(existing_keys))

    original_keys_removed = []
    keys_added_by_fixture = []

    for old_key in sorted(existing_keys):
        key_parts = old_key.split("|")
        if len(key_parts) != 4:
            logger.warning("Unexpected SNMP_AGENT_ADDRESS_CONFIG key format: %s", old_key)
            continue

        table_name, address, port, vrf = key_parts
        if table_name != SNMP_AGENT_ADDRESS_TABLE:
            continue

        new_key = f"{SNMP_AGENT_ADDRESS_TABLE}|{address}|{port}|mgmt"

        duthost.shell(
                f"sudo sonic-db-cli CONFIG_DB DEL '{old_key}'",
                module_ignore_errors=True,
        )
        original_keys_removed.append(old_key)
        logger.info("Removed SNMP agent address key: %s", old_key)

        duthost.shell(
                f"sudo sonic-db-cli CONFIG_DB HSET '{new_key}' 'NULL' 'NULL'",
                module_ignore_errors=True,
        )
        keys_added_by_fixture.append(new_key)
        logger.info("Added SNMP agent address key with mgmt VRF: %s", new_key)

    #duthost.shell("sudo config save -y", module_ignore_errors=True)

    verify_result = duthost.shell(
            f"sudo sonic-db-cli CONFIG_DB KEYS '{SNMP_AGENT_ADDRESS_TABLE}*'",
            module_ignore_errors=True,
    )
    configured_keys = set(verify_result.get("stdout_lines", []))

    expected_mgmt_keys = {
            f"{SNMP_AGENT_ADDRESS_TABLE}|{old_key.split('|')[1]}|{old_key.split('|')[2]}|mgmt"
            for old_key in original_keys_removed
    }
    missing_keys = sorted(expected_mgmt_keys - configured_keys)
    pytest_assert(not missing_keys,
                    "SNMP agent-address mgmt keys were not created: {}".format(missing_keys))

    logger.info("Verified SNMP_AGENT_ADDRESS_CONFIG entries: %s",
                sorted(configured_keys))

    yield

    for key in keys_added_by_fixture:
        duthost.shell(
                f"sudo sonic-db-cli CONFIG_DB DEL '{key}'",
                module_ignore_errors=True,
        )
        logger.info("Removed SNMP agent address mgmt key: %s", key)

    for key in original_keys_removed:
        duthost.shell(
                f"sudo sonic-db-cli CONFIG_DB HSET '{key}' 'NULL' 'NULL'",
                module_ignore_errors=True,
        )
        logger.info("Restored SNMP agent address original key: %s", key)
