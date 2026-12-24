# `pkg/film`

The video project and its renderer. It is pure: no files, no processes, no clock. It depends on std and `image`.
Only the recorder part uses it. The preview and the export call the same `film.render`, so they are equal.

| File | Content |
|---|---|
| `project`, `clean`, `store`, `history` | The model, the limits of the values, JSON and presets, undo and redo |
| `time`, `pieces`, `spans` | The time maps, and the changes of pieces, zooms and regions |
| `track`, `pointer`, `camera`, `motion`, `autozoom`, `smooth` | Pointer data, the smooth pointer path, the view of the zooms, automatic zooms |
| `frame`, `backdrop` | Output sizes, the place of the picture, background, shadow and corners |
| `render`, `scale`, `hide`, `cursor`, `color` | The pixels |
| `sound` | The sound as data for the `ffmpeg` command |
| `c/loops.c` | Only the inner loops of the scaler. Blood does the same loops 10 times slower. The tests compare the two |

## Rules

- Stored times are milliseconds of the source. Names with `_us` are microseconds. `frame_ms` and `frame_us` round up, so
  `frame_at` gives the same frame back.
- For each output frame `n`: `us = frame_us(n, fps)`, then `Timeline.place(us)`, then decode `Timeline.source_frame(place)`,
  then `film.render(...)`. In a gap, the renderer does not read the frame.
- Give the frame a fixed frame rate (`fps` filter of `ffmpeg`), so that frame `n` is at `n / fps`. A region is active
  for one more frame on each side, but not more.
- A hidden region shows only the averages of large cells. The blur is a smooth picture of the same averages. For a secret, use `Solid`:
  over many frames with a moving content, averages also give information.
- The project can have any values. The renderer uses a copy with correct values (`Project.clean`).
- Lengths of the frame are parts of an output side, and lengths of the pointer are parts of the source. Do not add a length in output pixels:
  the preview would then be different from the export.
- A `Renderer` keeps the background, the motion and the buffers. Call `reset` for another track. Use one for each output size:
  a change of the size draws the background again. Several renderers can work at the same time in different threads.
- `Project.has_pointer` says that the picture has no pointer, and that a track has it. The caller sets it. A track without
  `has_pointer` gives click effects, click sounds and zooms that follow, but no pointer.

## Look and measure

`tools/b test pkg/film/ -k demo` writes pictures to `build/shots/film_*.png`.
`tools/b test pkg/film/ -k timing --release --show-output` writes the time of a frame.
