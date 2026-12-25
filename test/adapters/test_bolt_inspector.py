from ballista_sdk.adapters.inspector import BoltInspector


async def test_collect_required_projects():
    expected_required_projects = set()

    assert {pr async for pr in BoltInspector.collect_required_projects([])} == expected_required_projects
