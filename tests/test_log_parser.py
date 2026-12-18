from app.log_parser import error_events, parse_log_file


def test_parse_counts():
    events = parse_log_file("data/logs/burst_mismatch_00.log")
    assert len(events) == 4
    errors = error_events(events)
    assert len(errors) == 2
    assert errors[0].severity == "UVM_ERROR"
    assert "Unexpected burst length" in errors[0].message
    assert errors[0].sim_time == 100


def test_parse_component_and_tag():
    events = parse_log_file("data/logs/burst_mismatch_00.log")
    first_error = error_events(events)[0]
    assert first_error.component == "uvm_test_top.env.axi_agent.monitor"
    assert first_error.tag == "AXI_MON"
