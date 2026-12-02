from unittest.mock import Mock

from lazyedit.subtitles_burner import burner


def _build_styles(monkeypatch, linked_scale, size=(1080, 1920)):
    components = burner._load_burner_module()
    encode = Mock()
    monkeypatch.setattr(burner, "_load_burner_module", lambda: (*components[:-1], encode))
    monkeypatch.setattr(burner, "_get_video_resolution", lambda _path: size)
    slots = [
        burner.BurnSlotConfig(1, "en", "unused.json", "en", font_scale=0.72),
        burner.BurnSlotConfig(2, "ja", "unused.json", "ja", font_scale=0.70, kana_romaji=True),
        burner.BurnSlotConfig(3, "zh-Hant", "unused.json", "zh", pinyin=True),
        burner.BurnSlotConfig(4, "fr", "unused.json", "fr", font_scale=0.84),
    ]
    burner.burn_video_with_slots(
        "unused.mp4", "unused.avi", slots, height_ratio=0.4, rows=4, cols=1,
        lift_ratio=0, linked_font_scale=linked_scale,
    )
    return encode.call_args.args[2:]


def test_story_uses_same_main_size_without_losing_ruby(monkeypatch):
    _, assignments = _build_styles(monkeypatch, 1.0)
    styles = [entry.style for entry in assignments]
    assert [style.main_font_size for style in styles] == [60] * 4
    assert [style.ruby_font_size for style in styles] == [0, 36, 36, 0]


def test_global_scale_and_resolution_apply_to_every_row(monkeypatch):
    _, reduced = _build_styles(monkeypatch, 0.8)
    _, lower_resolution = _build_styles(monkeypatch, 1.0, size=(720, 1280))
    assert [entry.style.main_font_size for entry in reduced] == [48] * 4
    assert [entry.style.main_font_size for entry in lower_resolution] == [39] * 4


def test_other_layouts_can_still_set_individual_scales(monkeypatch):
    _, assignments = _build_styles(monkeypatch, None)
    assert len({entry.style.main_font_size for entry in assignments}) > 1


def test_long_cue_splits_without_changing_the_shared_font_or_outer_times(monkeypatch):
    layout, (english, *_) = _build_styles(monkeypatch, 1.0)
    from subtitles_burner import burner as renderer

    text = "A long line can take more than one subtitle segment without making its font smaller."
    tokens = [renderer.RubyToken(word) for word in text.split(" ")]
    spaced_tokens = []
    for token in tokens:
        if spaced_tokens:
            spaced_tokens.append(renderer.RubyToken(" "))
        spaced_tokens.append(token)
    original = renderer.SubtitleSegment(1.0, 7.0, spaced_tokens, text)
    slot = layout.slots[0]
    segments = renderer._auto_split_segments_for_slot([original], slot, english.style)
    assert len(segments) > 1
    assert segments[0].start_time == 1.0 and segments[-1].end_time == 7.0
    assert " ".join(segment.text.strip() for segment in segments) == text
    assert english.style.main_font_size == 60
