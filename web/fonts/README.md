# Chinese plot font

`JinkeCJK-Regular.otf` is a renamed, unhinted subset of the open Noto Sans CJK SC
Regular font. It is distributed under the SIL Open Font License 1.1; the complete
license is included in `OFL-NotoSansCJK.txt` and embedded in exported lessons.

Official upstream source:
https://github.com/notofonts/noto-cjk/blob/main/Sans/OTF/SimplifiedChinese/NotoSansCJKsc-Regular.otf

Original source SHA-256:
`2c76254f6fc379fddfce0a7e84fb5385bb135d3e399294f6eeb6680d0365b74b`

The subset retains 29,066 Unicode mappings, including CJK unified ideographs,
extension A, compatibility ideographs, radicals, Chinese punctuation, Latin
letters and common mathematics/currency symbols. Unicode ranges:

`0000-024F,2000-206F,20A0-20CF,2100-22FF,2E80-2FDF,3000-303F,31C0-31EF,3400-9FFF,F900-FAFF,FE10-FE6F,FF00-FFEF`

It was generated using FontTools 4.51.0 with hinting disabled and the `ccmp`,
`liga`, `kern` layout features retained. Family, full and PostScript names were
changed to `Jinke CJK` / `JinkeCJK-Regular`, including CFF font names.

The platform serves this font from its own static assets. Standalone HTML
exports embed it directly, so plots never need an external font request.
