from todoimpl.runner.restart import needs_spec
from todoimpl.todo_mcp.items import Item


def test_needs_spec_reads_markers() -> None:
    def item(body: str, check: str | None = None) -> Item:
        return Item("abcd1234", 0, "t", body, "kuhyx/demo", "todo", check)

    assert needs_spec(item("make it nicer"))
    assert not needs_spec(item("x\ndone: it prints hi"))
    assert not needs_spec(item("x", "true"))
