from ballista_sdk.adapters.inspector import BoltInspector


def test_collect_required_projects():
    expected_required_projects = set()

    assert BoltInspector.collect_required_projects([]) == expected_required_projects
