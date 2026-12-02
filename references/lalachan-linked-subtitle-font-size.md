# Linked Subtitle Size for LALACHAN

The desert and Shanghai-to-Tokushima releases used per-language font scales
to fit long lines. Their burn receipts (1043 and 1045) record different scales
in the same subtitle stack. The earlier rocket release (1040) used the same
scale in every row. Adding French did not itself introduce this mismatch.

New burns with publish category `lalachan` use one main font size for all
subtitle rows, including on a native portrait source. Selecting the LALACHAN
portrait preset also links the rows when no category is supplied. The renderer
starts from a stable size based on the layout geometry, checks the vertical
space for ruby, and applies the global font-size control to the whole stack.
Japanese furigana, Chinese pinyin, grammar colors, and speaker indicators
keep their existing behavior. Other layouts may still set individual scales.

Long captions can split within their original cue. Review the first and
longest cues at phone size before publishing. If a line needs editing, shorten
the translation without changing its meaning or cue times rather than making
one language smaller. This change affects future burns only.

Regression checks:

```bash
python -m pytest -q tests/test_subtitle_linked_font_size.py tests/test_empty_corrected_burn.py
```
