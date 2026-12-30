import hashlib
import io
import tarfile

import deep
import ventoy_isos

REPORT = {"findings": [{"name": "Fan", "status": "warn", "detail": "x"}, {"name": "CPU", "status": "ok", "detail": ""}],
          "extras": {"rows": [["Ethernet e0", "warn", "100"]], "hardware": {"ram": 8}}}


def test_vulkan_output():
    assert deep.vulkan_result("memtest_vulkan: no any errors, testing PASSed.")[1] == "ok"
    assert deep.vulkan_result("memory/gpu ERRORS FOUND")[1] == "bad"
    assert deep.vulkan_result("llvmpipe testing PASSed")[1] == "na"
    assert deep.vulkan_result("")[1] == "na"


def test_fetch_checks_hash(tmp_path):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz") as tar:
        info = tarfile.TarInfo("memtest_vulkan")
        info.size = 2
        tar.addfile(info, io.BytesIO(b"hi"))
    src = tmp_path / "a.tar.xz"
    src.write_bytes(buf.getvalue())
    dest = str(tmp_path / "t" / "mv")
    assert not deep.fetch_vulkan(dest, src.as_uri(), "0" * 64)
    assert deep.fetch_vulkan(dest, src.as_uri(), hashlib.sha256(buf.getvalue()).hexdigest())


def test_psu():
    assert deep.psu_rows("+12V: +12.10 V\n+5V: 5.02 V", "desktop")[0][1] == "ok"
    assert deep.psu_rows("+12V: +10.80 V", "desktop")[0][1] == "warn"
    assert deep.psu_rows("in0: 1.00 V", "desktop")[0][1] == "na"
    assert deep.psu_rows("+12V: 1 V", "laptop") == []


def test_notes_and_evidence():
    assert "Airplane" in deep.search_notes("wifi blocked")[0]
    assert deep.search_notes('"; DROP') == [] or isinstance(deep.search_notes('"; DROP'), list)
    assert [e["part"] for e in deep.evidence(REPORT)] == ["Fan", "Ethernet e0"]


def test_agent_loop():
    replies = iter([{"message": {"tool_calls": [{"function": {"name": "get_hardware", "arguments": {}}},
                                                {"function": {"name": "rm_rf", "arguments": {}}}]}},
                    {"message": {"content": "<think>x</think>Cable badlein"}}])
    seen = []

    def chat(payload):
        seen.append([m for m in payload["messages"] if m["role"] == "tool"])
        return next(replies)

    assert deep.ask(REPORT, "?", "m", chat) == "Cable badlein"
    assert seen[1][1]["content"] == '"unknown tool"'
    assert deep.ask(REPORT, "?", "m", lambda p: {"message": {"content": '{"name": "x"}'}}) is None
    assert deep.ask(REPORT, "?", "m", lambda p: 1 / 0) is None


def test_isos(tmp_path):
    (tmp_path / "shredos-1.img").write_bytes(b"")
    assert [p for _, p, _ in ventoy_isos.status(str(tmp_path))] == [False, False, False, True]
