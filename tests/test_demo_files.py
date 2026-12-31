import gzip

import pytest

from vodcoach import demo_files


def test_prepare_demo_file_streams_gzip_to_destination(tmp_path):
    source = tmp_path / "match.dem.gz"
    destination = tmp_path / "unpacked.dem"
    payload = b"CS2 demo payload" * 100
    with gzip.open(source, "wb") as stream:
        stream.write(payload)

    result = demo_files.prepare_demo_file(source, destination)

    assert result == destination
    assert destination.read_bytes() == payload


def test_prepare_demo_file_rejects_decompression_bomb_and_removes_partial_output(
    tmp_path, monkeypatch
):
    source = tmp_path / "large.dem.gz"
    destination = tmp_path / "partial.dem"
    with gzip.open(source, "wb") as stream:
        stream.write(b"x" * 4096)
    monkeypatch.setattr(demo_files, "MAX_DEMO_UNPACKED_BYTES", 128)

    with pytest.raises(demo_files.DemoSizeLimitError):
        demo_files.prepare_demo_file(source, destination)

    assert not destination.exists()


def test_prepare_demo_file_rejects_oversized_raw_demo(tmp_path, monkeypatch):
    source = tmp_path / "large.dem"
    source.write_bytes(b"x" * 256)
    monkeypatch.setattr(demo_files, "MAX_DEMO_UNPACKED_BYTES", 128)

    with pytest.raises(demo_files.DemoSizeLimitError):
        demo_files.prepare_demo_file(source, tmp_path / "unused.dem")


def test_prepare_demo_file_reports_corrupt_compressed_input_and_cleans_up(tmp_path):
    source = tmp_path / "corrupt.dem.gz"
    destination = tmp_path / "partial.dem"
    source.write_bytes(b"not a gzip stream")

    with pytest.raises((OSError, EOFError, ValueError)):
        demo_files.prepare_demo_file(source, destination)

    assert not destination.exists()


def test_unpack_never_truncates_or_deletes_existing_destination(tmp_path):
    source = tmp_path / "input.dem.gz"
    source.write_bytes(gzip.compress(b"synthetic"))
    target = tmp_path / "original.dem"
    target.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        demo_files.prepare_demo_file(source, target)
    assert target.read_bytes() == b"keep"


def test_mid_unpack_no_space_only_removes_partial(tmp_path, monkeypatch):
    source = tmp_path / "input.dem.gz"
    original = gzip.compress(b"test" * 10)
    source.write_bytes(original)
    target = tmp_path / "scratch.dem"
    monkeypatch.setattr(demo_files, "CHUNK_SIZE", 4)
    remaining = iter([demo_files.DISK_RESERVE + 4, 0])
    from types import SimpleNamespace

    monkeypatch.setattr(
        demo_files.shutil, "disk_usage", lambda _: SimpleNamespace(free=next(remaining))
    )
    with pytest.raises(OSError, match="места"):
        demo_files.prepare_demo_file(source, target)
    assert source.read_bytes() == original and not target.exists()


@pytest.mark.parametrize("wrapped", [False, True])
def test_streamed_frames_preserve_compact_utf8_and_size_limits(tmp_path, monkeypatch, wrapped):
    import json

    frames = [{"tick": n, "name": 'я"\\🙂', "p": [0.1, None, False]} for n in range(513)]
    data = {"map_snapshots": frames, "micro_frames": [], "rounds": {1: []}}
    if wrapped:
        data = {"header": {}, "match": dict(data, micro_frames=frames)}
    expected = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    path = tmp_path / "job.json"
    monkeypatch.setattr(demo_files, "CHUNK_SIZE", 256)
    monkeypatch.setattr(demo_files, "MAX_JOB_JSON", len(expected))
    demo_files.write_job_json(path, data)
    with pytest.raises(FileExistsError):
        demo_files.write_job_json(path, {})
    assert path.read_bytes() == expected
    monkeypatch.setattr(demo_files, "MAX_JOB_JSON", len(expected) - 1)
    with pytest.raises(demo_files.DemoSizeLimitError):
        demo_files.write_job_json(tmp_path / "too-large", data)
    monkeypatch.setattr(demo_files, "DISK_RESERVE", 1 << 62)
    with pytest.raises(OSError, match="Недостаточно места"):
        demo_files.write_job_json(tmp_path / "no-room", data)
    assert (tmp_path / "no-room").stat().st_size == 0


def test_worker_result_is_fresh_complete_and_size_checked(tmp_path, monkeypatch):
    import json

    path = tmp_path / "analysis-result.json"
    for player, label in [("1", "первый 🎮"), ("2", "другой"), ("1", "повторный выбор")]:
        payload = {"steamid": player, "player_name": label, "analysis_version": 5,
                   "map_snapshots": [{"tick": 2**53 + 1, "value": -0.0, "visible": None}],
                   "raw_events": [{"fields": {"code": 2**64 - 1, "text": 'ё"\\\n'}}]}
        demo_files.write_job_json(path, payload)
        raw = path.read_bytes()
        with monkeypatch.context() as mp:
            mp.setattr(demo_files, "MAX_JOB_JSON", len(raw))
            result = demo_files.read_job_json(path)
            assert json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode() == raw
            mp.setattr(demo_files, "MAX_JOB_JSON", len(raw) - 1)
            mp.setattr(type(path), "open", lambda *a, **kw: pytest.fail("opened oversized result"))
            with pytest.raises(demo_files.DemoSizeLimitError):
                demo_files.read_job_json(path)
        path.unlink()


@pytest.mark.parametrize("raw", [b'{"a":1', b'{}{}', b'{"a":"\xff"}'])
def test_worker_result_rejects_incomplete_trailing_or_invalid_utf8(tmp_path, monkeypatch, raw):
    path = tmp_path / "analysis-result.json"
    path.write_bytes(raw)
    for decoder in (demo_files.from_json, None):
        monkeypatch.setattr(demo_files, "from_json", decoder)
        with pytest.raises(ValueError):
            demo_files.read_job_json(path)
