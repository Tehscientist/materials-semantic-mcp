"""Resources: read-only views of the governed definitions, no query/role/db."""

import asyncio

import server


def _run(coro):
    return asyncio.run(coro)


def test_semantic_metrics_resource_is_registered():
    resources = _run(server.mcp.list_resources())
    uris = {str(r.uri) for r in resources}
    assert "semantic://metrics" in uris


def test_metrics_template_is_registered():
    templates = _run(server.mcp.list_resource_templates())
    uris = {t.uriTemplate for t in templates}
    assert "semantic://metrics/{name}" in uris


def test_metrics_definitions_contain_first_pass_yield():
    contents = list(_run(server.mcp.read_resource("semantic://metrics")))
    assert len(contents) == 1
    assert "first_pass_yield" in contents[0].content


def test_metric_definition_returns_the_right_block():
    contents = list(_run(server.mcp.read_resource("semantic://metrics/first_pass_yield")))
    assert len(contents) == 1
    body = contents[0].content
    assert "first_pass_yield" in body
    assert "First-Pass Yield" in body


def test_metric_definition_errors_cleanly_on_unknown_name():
    contents = list(_run(server.mcp.read_resource("semantic://metrics/nope")))
    assert len(contents) == 1
    body = contents[0].content
    assert "nope" in body
    # known metrics are listed so the agent can self-correct
    assert "first_pass_yield" in body
